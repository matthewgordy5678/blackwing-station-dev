"""Blackwing BATTLE PASS MAKER - double-click. No commands needed (main pc helper PASS MAKER, 11-29).
Edit the BLACKWING PASS: tiers, rewards (Essence, title, hero calling card, free perk), rarity, XP, seasons.
Nothing in the mod changes until WRITE TO MOD, which checks everything (lupa runs the Lua, a mock of the real page
draws every tier, acts compiles the GSC), backs up to <backups>\\<MMDD_HHMM>_passmaker\\ and then writes
mods\\blackwing_menu\\lua\\blackwing_battlepass_data_post.lua + the BW PASS MAKER block of zm_blackwing_battlepass.gsc.
Source of truth: data\\battlepass\\season.json. The data side is battlepass_core.py.
Owner rule: NOTHING is locked behind the pass or the calendar - every reward stays free to use; the pass is
cosmetic and progress only.
Target BO3 (12-01, top bar): WRITE TO MOD makes a Black Ops III pack instead: tools\\battlepass_bo3_export.py ->
D:\\zm_bo7_staging\\bo3_export\\battlepass\\ (T7 GSC in the owner's BO3 pass style, zone lines, README). BO7 unchanged.
Needs Python 3.12 (Pillow + lupa); started with another Python it starts itself again with py -3.12."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import copy, os, queue, subprocess, sys, threading, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import lupa  # noqa: F401
    from PIL import Image, ImageTk
except ImportError:
    if not os.environ.get("BW_PASSMAKER_RELAUNCH"):
        os.environ["BW_PASSMAKER_RELAUNCH"] = "1"
        subprocess.Popen(["pyw", "-3.12", os.path.abspath(__file__)], creationflags=0x08000000 if os.name == "nt" else 0)
        sys.exit(0)
    import tkinter as _tk
    from tkinter import messagebox as _mb
    _r = _tk.Tk(); _r.withdraw()
    _mb.showerror("Blackwing Battle Pass Maker", "This needs Python 3.12 with Pillow and lupa (py -3.12 -m pip install pillow lupa).")
    sys.exit(1)

import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog

sys.path.insert(0, HERE)
import battlepass_core as C  # noqa: E402
import bo3_ebm_common as K3  # noqa: E402  (Target: BO3)

BG, CARD, FG, DIM = "#14161c", "#1f232d", "#f2f4f8", "#9aa3b5"
GREEN, RED, AMB, BLUE = "#2ecc71", "#e74c3c", "#f0b429", "#4aa3ff"
BTN, FIELD = "#3a4056", "#0d0f14"
FONT = "Segoe UI"
ESSENCE_AMOUNTS = (100, 250, 500, 750, 1000, 1500, 2000, 2500, 5000)


def F(size, bold=False):
    return (FONT, size, "bold" if bold else "normal")


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.S = None
        self.undo = []
        self.dirty = False
        self.busy = False
        self.cur = None          # selected tier index (0-based)
        self.loading = False     # editor being filled: ignore var traces
        self.thumbs = {}
        self.big = None
        self.drag = None
        self.heroes = C.load_heroes()
        self.perks = C.load_perks()
        root.title("Blackwing Battle Pass Maker")
        root.configure(bg=BG)
        root.geometry("1560x940")
        root.minsize(1200, 720)
        self.style()
        self.build()
        root.after(50, self.load)
        root.after(150, self.pump)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ look
    def style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=FIELD, font=F(10))
        s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=FG, rowheight=46, borderwidth=0, font=F(10))
        s.map("Treeview", background=[("selected", "#2d3650")], foreground=[("selected", "white")])
        s.configure("Treeview.Heading", background=BTN, foreground="white", font=F(10, True), relief="flat")
        s.configure("TCombobox", fieldbackground=FIELD, background=BTN, foreground=FG, arrowcolor="white", padding=3)
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)])
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=BTN, foreground="white", padding=(12, 5), font=F(10, True))
        s.map("TNotebook.Tab", background=[("selected", "#2d3650")])
        self.root.option_add("*TCombobox*Listbox.background", FIELD)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        self.root.option_add("*TCombobox*Listbox.font", F(10))

    def button(self, parent, text, cmd, color=BTN, size=10):
        return tk.Button(parent, text=text, command=cmd, font=F(size, True), bd=0, bg=color, fg="white",
                         activebackground="#4a5270", activeforeground="white", padx=9, pady=5, cursor="hand2")

    def lab(self, parent, text, fg=DIM, size=10, bold=False, bg=CARD, **kw):
        return tk.Label(parent, text=text, bg=bg, fg=fg, font=F(size, bold), anchor="w", justify="left", **kw)

    def entry(self, parent, var, width=12):
        e = tk.Entry(parent, textvariable=var, width=width, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=F(11))
        return e

    def thumb(self, name, size=40):
        key = (name, size)
        if key not in self.thumbs:
            p = C.image_path(name)
            try:
                im = Image.open(p).convert("RGBA")
                im.thumbnail((size, size), Image.LANCZOS)
                bg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                bg.alpha_composite(im, ((size - im.width) // 2, (size - im.height) // 2))
                self.thumbs[key] = ImageTk.PhotoImage(bg)
            except Exception:  # noqa: BLE001  (missing picture: a red X tile)
                im = Image.new("RGBA", (size, size), (90, 20, 20, 255))
                self.thumbs[key] = ImageTk.PhotoImage(im)
        return self.thumbs[key]

    # ------------------------------------------------------------------ layout
    def build(self):
        r = self.root
        top = tk.Frame(r, bg=BG)
        top.pack(fill="x", padx=14, pady=(10, 0))
        tk.Label(top, text="BLACKWING BATTLE PASS MAKER", bg=BG, fg=FG, font=F(22, True)).pack(side="left")
        tk.Label(top, text="   NOTHING IS LOCKED BEHIND THE PASS OR THE CALENDAR - every reward stays free to use; "
                 "the pass is cosmetic + progress only", bg=BG, fg=GREEN, font=F(10, True)).pack(side="left", pady=(8, 0))
        bar = tk.Frame(r, bg=BG)
        bar.pack(fill="x", padx=14, pady=(6, 6))
        self.button(bar, "+ Add tier", self.add_tier, "#2f7d4f").pack(side="left", padx=(0, 4))
        self.button(bar, "- Remove tier", self.remove_tier, "#7d2f2f").pack(side="left", padx=4)
        self.button(bar, "Move up", lambda: self.move(-1)).pack(side="left", padx=4)
        self.button(bar, "Move down", lambda: self.move(1)).pack(side="left", padx=4)
        self.button(bar, "Undo", self.do_undo).pack(side="left", padx=4)
        self.button(bar, "New season", self.new_season, "#6b4fa8").pack(side="left", padx=(14, 4))
        self.button(bar, "Check", self.check).pack(side="left", padx=4)
        self.button(bar, "Preview page", self.preview, BLUE).pack(side="left", padx=4)
        self.b_write = self.button(bar, "PUT IT IN THE GAME", self.write_mod, "#c0392b", 12)
        self.b_write.pack(side="left", padx=(14, 4))
        self.button(bar, "Reload from mod", self.reload_from_mod).pack(side="left", padx=4)
        self.button(bar, "Restore last backup", self.restore).pack(side="left", padx=4)
        self.button(bar, "Help", self.help).pack(side="left", padx=4)
        self.state_lab = tk.Label(bar, text="", bg=BG, fg=AMB, font=F(11, True))
        self.state_lab.pack(side="right")
        # 12-01 Target: BO7 (as always) / BO3 = WRITE TO MOD makes the BO3 pack in staging (tools\battlepass_bo3_export.py)
        self.target = K3.target_combo(bar, side="right", padx=(4, 10))

        # season card
        sc = tk.Frame(r, bg=CARD, padx=10, pady=6)
        sc.pack(fill="x", padx=14, pady=(0, 6))
        self.v_season, self.v_sname, self.v_clock = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.v_txp, self.v_kill, self.v_round, self.v_match = tk.StringVar(), tk.StringVar(), tk.StringVar(), tk.StringVar()
        row = tk.Frame(sc, bg=CARD)
        row.pack(fill="x")
        for text, var, w in (("Season", self.v_season, 4), ("Name", self.v_sname, 30), ("Clock text", self.v_clock, 52)):
            self.lab(row, text, size=10, bold=True, fg=FG).pack(side="left", padx=(6, 4))
            self.entry(row, var, w).pack(side="left")
        row2 = tk.Frame(sc, bg=CARD)
        row2.pack(fill="x", pady=(6, 0))
        for text, var in (("XP per tier", self.v_txp), ("XP per kill", self.v_kill), ("per round", self.v_round),
                          ("per match", self.v_match)):
            self.lab(row2, text, size=10, bold=True, fg=FG).pack(side="left", padx=(6, 4))
            self.entry(row2, var, 7).pack(side="left")
        self.button(row2, "Even XP steps (tier x XP per tier)", self.even_xp).pack(side="left", padx=12)
        self.count_lab = self.lab(row2, "", fg=DIM)
        self.count_lab.pack(side="left", padx=8)
        for v in (self.v_season, self.v_sname, self.v_clock, self.v_txp, self.v_kill, self.v_round, self.v_match):
            v.trace_add("write", lambda *_a: self.season_changed())

        pw = tk.PanedWindow(r, orient="horizontal", bg=BG, sashwidth=6, bd=0)
        pw.pack(fill="both", expand=True, padx=14)
        # ---- left: tiers
        left = tk.Frame(pw, bg=BG)
        tk.Label(left, text="TIERS (drop a hero / perk / title / Essence from the right onto a row)", bg=BG, fg=DIM,
                 font=F(9, True)).pack(anchor="w")
        tf = tk.Frame(left, bg=BG)
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, columns=("tier", "reward", "kind", "rarity", "xp"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="")
        self.tree.column("#0", width=62, stretch=False)
        for c, t, w in (("tier", "Tier", 44), ("reward", "Reward", 210), ("kind", "Type", 120), ("rarity", "Rarity", 92),
                        ("xp", "XP (total / cost)", 130)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, stretch=(c == "reward"), anchor="w")
        for rr in C.RARITIES:
            self.tree.tag_configure(rr, foreground=C.RARITY_RGB[rr])
        self.tree.tag_configure("bad", background="#4a1d1d")
        self.tree.tag_configure("pagebreak", background="#232838")
        sb = ttk.Scrollbar(tf, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        pw.add(left, minsize=560, width=640)

        # ---- middle: editor
        mid = tk.Frame(pw, bg=CARD, padx=12, pady=8)
        self.ed_title = self.lab(mid, "Pick a tier", fg=FG, size=15, bold=True)
        self.ed_title.pack(anchor="w")
        g = tk.Frame(mid, bg=CARD)
        g.pack(fill="x", pady=(6, 0))
        self.v_kind, self.v_name, self.v_amount, self.v_perk = tk.StringVar(), tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.v_rarity, self.v_xp, self.v_pic, self.v_hero = tk.StringVar(), tk.StringVar(), tk.StringVar(), tk.StringVar()
        rows = (("Reward type", "kind"), ("Name", "name"), ("Essence amount", "amount"), ("Perk", "perk"),
                ("Hero", "hero"), ("Rarity", "rarity"), ("XP total", "xp"), ("Picture", "pic"))
        self.ed = {}
        for i, (text, key) in enumerate(rows):
            self.lab(g, text, fg=FG, bold=True).grid(row=i, column=0, sticky="w", pady=3, padx=(0, 8))
            if key == "kind":
                w = ttk.Combobox(g, textvariable=self.v_kind, values=[C.KIND_LABEL[k] for k in C.KINDS], state="readonly", width=24)
                w.bind("<<ComboboxSelected>>", lambda e: self.kind_changed())
            elif key == "perk":
                w = ttk.Combobox(g, textvariable=self.v_perk, values=["%s  (%s)" % (p["name"], p["id"]) for p in self.perks],
                                 state="readonly", width=36)
                w.bind("<<ComboboxSelected>>", lambda e: self.perk_changed())
            elif key == "rarity":
                f = tk.Frame(g, bg=CARD)
                cb = ttk.Combobox(f, textvariable=self.v_rarity, values=list(C.RARITIES), state="readonly", width=12)
                cb.bind("<<ComboboxSelected>>", lambda e: self.commit())
                cb.pack(side="left")
                self.swatch = tk.Label(f, text="      ", bg=CARD)
                self.swatch.pack(side="left", padx=6)
                self.button(f, "auto", self.auto_rarity, size=9).pack(side="left")
                w = f
            elif key == "hero":
                w = self.lab(g, "", fg=AMB)
                w.configure(textvariable=self.v_hero)
            elif key == "pic":
                f = tk.Frame(g, bg=CARD)
                self.entry(f, self.v_pic, 28).pack(side="left")
                self.button(f, "Browse...", self.browse_pic, size=9).pack(side="left", padx=4)
                w = f
            else:
                var = {"name": self.v_name, "amount": self.v_amount, "xp": self.v_xp}[key]
                w = self.entry(g, var, 30 if key == "name" else 10)
            w.grid(row=i, column=1, sticky="w", pady=3)
            self.ed[key] = (g.grid_slaves(row=i, column=0)[0], w)
        self.cost_lab = self.lab(g, "", fg=DIM)
        self.cost_lab.grid(row=6, column=2, sticky="w", padx=6)
        for v in (self.v_name, self.v_amount, self.v_xp, self.v_pic):
            v.trace_add("write", lambda *_a: self.commit())
        self.lab(mid, "Description (shown on the page)", fg=FG, bold=True).pack(anchor="w", pady=(8, 0))
        self.desc = tk.Text(mid, height=3, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=F(10), wrap="word")
        self.desc.pack(fill="x")
        self.desc.bind("<KeyRelease>", lambda e: self.commit())
        self.button(mid, "Default description", self.default_desc, size=9).pack(anchor="w", pady=4)
        self.big_lab = tk.Label(mid, bg=CARD)
        self.big_lab.pack(pady=6)
        self.problem_lab = self.lab(mid, "", fg=RED, wraplength=420)
        self.problem_lab.pack(anchor="w")
        pw.add(mid, minsize=420, width=470)

        # ---- right: palette
        right = tk.Frame(pw, bg=BG)
        tk.Label(right, text="DRAG ONTO A TIER  (or double-click = put on the selected tier)", bg=BG, fg=DIM,
                 font=F(9, True)).pack(anchor="w")
        self.nb = ttk.Notebook(right)
        self.nb.pack(fill="both", expand=True)
        self.pal = {}
        hf = tk.Frame(self.nb, bg=BG)
        sf = tk.Frame(hf, bg=BG)
        sf.pack(fill="x", pady=4)
        tk.Label(sf, text="Search", bg=BG, fg=DIM).pack(side="left")
        self.v_search = tk.StringVar()
        e = tk.Entry(sf, textvariable=self.v_search, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=F(11))
        e.pack(side="left", fill="x", expand=True, padx=6)
        self.v_search.trace_add("write", lambda *_a: self.fill_heroes())
        self.pal["hero"] = self.palette_tree(hf)
        self.nb.add(hf, text="Heroes (%d)" % len(self.heroes))
        for key, title in (("perk", "Free perks"), ("title", "Titles"), ("essence", "Essence")):
            f = tk.Frame(self.nb, bg=BG)
            self.pal[key] = self.palette_tree(f)
            self.nb.add(f, text=title)
        pw.add(right, minsize=300, width=380)

        # ---- log
        self.logt = tk.Text(r, height=7, bg=FIELD, fg=FG, font=("Consolas", 9), relief="flat", wrap="word")
        self.logt.pack(fill="x", padx=14, pady=(6, 10))
        self.logt.tag_configure("bad", foreground=RED)
        self.logt.tag_configure("good", foreground=GREEN)
        self.logt.tag_configure("warn", foreground=AMB)
        self.root.bind_all("<B1-Motion>", self.drag_motion, add="+")
        self.root.bind_all("<ButtonRelease-1>", self.drag_drop, add="+")

    def palette_tree(self, parent):
        t = ttk.Treeview(parent, columns=("what",), show="tree", selectmode="browse")
        t.column("#0", width=62, stretch=False)
        t.column("what", width=260, stretch=True)
        sb = ttk.Scrollbar(parent, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        t.payload = {}
        t.bind("<ButtonPress-1>", lambda e, tr=t: self.drag_start(e, tr))
        t.bind("<Double-1>", lambda e, tr=t: self.pal_double(tr))
        return t

    def fill_palettes(self):
        self.fill_heroes()
        t = self.pal["perk"]
        t.delete(*t.get_children())
        t.payload = {}
        for p in self.perks:
            iid = t.insert("", "end", image=self.thumb(p["icon"]), values=("%s\n%s" % (p["name"], p["id"]),))
            t.payload[iid] = ("perk", p)
        self.fill_titles()
        t = self.pal["essence"]
        t.delete(*t.get_children())
        t.payload = {}
        for a in ESSENCE_AMOUNTS:
            iid = t.insert("", "end", image=self.thumb("bw_bp_essence"), values=("+{:,} Essence".format(a),))
            t.payload[iid] = ("essence", a)

    def fill_titles(self):
        t = self.pal["title"]
        t.delete(*t.get_children())
        t.payload = {}
        iid = t.insert("", "end", image=self.thumb("bw_bp_title"), values=("NEW TITLE... (asks the name)",))
        t.payload[iid] = ("title", None)
        names = []
        for x in (self.S or {}).get("tiers") or []:
            if x["type"] == "title" and x.get("name") and x["name"] not in names:
                names.append(x["name"])
        for nm in names + [n for n in ("Recruit", "Veteran", "Elite", "Legend", "Survivor", "Jedi Knight", "Sith Lord")
                           if n not in names]:
            iid = t.insert("", "end", image=self.thumb("bw_bp_title"), values=(nm,))
            t.payload[iid] = ("title", nm)

    def fill_heroes(self):
        t = self.pal["hero"]
        t.delete(*t.get_children())
        t.payload = {}
        q = self.v_search.get().strip().upper()
        n = 0
        for h in self.heroes:
            if q and q not in h["name"].upper() and q not in h["img"].upper():
                continue
            if not C.image_exists(h["img"]):
                continue
            iid = t.insert("", "end", image=self.thumb(h["img"]), values=("%s\n%s" % (h["nice"], h["name"]),))
            t.payload[iid] = ("hero", h)
            n += 1
            if n >= 150:
                t.insert("", "end", values=("... type in Search to find more",))
                break

    # ------------------------------------------------------------------ drag and drop / pick
    def drag_start(self, e, tr):
        iid = tr.identify_row(e.y)
        self.drag = (tr, iid, e.x_root, e.y_root) if iid in tr.payload else None

    def drag_motion(self, e):
        if self.drag:
            w = self.root.winfo_containing(e.x_root, e.y_root)
            self.root.configure(cursor="plus" if w is self.tree else "")

    def drag_drop(self, e):
        d, self.drag = self.drag, None
        self.root.configure(cursor="")
        if not d:
            return
        tr, iid, x0, y0 = d
        if abs(e.x_root - x0) + abs(e.y_root - y0) < 8:
            return
        if self.root.winfo_containing(e.x_root, e.y_root) is not self.tree:
            return
        row = self.tree.identify_row(e.y_root - self.tree.winfo_rooty())
        if row:
            self.put(int(row), tr.payload[iid])

    def pal_double(self, tr):
        sel = tr.selection()
        if not sel or sel[0] not in tr.payload:
            return
        if self.cur is None:
            messagebox.showinfo("Battle Pass Maker", "Pick a tier on the left first.")
            return
        self.put(self.cur, tr.payload[sel[0]])

    def put(self, i, payload):
        kind, val = payload
        if kind == "title" and val is None:
            val = simpledialog.askstring("New title", "Title name (shown on the pass and in the start-of-match toast):",
                                         parent=self.root)
            if not val or not val.strip():
                return
            val = val.strip()
        self.snapshot()
        T = self.S["tiers"]
        old = T[i]
        t = {"tier": i + 1, "xp": old["xp"]}
        if kind == "hero":
            t.update(type="card", reward_id=val["img"], hero_idx=val["idx"], name=val["nice"], picture=val["img"])
        elif kind == "perk":
            nm = val["name"]
            t.update(type="perk", reward_id=val["id"], name="Free " + nm, picture=val["icon"],
                     description="Once claimed: a free %s at the start of every Zombies match." % nm)
        elif kind == "title":
            t.update(type="title", reward_id=val, name=val, picture="bw_bp_title")
        else:
            t.update(type="essence", amount=int(val), reward_id=str(val), picture="bw_bp_essence")
            t["name"] = C.display_name(t)
        t["rarity"] = C.default_rarity(t, i + 1, len(T))
        t.setdefault("description", C.default_desc(t))
        T[i] = t
        self.changed("tier %d -> %s" % (i + 1, C.display_name(t)))
        self.select(i)

    # ------------------------------------------------------------------ data
    def load(self):
        try:
            if os.path.isfile(C.SEASON_JSON):
                self.S = C.load_season()
                same = C.lua_from_season(self.S) == C.read(C.LUA_DATA).replace("\r\n", "\n")
                self.log("loaded %s (%d tiers)" % (C.SEASON_JSON, len(self.S["tiers"])), "good")
                if not same:
                    self.log("NOTE: the mod's blackwing_battlepass_data_post.lua is not what season.json writes (edited "
                             "by hand or by another tool?). 'Reload from mod' takes the mod's version.", "warn")
            else:
                self.S = C.extract()
                C.save_season(self.S)
                self.log("first start: read the tiers from the mod into %s" % C.SEASON_JSON, "good")
        except Exception as e:  # noqa: BLE001
            self.log("could not load: %s" % e, "bad")
            self.S = {"season": 0, "season_name": "", "clock_text": "", "tier_xp": 5000,
                      "xp_rules": {"per_kill": 25, "per_round": 250, "per_match": 1000}, "tiers": []}
        self.log("%d heroes with portraits, %d BO7 perks the pass can give" % (
            len([h for h in self.heroes if C.image_exists(h["img"])]), len(self.perks)))
        self.fill_season()
        self.fill_palettes()
        self.refresh()
        self.select(0)
        self.set_dirty(False)

    def fill_season(self):
        self.loading = True
        S = self.S
        r = S.get("xp_rules") or {}
        self.v_season.set(str(S.get("season", 0)))
        self.v_sname.set(S.get("season_name", ""))
        self.v_clock.set(S.get("clock_text", ""))
        self.v_txp.set(str(S.get("tier_xp", 5000)))
        self.v_kill.set(str(r.get("per_kill", 25)))
        self.v_round.set(str(r.get("per_round", 250)))
        self.v_match.set(str(r.get("per_match", 1000)))
        self.loading = False

    def season_changed(self):
        if self.loading or not self.S:
            return

        def num(v, d):
            try:
                return int(v.get().replace(",", ""))
            except ValueError:
                return d
        S = self.S
        S["season"] = num(self.v_season, S.get("season", 0))
        S["season_name"] = self.v_sname.get()
        S["clock_text"] = self.v_clock.get()
        S["tier_xp"] = num(self.v_txp, S.get("tier_xp", 5000))
        S["xp_rules"] = {"per_kill": num(self.v_kill, 25), "per_round": num(self.v_round, 250),
                         "per_match": num(self.v_match, 1000)}
        self.set_dirty(True)

    def snapshot(self):
        self.undo.append(copy.deepcopy(self.S))
        del self.undo[:-60]

    def do_undo(self):
        if not self.undo:
            return
        self.S = self.undo.pop()
        self.fill_season()
        self.refresh()
        self.select(min(self.cur or 0, len(self.S["tiers"]) - 1))
        self.log("undone")

    def changed(self, what=None):
        C.renumber(self.S)
        self.set_dirty(True)
        self.refresh()
        if what:
            self.log(what)

    def set_dirty(self, d):
        self.dirty = d
        self.state_lab.configure(text="UNSAVED CHANGES - press WRITE TO MOD" if d else "mod is up to date",
                                 fg=AMB if d else GREEN)

    def refresh(self):
        T = self.S["tiers"]
        probs = {}
        for lvl, i, msg in C.check(self.S, self.heroes, self.perks):
            if i and lvl == "ERROR":
                probs.setdefault(i, []).append(msg)
        self.problems = probs
        self.tree.delete(*self.tree.get_children())
        prev = 0
        for i, t in enumerate(T):
            cost = int(t.get("xp") or 0) - prev
            prev = int(t.get("xp") or 0)
            tags = [t.get("rarity") or "common"]
            if (i + 1) in probs:
                tags.append("bad")
            elif i % C.CELLS == 0 and i:
                tags.append("pagebreak")
            self.tree.insert("", "end", iid=str(i), image=self.thumb(t.get("picture") or ""),
                             values=(i + 1, C.display_name(t), C.KIND_LABEL.get(t["type"], t["type"]),
                                     (t.get("rarity") or "").upper(), "{:,} / {:,}".format(prev, cost)), tags=tags)
        n = len(T)
        self.count_lab.configure(text="%d tiers = %d page(s) of %d  (max %d)   |   %d tier(s) with problems" % (
            n, -(-n // C.CELLS), C.CELLS, C.CELLS * C.MAX_PAGES, len(probs)), fg=RED if probs else DIM)

    def select(self, i):
        if not self.S["tiers"]:
            self.cur = None
            return
        i = max(0, min(i, len(self.S["tiers"]) - 1))
        self.tree.selection_set(str(i))
        self.tree.see(str(i))
        self.cur = i
        self.fill_editor()

    def on_select(self, _e=None):
        sel = self.tree.selection()
        if sel:
            self.cur = int(sel[0])
            self.fill_editor()

    def fill_editor(self):
        if self.cur is None:
            return
        t = self.S["tiers"][self.cur]
        self.loading = True
        k = t["type"]
        self.ed_title.configure(text="Tier %d  -  %s" % (self.cur + 1, C.display_name(t)))
        self.v_kind.set(C.KIND_LABEL[k])
        self.v_name.set(t.get("name") or "")
        self.v_amount.set(str(t.get("amount") or ""))
        p = next((p for p in self.perks if p["id"] == t.get("reward_id")), None)
        self.v_perk.set("%s  (%s)" % (p["name"], p["id"]) if p else (t.get("reward_id") or "") if k == "perk" else "")
        h = next((h for h in self.heroes if h["img"] == t.get("reward_id")), None)
        self.v_hero.set(("%s  [%s]" % (h["name"], h["img"])) if (k == "card" and h) else
                        ("(drag a hero from the Heroes tab)" if k == "card" else ""))
        self.v_rarity.set(t.get("rarity") or "")
        self.v_xp.set(str(t.get("xp") or ""))
        self.v_pic.set(t.get("picture") or "")
        self.desc.delete("1.0", "end")
        self.desc.insert("1.0", t.get("description") or "")
        show = {"essence": ("amount",), "card": ("name", "hero"), "title": ("name",), "perk": ("name", "perk")}[k]
        for key in ("name", "amount", "perk", "hero"):
            for w in self.ed[key]:
                if key in show:
                    w.grid()
                else:
                    w.grid_remove()
        self.loading = False
        self.paint_extras()

    def paint_extras(self):
        t = self.S["tiers"][self.cur]
        self.swatch.configure(bg=C.RARITY_RGB.get(t.get("rarity"), CARD))
        prev = int(self.S["tiers"][self.cur - 1]["xp"]) if self.cur else 0
        try:
            self.cost_lab.configure(text="cost of this tier: {:,} XP".format(int(t["xp"]) - prev))
        except (TypeError, ValueError):
            self.cost_lab.configure(text="")
        self.big = self.thumb(t.get("picture") or "", 180)
        self.big_lab.configure(image=self.big)
        self.problem_lab.configure(text="\n".join(self.problems.get(self.cur + 1, [])))

    def commit(self):
        if self.loading or self.cur is None:
            return
        t = self.S["tiers"][self.cur]
        before = copy.deepcopy(t)
        k = t["type"]
        if k != "essence":
            t["name"] = self.v_name.get()
            if k == "title":
                t["reward_id"] = t["name"]
        else:
            try:
                t["amount"] = int(self.v_amount.get().replace(",", ""))
                t["reward_id"] = str(t["amount"])
                t["name"] = C.display_name(t)
            except ValueError:
                pass
        try:
            t["xp"] = int(self.v_xp.get().replace(",", ""))
        except ValueError:
            pass
        if self.v_rarity.get() in C.RARITIES:
            t["rarity"] = self.v_rarity.get()
        t["picture"] = self.v_pic.get().strip()
        t["description"] = self.desc.get("1.0", "end").strip()
        if t != before:
            self.undo.append({**copy.deepcopy(self.S), "tiers": [before if j == self.cur else copy.deepcopy(x)
                                                                 for j, x in enumerate(self.S["tiers"])]})
            del self.undo[:-60]
            self.set_dirty(True)
            cur = self.cur
            self.refresh()
            self.tree.selection_set(str(cur))
            self.ed_title.configure(text="Tier %d  -  %s" % (cur + 1, C.display_name(t)))
            self.paint_extras()

    def kind_changed(self):
        if self.cur is None:
            return
        want = next(k for k in C.KINDS if C.KIND_LABEL[k] == self.v_kind.get())
        t = self.S["tiers"][self.cur]
        if want == t["type"]:
            return
        if want == "card":
            h = next((h for h in self.heroes if C.image_exists(h["img"])), None)
            payload = ("hero", h)
        elif want == "perk":
            payload = ("perk", self.perks[0])
        elif want == "title":
            payload = ("title", "New Title")
        else:
            payload = ("essence", 250)
        self.put(self.cur, payload)

    def perk_changed(self):
        lab = self.v_perk.get()
        p = next((p for p in self.perks if lab.endswith("(%s)" % p["id"])), None)
        if p and self.cur is not None:
            self.put(self.cur, ("perk", p))

    def auto_rarity(self):
        if self.cur is None:
            return
        t = self.S["tiers"][self.cur]
        self.v_rarity.set(C.default_rarity(t, self.cur + 1, len(self.S["tiers"])))
        self.commit()

    def default_desc(self):
        if self.cur is None:
            return
        t = self.S["tiers"][self.cur]
        d = C.default_desc(t) or ("Once claimed: a free %s at the start of every Zombies match." % C.gsc_perk_name(t))
        self.desc.delete("1.0", "end")
        self.desc.insert("1.0", d)
        self.commit()

    def browse_pic(self):
        p = filedialog.askopenfilename(parent=self.root, title="Picture (must be in mods\\blackwing_menu\\images)",
                                       initialdir=C.IMAGES, filetypes=[("PNG", "*.png")])
        if not p:
            return
        if os.path.normcase(os.path.dirname(os.path.abspath(p))) != os.path.normcase(os.path.abspath(C.IMAGES)):
            messagebox.showwarning("Battle Pass Maker", "The game loads pictures only from\n%s\nCopy the PNG there first."
                                   % C.IMAGES)
            return
        self.v_pic.set(os.path.splitext(os.path.basename(p))[0])

    # ------------------------------------------------------------------ tier list buttons
    def add_tier(self):
        T = self.S["tiers"]
        if len(T) >= C.CELLS * C.MAX_PAGES:
            messagebox.showwarning("Battle Pass Maker", "The page fits %d tiers at most (%d page buttons)."
                                   % (C.CELLS * C.MAX_PAGES, C.MAX_PAGES))
            return
        self.snapshot()
        at = (self.cur + 1) if self.cur is not None else len(T)
        tx = int(self.S.get("tier_xp") or 5000)
        if at < len(T):  # inserted in the middle: shift the later tiers' XP up by one step
            for x in T[at:]:
                x["xp"] = int(x["xp"]) + tx
        prev = int(T[at - 1]["xp"]) if at else 0
        t = {"tier": at + 1, "xp": prev + tx, "type": "essence", "amount": 250, "reward_id": "250", "picture": "bw_bp_essence"}
        t["name"] = C.display_name(t)
        t["rarity"] = C.default_rarity(t, at + 1, len(T) + 1)
        t["description"] = C.default_desc(t)
        T.insert(at, t)
        self.changed("added tier %d (+250 Essence; drop a reward on it)" % (at + 1))
        self.select(at)

    def remove_tier(self):
        if self.cur is None or len(self.S["tiers"]) <= 1:
            return
        t = self.S["tiers"][self.cur]
        if not messagebox.askyesno("Battle Pass Maker", "Remove tier %d (%s)?\nLater tiers keep their XP totals."
                                   % (self.cur + 1, C.display_name(t))):
            return
        self.snapshot()
        del self.S["tiers"][self.cur]
        self.changed("removed tier %d" % (self.cur + 1))
        self.select(self.cur)

    def move(self, d):
        T = self.S["tiers"]
        i = self.cur
        if i is None or not (0 <= i + d < len(T)):
            return
        self.snapshot()
        # rewards move; the XP ladder stays in place
        T[i], T[i + d] = T[i + d], T[i]
        T[i]["xp"], T[i + d]["xp"] = T[i + d]["xp"], T[i]["xp"]
        self.changed("moved tier %d to %d" % (i + 1, i + d + 1))
        self.select(i + d)

    def even_xp(self):
        self.snapshot()
        tx = int(self.S.get("tier_xp") or 5000)
        for i, t in enumerate(self.S["tiers"], 1):
            t["xp"] = i * tx
        self.changed("every tier now costs %d XP" % tx)
        self.select(self.cur or 0)

    def new_season(self):
        S = self.S
        num = simpledialog.askinteger("New season", "Season number (now %d):" % S.get("season", 0),
                                      initialvalue=int(S.get("season", 0)) + 1, minvalue=0, parent=self.root)
        if num is None:
            return
        name = simpledialog.askstring("New season", "Season name:", initialvalue="SEASON %d: " % num, parent=self.root)
        if name is None:
            return
        clock = simpledialog.askstring("New season", "Clock text (under the name):",
                                       initialvalue="Season %d" % num, parent=self.root)
        if clock is None:
            return
        keep = messagebox.askyesnocancel("New season", "Keep the current tiers as the start for the new season?\n\n"
                                         "Yes = copy them (then change the rewards)\nNo = 30 fresh Essence tiers")
        if keep is None:
            return
        if num != int(S.get("season", 0)) and not messagebox.askokcancel(
                "New season", "When this is written to the mod, every player's pass starts fresh for season %d "
                "(pass XP, claims, equipped title + card; matches and kills stay). Season 0 never resets.\n\n"
                "Nothing is locked either way - the pass is cosmetic and progress only." % num):
            return
        try:  # keep the old season beside it
            arch = os.path.join(C.SEASON_DIR, "seasons", "season_%d.json" % int(S.get("season", 0)))
            if os.path.isfile(C.SEASON_JSON) and not os.path.isfile(arch):
                os.makedirs(os.path.dirname(arch), exist_ok=True)
                import shutil
                shutil.copy2(C.SEASON_JSON, arch)
                self.log("old season saved as " + arch)
        except OSError as e:
            self.log("could not save the old season: %s" % e, "warn")
        self.snapshot()
        self.S = C.new_season(S, num, name, clock, keep_tiers=bool(keep))
        self.fill_season()
        self.fill_titles()
        self.changed("new season %d: %s" % (num, name))
        self.select(0)

    # ------------------------------------------------------------------ check / preview / write
    def check(self):
        msgs = C.check(self.S, self.heroes, self.perks)
        self.log("---- check ----")
        for lvl, i, m in msgs:
            self.log("%s %s%s" % (lvl, ("tier %d: " % i) if i else "", m),
                     {"ERROR": "bad", "WARN": "warn", "OK": "good"}[lvl])
        self.refresh()
        if self.cur is not None:
            self.tree.selection_set(str(self.cur))

    def preview(self):
        if self.busy:
            return
        sel = (self.cur or 0) + 1
        S = copy.deepcopy(self.S)
        out = os.path.join(C.SEASON_DIR, "preview.png")
        self.log("drawing the page with the real page Lua (mock BO7 UI), tier %d selected ..." % sel)

        def work():
            try:
                img, res = C.preview(S, sel, out)
                self.q.put(("preview", (img, out, res)))
            except Exception as e:  # noqa: BLE001
                self.q.put(("log", ("preview failed: %s" % e, "bad")))
        threading.Thread(target=work, daemon=True).start()

    def show_preview(self, img, out, res):
        w = tk.Toplevel(self.root)
        w.title("Pass page preview (mock of the real page Lua) - %s" % out)
        w.configure(bg=BG)
        im = img.resize((1280, 720), Image.LANCZOS)
        ph = ImageTk.PhotoImage(im)
        lb = tk.Label(w, image=ph, bg=BG)
        lb.image = ph
        lb.pack(padx=8, pady=8)
        f = tk.Frame(w, bg=BG)
        f.pack(fill="x", padx=8, pady=(0, 8))
        tk.Label(f, text="Drawn by running blackwing_battlepass_post.lua with these tiers in a mock BO7 UI. "
                 "BO7's fonts and lighting differ a little in game.", bg=BG, fg=DIM, font=F(9)).pack(side="left")
        self.button(f, "Open full size", lambda: os.startfile(out)).pack(side="right")
        self.log("preview saved: %s (%d draw ops)" % (out, len(res["ops"])), "good")

    def write_mod(self):
        if self.busy:
            return
        errs = [m for m in C.check(self.S, self.heroes, self.perks) if m[0] == "ERROR"]
        if errs:
            self.check()
            messagebox.showerror("Battle Pass Maker", "Fix the %d problem(s) first (red rows / log)." % len(errs))
            return
        if self.target.get() == "BO3":
            return self.write_bo3()
        if not messagebox.askokcancel("Put it in the game", "Check everything and write the pass into the mod?\n\n"
                                      "Backup first: %s\\<time>_passmaker\nThe game picks it up at its next start "
                                      "(this never starts or stops BO7)." % C.BACKUP_ROOT):
            return
        self.busy = True
        self.b_write.configure(state="disabled", text="WORKING ...")
        S = copy.deepcopy(self.S)
        self.log("---- write to mod ----")

        def work():
            try:
                R = C.build(S, apply=True, say=lambda s: self.q.put(("log", (s, "bad" if s.startswith("FAIL") else
                                                                              "good" if s.startswith("PASS") else None))))
                self.q.put(("done", R))
            except Exception:  # noqa: BLE001
                self.q.put(("log", (traceback.format_exc(), "bad")))
                self.q.put(("done", {"ok": False, "warnings": []}))
        threading.Thread(target=work, daemon=True).start()

    def write_bo3(self):
        """Target BO3: tools\\battlepass_bo3_export.py -> D:\\zm_bo7_staging\\bo3_export\\battlepass (the season on screen).
        Nothing in the BO7 mod or any BO3 map / mod is touched."""
        import json
        import tempfile
        tmp = os.path.join(tempfile.gettempdir(), "bw_pass_bo3_input.json")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.S, fh)
        self.busy = True
        self.b_write.configure(state="disabled", text="WORKING ...")
        self.log("---- write to mod (Target: BO3) ----")

        def done(rc, res):
            self.busy = False
            self.b_write.configure(state="normal", text="PUT IT IN THE GAME")
            ok, msg = K3.done_text("battlepass", rc, res)
            self.log(msg, "good" if ok else "bad")
            messagebox.showinfo("Battle Pass Maker", msg) if ok else messagebox.showwarning("Battle Pass Maker", msg)
        K3.run_export_async(self.root, "battlepass_bo3_export.py", ["--season", tmp],
                            lambda t: self.log(t, "bad" if t.startswith("FAIL") else "good" if t.startswith("OK") else None), done)

    def write_done(self, R):
        self.busy = False
        self.b_write.configure(state="normal", text="PUT IT IN THE GAME")
        for w in R.get("warnings") or []:
            self.log("WARN " + w, "warn")
        if R.get("ok"):
            self.set_dirty(False)
            self.log("DONE. Backup: %s. Changed: %s" % (R.get("backup"), ", ".join(R.get("changed") or []) or "nothing"
                                                       " (already the same)"), "good")
            messagebox.showinfo("Battle Pass Maker", "Written. The game uses it at its next start.\n\nBackup: %s"
                                % R.get("backup"))
        else:
            messagebox.showerror("Battle Pass Maker", "Nothing was written: a check failed (see the log).")

    def reload_from_mod(self):
        if self.dirty and not messagebox.askyesno("Battle Pass Maker", "Throw away your unsaved changes and read the "
                                                  "tiers from the mod's Lua + GSC?"):
            return
        try:
            self.snapshot()
            self.S = C.extract()
            self.fill_season()
            self.fill_titles()
            self.refresh()
            self.select(0)
            self.set_dirty(True)
            self.log("read %d tiers from the mod (WRITE TO MOD saves them into season.json too)" % len(self.S["tiers"]), "good")
        except Exception as e:  # noqa: BLE001
            self.log("could not read the mod: %s" % e, "bad")

    def restore(self):
        b = C.last_backup()
        if not b:
            messagebox.showinfo("Battle Pass Maker", "No Battle Pass Maker backup found in %s." % C.BACKUP_ROOT)
            return
        if not messagebox.askyesno("Battle Pass Maker", "Copy the files from this backup back into place?\n\n%s" % b):
            return
        try:
            done = C.restore(b)
            self.log("restored: " + ", ".join(done), "good")
            self.S = C.load_season() if os.path.isfile(C.SEASON_JSON) else C.extract()
            self.fill_season()
            self.refresh()
            self.select(0)
            self.set_dirty(False)
        except Exception as e:  # noqa: BLE001
            self.log("restore failed: %s" % e, "bad")

    def help(self):
        messagebox.showinfo("Battle Pass Maker", (
            "NOTHING IS LOCKED behind the pass or the calendar: every hero, perk and mode stays free to use. The pass "
            "is cosmetic and progress only.\n\n"
            "1. Pick a tier on the left (thumbnail = its picture, colour = rarity, dark band = a new page of 10).\n"
            "2. Drag a hero, free perk, title or Essence amount from the right onto any tier (or double-click it to put "
            "it on the selected tier).\n"
            "3. Change name, rarity, XP and description in the middle. XP is the TOTAL pass XP needed for the tier.\n"
            "4. + Add tier / - Remove tier / Move: up to %d tiers (6 pages of 10).\n"
            "5. New season: number + name + clock text. A new season number makes every pass start fresh in game.\n"
            "6. Preview page draws the real page with your tiers. Check lists problems.\n"
            "7. WRITE TO MOD checks everything, backs up, then writes the mod's pass Lua + GSC. Restore last backup "
            "undoes it.\n\nPictures must be PNGs in %s." % (C.CELLS * C.MAX_PAGES, C.IMAGES)))

    # ------------------------------------------------------------------ plumbing
    def log(self, s, tag=None):
        self.logt.insert("end", s + "\n", tag or ())
        self.logt.see("end")

    def pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.log(*val)
                elif kind == "preview":
                    self.show_preview(*val)
                elif kind == "done":
                    self.write_done(val)
        except queue.Empty:
            pass
        self.root.after(120, self.pump)

    def on_close(self):
        if self.busy:
            messagebox.showinfo("Battle Pass Maker", "Still writing - wait a moment.")
            return
        if self.dirty and not messagebox.askyesno("Battle Pass Maker", "You have changes that are not written to the "
                                                  "mod. Close anyway?"):
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        ico = os.path.join(HERE, "battlepass_maker.ico")
        if os.path.isfile(ico) and not getattr(sys, "frozen", False):
            root.iconbitmap(ico)
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
