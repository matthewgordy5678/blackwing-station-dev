"""Blackwing CHARACTER MAKER - double-click (desktop shortcut "Blackwing Character Maker"). No commands needed.
Browse, edit and add our heroes. Nothing in the game files changes until SAVE & BUILD, which backs up first
(<backups>\\<MMDD_HHMM>_charmaker\\), writes data\\characters\\characters.json (the one source of truth),
regenerates the marked blocks of the BO7 hero Lua files, checks them with lupa and rebuilds the Drive zip.
BO3: data only (era picks, signature perks); the Mod Tools build is done separately.
The data side is character_maker_core.py (tested by tests\\test_character_maker.py).
Needs Python 3.12 (Pillow + lupa); started with another Python it starts itself again with py -3.12."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import collections, copy, os, queue, subprocess, sys, threading, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import lupa  # noqa: F401
    from PIL import Image, ImageTk
except ImportError:
    if not os.environ.get("BW_CHARMAKER_RELAUNCH"):
        os.environ["BW_CHARMAKER_RELAUNCH"] = "1"
        subprocess.Popen(["pyw", "-3.12", os.path.abspath(__file__)], creationflags=0x08000000 if os.name == "nt" else 0)
        sys.exit(0)
    import tkinter as _tk
    from tkinter import messagebox as _mb
    _r = _tk.Tk(); _r.withdraw()
    _mb.showerror("Blackwing Character Maker", "This needs Python 3.12 with Pillow and lupa (py -3.12 -m pip install pillow lupa).")
    sys.exit(1)

import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog

sys.path.insert(0, HERE)
import character_maker_core as C  # noqa: E402
import character_roster as R  # noqa: E402
import game_targets as GT  # noqa: E402  (12-01 claude-cod-coverage: one target list, data\game_targets.json)  roster / validation / voice coverage / batch / contact sheet (12-01)
try:  # upgrade #3: look-confidence + 3D body preview (optional; the Maker works without it)
    import character_look_confidence as CLC
except Exception:  # noqa: BLE001
    CLC = None
try:  # the 101 real BO7 operator skin refs (route A), 11-29 CHARACTERS LOAD
    from match_heroes_to_bo7_skins import SKINS as BO7_SKINS  # noqa: E402
except Exception:  # noqa: BLE001
    BO7_SKINS = {}

# same look as the Blackwing Control Panel (and the Perk Maker)
BG, CARD, FG, DIM = "#14161c", "#1f232d", "#f2f4f8", "#9aa3b5"
GREEN, RED, AMB, BLUE = "#2ecc71", "#e74c3c", "#f0b429", "#4aa3ff"
BTN, FIELD = "#3a4056", "#0d0f14"
FONT = "Segoe UI"


def F(size, bold=False):
    return (FONT, size, "bold" if bold else "normal")


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.undo = []
        self.dirty = False
        self.busy = False
        self.cur = None
        self.thumbs = {}
        self.big_img = None
        self.problems = {}
        self.wraps = []
        root.title("Blackwing Character Maker")
        root.configure(bg=BG)
        root.geometry("1500x930")
        root.minsize(1150, 700)
        self.style()
        self.build()
        self.log("loading the heroes ...")
        root.after(50, self.load)
        root.after(200, self.pump)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ look
    def style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=FIELD, font=F(10))
        s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=FG, rowheight=46, borderwidth=0, font=F(10))
        s.map("Treeview", background=[("selected", "#2d3650")], foreground=[("selected", "white")])
        s.configure("Treeview.Heading", background=BTN, foreground="white", font=F(10, True), relief="flat")
        s.map("Treeview.Heading", background=[("active", "#4a5270")])
        s.configure("TCombobox", fieldbackground=FIELD, background=BTN, foreground=FG, arrowcolor="white", padding=3)
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)])
        s.configure("Vertical.TScrollbar", background=BTN, troughcolor=BG, arrowcolor="white")
        self.root.option_add("*TCombobox*Listbox.background", FIELD)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#2d3650")
        self.root.option_add("*TCombobox*Listbox.font", F(10))

    def button(self, parent, text, cmd, color=BTN, size=11, width=None):
        b = tk.Button(parent, text=text, command=cmd, font=F(size, True), bd=0, bg=color, fg="white",
                      activebackground="#4a5270", activeforeground="white", padx=10, pady=5, cursor="hand2")
        if width:
            b.configure(width=width)
        return b

    def card(self, parent, title, note=None):
        c = tk.Frame(parent, bg=CARD, padx=12, pady=8)
        c.pack(fill="x", pady=(0, 8))
        tk.Label(c, text=title, bg=CARD, fg=FG, font=F(13, True), anchor="w").pack(anchor="w")
        if note:
            self.wrap(tk.Label(c, text=note, bg=CARD, fg=DIM, font=F(9), anchor="w", justify="left", wraplength=600)).pack(anchor="w")
        body = tk.Frame(c, bg=CARD)
        body.pack(fill="x", pady=(4, 0))
        return body

    def wrap(self, lab):
        """a long label that re-wraps to the width of the form"""
        self.wraps.append(lab)
        return lab

    def label(self, parent, text, fg=DIM, size=10, bold=False, **kw):
        return tk.Label(parent, text=text, bg=CARD, fg=fg, font=F(size, bold), anchor="w", justify="left", **kw)

    def entry(self, parent, width=40):
        e = tk.Entry(parent, width=width, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=F(11))
        return e

    # ------------------------------------------------------------------ layout
    def build(self):
        r = self.root
        top = tk.Frame(r, bg=BG)
        top.pack(fill="x", padx=14, pady=(10, 4))
        tk.Label(top, text="BLACKWING CHARACTER MAKER", bg=BG, fg=FG, font=F(22, True)).pack(side="left")
        tk.Label(top, text="   browse, edit and add heroes - nothing in the game files changes until SAVE & BUILD",
                 bg=BG, fg=DIM, font=F(11)).pack(side="left", pady=(8, 0))
        bar = tk.Frame(r, bg=BG)
        bar.pack(fill="x", padx=14, pady=(0, 8))
        self.b_new = self.button(bar, "+  New character", self.new_char, "#2f7d4f")
        self.b_new.pack(side="left", padx=(0, 6))
        self.b_undo = self.button(bar, "Undo last change", self.do_undo)
        self.b_undo.pack(side="left", padx=6)
        self.button(bar, "Check everything", self.check_all).pack(side="left", padx=6)
        self.b_save = self.button(bar, "SAVE & BUILD", self.save, "#c0392b", 12)
        self.b_save.pack(side="left", padx=6)
        # 12-01 claude-bo3-char-voice-text: output game. BO7 = the Lua build (unchanged); BO3 = SAVE & BUILD writes the
        # owner-style BO3 character files (tools\character_bo3_export.py) to D:\zm_bo7_staging\bo3_export\characters
        tk.Label(bar, text="Target:", bg=BG, fg=DIM, font=F(10)).pack(side="left", padx=(6, 2))
        self.v_target = tk.StringVar(value=GT.initial_target("character_maker"))
        tcb = ttk.Combobox(bar, textvariable=self.v_target, values=GT.labels_for("character_maker"),
                           state="readonly", width=5)
        tcb.pack(side="left", padx=(0, 6))
        _lab = lambda: self.b_save.configure(  # noqa: E731
            text=("EXPORT FOR " + self.v_target.get()) if self.v_target.get() != "BO7" else "SAVE & BUILD")
        tcb.bind("<<ComboboxSelected>>", lambda _e: _lab())
        self.root.after(80, _lab)
        self.button(bar, "Export list (CSV + table)", self.export).pack(side="left", padx=6)
        self.button(bar, "Restore last backup", self.restore).pack(side="left", padx=6)
        self.button(bar, "Help", self.help).pack(side="left", padx=6)
        self.state_lab = tk.Label(bar, text="", bg=BG, fg=AMB, font=F(11, True))
        self.state_lab.pack(side="right")
        bar2 = tk.Frame(r, bg=BG)
        bar2.pack(fill="x", padx=14, pady=(0, 8))
        self.button(bar2, "Roster + problems", self.roster_window, "#2d5a88", 10).pack(side="left", padx=(0, 6))
        self.button(bar2, "Voice coverage", self.voice_window, "#2d5a88", 10).pack(side="left", padx=6)
        self.button(bar2, "Batch fixes", self.batch_window, "#2d5a88", 10).pack(side="left", padx=6)
        self.button(bar2, "Contact sheet (all pictures)", self.make_sheet, "#2d5a88", 10).pack(side="left", padx=6)
        self.button(bar2, "Export roster (CSV + MD)", self.export_roster, "#2d5a88", 10).pack(side="left", padx=6)
        tk.Label(bar2, text="   every character: look, maps, picture, voice lines, outfits - with click-to-fix",
                 bg=BG, fg=DIM, font=F(10)).pack(side="left")

        pw = tk.PanedWindow(r, orient="horizontal", bg=BG, sashwidth=6, bd=0)
        pw.pack(fill="both", expand=True, padx=14)
        # ---- left: the list
        left = tk.Frame(pw, bg=BG)
        f = tk.Frame(left, bg=BG)
        f.pack(fill="x", pady=(0, 6))
        tk.Label(f, text="Search", bg=BG, fg=DIM, font=F(10)).pack(side="left")
        self.search = tk.Entry(f, width=22, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=F(11))
        self.search.pack(side="left", padx=(4, 10))
        self.search.bind("<KeyRelease>", lambda e: self.fill_list())
        tk.Label(f, text="Era", bg=BG, fg=DIM, font=F(10)).pack(side="left")
        self.era_f = ttk.Combobox(f, values=["ALL ERAS"] + C.ERA_NAMES, state="readonly", width=24)
        self.era_f.current(0)
        self.era_f.pack(side="left", padx=(4, 10))
        self.era_f.bind("<<ComboboxSelected>>", lambda e: self.fill_list())
        tk.Label(f, text="Side", bg=BG, fg=DIM, font=F(10)).pack(side="left")
        self.side_f = ttk.Combobox(f, values=["ALL", "LIGHT", "DARK", "NEUTRAL"], state="readonly", width=9)
        self.side_f.current(0)
        self.side_f.pack(side="left", padx=4)
        self.side_f.bind("<<ComboboxSelected>>", lambda e: self.fill_list())
        f2 = tk.Frame(left, bg=BG)
        f2.pack(fill="x", pady=(0, 4))
        self.only_prob = tk.BooleanVar(value=False)
        tk.Checkbutton(f2, text="only heroes with a warning", variable=self.only_prob, command=self.fill_list, bg=BG, fg=FG,
                       selectcolor=BG, activebackground=BG, activeforeground=FG, font=F(10)).pack(side="left")
        self.count_lab = tk.Label(f2, text="", bg=BG, fg=DIM, font=F(10))
        self.count_lab.pack(side="right")
        tf = tk.Frame(left, bg=BG)
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, columns=("name", "era", "source", "side", "look", "conf"), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="  #")
        self.tree.column("#0", width=100, stretch=False)
        for c, w, t in (("name", 230, "Name"), ("era", 140, "Era"), ("source", 120, "Source game"), ("side", 60, "Side"),
                        ("look", 230, "BO7 body"), ("conf", 80, "Conf")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, stretch=(c == "name"))
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_pick)
        self.tree.tag_configure("warn", foreground=AMB)
        self.tree.tag_configure("err", foreground=RED)
        self.tree.tag_configure("new", foreground=GREEN)
        pw.add(left, minsize=480, width=700)
        # ---- right: the editor (scrolls)
        right = tk.Frame(pw, bg=BG)
        cv = tk.Canvas(right, bg=BG, highlightthickness=0)
        vs = ttk.Scrollbar(right, orient="vertical", command=cv.yview)
        self.form = tk.Frame(cv, bg=BG)
        self.form.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        win = cv.create_window((0, 0), window=self.form, anchor="nw")
        cv.bind("<Configure>", lambda e: (cv.itemconfigure(win, width=e.width), self.rewrap(e.width)))
        cv.configure(yscrollcommand=vs.set)
        cv.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.canvas = cv
        right.bind_all("<MouseWheel>", self.on_wheel)
        pw.add(right, minsize=560)
        self.build_form()
        # ---- bottom: messages
        self.txt = tk.Text(r, bg=FIELD, fg=FG, font=("Consolas", 10), wrap="word", bd=0, height=7)
        self.txt.pack(fill="x", padx=14, pady=(6, 10))
        self.txt.tag_configure("err", foreground=RED)
        self.txt.tag_configure("ok", foreground=GREEN)
        self.txt.tag_configure("warn", foreground=AMB)

    def rewrap(self, width):
        for lab in self.wraps:
            try:
                lab.configure(wraplength=max(300, width - 60))
            except tk.TclError:
                pass

    def on_wheel(self, e):
        w = self.root.winfo_containing(e.x_root, e.y_root)
        while w is not None:
            if w is self.canvas:
                self.canvas.yview_scroll(int(-e.delta / 120), "units")
                return
            if w is self.tree:
                return
            w = w.master

    def build_form(self):
        fm = self.form
        self.head = tk.Label(fm, text="Pick a hero on the left", bg=BG, fg=FG, font=F(18, True), anchor="w")
        self.head.pack(fill="x", pady=(0, 6))
        # portrait + basics side by side
        row = tk.Frame(fm, bg=BG)
        row.pack(fill="x")
        pc = tk.Frame(row, bg=CARD, padx=10, pady=8)
        pc.pack(side="left", fill="y", padx=(0, 8), pady=(0, 8))
        tk.Label(pc, text="Portrait", bg=CARD, fg=FG, font=F(13, True)).pack(anchor="w")
        self.pic = tk.Label(pc, bg=FIELD, width=200, height=200)
        self.pic.pack(pady=4)
        self.pic_lab = self.label(pc, "", wraplength=210)
        self.pic_lab.pack(anchor="w")
        self.button(pc, "Choose new picture...", self.pick_picture, size=10).pack(fill="x", pady=(4, 2))
        self.button(pc, "Rebuild operator portraits", self.rebuild_portraits, size=10).pack(fill="x")
        bc = tk.Frame(row, bg=CARD, padx=12, pady=8)
        bc.pack(side="left", fill="both", expand=True, pady=(0, 8))
        tk.Label(bc, text="Basics", bg=CARD, fg=FG, font=F(13, True)).pack(anchor="w")
        g = tk.Frame(bc, bg=CARD)
        g.pack(fill="x", pady=4)
        self.e_name = self.entry(g, 30)
        self.e_cap = self.entry(g, 16)
        self.c_era = ttk.Combobox(g, state="readonly", width=36)
        self.c_side = ttk.Combobox(g, values=C.SIDES, state="readonly", width=12)
        self.e_src = self.entry(g, 30)
        for i, (t, w) in enumerate((("Name", self.e_name), ("Short name", self.e_cap), ("Era tab", self.c_era),
                                    ("Side", self.c_side), ("Source / credit", self.e_src))):
            self.label(g, t, FG, 11, True).grid(row=i, column=0, sticky="w", pady=3)
            w.grid(row=i, column=1, sticky="w", padx=8, pady=3)
        (self.label(bc, "Type, then press Enter (or click elsewhere) to apply. Short name = the caption under the "
                                 "small portrait. Era tab 'Automatic' = guessed from the name by the BO3 tab rules.",
                             size=9, wraplength=420)).pack(anchor="w")
        self.e_name.bind("<Return>", lambda e: self.apply_name())
        self.e_name.bind("<FocusOut>", lambda e: self.apply_name())
        self.e_cap.bind("<Return>", lambda e: self.apply_field("cap", self.e_cap.get().strip().upper(), "short name"))
        self.e_cap.bind("<FocusOut>", lambda e: self.apply_field("cap", self.e_cap.get().strip().upper(), "short name"))
        self.e_src.bind("<Return>", lambda e: self.apply_field("source", self.e_src.get().strip(), "source"))
        self.e_src.bind("<FocusOut>", lambda e: self.apply_field("source", self.e_src.get().strip(), "source"))
        self.c_era.bind("<<ComboboxSelected>>", lambda e: self.apply_era())
        self.c_side.bind("<<ComboboxSelected>>", lambda e: self.apply_side())
        self.idx_lab = self.label(bc, "")
        self.idx_lab.pack(anchor="w")

        # signature perk
        b = self.card(fm, "Signature perk", "Each hero's own perk (BO3 rules: it works x1.5 for its own hero, and kills pay 10 more). "
                                            "Pick one that exists or make your own, then press USE THIS PERK.")
        g = tk.Frame(b, bg=CARD)
        g.pack(fill="x")
        self.label(g, "Copy from", FG, 11, True).grid(row=0, column=0, sticky="w", pady=3)
        self.c_perk = ttk.Combobox(g, state="readonly", width=70)
        self.c_perk.grid(row=0, column=1, columnspan=3, sticky="w", padx=8)
        self.c_perk.bind("<<ComboboxSelected>>", lambda e: self.copy_perk())
        self.label(g, "Perk name", FG, 11, True).grid(row=1, column=0, sticky="w", pady=3)
        self.e_perk = self.entry(g, 30)
        self.e_perk.grid(row=1, column=1, sticky="w", padx=8)
        self.label(g, "Effect", FG, 11, True).grid(row=2, column=0, sticky="w", pady=3)
        self.kind_keys = list(C.SIG_KINDS)
        self.c_kind = ttk.Combobox(g, state="readonly", width=48, values=[C.SIG_KIND_LABEL[k] for k in self.kind_keys])
        self.c_kind.grid(row=2, column=1, columnspan=2, sticky="w", padx=8)
        self.c_kind.bind("<<ComboboxSelected>>", lambda e: self.preview_perk())
        self.label(g, "Value", FG, 11, True).grid(row=3, column=0, sticky="w", pady=3)
        self.e_val = self.entry(g, 10)
        self.e_val.grid(row=3, column=1, sticky="w", padx=8)
        self.e_val.bind("<KeyRelease>", lambda e: self.preview_perk())
        self.perk_words = self.label(g, "", FG, 10)
        self.perk_words.grid(row=4, column=0, columnspan=4, sticky="w", pady=(4, 0))
        self.perk_gives = self.label(g, "", BLUE, 10)
        self.perk_gives.grid(row=5, column=0, columnspan=4, sticky="w")
        self.button(g, "USE THIS PERK", self.apply_perk, "#2f7d4f", 10).grid(row=1, column=2, rowspan=1, sticky="w", padx=8)

        # outfits
        b = self.card(fm, "Outfits", "Outfit names for the BO7 menu (one tile per outfit). BO7 has no BO3 outfit models, so it is "
                                     "the name and the hero's own look-alike body. The first one is the default look.")
        g = tk.Frame(b, bg=CARD)
        g.pack(fill="x")
        self.l_out = tk.Listbox(g, height=5, width=40, bg=FIELD, fg=FG, selectbackground="#2d3650", relief="flat", font=F(11))
        self.l_out.grid(row=0, column=0, rowspan=4, sticky="w")
        self.e_out = self.entry(g, 26)
        self.e_out.grid(row=0, column=1, padx=8, sticky="w")
        self.e_out.bind("<Return>", lambda e: self.outfit_add())
        self.button(g, "Add outfit", self.outfit_add, size=10).grid(row=0, column=2, sticky="w")
        self.button(g, "Remove", self.outfit_del, size=10).grid(row=1, column=1, padx=8, sticky="w", pady=2)
        self.button(g, "Move up", lambda: self.outfit_move(-1), size=10).grid(row=2, column=1, padx=8, sticky="w", pady=2)
        self.button(g, "Move down", lambda: self.outfit_move(1), size=10).grid(row=3, column=1, padx=8, sticky="w", pady=2)

        # kit + voice
        b = self.card(fm, "Hero Assault kit and voice")
        g = tk.Frame(b, bg=CARD)
        g.pack(fill="x")
        self.label(g, "Hero Assault kit", FG, 11, True).grid(row=0, column=0, sticky="w", pady=3)
        self.c_kit = ttk.Combobox(g, state="readonly", width=34)
        self.c_kit.grid(row=0, column=1, sticky="w", padx=8)
        self.c_kit.bind("<<ComboboxSelected>>", lambda e: self.apply_kit())
        self.label(g, "powers in the HERO ASSAULT mode", size=9).grid(row=0, column=2, sticky="w")
        self.label(g, "Voice pack", FG, 11, True).grid(row=1, column=0, sticky="w", pady=3)
        self.c_voice = ttk.Combobox(g, state="readonly", width=60)
        self.c_voice.grid(row=1, column=1, columnspan=2, sticky="w", padx=8)
        self.c_voice.bind("<<ComboboxSelected>>", lambda e: self.apply_voice())
        self.button(g, "Voice coverage...", lambda: self.voice_window(), size=9).grid(row=1, column=3, sticky="w", padx=4)
        self.voice_note = self.wrap(self.label(g, "", size=9, wraplength=600))
        self.voice_note.grid(row=2, column=0, columnspan=3, sticky="w")

        # BO7 body
        b = self.card(fm, "BO7 look-alike body", "BO7 cannot load our BO3 models, so a hero is played in the BO7 body that looks "
                                                 "closest (Forge Tools 'play as'). Type to search the BO7 bodies.")
        g = tk.Frame(b, bg=CARD)
        g.pack(fill="x")
        self.c_body = ttk.Combobox(g, width=62)
        self.c_body.grid(row=0, column=0, sticky="w")
        self.c_body.bind("<KeyRelease>", self.filter_bodies)
        self.c_body.bind("<<ComboboxSelected>>", lambda e: self.apply_body())
        self.c_body.bind("<Return>", lambda e: self.apply_body())
        self.button(g, "Use this body", self.apply_body, size=10).grid(row=0, column=1, padx=8)
        self.button(g, "No body", self.clear_body, size=10).grid(row=0, column=2)
        self.body_note = self.label(g, "", size=9)
        self.body_note.grid(row=1, column=0, columnspan=3, sticky="w")
        # BO7 operator skin (route A, tried FIRST by zm_blackwing_heroes.gsc: real BO7 body + head + first-person arms)
        self.label(g, "BO7 operator skin (tried first; the body above is the fallback):", size=9).grid(row=2, column=0, columnspan=3,
                                                                                                     sticky="w", pady=(8, 0))
        self.c_skin = ttk.Combobox(g, width=62, values=sorted(BO7_SKINS))
        self.c_skin.grid(row=3, column=0, sticky="w")
        self.c_skin.bind("<KeyRelease>", self.filter_skins)
        self.c_skin.bind("<<ComboboxSelected>>", lambda e: self.apply_skin())
        self.c_skin.bind("<Return>", lambda e: self.apply_skin())
        self.button(g, "Use this skin", self.apply_skin, size=10).grid(row=3, column=1, padx=8)
        self.button(g, "No skin", self.clear_skin, size=10).grid(row=3, column=2)
        self.skin_note = self.label(g, "", size=9)
        self.skin_note.grid(row=4, column=0, columnspan=3, sticky="w")
        # upgrade #3: look-confidence detail + 3D body preview (static mesh only)
        self.conf_lab = self.wrap(self.label(g, "", size=9, wraplength=600))
        self.conf_lab.grid(row=5, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self.button(g, "3D body preview...", self.preview_body, size=10).grid(row=6, column=0, sticky="w", pady=(4, 0))

        # BO3
        b = self.card(fm, "BO3 (Black Ops III project)", "Read from sheets\\player_characters.json and tools\\hero_bone_totals.json. "
                                                         "The era pick and the signature perk are written to BO3 on SAVE; the menu "
                                                         "mod build is done separately.")
        self.bo3_lab = self.wrap(self.label(b, "", FG, 10, wraplength=600))
        self.bo3_lab.pack(anchor="w")
        self.bones_lab = self.wrap(self.label(b, "", GREEN, 11, True, wraplength=600))
        self.bones_lab.pack(anchor="w", pady=(2, 0))
        self.tg_lab = self.wrap(self.label(b, "", AMB, 10, wraplength=600))
        self.tg_lab.pack(anchor="w", pady=(4, 0))

        # checks
        b = self.card(fm, "Checks for this hero")
        self.chk_lab = self.wrap(self.label(b, "", FG, 10, wraplength=600))
        self.chk_lab.pack(anchor="w")

    # ------------------------------------------------------------------ messages
    def log(self, s, tag=None):
        self.txt.insert("end", s + "\n", tag or ())
        self.txt.see("end")

    def pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    t = "err" if ("FAIL" in val or "ERROR" in val) else ("ok" if val.startswith(("wrote", "lupa", "Drive zip")) else None)
                    self.log(val, t)
                elif kind == "call":
                    val()
        except queue.Empty:
            pass
        self.root.after(150, self.pump)

    def set_dirty(self, d=None):
        if d is None:   # after an undo: compare with what is saved
            try:
                d = bool(self.m.portrait_pending) or not os.path.isfile(self.m.p.json) or \
                    C.read(self.m.p.json) != self.m.json_text()
            except Exception:
                d = True
        self.dirty = d
        self.state_lab.configure(text="UNSAVED CHANGES - press SAVE & BUILD" if d else "")
        self.b_undo.configure(text="Undo: " + self.undo[-1][0][:40] if self.undo else "Undo last change")

    # ------------------------------------------------------------------ load + list
    def load(self):
        try:
            self.m = C.Model()
        except Exception as e:
            traceback.print_exc()
            messagebox.showerror("Blackwing Character Maker", "Could not read the hero files:\n\n%s" % e)
            self.root.destroy()
            return
        for s in self.m.messages:
            self.log(s, "warn" if ("outside" in s or "WARNING" in s) else None)
        self.c_body.configure(values=self.m.bodies_known)
        self.voice_ops = sorted(self.m.voice_packs)
        self.refresh_problems()
        self.fill_list()
        self.log("%d heroes, %d BO7 bodies, %d voice packs, %d BO3 rows. Pick a hero on the left."
                 % (len(self.m.heroes) - 1, len(self.m.bodies_known), len(self.m.voice_packs), len(self.m.bo3_rows)), "ok")
        self.root.after(30, self.load_thumbs, 0)
        self.set_dirty()
        if not os.path.isfile(self.m.p.json):
            self.log("The first SAVE & BUILD writes data\\characters\\characters.json and adds the CHARACTER MAKER marker "
                     "lines around the hero tables (the rows stay exactly as they are).")

    def refresh_problems(self):
        self.problems = {}
        for lv, idx, t in self.m.check(lua=False):
            if lv in ("ERROR", "WARN") and idx is not None:
                self.problems.setdefault(idx, []).append((lv, t))

    def hero_values(self, h):
        r = h["row"]
        era = C.ERA_NAMES[self.m.era_of(h) - 1] if h["idx"] else "RANDOM"
        look = ("skin " + r["bo7_skin"][:-5]) if r.get("bo7_skin") else (h.get("body") or "stock operator")
        try:
            lc = self.m.look_confidence(h)
            conf = lc["look_text"] if lc else ""
        except Exception:  # noqa: BLE001
            conf = ""
        return (r.get("name", ""), era + (" *" if h.get("era_pick") else ""), C.source_game(h), r.get("side", ""), look, conf)

    def fill_list(self):
        q = self.search.get().strip().upper()
        era = self.era_f.current()
        side = self.side_f.get()
        self.tree.delete(*self.tree.get_children())
        n = 0
        for h in self.m.heroes:
            r = h["row"]
            if q and q not in str(r.get("name", "")).upper() and q != str(h["idx"]) and q not in C.source_game(h).upper():
                continue
            if era > 0 and (h["idx"] == 0 or self.m.era_of(h) != era):
                continue
            if side != "ALL" and str(r.get("side", "")).upper() != side:
                continue
            pr = self.problems.get(h["idx"], [])
            if self.only_prob.get() and not pr:
                continue
            tag = "new" if h.get("new") else ("err" if any(p[0] == "ERROR" for p in pr) else ("warn" if pr else ""))
            self.tree.insert("", "end", iid=str(h["idx"]), text="  %d" % h["idx"], values=self.hero_values(h),
                             image=self.thumbs.get(h["idx"], ""), tags=(tag,))
            n += 1 if h["idx"] else 0
        self.count_lab.configure(text="%d shown of %d" % (n, len(self.m.heroes) - 1))
        if self.cur is not None and self.tree.exists(str(self.cur["idx"])):
            self.tree.selection_set(str(self.cur["idx"]))
            self.tree.see(str(self.cur["idx"]))

    def thumb_file(self, h):
        idx = h["idx"]
        if idx in self.m.portrait_pending:
            return self.m.portrait_pending[idx]
        img = h["row"].get("img") or C.FALLBACK_IMG
        p = os.path.join(self.m.p.images, img + ".png")
        return p if os.path.isfile(p) else os.path.join(self.m.p.images, C.FALLBACK_IMG + ".png")

    def make_photo(self, path, size):
        try:
            im = Image.open(path)
            im.load()
            im = im.convert("RGBA")
            w, hh = im.size
            s = min(w, hh)
            im = im.crop(((w - s) // 2, (hh - s) // 2, (w - s) // 2 + s, (hh - s) // 2 + s)).resize((size, size), Image.LANCZOS)
            return ImageTk.PhotoImage(im)
        except Exception:
            return None

    def load_thumbs(self, start):
        hs = self.m.heroes
        end = min(len(hs), start + 40)
        for h in hs[start:end]:
            ph = self.make_photo(self.thumb_file(h), 40)
            if ph:
                self.thumbs[h["idx"]] = ph
                if self.tree.exists(str(h["idx"])):
                    self.tree.item(str(h["idx"]), image=ph)
        if end < len(hs):
            self.root.after(10, self.load_thumbs, end)

    def update_row(self, h):
        iid = str(h["idx"])
        if self.tree.exists(iid):
            self.tree.item(iid, values=self.hero_values(h), image=self.thumbs.get(h["idx"], ""))

    # ------------------------------------------------------------------ show one hero
    def on_pick(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        h = self.m.hero(int(sel[0]))
        if h is not None and h is not self.cur:
            self.show(h)

    def show(self, h):
        self.cur = h
        m, r = self.m, h["row"]
        self.head.configure(text="%s   (#%d)" % (r.get("name", ""), h["idx"]))
        # portrait
        path = self.thumb_file(h)
        self.big_img = self.make_photo(path, 200)
        self.pic.configure(image=self.big_img or "", width=200, height=200)
        if h["idx"] in m.portrait_pending:
            self.pic_lab.configure(text="NEW picture chosen (copied on SAVE):\n" + os.path.basename(path), fg=GREEN)
        elif r.get("img") and os.path.isfile(os.path.join(m.p.images, r["img"] + ".png")):
            self.pic_lab.configure(text=r["img"] + ".png", fg=DIM)
        else:
            self.pic_lab.configure(text="no picture yet: the menu shows the fallback %s" % C.FALLBACK_IMG, fg=AMB)
        # basics
        for e, v in ((self.e_name, r.get("name", "")), (self.e_cap, r.get("cap", "")), (self.e_src, r.get("source", ""))):
            e.delete(0, "end")
            e.insert(0, v)
        auto = m.auto_era(r.get("name"))
        self.c_era.configure(values=["Automatic (by name): " + C.ERA_NAMES[auto - 1]] + C.ERA_NAMES)
        self.c_era.current(h["era_pick"] if h.get("era_pick") else 0)
        self.c_side.set(str(r.get("side", "")).upper())
        b3e = m.bo3_auto_era(r.get("name")) if h.get("bo3_id") else None
        self.idx_lab.configure(text="Hero number %d (its place in the BO7 list). Era now: %s%s" % (
            h["idx"], C.ERA_NAMES[m.era_of(h) - 1], "" if b3e is None else "   (BO3 by name: %s)" % C.ERA_NAMES[b3e - 1]))
        # perk
        cat = m.sig_catalog()
        self.cat_keys = list(cat)
        self.c_perk.configure(values=["%s  -  %s" % (k, cat[k][4]) for k in self.cat_keys])
        s = h.get("sig") or ["neutral", "", "pts_kill", 10, ""]
        self.c_perk.set("")
        self.e_perk.delete(0, "end")
        self.e_perk.insert(0, s[1])
        self.c_kind.current(self.kind_keys.index(s[2]) if s[2] in self.kind_keys else 0)
        self.e_val.delete(0, "end")
        self.e_val.insert(0, C.bo3_num(s[3]) if isinstance(s[3], (int, float)) else str(s[3]))
        self.preview_perk()
        # outfits
        self.l_out.delete(0, "end")
        for o in h.get("outfits") or []:
            self.l_out.insert("end", o)
        # kit + voice
        self.c_kit.configure(values=["Automatic (guess: %s)" % C.KIT_NAMES[m.kit_guess(h) - 1]] + C.KIT_NAMES)
        k = r.get("kit")
        self.c_kit.current(int(k) if isinstance(k, int) and 1 <= k <= 6 else 0)
        vals = ["None"] + ["%s - %s%s, %d lines" % (op, m.voice_packs[op].get("hero_display"),
                                                    " (BO7 operator %s, can be picked)" % m.voice_packs[op]["op_name"]
                                                    if m.voice_packs[op].get("selectable") else " (operator not selectable)",
                                                    m.voice_packs[op].get("lines") or 0) for op in self.voice_ops]
        self.c_voice.configure(values=vals)
        self.c_voice.current(self.voice_ops.index(h["voice"]) + 1 if h.get("voice") in self.voice_ops else 0)
        self.voice_note.configure(text=self.voice_summary(h) + "A voice pack swaps the lines of one BO7 operator. Picking it "
                                       "here records which hero it voices (export + sheet). Changing what a pack says needs "
                                       "tools\\bo3_vo_pack.py build --slots real and <voices>\\install_pack.ps1 (game closed, "
                                       "sound budget checked first: Voice coverage... > Check sound budget).")
        # body
        self.c_body.configure(values=m.bodies_known)
        self.c_body.set(h.get("body") or "")
        sc = h.get("body_score") or ""
        self.body_note.configure(text=("look-alike match %s%% (match_heroes_to_bo7_bodies.py)" % sc if sc.isdigit() else
                                       ("picked by the owner" if h.get("body") else "no body: plays as the stock BO7 operator")))
        sk = h["row"].get("bo7_skin") or ""
        self.c_skin.configure(values=sorted(BO7_SKINS))
        self.c_skin.set(sk)
        self.skin_note.configure(text=("in game: the real BO7 operator skin %s (own head + arms, first person); if the game "
                                       "refuses it, the body above" % sk) if sk else
                                 "no skin: in game the body above is worn (third person, BO7 arms stay)")
        try:
            lc = self.m.look_confidence(h)
            self.conf_lab.configure(text=lc["detail"] if lc else "")
        except Exception:  # noqa: BLE001
            self.conf_lab.configure(text="")
        self.show_bo3(h)
        self.show_checks(h)

    def show_bo3(self, h):
        m = self.m
        b = m.bo3_info(h)
        if not b:
            self.bo3_lab.configure(text="No BO3 row: this hero exists in BO7 only. A BO3 character needs a built model first "
                                        "(BO3 pipeline), so nothing is written to BO3 for it.")
            self.bones_lab.configure(text="", fg=GREEN)
        else:
            outs = ", ".join("%s %s" % (o["name"], "not counted" if o["total"] is None else o["total"]) for o in b["outfits"])
            self.bo3_lab.configure(text="BO3 row %s  -  shown as \"%s\"  -  body %s%s%s" % (
                b["id"], b["shown_name"], b["body"], "  -  worn over the blank body" if b.get("attach") else "",
                ("\nOutfits (bones): " + outs) if outs else ""))
            t, lim = b["total"], b["limit"]
            if t is None and not b["counted"] and b["kind"] == "slot":
                self.bones_lab.configure(text="Bones: a stock character slot (its own body, not worn over the blank body) - "
                                              "not in the 384 table", fg=GREEN)
            elif t is None:
                self.bones_lab.configure(text="Bones: NOT COUNTED (no export file) - refused on the Thanksgiving map", fg=AMB)
            else:
                col = RED if t > C.BONE_ENGINE_LIMIT else (AMB if t > lim else GREEN)
                msg = "Bones: %d of %d (blank %d + body + head; proven safe up to %d)" % (t, C.BONE_ENGINE_LIMIT, b["blank"], lim)
                if t > C.BONE_ENGINE_LIMIT:
                    msg += "  -  OVER 384: BO3 would crash, never dealt"
                elif t > lim:
                    msg += "  -  over the safe %d: refused by the dress code" % lim
                self.bones_lab.configure(text=msg, fg=col)
        sig = m.bo3_sig or {}
        hp = (sig.get("settings") or {}).get("harvest_perk_name", "{name}'s Keepsake")
        key = C.base_name(b["shown_name"]) if b else C.base_name(h["row"].get("name", "")).title()
        side = (h.get("sig") or ["neutral"])[0]
        lines = ["Thanksgiving map (zm_harvest_feast): no Star Wars items there; CHARACTERS are the one exception (owner 11-22), "
                 "so this hero can be played."]
        if side in ("light", "dark"):
            lines.append("Its signature perk is shown there as \"%s\"." % hp.format(name=key))
        if b and b["total"] is None and (b["counted"] or b["kind"] == "model"):
            lines.append("Its BO3 body has no bone count, so the Thanksgiving deal leaves it out.")
        if m.era_of(h) == 8:
            lines.append("HOLIDAY tab: keep its outfits, words and perk free of Star Wars things.")
        self.tg_lab.configure(text="\n".join(lines))

    def show_checks(self, h):
        res = [c for c in self.m.check(lua=False) if c[1] == h["idx"]]
        if not res:
            self.chk_lab.configure(text="All good.", fg=GREEN)
            return
        self.chk_lab.configure(text="\n".join("%s  %s" % (lv, t) for lv, _i, t in res),
                               fg=RED if any(c[0] == "ERROR" for c in res) else (AMB if any(c[0] == "WARN" for c in res) else DIM))

    # ------------------------------------------------------------------ edits (each one can be undone)
    def change(self, desc, fn, h=None):
        h = h or self.cur
        if h is None:
            return
        snap = (copy.deepcopy(h), copy.deepcopy(self.m.bo3_pending.get(h["idx"])), self.m.portrait_pending.get(h["idx"]))
        fn(h)
        if (copy.deepcopy(h), self.m.bo3_pending.get(h["idx"]), self.m.portrait_pending.get(h["idx"])) == snap:
            return
        self.undo.append(("%s: %s" % (h["row"].get("name", "?"), desc), "edit", h["idx"], snap))
        self.after_change(h, "%s: %s" % (h["row"].get("name", "?"), desc))

    def after_change(self, h, desc):
        self.m._auto_cache.clear()
        self.set_dirty(True)
        self.log("changed - " + desc)
        self.problems.pop(h["idx"], None)
        for lv, idx, t in self.m.check(lua=False):
            if idx == h["idx"] and lv in ("ERROR", "WARN"):
                self.problems.setdefault(idx, []).append((lv, t))
        self.update_row(h)
        self.show(h)

    def do_undo(self):
        if not self.undo:
            self.log("nothing to undo")
            return
        desc, kind, idx, snap = self.undo.pop()
        if kind == "batch":
            for i, (old, pend, pic) in snap:
                h = self.m.hero(i)
                if h is None:
                    continue
                h.clear()
                h.update(copy.deepcopy(old))
                if pend is None:
                    self.m.bo3_pending.pop(i, None)
                else:
                    self.m.bo3_pending[i] = pend
                if pic is None:
                    self.m.portrait_pending.pop(i, None)
                else:
                    self.m.portrait_pending[i] = pic
            self.m._auto_cache.clear()
            self.refresh_problems()
            self.fill_list()
            if self.cur is not None:
                self.show(self.cur)
            self.log("undone - " + desc, "warn")
            self.set_dirty()
            return
        if kind == "new":
            if self.m.heroes and self.m.heroes[-1]["idx"] == idx:
                self.m.heroes.pop()
                self.m.portrait_pending.pop(idx, None)
                self.m.bo3_pending.pop(idx, None)
                self.cur = None
            self.fill_list()
        else:
            h = self.m.hero(idx)
            old, pend, pic = snap
            h.clear()
            h.update(copy.deepcopy(old))
            if pend is None:
                self.m.bo3_pending.pop(idx, None)
            else:
                self.m.bo3_pending[idx] = pend
            if pic is None:
                self.m.portrait_pending.pop(idx, None)
            else:
                self.m.portrait_pending[idx] = pic
            ph = self.make_photo(self.thumb_file(h), 40)
            if ph:
                self.thumbs[idx] = ph
            self.m._auto_cache.clear()
            self.update_row(h)
            self.show(h)
        self.log("undone - " + desc, "warn")
        self.set_dirty()

    def apply_field(self, key, val, what):
        h = self.cur
        if h is None or h["row"].get(key, "") == val:
            return
        if key == "cap" and not val:
            return

        def fn(h):
            h["row"][key] = val
        self.change(what + " = " + val, fn)

    def apply_name(self):
        h = self.cur
        if h is None:
            return
        new = self.e_name.get().strip().upper()
        old = h["row"].get("name", "")
        if not new or new == old:
            return
        if h["idx"] == 0:
            messagebox.showinfo("Name", "Hero 0 is RANDOM - its name stays.")
            self.e_name.delete(0, "end"); self.e_name.insert(0, old)
            return

        def fn(h):
            if h["row"].get("cap") in (C.short_cap(old), old[:12], old[:13]):
                h["row"]["cap"] = C.short_cap(new)
            h["row"]["name"] = new
            if h.get("era_pick") and h["era_pick"] == self.m.auto_era(new):
                h["era_pick"] = None
                h["bo3_era_pick"] = None
        self.change("name %s -> %s" % (old, new), fn)
        if h.get("bo3_id"):
            self.log("note: BO3 keeps its own name (%s); renaming in BO3 is not done by this tool"
                     % self.m.bo3_rows[h["bo3_id"]]["shown_name"], "warn")

    def apply_era(self):
        i = self.c_era.current()
        self.change("era = " + ("automatic" if i == 0 else C.ERA_NAMES[i - 1]),
                    lambda h: self.m.set_era(h, None if i == 0 else i))

    def apply_side(self):
        v = self.c_side.get()
        self.change("side = " + v, lambda h: self.m.set_side(h, v))

    def copy_perk(self):
        i = self.c_perk.current()
        if i < 0:
            return
        s = self.m.sig_catalog()[self.cat_keys[i]]
        self.e_perk.delete(0, "end")
        self.e_perk.insert(0, s[1])
        self.c_kind.current(self.kind_keys.index(s[2]))
        self.e_val.delete(0, "end")
        self.e_val.insert(0, C.bo3_num(s[3]))
        self.preview_perk()

    def read_perk(self):
        kind = self.kind_keys[max(0, self.c_kind.current())]
        try:
            val = float(self.e_val.get().strip())
        except ValueError:
            return kind, None
        return kind, val

    def preview_perk(self):
        kind, val = self.read_perk()
        if val is None:
            self.perk_words.configure(text="Value must be a number (for example 1.15 or 20)", fg=RED)
            self.perk_gives.configure(text="")
            return
        self.perk_words.configure(text="It says: \"%s\"" % C.sig_words(kind, val), fg=FG)
        g = self.m.sig_gives(["x", "x", kind, val])
        self.perk_gives.configure(text=("In BO7 it gives: %s Lv.%d (+ Fat Wallet Lv.1 for the extra 10 points)" % g) if g
                                  else "In BO7: this effect has no BO7 perk yet (only the extra points)")

    def apply_perk(self):
        kind, val = self.read_perk()
        name = self.e_perk.get().strip()
        if val is None or not name:
            messagebox.showwarning("Signature perk", "Give the perk a name and a number value.")
            return
        if '"' in name or "\\" in name:
            messagebox.showwarning("Signature perk", "No quote marks or backslashes in the perk name, please.")
            return
        side = self.cur["row"].get("side", "NEUTRAL")
        self.change("signature perk = %s (%s %s)" % (name, kind, C.bo3_num(val)),
                    lambda h: self.m.set_sig(h, side, name, kind, val))
        if self.cur.get("bo3_id"):
            self.log("BO3: the signature perk goes to sheets\\signature_perks.json for \"%s\" (every version of that "
                     "character shares it)" % C.base_name(self.m.bo3_rows[self.cur["bo3_id"]]["shown_name"]))

    def outfit_add(self):
        v = self.e_out.get().strip().upper()
        if not v:
            return

        def fn(h):
            of = list(h.get("outfits") or ["DEFAULT"])
            if v not in of:
                of.append(v)
            h["outfits"] = of
        self.change("outfit added: " + v, fn)
        self.e_out.delete(0, "end")

    def outfit_del(self):
        sel = self.l_out.curselection()
        if not sel:
            return
        i = sel[0]

        def fn(h):
            of = list(h.get("outfits") or [])
            if i < len(of):
                of.pop(i)
            h["outfits"] = of if len(of) > 1 or (of and of[0] != "DEFAULT") else None
        self.change("outfit removed", fn)

    def outfit_move(self, d):
        sel = self.l_out.curselection()
        if not sel:
            return
        i = sel[0]

        def fn(h):
            of = list(h.get("outfits") or [])
            j = i + d
            if 0 <= j < len(of):
                of[i], of[j] = of[j], of[i]
            h["outfits"] = of
        self.change("outfit moved", fn)
        j = i + d
        if 0 <= j < self.l_out.size():
            self.l_out.selection_set(j)

    def apply_kit(self):
        i = self.c_kit.current()

        def fn(h):
            if i == 0:
                h["row"].pop("kit", None)
            else:
                h["row"]["kit"] = i
        self.change("Hero Assault kit = " + ("automatic" if i == 0 else C.KIT_NAMES[i - 1]), fn)

    def apply_voice(self):
        i = self.c_voice.current()
        op = None if i <= 0 else self.voice_ops[i - 1]
        if op:
            for o in self.m.heroes:
                if o is not self.cur and o.get("voice") == op:
                    self.change("voice pack %s moved away" % op, lambda h: h.__setitem__("voice", None), h=o)
        self.change("voice pack = " + (op or "none"), lambda h: h.__setitem__("voice", op))

    def filter_bodies(self, e):
        if e.keysym in ("Return", "Up", "Down", "Escape"):
            return
        t = self.c_body.get().strip().lower()
        self.c_body.configure(values=[b for b in self.m.bodies_known if t in b.lower()] if t else self.m.bodies_known)

    def apply_body(self):
        v = self.c_body.get().strip()
        if not v or (self.cur and v == self.cur.get("body")):
            return
        if v not in self.m.bodies_known and not messagebox.askyesno("BO7 body", "'%s' is not in the BO7 body list. Use it anyway?" % v):
            return

        def fn(h):
            h["body"] = v
            h["body_score"] = "owner pick"
        self.change("BO7 body = " + v, fn)

    def filter_skins(self, e):
        if e.keysym in ("Return", "Up", "Down", "Escape"):
            return
        t = self.c_skin.get().strip().lower()
        self.c_skin.configure(values=[b for b in sorted(BO7_SKINS) if t in b.lower()] if t else sorted(BO7_SKINS))

    def apply_skin(self):
        v = self.c_skin.get().strip()
        if not v or (self.cur and v == self.cur["row"].get("bo7_skin")):
            return
        if v not in BO7_SKINS and not messagebox.askyesno("BO7 skin", "'%s' is not one of the %d BO7 skin refs. Use it anyway?"
                                                          % (v, len(BO7_SKINS))):
            return
        self.change("BO7 skin = " + v, lambda h: h["row"].__setitem__("bo7_skin", v))

    def clear_skin(self):
        self.change("no BO7 skin", lambda h: h["row"].pop("bo7_skin", None))

    def clear_body(self):
        def fn(h):
            h["body"] = None
            h["body_score"] = ""
        self.change("no BO7 body", fn)

    def preview_body(self):
        """Upgrade #3: 3D preview of this hero's converted BO3 body (static mesh only, CAST has no skeleton)."""
        h = self.cur
        if h is None:
            return
        if CLC is None:
            messagebox.showinfo("3D body preview", "character_look_confidence.py is not installed next to Character Maker.")
            return
        bw = getattr(self, "_bw_models_dir", "") or filedialog.askdirectory(
            title="Pick the bw_models folder with the converted character models")
        if not bw:
            return
        self._bw_models_dir = bw
        res = CLC.resolve_body_source(h, bw)
        if res["status"] != "found":
            messagebox.showinfo("3D body preview", "No body source: %s" % res.get("reason", res["status"]))
            return
        r = CLC.open_in_model_viewer(res["path"])
        if not r["ok"]:
            messagebox.showinfo("3D body preview", r["reason"])

    def pick_picture(self):
        h = self.cur
        if h is None or h["idx"] == 0:
            return
        p = filedialog.askopenfilename(title="Pick a picture for " + h["row"].get("name", ""),
                                       filetypes=[("Pictures", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"), ("All files", "*.*")])
        if not p:
            return
        try:
            Image.open(p).verify()
        except Exception as e:
            messagebox.showerror("Picture", "That file is not a picture I can read:\n%s" % e)
            return
        self.change("new picture " + os.path.basename(p), lambda h: self.m.portrait_pending.__setitem__(h["idx"], p))
        ph = self.make_photo(p, 40)
        if ph:
            self.thumbs[h["idx"]] = ph
            self.update_row(h)
        if C.in_folder(p, self.m.p.images) and p.lower().endswith(".png"):
            self.log("That picture is already in the game (mods\\blackwing_menu\\images): on SAVE & BUILD the hero just uses it, "
                     "nothing is copied.")
        else:
            self.log("The picture is cut to a square, made 256x256 and copied into mods\\blackwing_menu\\images on SAVE & BUILD.")

    def rebuild_portraits(self):
        if self.busy:
            return
        if not messagebox.askyesno("Operator portraits", "Rebuild the BO7 operator portrait pack (<portraits>) "
                                                         "from the hero pictures now? This does not touch the game; "
                                                         "installing it is install.ps1 with the game closed."):
            return
        self.busy = True
        self.log("rebuilding the operator portraits (build_portraits.py) ...")

        def work():
            try:
                rc, out = C.rebuild_operator_portraits(self.m.p)
                self.q.put(("log", ("operator portraits rebuilt: " if rc == 0 else "operator portraits FAILED: ") + out.strip()[-600:]))
            finally:
                self.q.put(("call", lambda: setattr(self, "busy", False)))
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ new / checks / save / export / restore
    def new_char(self):
        name = simpledialog.askstring("New character", "Name of the new character\n(for example: KYLO REN (BATTLEFRONT II 2017))",
                                      parent=self.root)
        if not name or not name.strip():
            return
        up = name.strip().upper()
        if any(str(h["row"].get("name", "")).upper() == up for h in self.m.heroes):
            if not messagebox.askyesno("New character", "A hero called %s already exists. Add another one anyway?" % up):
                return
        h = self.m.new_hero(up)
        self.undo.append(("new character %s" % up, "new", h["idx"], None))
        self.set_dirty(True)
        ph = self.make_photo(self.thumb_file(h), 40)
        if ph:
            self.thumbs[h["idx"]] = ph
        self.search.delete(0, "end")
        self.era_f.current(0)
        self.side_f.current(0)
        self.only_prob.set(False)
        self.cur = h
        self.fill_list()
        self.show(h)
        self.log("new character #%d %s: era %s (guessed from the name), side %s, perk \"%s\", kit %s, BO7 body %s. "
                 "Give it a picture, check the perk and press SAVE & BUILD." % (
                     h["idx"], up, C.ERA_NAMES[self.m.era_of(h) - 1], h["row"]["side"], h["sig"][1],
                     C.KIT_NAMES[self.m.kit_of(h) - 1], h.get("body") or "none"), "ok")

    def check_all(self):
        res = self.m.check()
        self.refresh_problems()
        self.fill_list()
        w = tk.Toplevel(self.root, bg=BG)
        w.title("Checks")
        w.geometry("1100x600")
        n = {k: sum(1 for c in res if c[0] == k) for k in ("ERROR", "WARN", "INFO")}
        tk.Label(w, text="%d errors (must fix before saving), %d warnings, %d notes  -  double-click a row to open the hero"
                 % (n["ERROR"], n["WARN"], n["INFO"]), bg=BG, fg=RED if n["ERROR"] else FG, font=F(12, True)).pack(anchor="w", padx=10, pady=6)
        show_info = tk.BooleanVar(value=False)
        tv = ttk.Treeview(w, columns=("lv", "hero", "text"), show="headings")
        for c, t, wd in (("lv", "Level", 70), ("hero", "Hero", 280), ("text", "What", 720)):
            tv.heading(c, text=t)
            tv.column(c, width=wd, stretch=(c == "text"))
        tv.tag_configure("ERROR", foreground=RED)
        tv.tag_configure("WARN", foreground=AMB)
        tv.tag_configure("INFO", foreground=DIM)

        def fill():
            tv.delete(*tv.get_children())
            for k, (lv, idx, t) in enumerate(res):
                if lv == "INFO" and not show_info.get():
                    continue
                h = self.m.hero(idx) if idx is not None else None
                tv.insert("", "end", iid=str(k), values=(lv, ("%d %s" % (idx, h["row"].get("name"))) if h else "(all)", t), tags=(lv,))
        tk.Checkbutton(w, text="show notes (INFO)", variable=show_info, command=fill, bg=BG, fg=FG, selectcolor=BG,
                       activebackground=BG, activeforeground=FG).pack(anchor="w", padx=10)
        tv.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        fill()

        def jump(_e):
            sel = tv.selection()
            if sel:
                idx = res[int(sel[0])][1]
                if idx is not None:
                    self.search.delete(0, "end")
                    self.era_f.current(0)
                    self.side_f.current(0)
                    self.only_prob.set(False)
                    self.cur = self.m.hero(idx)
                    self.fill_list()
                    self.show(self.cur)
        tv.bind("<Double-1>", jump)
        self.log("check: %d errors, %d warnings, %d notes (lupa: every BO7 hero file loads and every hero is in one era%s)"
                 % (n["ERROR"], n["WARN"], n["INFO"], "" if not any("Lua" in c[2] or "BO7 data run" in c[2] for c in res) else " - NO, see the list"),
                 "err" if n["ERROR"] else "ok")

    def export_bo3(self):
        """Target BO3: every hero -> the owner's BO3 character setup in staging (never his project, never Kronos)"""
        if GT.is_other(self.v_target.get()):        # WaW / BO1: hero table + model swap script (partial)
            return GT.gui_export(self.root, 'character_maker', self.v_target.get(), log=self.log, app="Blackwing Character Maker")
        if self.busy:
            return
        self.root.focus_set()
        self.root.update()
        self.busy = True
        self.b_save.configure(text="EXPORTING ...", bg="#555")
        heroes = copy.deepcopy(self.m.heroes)   # the window's current rows, saved or not

        def work():
            r = None
            try:
                import character_bo3_export
                r = character_bo3_export.export(heroes=heroes, say=lambda s: self.q.put(("log", s)))
                self.q.put(("log", "wrote BO3: %d heroes (%s) -> %s (README.txt; %d can't map: cant_map.txt)" % (
                    r["heroes"], r["sources"], r["out"], len(r["cant_map"]))))
            except Exception as e:
                self.q.put(("log", "ERROR BO3 export failed: %s" % e))
                self.q.put(("log", traceback.format_exc()))

            def done():
                self.busy = False
                self.b_save.configure(text="EXPORT FOR BO3", bg="#c0392b")
                if r:
                    messagebox.showinfo("Export for BO3", "%d heroes written to\n%s\n\n%d could not map (cant_map.txt)."
                                        % (r["heroes"], r["out"], len(r["cant_map"])))
            self.q.put(("call", done))
        threading.Thread(target=work, daemon=True).start()

    def save(self):
        if self.busy:
            return
        if getattr(self, "v_target", None) is not None and self.v_target.get() != "BO7":
            return self.export_bo3()
        self.root.focus_set()   # applies a field that is still being typed in
        self.root.update()
        try:
            changes = self.m.pending_changes()
        except Exception as e:
            messagebox.showerror("Save", "Could not prepare the files:\n%s" % e)
            return
        if not changes and not self.m.portrait_pending:
            messagebox.showinfo("Save & Build", "Nothing changed - nothing to save.")
            return
        names = "\n".join("  " + os.path.relpath(p, "C:\\") if p.startswith("C:") else "  " + p for p, _o, _n in changes)
        pics = len(self.m.portrait_pending)
        if not messagebox.askyesno("Save & Build", "These files will be written (a backup is made first):\n\n%s%s\n\n"
                                                   "Then the BO7 Lua is checked with lupa and the Drive zip is rebuilt. "
                                                   "Go ahead?" % (names, "\n  + %d portrait picture(s) (the hero list file + characters.json get the picture name)" % pics if pics else "")):
            return
        self.busy = True
        self.b_save.configure(text="SAVING ...", bg="#555")

        def work():
            try:
                r = self.m.save(log=lambda s: self.q.put(("log", s)))
            except Exception as e:
                r = {"ok": False, "errors": [("ERROR", None, "save failed: %s" % e)], "bo3_notes": []}
                self.q.put(("log", traceback.format_exc()))
            self.q.put(("call", lambda: self.saved(r)))
        threading.Thread(target=work, daemon=True).start()

    def saved(self, r):
        self.busy = False
        self.b_save.configure(text="SAVE & BUILD", bg="#c0392b")
        if not r.get("ok"):
            msg = "\n".join(c[2] for c in r.get("errors", [])[:15])
            self.log("SAVE STOPPED - nothing was changed in the game files:\n" + msg, "err")
            messagebox.showerror("Save & Build", "Not saved - fix these first (Check everything shows them all):\n\n" + msg)
            return
        self.set_dirty(False)
        self.refresh_problems()
        self.fill_list()
        if self.cur:
            self.show(self.cur)
        notes = r.get("bo3_notes") or []
        for n in notes:
            self.log("BO3: " + n, "warn")
        self.log("SAVED. Backup: %s. Restart BO7 to see the changes." % r.get("backup"), "ok")
        messagebox.showinfo("Save & Build", "Saved and built.\n\nBackup: %s\nBO7: restart the game to see it.\n\n%s" % (
            r.get("backup"), "\n\n".join("BO3: " + n for n in notes) if notes else "BO3: nothing to rebuild."))

    def export(self):
        try:
            cp, mp = self.m.export()
        except Exception as e:
            messagebox.showerror("Export", str(e))
            return
        self.log("exported %s and %s" % (cp, mp), "ok")
        if messagebox.askyesno("Export", "Written:\n%s\n%s\n\nOpen the folder?" % (cp, mp)):
            os.startfile(os.path.dirname(cp))

    def restore(self):
        if self.busy:
            return
        b = self.m.last_backup()
        if not b:
            messagebox.showinfo("Restore", "No Character Maker backup yet.")
            return
        if not messagebox.askyesno("Restore last backup", "Put back the files as they were before the last SAVE?\n\n%s\n\n"
                                                          "Files changed since then by someone else are left alone. "
                                                          "Your unsaved edits are dropped." % b):
            return
        done, skipped = self.m.restore(b, log=lambda s: self.log(s, "warn"))
        self.undo.clear()
        self.cur = None
        self.thumbs.clear()
        self.load()
        self.set_dirty(False)
        messagebox.showinfo("Restore", "Restored %d files (%d left alone). Press SAVE & BUILD only if you want to rebuild the "
                                       "Drive zip with the restored files." % (done, skipped))

    def help(self):
        messagebox.showinfo("Help", (
            "LEFT: every hero. Search by name or number, filter by era and side. Orange = has a warning.\n\n"
            "RIGHT: change a field, then press Enter (or pick from a list). Every change can be undone with "
            "'Undo last change'.\n\n"
            "NEW CHARACTER: gets the next number; era, side, perk, kit and a BO7 body are guessed from the name.\n\n"
            "SAVE & BUILD: backs up to <backups>, writes the files, checks them and rebuilds the Drive zip. "
            "'Restore last backup' puts the files back.\n\n"
            "BO7 limits: a hero can only wear the closest BO7 body (look-alike), outfits are names only, and a voice pack "
            "belongs to a BO7 operator.\n\n"
            "BO3: only data is written (era picks, signature perks). Building the menu mod is done separately.\n\n"
            "ROSTER + PROBLEMS: every character with its look, the maps it loads on, picture, voice (unique lines vs slots) "
            "and outfits; pick a problem and press Fix (or Fix for ALL). VOICE COVERAGE: per BO7 voice event, real line / "
            "repeat / empty, and the sound budget verdict. BATCH FIXES, CONTACT SHEET and EXPORT ROSTER are on the second "
            "row. Headless: py -3.12 -I tools\\character_roster.py validate"))

    # ------------------------------------------------------------------ roster / validation / voice / batch (12-01)
    def roster(self, fresh=False):
        """character_roster.Roster on the hero data in memory (voice packs, map table and pictures read once)"""
        ro = getattr(self, "_roster", None)
        if ro is None or ro.m is not self.m or fresh:
            self.root.config(cursor="watch")
            self.root.update_idletasks()
            try:
                ro = self._roster = R.Roster(self.m)
            finally:
                self.root.config(cursor="")
        return ro

    def voice_summary(self, h):
        try:
            vi = self.roster().voice_info(h)
        except Exception:  # noqa: BLE001
            return ""
        if vi["kind"] == "own pack":
            c = vi["cov"]
            return ("THIS PACK: %d unique lines fill %d of %d BO7 voice slots (%d repeats, %d left to BO7's own voice); "
                    "%s; operator %s%s.\n" % (c["unique"], c["files"], c["slots"], c["repeat"], c["empty"],
                                              vi.get("installed", "?"), c["op_name"] or vi["op"],
                                              "" if c["selectable"] else " is NOT selectable in this install - never heard"))
        if vi["kind"] == "sibling pack":
            return "No own pack: the %s voice pack (%s) belongs to %s.\n" % (
                vi["key"], vi["op_sib"], vi["sibling"]["row"].get("name") if vi["sibling"] else "?")
        if vi["kind"] == "lines, no pack":
            return "Voice lines of %s exist in the project but no pack is built yet (Voice Maker).\n" % vi["key"]
        return "No voice lines from this character's own game in the project yet.\n"

    def open_hero(self, idx):
        h = self.m.hero(idx)
        if h is None:
            return
        self.search.delete(0, "end")
        self.era_f.current(0)
        self.side_f.current(0)
        self.only_prob.set(False)
        self.cur = h
        self.fill_list()
        self.show(h)

    def fix_one(self, h, code):
        ro = self.roster()
        self.change(R.FIX_LABEL.get(code, code), lambda hh: ro.apply_fix(hh, code), h=h)

    def batch_change(self, code, heroes=None):
        """one fix on many characters as ONE undo step"""
        ro = self.roster()
        heroes = ro.candidates(code) if heroes is None else heroes
        snaps, n = [], 0
        for h in heroes:
            snap = (copy.deepcopy(h), copy.deepcopy(self.m.bo3_pending.get(h["idx"])), self.m.portrait_pending.get(h["idx"]))
            if ro.apply_fix(h, code):
                snaps.append((h["idx"], snap))
                n += 1
        if not n:
            self.log("batch %s: nothing to change" % code)
            return 0
        desc = "batch: %s (%d characters)" % (R.FIX_LABEL.get(code, code), n)
        self.undo.append((desc, "batch", None, snaps))
        self.m._auto_cache.clear()
        self.set_dirty(True)
        self.refresh_problems()
        self.fill_list()
        if self.cur is not None:
            self.show(self.cur)
        self.log("changed - " + desc + " (one Undo puts all of them back)", "ok")
        return n

    def roster_window(self):
        ro = self.roster()
        w = tk.Toplevel(self.root, bg=BG)
        w.title("Roster + problems")
        w.geometry("1400x820")
        head = tk.Label(w, text="", bg=BG, fg=FG, font=F(10), justify="left", anchor="w", wraplength=1350)
        head.pack(fill="x", padx=10, pady=(8, 4))
        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", padx=10)
        tk.Label(bar, text="Search", bg=BG, fg=DIM, font=F(10)).pack(side="left")
        q = tk.Entry(bar, width=22, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=F(11))
        q.pack(side="left", padx=(4, 10))
        tk.Label(bar, text="Show", bg=BG, fg=DIM, font=F(10)).pack(side="left")
        show = ttk.Combobox(bar, state="readonly", width=48)
        show.pack(side="left", padx=4)
        cnt = tk.Label(bar, text="", bg=BG, fg=DIM, font=F(10))
        cnt.pack(side="right")
        cols = (("name", 250, "Name"), ("look", 60, "Look"), ("maps", 120, "Maps"), ("pic", 60, "Picture"),
                ("voice", 170, "Voice"), ("lines", 110, "Unique / slots"), ("out", 60, "Outfits"), ("prob", 420, "Problems"))
        tf = tk.Frame(w, bg=BG)
        tf.pack(fill="both", expand=True, padx=10, pady=6)
        tv = ttk.Treeview(tf, columns=[c[0] for c in cols], show="tree headings", selectmode="browse")
        tv.heading("#0", text="#")
        tv.column("#0", width=60, stretch=False)
        for c, wd, t in cols:
            tv.heading(c, text=t)
            tv.column(c, width=wd, stretch=(c in ("name", "prob")))
        sb = ttk.Scrollbar(tf, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for lv, col in (("ERROR", RED), ("WARN", AMB), ("TODO", BLUE), ("INFO", DIM), ("OK", GREEN)):
            tv.tag_configure(lv, foreground=col)
        low = tk.Frame(w, bg=CARD, padx=8, pady=6)
        low.pack(fill="x", padx=10, pady=(0, 10))
        pl = tk.Listbox(low, height=6, bg=FIELD, fg=FG, selectbackground="#2d3650", relief="flat", font=F(10))
        pl.pack(side="left", fill="both", expand=True)
        bf = tk.Frame(low, bg=CARD)
        bf.pack(side="left", fill="y", padx=(8, 0))
        st = {"rows": [], "by": {}, "cur": None}

        def load(fresh=False):
            nonlocal ro
            if fresh:
                ro = self.roster(fresh=True)
            w.config(cursor="watch")
            w.update_idletasks()
            st["rows"] = ro.rows()
            st["by"] = {r["idx"]: r for r in st["rows"]}
            s = ro.summary(st["rows"])
            head.configure(text=(
                "%d characters | look: %s | on every Zombies map: %d | pictures ok: %d\n"
                "voice: %s | heard in game: %d | %d packs: %d unique lines fill %d slots\n"
                "look confidence: %d below 50 | %d human heroes in zombie bodies | %d headless\n"
                "outfits on %d | locked: %d (owner: nothing locked) | problems: %s | %d can be fixed with a click"
                % (s["characters"], ", ".join("%s %d" % kv for kv in s["look"].items()), s["on every ZM map"],
                   s["pictures ok"], ", ".join("%s %d" % kv for kv in s["voice"].items()), s["voice heard in game"],
                   s["voice packs"], s["unique lines in packs"], s["voice slots filled"],
                   s["below 50 confidence"], s["zombie-body humans"], s["headless bodies"],
                   s["with outfits"], s["locked"],
                   ", ".join("%s %d" % kv for kv in s["problems"].items()), s["fixable"])))
            codes = collections.Counter(p[1] for r in st["rows"] for p in r["problems"])
            vals = ["all characters", "with an ERROR or WARN", "with a fix button", "with any problem"] + \
                   ["problem: %s (%d)" % (c, n) for c, n in codes.most_common()]
            old = show.get()
            show.configure(values=vals)
            show.set(old if old in vals else vals[1])
            w.config(cursor="")
            fill()

        def fill():
            tv.delete(*tv.get_children())
            t = q.get().strip().upper()
            mode = show.get()
            n = 0
            for r in st["rows"]:
                pr = r["problems"]
                if t and t not in r["name"].upper() and t != str(r["idx"]):
                    continue
                if mode.startswith("with an ERROR") and not any(p[0] in ("ERROR", "WARN") for p in pr):
                    continue
                if mode.startswith("with a fix") and not any(p[3] for p in pr):
                    continue
                if mode.startswith("with any") and not pr:
                    continue
                if mode.startswith("problem: ") and not any(p[1] == mode[9:].rsplit(" (", 1)[0] for p in pr):
                    continue
                worst = next((lv for lv in R.LEVELS if any(p[0] == lv for p in pr)), "OK")
                voice = r["voice"] + (" " + r["voice op"] if r["voice op"] else "") + (" (heard)" if r["voice heard"] else "")
                tv.insert("", "end", iid=str(r["idx"]), text=str(r["idx"]), tags=(worst,), values=(
                    r["name"], r["look"], r["maps"], "ok" if r["picture ok"] else "MISSING", voice,
                    "%d / %d" % (r["voice unique"], r["voice slots"]) if r["voice slots"] else "",
                    r["outfits"] or "", "; ".join("%s %s" % (p[0], p[1]) for p in pr if p[0] != "INFO") or
                    ("; ".join("INFO " + p[1] for p in pr) if pr else "ok")))
                n += 1
            cnt.configure(text="%d shown of %d" % (n, len(st["rows"])))

        def pick(_e=None):
            sel = tv.selection()
            pl.delete(0, "end")
            if not sel:
                return
            r = st["by"].get(int(sel[0]))
            st["cur"] = r
            for p in r["problems"]:
                pl.insert("end", "%-5s %s%s" % (p[0], p[2], "   [FIX: %s]" % R.FIX_LABEL[p[3]] if p[3] else ""))
            if not r["problems"]:
                pl.insert("end", "no problems")

        def chosen():
            r = st["cur"]
            i = pl.curselection()
            if not r or not i or i[0] >= len(r["problems"]):
                return r, None
            return r, r["problems"][i[0]]

        def fix_sel():
            r, p = chosen()
            if not p or not p[3]:
                messagebox.showinfo("Fix", "Pick a problem that has [FIX: ...] in the list below first.", parent=w)
                return
            self.fix_one(self.m.hero(r["idx"]), p[3])
            reload_one(r["idx"])

        def fix_all():
            r, p = chosen()
            if not p or not p[3]:
                messagebox.showinfo("Fix for all", "Pick a problem that has [FIX: ...] first.", parent=w)
                return
            heroes = [self.m.hero(x["idx"]) for x in st["rows"] if any(pp[1] == p[1] and pp[3] == p[3] for pp in x["problems"])]
            if not messagebox.askyesno("Fix for all", "%s\n\nfor %d characters with '%s'? One Undo puts them all back. "
                                                      "Nothing is written until SAVE & BUILD." % (R.FIX_LABEL[p[3]], len(heroes), p[1]),
                                       parent=w):
                return
            self.batch_change(p[3], heroes)
            load()

        def reload_one(idx):
            core = self.m.check(lua=False)
            h = self.m.hero(idx)
            new = [x for x in ro.rows() if x["idx"] == idx] if h else []
            if new:
                new[0]["problems"] = ro.problems(h, core)
                st["by"][idx].update(new[0])
            fill()
            if tv.exists(str(idx)):
                tv.selection_set(str(idx))
                tv.see(str(idx))
            pick()

        tv.bind("<<TreeviewSelect>>", pick)
        tv.bind("<Double-1>", lambda e: tv.selection() and self.open_hero(int(tv.selection()[0])))
        q.bind("<KeyRelease>", lambda e: fill())
        show.bind("<<ComboboxSelected>>", lambda e: fill())
        for t, fn, c in (("Fix selected problem", fix_sel, "#2f7d4f"), ("Fix this for ALL characters", fix_all, "#2f7d4f"),
                         ("Open in editor", lambda: st["cur"] and self.open_hero(st["cur"]["idx"]), BTN),
                         ("Voice coverage", lambda: st["cur"] and self.voice_window(self.m.hero(st["cur"]["idx"])), BTN),
                         ("Refresh", lambda: load(True), BTN), ("Export CSV + MD", self.export_roster, BTN)):
            self.button(bf, t, fn, c, 9).pack(fill="x", pady=1)
        load()
        return w

    def voice_window(self, h=None):
        ro = self.roster()
        v = ro.voice
        ops = sorted(v.packs, key=lambda o: (not v.coverage(o)["selectable"], o))
        if not ops:
            messagebox.showinfo("Voice coverage", "No built voice packs found in %s" % v.packs_dir)
            return None
        h = h or self.cur
        start = None
        if h is not None:
            vi = ro.voice_info(h)
            start = vi.get("op") if vi["kind"] == "own pack" else vi.get("op_sib")
        w = tk.Toplevel(self.root, bg=BG)
        w.title("Voice coverage")
        w.geometry("1300x820")
        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", padx=10, pady=8)
        tk.Label(bar, text="Voice pack", bg=BG, fg=FG, font=F(11, True)).pack(side="left")
        labels = ["%s - %s (%s, %s)" % (o, v.coverage(o)["hero_display"], ("operator " + v.coverage(o)["op_name"]) if
                                        v.coverage(o)["selectable"] else "operator NOT selectable", v.install_state(o)) for o in ops]
        cb = ttk.Combobox(bar, state="readonly", width=80, values=labels)
        cb.pack(side="left", padx=8)
        cb.current(ops.index(start) if start in ops else 0)
        info = tk.Label(w, text="", bg=BG, fg=FG, font=F(10), justify="left", anchor="w", wraplength=1250)
        info.pack(fill="x", padx=10)
        bud = tk.Label(w, text="Sound budget: press 'Check sound budget' (reads the installed audio, writes nothing).",
                       bg=BG, fg=DIM, font=F(10, True), justify="left", anchor="w", wraplength=1250)
        bud.pack(fill="x", padx=10, pady=(4, 0))
        mid = tk.PanedWindow(w, orient="horizontal", bg=BG, sashwidth=6, bd=0)
        mid.pack(fill="both", expand=True, padx=10, pady=6)
        gt = ttk.Treeview(mid, columns=("slots", "real", "rep", "empty"), show="tree headings")
        gt.heading("#0", text="Event group")
        gt.column("#0", width=170)
        for c, t in (("slots", "Slots"), ("real", "Real line"), ("rep", "Repeat"), ("empty", "Empty")):
            gt.heading(c, text=t)
            gt.column(c, width=60, anchor="e")
        mid.add(gt, width=430)
        ef = tk.Frame(mid, bg=BG)
        et = ttk.Treeview(ef, columns=("group", "event", "st", "uses", "q", "text"), show="headings")
        for c, t, wd in (("group", "Group", 110), ("event", "BO7 event", 220), ("st", "Status", 70), ("uses", "Line used", 70),
                         ("q", "Fit", 60), ("text", "Line", 420)):
            et.heading(c, text=t)
            et.column(c, width=wd, stretch=(c == "text"))
        esb = ttk.Scrollbar(ef, orient="vertical", command=et.yview)
        et.configure(yscrollcommand=esb.set)
        et.pack(side="left", fill="both", expand=True)
        esb.pack(side="right", fill="y")
        mid.add(ef)
        et.tag_configure("real", foreground=GREEN)
        et.tag_configure("repeat", foreground=AMB)
        et.tag_configure("empty", foreground=DIM)

        def op():
            return ops[max(0, cb.current())]

        def fill(_e=None):
            c = v.coverage(op())
            linked = [x["row"].get("name") for x in self.m.heroes if x.get("voice") == op()]
            info.configure(text=(
                "%s voices %s (%s). %d BO7 voice slots: %d filled with %d UNIQUE lines (%d repeats of a line used before), "
                "%d empty (BO7's own operator line plays there). The project has %d lines for this voice. %s.\n"
                "Character: %s. A repeat is the same recording in another slot - every copy costs sound memory "
                "(sound memory is FULL: deleting a copy makes BO7's own voice play in that slot)." % (
                    op(), c["hero_display"], ("operator %s, selectable" % c["op_name"]) if c["selectable"] else
                    "operator NOT selectable in this install: never heard", c["slots"], c["files"], c["unique"], c["repeat"],
                    c["empty"], c["hero_lines"], v.install_state(op()).capitalize(), ", ".join(linked) or "none linked")))
            gt.delete(*gt.get_children())
            for g, d in c["groups"].items():
                gt.insert("", "end", text=g, values=(d["slots"], d["real"], d["repeat"], d["empty"]))
            et.delete(*et.get_children())
            for k, r in enumerate(c["rows"]):
                et.insert("", "end", iid=str(k), tags=(r["status"],), values=(
                    r["group"], r["event"], r["status"], r["uses"] or "", r["quality"], r["text"]))
            bud.configure(text="Sound budget: press 'Check sound budget' (reads the installed audio, writes nothing).", fg=DIM)

        def budget():
            o = op()
            bud.configure(text="Sound budget: measuring %s ..." % o, fg=DIM)

            def work():
                try:
                    b = ro.pack_budget(o)
                    sec = lambda n: n / float(b["rate"])  # noqa: E731
                    t = ("Sound budget for %s: built pack %d files = %.1f s mono-eq (%d unique recordings = %.1f s); %s. "
                         "Installing it %s total %+.2f s -> VERDICT %s (now %s).  %s" % (
                             o, b["files"], sec(b["built_samples"]), b["unique_files"], sec(b["built_unique_samples"]),
                             "installed now %.1f s" % sec(b["installed_samples"]) if b["installed"] else "not installed",
                             "changes the" if b["installed"] else "adds to the", sec(b["delta"]), b["verdict"],
                             b["verdict_now"], b["meter"]))
                    col = GREEN if b["verdict"] == "SAFE" else (AMB if b["verdict"] == "RISKY" else RED)
                except Exception as e:  # noqa: BLE001
                    t, col = "Sound budget check failed: %s" % e, RED
                self.q.put(("call", lambda: bud.winfo_exists() and bud.configure(text=t, fg=col)))
            threading.Thread(target=work, daemon=True).start()

        cb.bind("<<ComboboxSelected>>", fill)
        bb = tk.Frame(w, bg=BG)
        bb.pack(fill="x", padx=10, pady=(0, 10))
        self.button(bb, "Check sound budget", budget, "#2d5a88", 10).pack(side="left")
        tk.Label(bb, text="   The Character Maker never writes voice packs. Before any pack is built or installed (Voice Maker, "
                          "install_pack.ps1) check here that the verdict is SAFE.", bg=BG, fg=DIM, font=F(9)).pack(side="left")
        fill()
        return w

    def batch_window(self):
        ro = self.roster()
        rows = ro.rows()
        counts = collections.Counter(p[3] for r in rows for p in r["problems"] if p[3])
        w = tk.Toplevel(self.root, bg=BG)
        w.title("Batch fixes")
        w.geometry("900x430")
        tk.Label(w, text="Batch fixes - each is ONE undo step; nothing is written until SAVE & BUILD", bg=BG, fg=FG,
                 font=F(13, True)).pack(anchor="w", padx=10, pady=(10, 6))
        g = tk.Frame(w, bg=CARD, padx=10, pady=8)
        g.pack(fill="x", padx=10)

        def run(code, n):
            if not messagebox.askyesno("Batch fix", "%s\n\nfor %d characters?" % (R.FIX_LABEL[code], n), parent=w):
                return
            k = self.batch_change(code)
            messagebox.showinfo("Batch fix", "%d characters changed. Undo puts them all back." % k, parent=w)
            w.destroy()

        for i, code in enumerate(["skin_auto", "body_auto", "body_mapsafe", "pic_sibling", "outfits_bo3", "cap_short"]):
            n = counts.get(code, 0)
            b = self.button(g, "%s  (%d)" % (code, n), (lambda c=code, n=n: run(c, n)), "#2f7d4f" if n else BTN, 10, 18)
            b.grid(row=i, column=0, sticky="w", pady=2)
            if not n:
                b.configure(state="disabled")
            self.label(g, R.FIX_LABEL[code], FG, 10).grid(row=i, column=1, sticky="w", padx=10)
        g2 = tk.Frame(w, bg=BG)
        g2.pack(fill="x", padx=10, pady=8)
        self.button(g2, "Export roster (CSV + MD)", self.export_roster, size=10).pack(side="left")
        self.button(g2, "Contact sheet", self.make_sheet, size=10).pack(side="left", padx=8)
        return w

    def export_roster(self):
        try:
            cp, mp, pp = self.roster().export()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Export roster", str(e))
            return
        self.log("roster exported: %s, %s, %s" % (cp, mp, pp), "ok")
        if messagebox.askyesno("Export roster", "Written:\n%s\n%s\n%s\n\nOpen the folder?" % (cp, mp, pp)):
            os.startfile(os.path.dirname(cp))

    def make_sheet(self):
        if self.busy:
            return
        ro = self.roster()
        rows = ro.rows()
        self.busy = True
        self.log("making the contact sheet of %d characters ..." % len(rows))

        def work():
            try:
                pages = R.contact_sheet(ro, rows=rows, log=lambda s: self.q.put(("log", s)))
                self.q.put(("call", lambda: self.sheet_done(pages)))
            except Exception as e:  # noqa: BLE001
                self.q.put(("log", "contact sheet FAILED: %s" % e))
            finally:
                self.q.put(("call", lambda: setattr(self, "busy", False)))
        threading.Thread(target=work, daemon=True).start()

    def sheet_done(self, pages):
        self.log("contact sheet: %d pages in %s" % (len(pages), os.path.dirname(pages[0]) if pages else "-"), "ok")
        if pages and messagebox.askyesno("Contact sheet", "%d pages made in\n%s\n\nOpen the first page?" % (
                len(pages), os.path.dirname(pages[0]))):
            os.startfile(pages[0])

    def on_close(self):
        if self.busy:
            messagebox.showinfo("Busy", "Still saving - wait for it to finish.")
            return
        if self.dirty and not messagebox.askyesno("Unsaved changes", "You have changes that are not saved. Close anyway?"):
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.25)
    except tk.TclError:
        pass
    App(root)
    from shared_asset_review import attach
    attach(root, skeleton=True)
    root.mainloop()


if __name__ == "__main__":
    main()
