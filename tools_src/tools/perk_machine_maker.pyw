"""Blackwing Perk Machine Maker - design and place PERK MACHINES for BO7 (Kronos) and BO3. Double-click the desktop
shortcut "Blackwing Perk Machine Maker" (or: py -3.12 tools\\perk_machine_maker.pyw).

The perks themselves are made in the Perk / Augment Maker (perk_maker.pyw). Here, per map project, each machine gets:
which perk it sells (one of our 215, a BO7 stock perk, or RANDOM = Wunderfizz style with an optional pool), price, look
(BO7 machine model / BO3 model or stock prefab), glow colour, light / fx, hint, jingle / buy sound, where it stands and
which way it faces. The map view: click a machine to pick it, drag to move it, R / right-click turns it 90 degrees.

Buttons (engine: tools\\perk_machine_core.py)
    Check          the design checks (perks exist, known BO7 models only, prices, colours, inside a room, 30-model cap)
    Save           data\\perk_machines\\<project>.json + the map project's perks (+ the start-room BO3 truth machines)
                   - under edit locks, with backups in data\\perk_machines\\backups
    Save & Build   Save, then rebuild the start room bundle / import pack into D:\\zm_bo7_staging\\perk_machine_maker
                   (never kronos\\mods: the install is done by main Claude)
    BO3 export     Radiant prefabs + GSC + aliases + zone + README -> D:\\zm_bo7_staging\\bo3_export\\perk_machines\\<project>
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
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import perk_machine_core as C  # noqa: E402
import game_targets as GT  # noqa: E402  (12-01 claude-cod-coverage: one target list, data\game_targets.json)

APP = "Blackwing Perk Machine Maker"
BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"
KINDS = [("perk", "Our perk (215)"), ("stock", "BO7 stock perk"), ("random", "Random perk (Wunderfizz)")]


def hexrgb(rgb):
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, c))) for c in rgb)


class App:
    def __init__(self, root, key=None):
        self.root = root
        self._poll_after = None
        root.bind("<Destroy>", self._cancel_poll, add="+")
        self.q = queue.Queue()
        self.d = None
        self.proj = None
        self.sel = None
        self.dirty = False
        self.busy = False
        self.view = {"s": 0.1, "ox": 0.0, "oy": 0.0}
        self.drag = None
        self.vars = {}
        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1500x900")
        try:
            root.iconbitmap(os.path.join(HERE, "perk_machine_maker.ico"))
        except tk.TclError:
            pass
        self.style()
        self.build_ui()
        self.perk_choices = ["%s  (%s)" % (p["name"], p["id"]) for p in sorted(C.perks(), key=lambda p: p["name"].lower())]
        self.cb_perk.configure(values=self.perk_choices)
        projects = C.list_projects()
        self.cb_proj.configure(values=projects)
        first = key or ("imp_mustafar_m_lf" if "imp_mustafar_m_lf" in projects else (projects[0] if projects else ""))
        if first:
            self.cb_proj.set(first)
            self.load(first)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._poll_after = root.after(150, self.poll)

    # ------------------------------------------------------------------ ui
    def style(self):
        s = ttk.Style(self.root)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10), bordercolor="#3a4252")
        s.configure("TFrame", background=BG)
        s.configure("Card.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Card.TLabel", background=PANEL, foreground=FG)
        s.configure("Dim.TLabel", foreground=DIM)
        s.configure("Head.TLabel", font=("Segoe UI", 15, "bold"), foreground=ACCENT)
        s.configure("Sec.TLabel", background=PANEL, foreground=ACCENT, font=("Segoe UI", 10, "bold"))
        s.configure("TButton", background="#334155", foreground=FG, padding=(10, 5))
        s.map("TButton", background=[("active", "#475569"), ("disabled", "#2a303b")], foreground=[("disabled", "#6b7487")])
        s.configure("Accent.TButton", background="#0e7490", font=("Segoe UI", 10, "bold"))
        s.map("Accent.TButton", background=[("active", "#0891b2")])
        s.configure("TEntry", fieldbackground=PANEL, foreground=FG, insertcolor=FG)
        s.configure("TCombobox", fieldbackground=PANEL, foreground=FG, arrowcolor=FG)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)])
        s.configure("TRadiobutton", background=PANEL, foreground=FG)
        s.configure("TCheckbutton", background=BG, foreground=FG)

    def build_ui(self):
        top = ttk.Frame(self.root)
        top.pack(fill="x", padx=10, pady=(8, 4))
        ttk.Label(top, text=APP, style="Head.TLabel").pack(side="left")
        ttk.Label(top, text="   Map project").pack(side="left")
        self.cb_proj = ttk.Combobox(top, width=30, state="readonly")
        self.cb_proj.pack(side="left", padx=4)
        self.cb_proj.bind("<<ComboboxSelected>>", lambda e: self.load(self.cb_proj.get()))
        ttk.Button(top, text="Reload from project", command=self.reload_from_project).pack(side="left", padx=4)
        self.lbl_info = ttk.Label(top, text="", style="Dim.TLabel")
        self.lbl_info.pack(side="left", padx=8)

        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True, padx=10)
        # left: list
        left = ttk.Frame(body, style="Card.TFrame")
        left.pack(side="left", fill="y", padx=(0, 6))
        ttk.Label(left, text="Machines", style="Sec.TLabel").pack(anchor="w", padx=6, pady=(6, 2))
        self.lb = tk.Listbox(left, width=34, bg=PANEL, fg=FG, selectbackground="#0e7490", highlightthickness=0,
                             activestyle="none", font=("Segoe UI", 10), exportselection=False)
        self.lb.pack(fill="both", expand=True, padx=6)
        self.lb.bind("<<ListboxSelect>>", lambda e: self.pick(self.lb.curselection()[0] if self.lb.curselection() else None))
        for txt, kind in (("+ Perk machine", "perk"), ("+ BO7 stock perk", "stock"), ("+ Random perk (Wunderfizz)", "random")):
            ttk.Button(left, text=txt, command=lambda k=kind: self.add(k)).pack(fill="x", padx=6, pady=2)
        ttk.Button(left, text="Duplicate", command=self.duplicate).pack(fill="x", padx=6, pady=2)
        ttk.Button(left, text="Delete", command=self.delete).pack(fill="x", padx=6, pady=(2, 8))
        # middle: map
        mid = ttk.Frame(body)
        mid.pack(side="left", fill="both", expand=True)
        self.cv = tk.Canvas(mid, bg="#11151c", highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Button-1>", self.on_down)
        self.cv.bind("<B1-Motion>", self.on_drag)
        self.cv.bind("<ButtonRelease-1>", self.on_up)
        self.cv.bind("<Button-3>", lambda e: self.turn(90))
        self.cv.bind("<MouseWheel>", self.on_wheel)
        self.cv.bind("<Configure>", lambda e: self.draw())
        self.root.bind("<KeyPress-r>", lambda e: self.turn(90) if self.root.focus_get() in (self.cv, self.lb, None) else None)
        ttk.Label(mid, text="click = pick   drag = move   R / right-click = turn 90   wheel = zoom   "
                            "arrow = the way the machine's front looks", style="Dim.TLabel").pack(anchor="w")
        # right: editor
        right = ttk.Frame(body, style="Card.TFrame")
        right.pack(side="left", fill="y", padx=(6, 0))
        self.form = right
        r = 0

        def sec(t):
            nonlocal r
            ttk.Label(right, text=t, style="Sec.TLabel").grid(row=r, column=0, columnspan=3, sticky="w", padx=6, pady=(8, 2))
            r += 1

        def row(label, widget, extra=None):
            nonlocal r
            ttk.Label(right, text=label, style="Card.TLabel").grid(row=r, column=0, sticky="w", padx=6, pady=1)
            widget.grid(row=r, column=1, sticky="we", padx=4, pady=1)
            if extra is not None:
                extra.grid(row=r, column=2, sticky="w", padx=2)
            r += 1
            return widget

        def var(name, kind=tk.StringVar):
            v = kind()
            self.vars[name] = v
            v.trace_add("write", lambda *_: self.form_changed(name))
            return v

        sec("What it sells")
        kf = ttk.Frame(right, style="Card.TFrame")
        for k, t in KINDS:
            ttk.Radiobutton(kf, text=t, value=k, variable=var("kind")).pack(anchor="w")
        row("Kind", kf)
        self.cb_perk = row("Perk", ttk.Combobox(right, width=34, textvariable=var("perk_txt")))
        self.cb_stock = row("Stock perk", ttk.Combobox(right, width=34, state="readonly", values=list(C.BO7_STOCK),
                                                       textvariable=var("stock")))
        self.e_pool = row("Random pool", ttk.Entry(right, width=36, textvariable=var("pool")))
        ttk.Label(right, text="ids, comma separated; empty = every perk", style="Card.TLabel").grid(row=r, column=1, sticky="w")
        r += 1
        self.lbl_sells = ttk.Label(right, text="", style="Card.TLabel", foreground=DIM, wraplength=330)
        self.lbl_sells.grid(row=r, column=0, columnspan=3, sticky="w", padx=6)
        r += 1
        sec("Price + text")
        row("Price (0 = shop)", ttk.Entry(right, width=12, textvariable=var("price")))
        row("Label", ttk.Entry(right, width=36, textvariable=var("label")))
        row("Hint name", ttk.Entry(right, width=36, textvariable=var("hint")))
        sec("BO7 look (BO7 models only)")
        self.cb_model = row("Model", ttk.Combobox(right, width=34, state="readonly", values=C.BO7_MODEL_NAMES,
                                                 textvariable=var("bo7_model")))
        self.lbl_model = ttk.Label(right, text="", style="Card.TLabel", foreground=DIM)
        self.lbl_model.grid(row=r, column=1, sticky="w")
        r += 1
        self.sw = tk.Label(right, text="", width=4, bg="#000000")
        row("Glow colour", ttk.Combobox(right, width=12, state="readonly", values=C.GLOWS, textvariable=var("glow")), self.sw)
        row("Light / fx", ttk.Combobox(right, width=12, state="readonly", values=list(C.FX_BO7), textvariable=var("fx")))
        row("Buy sound (alias)", ttk.Entry(right, width=36, textvariable=var("sound")))
        sec("Where")
        row("X", ttk.Entry(right, width=12, textvariable=var("x")))
        row("Y", ttk.Entry(right, width=12, textvariable=var("y")))
        row("Z", ttk.Entry(right, width=12, textvariable=var("z")))
        row("Facing (deg)", ttk.Entry(right, width=12, textvariable=var("facing")))
        sec("BO3 (Radiant prefab)")
        row("Model", ttk.Entry(right, width=36, textvariable=var("b3_model")))
        row("Stock prefab", ttk.Combobox(right, width=34, values=[""] + sorted(set(C.BO3_STOCK_PREFAB.values())),
                                         textvariable=var("b3_prefab")))
        row("Jingle alias", ttk.Entry(right, width=36, textvariable=var("b3_jingle")))
        row("Sting alias", ttk.Entry(right, width=36, textvariable=var("b3_sting")))
        row("Light colour r g b", ttk.Entry(right, width=16, textvariable=var("b3_light")))
        row("Light radius", ttk.Entry(right, width=8, textvariable=var("b3_light_radius")))
        row("FX (BO3 path)", ttk.Entry(right, width=36, textvariable=var("b3_fx")))
        sec("Preview")
        self.pv = tk.Canvas(right, width=330, height=150, bg="#0b0e13", highlightthickness=0)
        self.pv.grid(row=r, column=0, columnspan=3, padx=6, pady=4)
        r += 1
        # bottom
        bot = ttk.Frame(self.root)
        bot.pack(fill="x", padx=10, pady=6)
        ttk.Button(bot, text="1. Check", command=self.check).pack(side="left")
        ttk.Button(bot, text="2. Save", command=self.save).pack(side="left", padx=4)
        self.b_build = ttk.Button(bot, text="3. Save & Build (BO7 -> staging)", style="Accent.TButton", command=self.build)
        self.b_build.pack(side="left", padx=4)
        self.b_bo3 = ttk.Button(bot, text="BO3 export", command=self.bo3)
        self.b_bo3.pack(side="left", padx=4)
        _t0 = GT.initial_target("perk_machine_maker")
        self.v_other = tk.StringVar(value=_t0 if GT.is_other(_t0) else "WaW")
        _oth = [t for t in GT.labels_for("perk_machine_maker", only=("waw", "bo1"))]
        ttk.Combobox(bot, textvariable=self.v_other, values=_oth, state="readonly", width=5).pack(side="left", padx=(8, 2))
        ttk.Button(bot, text="export", command=self.other_export).pack(side="left")
        self.full = tk.BooleanVar(value=False)
        ttk.Checkbutton(bot, text="full import pack (not the start room)", variable=self.full).pack(side="left", padx=8)
        self.log = tk.Text(self.root, height=9, bg="#0b0e13", fg=FG, insertbackground=FG, font=("Consolas", 9))
        self.log.pack(fill="x", padx=10, pady=(0, 8))
        for t, c in (("bad", BAD), ("warn", WARN), ("ok", GOOD)):
            self.log.tag_configure(t, foreground=c)

    def say(self, text, tag=None):
        self.log.insert("end", text + "\n", tag or ())
        self.log.see("end")

    # ------------------------------------------------------------------ data
    def load(self, key):
        if self.dirty and self.d and not messagebox.askyesno(APP, "Unsaved changes to %s. Drop them?" % self.d["project"]):
            self.cb_proj.set(self.d["project"])
            return
        try:
            self.proj = C.load_project(key)
            self.d = C.load_design(key)
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror(APP, "Could not load %s:\n%s" % (key, ex))
            return
        sr = C.startroom_maps().get(key)
        info = "%s - %d rooms" % (self.proj.get("title", key), len(self.proj.get("rooms", [])))
        if sr:
            info += "   start room: %s%s" % (sr[0], " (BO3 truth %s)" % sr[1] if sr[1] else "")
        self.lbl_info.configure(text=info + ("" if os.path.isfile(C.design_path(key)) else "   (new design from the project)"))
        self.dirty = False
        self.fit_view()
        self.refresh_list()
        self.pick(0 if self.d["machines"] else None)

    def reload_from_project(self):
        if not self.d:
            return
        if not messagebox.askyesno(APP, "Throw away this design and read the machines from the map project again?"):
            return
        self.d = C.design_from_project(self.d["project"], self.proj)
        self.dirty = True
        self.refresh_list()
        self.pick(0 if self.d["machines"] else None)

    def refresh_list(self):
        self.lb.delete(0, "end")
        for m in self.d["machines"]:
            tag = {"perk": "", "stock": "[stock] ", "random": "[random] "}.get(m["kind"], "")
            self.lb.insert("end", "%s  %s%s  $%d" % (m["id"], tag, C.machine_name(m), C.shop_price(m)))
        if self.sel is not None and self.sel < len(self.d["machines"]):
            self.lb.selection_clear(0, "end")
            self.lb.selection_set(self.sel)
        self.draw()

    def cur(self):
        if self.d and self.sel is not None and 0 <= self.sel < len(self.d["machines"]):
            return self.d["machines"][self.sel]
        return None

    def pick(self, i):
        self.sel = i
        m = self.cur()
        self._loading = True
        try:
            if m:
                p = C.perk_by_id(m.get("perk"))
                vals = {"kind": m["kind"], "perk_txt": "%s  (%s)" % (p["name"], p["id"]) if p else (m.get("perk") or ""),
                        "stock": m.get("stock") or "", "pool": ", ".join(m.get("pool") or []),
                        "price": str(int(m.get("price") or 0)), "label": m.get("label") or "", "hint": m.get("hint") or "",
                        "bo7_model": m.get("bo7_model") or "", "glow": m.get("glow") or "-", "fx": m.get("fx") or "-",
                        "sound": m.get("sound") or "", "x": "%g" % m["pos"][0], "y": "%g" % m["pos"][1],
                        "z": "%g" % m["pos"][2], "facing": "%g" % float(m.get("facing", 270))}
                b3 = m.get("bo3") or {}
                for k in ("model", "prefab", "jingle", "sting", "light", "light_radius", "fx"):
                    vals["b3_" + k] = str(b3.get(k) if b3.get(k) is not None else "")
                for k, v in vals.items():
                    self.vars[k].set(v)
                self.lb.selection_clear(0, "end")
                self.lb.selection_set(i)
                self.lb.see(i)
        finally:
            self._loading = False
        self.update_side()
        self.draw()

    def form_changed(self, name):
        if getattr(self, "_loading", False):
            return
        m = self.cur()
        if not m:
            return
        v = self.vars[name].get()
        try:
            if name == "kind":
                m["kind"] = v
                if v == "random" and not m.get("price"):
                    m["price"] = 1500
            elif name == "perk_txt":
                pid = v.rsplit("(", 1)[-1].rstrip(") ").strip() if "(" in v else C.norm_id(v)
                if C.perk_by_id(pid):
                    old = m.get("perk")
                    m["perk"] = pid
                    if old != pid:      # new perk: its own look unless the user picked one
                        m["bo7_model"] = C.perk_look(pid) or m.get("bo7_model")
                        m["glow"] = C.nearest_glow(C.rgb_hex(C.perk_by_id(pid).get("rgb")))
                        m["bo3"] = dict(m.get("bo3") or {}, model="", prefab="", jingle="", sting="", light="")
                        C.fill_defaults(m)
                        self.after_idle_pick()
            elif name == "stock":
                m["stock"] = v
            elif name == "pool":
                m["pool"] = [C.norm_id(x) for x in v.replace(";", ",").split(",") if x.strip()]
            elif name == "price":
                m["price"] = int(float(v or 0))
            elif name in ("label", "hint", "bo7_model", "glow", "fx", "sound"):
                m[name] = v.strip()
            elif name in ("x", "y", "z"):
                m["pos"]["xyz".index(name)] = round(float(v), 1)
            elif name == "facing":
                m["facing"] = float(v) % 360.0
            elif name.startswith("b3_"):
                k = name[3:]
                m.setdefault("bo3", {})[k] = int(float(v)) if k == "light_radius" and v.strip() else v.strip()
        except (ValueError, IndexError):
            return          # half-typed number: keep the old value
        self.dirty = True
        self.update_side()
        self.refresh_list()

    def after_idle_pick(self):
        self.root.after_idle(lambda: self.pick(self.sel))

    def update_side(self):
        m = self.cur()
        st = "normal" if m else "disabled"
        for w in (self.cb_perk, self.e_pool):
            w.configure(state=st)
        if not m:
            self.lbl_sells.configure(text="")
            self.draw_preview(None)
            return
        k = m["kind"]
        self.cb_perk.configure(state="normal" if k == "perk" else "disabled")
        self.cb_stock.configure(state="readonly" if k == "stock" else "disabled")
        self.e_pool.configure(state="normal" if k == "random" else "disabled")
        if k == "stock":
            t = "BO7 sells %s as our %s (shop stand-in). BO3: %s." % (
                m.get("stock") or "?", C.BO7_STOCK.get(m.get("stock") or "", "?"),
                "stock prefab " + C.BO3_STOCK_PREFAB[m["stock"]] if m.get("stock") in C.BO3_STOCK_PREFAB
                else "a bw_perk_vend struct")
        elif k == "random":
            t = "A random perk the player does not hold yet, from %s; one flat price." % (
                "%d perks" % len(m["pool"]) if m.get("pool") else "every perk")
        else:
            p = C.perk_by_id(m.get("perk"))
            t = ("%s - %s (shop price %d)" % (p["name"], p.get("desc", ""), p.get("cost", 0))) if p else "pick a perk"
        self.lbl_sells.configure(text=t + "\nHint: " + C.hint_text(m))
        seen = dict((a, c) for a, _, c in C.BO7_MODELS).get(m.get("bo7_model"))
        self.lbl_model.configure(text={True: "seen working in game", False: "in every host's catalog (not seen yet)",
                                       None: "NOT a known BO7 model"}[seen], foreground=GOOD if seen else (WARN if seen is False else BAD))
        self.sw.configure(bg=hexrgb(C.OUTLINE_RGB.get(m.get("glow"), (0, 0, 0))))
        self.draw_preview(m)

    def draw_preview(self, m):
        c = self.pv
        c.delete("all")
        if not m:
            return
        col = hexrgb(C.preview_rgb(m))
        glow = m.get("glow") in C.OUTLINE_RGB
        if glow:
            for i, w in enumerate((10, 6, 3)):
                c.create_rectangle(140 - w, 12 - w, 190 + w, 118 + w, outline=col, width=2, stipple="gray50" if i < 2 else "")
        c.create_rectangle(140, 12, 190, 118, fill="#2a2f3a", outline=col, width=2)
        c.create_rectangle(146, 20, 184, 70, fill=col, outline="")
        c.create_text(165, 92, text=("?" if m["kind"] == "random" else C.machine_name(m)[:2].upper()), fill=FG,
                      font=("Segoe UI", 14, "bold"))
        if m.get("fx") == "wbglow":
            c.create_oval(150, 110, 180, 130, fill="#ffe14a", outline="")
        elif m.get("fx") == "paplight":
            c.create_oval(148, 2, 162, 14, fill="#ffe14a", outline="")
            c.create_oval(168, 2, 182, 14, fill="#4ade80", outline="")
        c.create_text(165, 140, text=C.hint_text(m), fill=DIM, font=("Segoe UI", 8))
        c.create_text(8, 8, anchor="nw", text=(m.get("bo7_model") or "-").replace("t10_zm_machine_", ""), fill=DIM,
                      font=("Segoe UI", 8))

    # ------------------------------------------------------------------ map
    def fit_view(self):
        rooms = (self.proj or {}).get("rooms", [])
        pts = [(r["bounds"]["x0"], r["bounds"]["y0"]) for r in rooms] + [(r["bounds"]["x1"], r["bounds"]["y1"]) for r in rooms]
        pts += [(m["pos"][0], m["pos"][1]) for m in (self.d or {}).get("machines", [])]
        if not pts:
            pts = [(-1000, -1000), (1000, 1000)]
        x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
        y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
        w, h = max(self.cv.winfo_width(), 600), max(self.cv.winfo_height(), 500)
        s = min((w - 40) / max(x1 - x0, 1), (h - 40) / max(y1 - y0, 1))
        self.view = {"s": s, "ox": (x0 + x1) / 2, "oy": (y0 + y1) / 2}

    def w2c(self, x, y):
        w, h = self.cv.winfo_width(), self.cv.winfo_height()
        return w / 2 + (x - self.view["ox"]) * self.view["s"], h / 2 - (y - self.view["oy"]) * self.view["s"]

    def c2w(self, cx, cy):
        w, h = self.cv.winfo_width(), self.cv.winfo_height()
        return self.view["ox"] + (cx - w / 2) / self.view["s"], self.view["oy"] - (cy - h / 2) / self.view["s"]

    def draw(self):
        cv = self.cv
        cv.delete("all")
        if not self.d:
            return
        for r in (self.proj or {}).get("rooms", []):
            b = r["bounds"]
            a, bb = self.w2c(b["x0"], b["y0"]), self.w2c(b["x1"], b["y1"])
            cv.create_rectangle(a[0], a[1], bb[0], bb[1], outline="#3a4252", fill="#1a1f29")
        for b in (self.proj or {}).get("buys", []):
            if b.get("kind") in ("pap", "mystery box"):
                x, y = self.w2c(b["pos"][0], b["pos"][1])
                cv.create_text(x, y, text="PaP" if b["kind"] == "pap" else "?", fill=DIM, font=("Segoe UI", 8))
        import math
        for i, m in enumerate(self.d["machines"]):
            x, y = self.w2c(m["pos"][0], m["pos"][1])
            col = hexrgb(C.preview_rgb(m))
            sz = max(5, min(14, 40 * self.view["s"]))
            if m.get("glow") in C.OUTLINE_RGB:
                cv.create_oval(x - sz * 1.9, y - sz * 1.9, x + sz * 1.9, y + sz * 1.9, outline=col, dash=(2, 2))
            cv.create_rectangle(x - sz, y - sz, x + sz, y + sz, fill=col, outline="#ffffff" if i == self.sel else "#000000",
                                width=3 if i == self.sel else 1)
            a = math.radians(float(m.get("facing", 270)))
            cv.create_line(x, y, x + math.cos(a) * sz * 2.6, y - math.sin(a) * sz * 2.6, fill="#ffffff", arrow="last")
            cv.create_text(x, y + sz + 9, text=("? " if m["kind"] == "random" else "") + C.machine_name(m), fill=FG,
                           font=("Segoe UI", 8))

    def hit(self, cx, cy):
        best, bd = None, 18.0
        for i, m in enumerate(self.d["machines"] if self.d else []):
            x, y = self.w2c(m["pos"][0], m["pos"][1])
            dd = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            if dd < bd:
                best, bd = i, dd
        return best

    def on_down(self, e):
        self.cv.focus_set()
        i = self.hit(e.x, e.y)
        if i is not None:
            self.pick(i)
            self.drag = ("m", e.x, e.y)
        else:
            self.drag = ("pan", e.x, e.y, self.view["ox"], self.view["oy"])

    def on_drag(self, e):
        if not self.drag:
            return
        if self.drag[0] == "pan":
            _, x0, y0, ox, oy = self.drag
            self.view["ox"] = ox - (e.x - x0) / self.view["s"]
            self.view["oy"] = oy + (e.y - y0) / self.view["s"]
            self.draw()
            return
        m = self.cur()
        if not m:
            return
        wx, wy = self.c2w(e.x, e.y)
        m["pos"][0], m["pos"][1] = round(wx, 1), round(wy, 1)
        rid = C._room_holding(self.proj, [wx, wy, m["pos"][2]]) or C._nearest_room(self.proj, [wx, wy, m["pos"][2]])
        for r in self.proj.get("rooms", []):
            if r["id"] == rid and r.get("bounds", {}).get("floor_z") is not None:
                m["pos"][2] = round(float(r["bounds"]["floor_z"]), 1)
                m["room"] = rid
        self.dirty = True
        self.draw()

    def on_up(self, e):
        if self.drag and self.drag[0] == "m":
            self.pick(self.sel)
            self.refresh_list()
        self.drag = None

    def on_wheel(self, e):
        f = 1.15 if e.delta > 0 else 1 / 1.15
        wx, wy = self.c2w(e.x, e.y)
        self.view["s"] *= f
        nx, ny = self.c2w(e.x, e.y)
        self.view["ox"] += wx - nx
        self.view["oy"] += wy - ny
        self.draw()

    def turn(self, deg):
        m = self.cur()
        if m:
            m["facing"] = (float(m.get("facing", 270)) + deg) % 360.0
            self.dirty = True
            self.pick(self.sel)

    # ------------------------------------------------------------------ edit
    def add(self, kind):
        if not self.d:
            return
        x, y = self.view["ox"], self.view["oy"]
        z = 0.0
        if self.proj and self.proj.get("rooms"):
            rid = C._nearest_room(self.proj, [x, y, 0])
            r = next(r for r in self.proj["rooms"] if r["id"] == rid)
            b = r["bounds"]
            x, y, z = (b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2, float(b.get("floor_z", 0))
        perk = "headhunter" if kind == "perk" else ""
        m = C.new_machine(self.d, kind=kind, perk=perk, stock="Juggernog" if kind == "stock" else "", pos=[x, y, z])
        self.d["machines"].append(m)
        self.dirty = True
        self.refresh_list()
        self.pick(len(self.d["machines"]) - 1)

    def duplicate(self):
        m = self.cur()
        if not m:
            return
        n = copy.deepcopy(m)
        n["id"] = C.new_machine(self.d)["id"]
        n["src_id"] = ""
        n["pos"] = [n["pos"][0] + 64, n["pos"][1], n["pos"][2]]
        self.d["machines"].append(n)
        self.dirty = True
        self.refresh_list()
        self.pick(len(self.d["machines"]) - 1)

    def delete(self):
        m = self.cur()
        if not m:
            return
        if m.get("src_id"):
            self.d.setdefault("removed_src", []).append(m["src_id"])
        del self.d["machines"][self.sel]
        self.dirty = True
        self.sel = None
        self.refresh_list()
        self.pick(0 if self.d["machines"] else None)

    # ------------------------------------------------------------------ actions
    def check(self):
        if not self.d:
            return []
        res = C.validate(self.d, self.proj)
        self.say("---- check %s" % self.d["project"])
        for lv, t in res:
            self.say("%-4s %s" % (lv, t), lv)
        return res

    def save(self, then=None):
        if not self.d or self.busy:
            return
        if any(lv == "bad" for lv, _ in self.check()):
            messagebox.showwarning(APP, "Fix the red lines first.")
            return
        try:
            C.save_design(self.d)
            res = C.apply(self.d, log=lambda t: self.say(t))
        except Exception as ex:  # noqa: BLE001
            self.say("SAVE FAILED: %s" % ex, "bad")
            messagebox.showerror(APP, "Save failed:\n%s" % ex)
            return
        self.dirty = False
        self.d["removed_src"] = []
        C.save_design(self.d)
        self.proj = C.load_project(self.d["project"])
        self.say("saved: %s (%d machines)%s" % (C.design_path(self.d["project"]), res["records"],
                                                ", truth %s" % os.path.basename(res["truth"]) if res["truth"] else ""), "ok")
        if then:
            then()

    def run_bg(self, title, fn):
        self.busy = True
        for b in (self.b_build, self.b_bo3):
            b.configure(state="disabled")
        self.say("---- %s (running, this can take minutes)" % title)

        def work():
            try:
                out = fn()
            except Exception as ex:  # noqa: BLE001
                out = ex
            self.q.put((title, out))
        threading.Thread(target=work, daemon=True).start()

    def build(self):
        d = copy.deepcopy(self.d) if self.d else None
        self.save(then=lambda: self.run_bg("Save & Build", lambda: C.build_bo7(
            d, full=self.full.get(), log=lambda t: self.q.put(("log", t)))))

    def other_export(self):
        """12-01 claude-cod-coverage: WaW / BO1 prefab + spots GSC from the SAVED designs (oldcod_content_gen)"""
        if self.d and not self.busy:
            C.save_design(self.d)
        GT.gui_export(self.root, "perk_machine_maker", self.v_other.get(), log=self.say, app=APP)

    def bo3(self):
        if not self.d or self.busy:
            return
        if any(lv == "bad" for lv, _ in self.check()):
            messagebox.showwarning(APP, "Fix the red lines first.")
            return
        C.save_design(self.d)
        d = copy.deepcopy(self.d)
        self.run_bg("BO3 export", lambda: C.export_bo3(d, log=lambda t: self.q.put(("log", t))))

    def poll(self):
        try:
            if not self.root.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            while True:
                title, out = self.q.get_nowait()
                if title == "log":
                    self.say(out)
                    continue
                self.busy = False
                for b in (self.b_build, self.b_bo3):
                    b.configure(state="normal")
                if isinstance(out, Exception):
                    self.say("%s FAILED: %s" % (title, out), "bad")
                elif title == "Save & Build":
                    ok, _cmd, tail = out
                    self.say(tail[-1500:])
                    self.say("BUILD %s -> %s" % ("OK" if ok else "FAILED", C.STAGING), "ok" if ok else "bad")
                else:
                    self.say("BO3 export %s -> %s" % ("OK" if out.get("ok") else "WITH PROBLEMS", out.get("out")),
                             "ok" if out.get("ok") else "bad")
                    for t, ok in out.get("checks", []):
                        if not ok:
                            self.say("  failed: " + t, "bad")
        except queue.Empty:
            pass
        try:
            if self.root.winfo_exists():
                self._poll_after = self.root.after(200, self.poll)
        except tk.TclError:
            self._poll_after = None

    def _cancel_poll(self, event=None):
        if event is not None and event.widget is not self.root:
            return
        if self._poll_after is not None:
            try:
                self.root.after_cancel(self._poll_after)
            except tk.TclError:
                pass
            self._poll_after = None

    def close(self):
        if self.dirty and not messagebox.askyesno(APP, "You have unsaved machine changes. Close anyway?"):
            return
        if self.busy and not messagebox.askyesno(APP, "A build is still running. Close anyway?"):
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass
    App(root, sys.argv[1] if len(sys.argv) > 1 else None)
    root.mainloop()


if __name__ == "__main__":
    main()
