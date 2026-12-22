"""Blackwing VOICE MAKER - double-click (desktop shortcut "Blackwing Voice Maker"). No commands needed.

BO7 OPERATOR PACKS tab: pick a BO7 operator (or search a hero). Every BO7 voice slot of that operator (perk drink, box,
round milestone, downed, revive, scorestreak ...) is listed with the line of ours that plays there, and the coverage
("Emperor Palpatine: 62 of 62 slots filled"). Play any line, drag a line onto a slot (or pick it and press Use), clear
slots, fill empty slots automatically, swap which hero voices which operator. SAVE writes the data files (backup first),
BUILD makes the pack (bo3_vo_pack.py, file names = full 64-bit FNV), INSTALL copies it into Kronos (install_pack.ps1;
refused while BO7 runs), UNINSTALL removes it again. Every change can be undone.
BO3 VOICE CHECK tab: every character's BO3 lines on every map, with the missing / silent / stripped ones marked.

The data side is voice_maker_core.py (tested by tests\\test_voice_maker.py). Tkinter only (Python standard library).
It never starts or touches a game, never runs Mod Tools, never downloads anything.
"""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os
import queue
import sys
import threading
import traceback

import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import voice_maker_core as V  # noqa: E402
import game_targets as GT  # noqa: E402  (12-01 claude-cod-coverage: one target list, data\game_targets.json)

APP = "Blackwing Voice Maker"
# same look as the Blackwing Control Panel / Character Maker
BG, CARD, FG, DIM = "#14161c", "#1f232d", "#f2f4f8", "#9aa3b5"
GREEN, RED, AMB, BLUE = "#2ecc71", "#e74c3c", "#f0b429", "#4aa3ff"
BTN, FIELD = "#3a4056", "#0d0f14"
FONT = "Segoe UI"

LIMITS = ("BO7 LIMITS:  only the 12 operators BO7 lets you pick (Carver, Weaver, Voss, Purple, Grey, Magenta, Amber, "
          "Scarlet, Raven, Maya, Brie, Iris) can carry a voice you will hear - each hero pack rides on ONE of them, and "
          "an operator has only the voice slots BO7 gave it.  New audio can only come from files we already have (our "
          "BO3 lines) - this tool never downloads or records anything.")
FIT_WORD = {"exact": "good fit", "related": "close fit", "generic": "weak fit", "empty": "EMPTY", "missing": "LINE GONE"}
SHOW = ["Every slot", "Only empty slots", "Only weak fits", "Only Zombies-mode slots"]
DOCTOR_MAPS = [("Blackwing", "blackwing"), ("Mustafar", "mustafar"), ("Thanksgiving", "harvest_feast"), ("Christmas", "yule_market")]


def F(size, bold=False):
    return (FONT, size, "bold" if bold else "normal")


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.undo = []
        self.busy = False
        self.m = None
        self.bo3 = None
        self.cur = None
        self.cur_sp = None
        self.inst = {}
        self.drag = None
        self.wraps = []
        self.grp_keys = []
        self._bl_lines = {}
        self.paths = V.Paths()
        self.player = V.Player(self.paths.cache)
        root.title(APP)
        root.configure(bg=BG)
        root.geometry("1560x960")
        root.minsize(1180, 720)
        self.style()
        self.build()
        self.log("loading the voice packs ...")
        root.after(50, self.load)
        root.after(200, self.pump)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ look
    def style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=FIELD, font=F(10))
        s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=FG, rowheight=26, borderwidth=0, font=F(10))
        s.map("Treeview", background=[("selected", "#2d3650")], foreground=[("selected", "white")])
        s.configure("Treeview.Heading", background=BTN, foreground="white", font=F(10, True), relief="flat")
        s.map("Treeview.Heading", background=[("active", "#4a5270")])
        s.configure("TCombobox", fieldbackground=FIELD, background=BTN, foreground=FG, arrowcolor="white", padding=3)
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)])
        s.configure("Vertical.TScrollbar", background=BTN, troughcolor=BG, arrowcolor="white")
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=BTN, foreground="white", padding=(16, 6), font=F(11, True))
        s.map("TNotebook.Tab", background=[("selected", "#2d3650")])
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

    def card(self, parent, title, note=None, expand=False):
        c = tk.Frame(parent, bg=CARD, padx=12, pady=8)
        c.pack(fill="both" if expand else "x", expand=expand, pady=(0, 8))
        tk.Label(c, text=title, bg=CARD, fg=FG, font=F(13, True), anchor="w").pack(anchor="w")
        if note:
            self.wrap(tk.Label(c, text=note, bg=CARD, fg=DIM, font=F(9), anchor="w", justify="left", wraplength=700)).pack(anchor="w")
        body = tk.Frame(c, bg=CARD)
        body.pack(fill="both" if expand else "x", expand=expand, pady=(4, 0))
        return body

    def wrap(self, lab):
        self.wraps.append(lab)
        return lab

    def label(self, parent, text, fg=DIM, size=10, bold=False, **kw):
        return tk.Label(parent, text=text, bg=CARD, fg=fg, font=F(size, bold), anchor="w", justify="left", **kw)

    def tree(self, parent, cols, height=10, select="browse"):
        f = tk.Frame(parent, bg=CARD)
        t = ttk.Treeview(f, columns=[c[0] for c in cols], show="tree headings" if cols[0][0] == "#0" else "headings",
                         selectmode=select, height=height)
        for key, text, w, stretch in cols:
            if key == "#0":
                t.heading("#0", text=text)
                t.column("#0", width=w, stretch=stretch)
            else:
                t.heading(key, text=text)
                t.column(key, width=w, stretch=stretch)
        sb = ttk.Scrollbar(f, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for tag, col in (("good", FG), ("close", "#cfd6e4"), ("weak", AMB), ("empty", RED), ("dim", DIM), ("err", RED),
                         ("warn", AMB), ("ok", GREEN)):
            t.tag_configure(tag, foreground=col)
        return f, t

    # ------------------------------------------------------------------ layout
    def build(self):
        r = self.root
        top = tk.Frame(r, bg=BG)
        top.pack(fill="x", padx=14, pady=(10, 4))
        tk.Label(top, text="BLACKWING VOICE MAKER", bg=BG, fg=FG, font=F(22, True)).pack(side="left")
        tk.Label(top, text="   which line plays for every BO7 voice moment - nothing in the game changes until BUILD & INSTALL",
                 bg=BG, fg=DIM, font=F(11)).pack(side="left", pady=(8, 0))
        bar = tk.Frame(r, bg=BG)
        bar.pack(fill="x", padx=14, pady=(0, 6))
        self.b_undo = self.button(bar, "Undo last change", self.do_undo)
        self.b_undo.pack(side="left", padx=(0, 6))
        self.b_save = self.button(bar, "SAVE", self.save, "#2f7d4f", 12)
        self.b_save.pack(side="left", padx=6)
        self.b_bi = self.button(bar, "BUILD & INSTALL this operator", self.build_install, "#c0392b", 12)
        self.b_bi.pack(side="left", padx=6)
        # 12-01 claude-bo3-char-voice-text: output game. BO7 = Kronos operator packs (unchanged); BO3 = the red button
        # writes BO3 alias csv + plr_<char>_<event> hooks (tools\voice_bo3_export.py) to D:\zm_bo7_staging\bo3_export\voice
        tk.Label(bar, text="Target:", bg=BG, fg=DIM, font=F(10)).pack(side="left", padx=(6, 2))
        self.v_target = tk.StringVar(value=GT.initial_target("voice_maker"))
        tcb = ttk.Combobox(bar, textvariable=self.v_target, values=GT.labels_for("voice_maker"),
                           state="readonly", width=5)
        tcb.pack(side="left", padx=(0, 6))
        _lab = lambda: self.b_bi.configure(  # noqa: E731
            text=("EXPORT ALL HEROES FOR " + self.v_target.get()) if self.v_target.get() != "BO7" else "BUILD & INSTALL this operator")
        tcb.bind("<<ComboboxSelected>>", lambda _e: _lab())
        self.root.after(80, _lab)
        self.button(bar, "Build only", lambda: self.build_ops(install=False)).pack(side="left", padx=4)
        self.button(bar, "Build all packs", self.build_all).pack(side="left", padx=4)
        self.button(bar, "Build & install all 12", self.install_all).pack(side="left", padx=4)
        if getattr(self.root, "_bw_page", False):              # a page of the Character Studio is less wide: two rows
            bar = tk.Frame(bar.master, bg=BG)
            bar.pack(fill="x", pady=(4, 0))
        self.button(bar, "Uninstall", self.uninstall).pack(side="left", padx=4)
        self.button(bar, "Sound budget", self.sound_budget).pack(side="left", padx=4)   # 12-01 sound_budget.scan
        self.button(bar, "Export coverage", self.export).pack(side="left", padx=4)
        self.button(bar, "Reload", self.reload).pack(side="left", padx=4)
        self.button(bar, "Restore last backup", self.restore).pack(side="left", padx=4)
        self.button(bar, "Check game folders", lambda: __import__("kronos_folder_check").open_check(self.root, "audio")).pack(side="left", padx=4)
        self.button(bar, "Help", self.help).pack(side="left", padx=4)
        self.state_lab = tk.Label(bar, text="", bg=BG, fg=AMB, font=F(11, True))
        self.state_lab.pack(side="right")
        lim = self.wrap(tk.Label(r, text=LIMITS, bg=BG, fg=AMB, font=F(10, True), anchor="w", justify="left", wraplength=1500))
        lim.pack(fill="x", padx=14, pady=(0, 6))
        self.nb = ttk.Notebook(r)
        self.nb.pack(fill="both", expand=True, padx=14)
        t1 = tk.Frame(self.nb, bg=BG)
        t2 = tk.Frame(self.nb, bg=BG)
        self.nb.add(t1, text="BO7 operator packs")
        self.nb.add(t2, text="BO3 voice check")
        self.nb.bind("<<NotebookTabChanged>>", self.on_tab)
        self.build_bo7(t1)
        self.build_bo3(t2)
        self.txt = tk.Text(r, bg=FIELD, fg=FG, font=("Consolas", 10), wrap="word", bd=0, height=7)
        self.txt.pack(fill="x", padx=14, pady=(6, 10))
        for tag, col in (("err", RED), ("ok", GREEN), ("warn", AMB)):
            self.txt.tag_configure(tag, foreground=col)
        r.bind("<Configure>", lambda e: self.rewrap(r.winfo_width()) if e.widget is r else None)
        r.bind_all("<Control-z>", lambda e: self.do_undo())

    def rewrap(self, width):
        for lab in self.wraps:
            try:
                lab.configure(wraplength=max(400, width - 60))
            except tk.TclError:
                pass

    def build_bo7(self, tab):
        pw = tk.PanedWindow(tab, orient="horizontal", bg=BG, sashwidth=6, bd=0)
        pw.pack(fill="both", expand=True, pady=(6, 0))
        left = tk.Frame(pw, bg=BG)
        f = tk.Frame(left, bg=BG)
        f.pack(fill="x", pady=(0, 6))
        tk.Label(f, text="Search hero or operator", bg=BG, fg=DIM, font=F(10)).pack(side="left")
        self.search = tk.Entry(f, width=22, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=F(11))
        self.search.pack(side="left", padx=(4, 10))
        self.search.bind("<KeyRelease>", lambda e: self.fill_ops())
        lf, self.ops_tree = self.tree(left, [("#0", "op", 70, False), ("name", "BO7 operator", 105, False),
                                             ("hero", "Hero", 190, True), ("cov", "Filled", 80, False),
                                             ("inst", "Installed", 95, False)], height=20)
        lf.pack(fill="both", expand=True)
        self.ops_tree.bind("<<TreeviewSelect>>", self.on_op)
        tk.Label(left, text="White = BO7 lets you pick this operator.  Grey = a pack nobody hears (BO7 has no pick for it).",
                 bg=BG, fg=DIM, font=F(9), wraplength=520, justify="left").pack(anchor="w", pady=(4, 0))
        pw.add(left, minsize=400, width=400 if getattr(self.root, "_bw_page", False) else 560)

        right = tk.Frame(pw, bg=BG)
        self.head = tk.Label(right, text="Pick an operator on the left", bg=BG, fg=FG, font=F(17, True), anchor="w")
        self.head.pack(fill="x")
        self.cov_lab = tk.Label(right, text="", bg=BG, fg=GREEN, font=F(12, True), anchor="w", justify="left")
        self.cov_lab.pack(fill="x")
        self.info_lab = self.wrap(tk.Label(right, text="", bg=BG, fg=DIM, font=F(10), anchor="w", justify="left", wraplength=900))
        self.info_lab.pack(fill="x", pady=(0, 6))
        rp = tk.PanedWindow(right, orient="vertical", bg=BG, sashwidth=6, bd=0)
        rp.pack(fill="both", expand=True)
        # slots
        top = tk.Frame(rp, bg=CARD, padx=10, pady=6)
        g = tk.Frame(top, bg=CARD)
        g.pack(fill="x")
        tk.Label(g, text="BO7 voice slots", bg=CARD, fg=FG, font=F(13, True)).pack(side="left")
        tk.Label(g, text="   Moment", bg=CARD, fg=DIM, font=F(10)).pack(side="left")
        self.grp_f = ttk.Combobox(g, state="readonly", width=30, values=["All moments"])
        self.grp_f.current(0)
        self.grp_f.pack(side="left", padx=4)
        self.grp_f.bind("<<ComboboxSelected>>", lambda e: self.fill_slots())
        self.show_f = ttk.Combobox(g, state="readonly", width=22, values=SHOW)
        self.show_f.current(0)
        self.show_f.pack(side="left", padx=4)
        self.show_f.bind("<<ComboboxSelected>>", lambda e: self.fill_slots())
        self.slot_count = tk.Label(g, text="", bg=CARD, fg=DIM, font=F(10))
        self.slot_count.pack(side="right")
        sf, self.slots = self.tree(top, [("moment", "Moment", 190, False), ("event", "BO7 event", 230, False),
                                         ("line", "Line that plays", 380, True), ("fit", "Fit", 80, False),
                                         ("zone", "Where", 85, False)], height=12, select="extended")
        sf.pack(fill="both", expand=True, pady=(4, 4))
        self.slots.bind("<Double-1>", lambda e: self.play_slot())
        self.slots.bind("<<TreeviewSelect>>", lambda e: self.on_slot())
        b = tk.Frame(top, bg=CARD)
        b.pack(fill="x")
        self.button(b, "Play", self.play_slot, size=10).pack(side="left", padx=(0, 4))
        self.button(b, "Play the built file", self.play_built, size=10).pack(side="left", padx=4)
        self.button(b, "Stop", self.player.stop, size=10).pack(side="left", padx=4)
        self.button(b, "Empty the slot(s)", self.clear_slots, size=10).pack(side="left", padx=4)
        self.button(b, "Auto-fill empty slots", lambda: self.autofill("fit"), "#2f7d4f", 10).pack(side="left", padx=4)
        self.button(b, "...also with weak fits", lambda: self.autofill("any"), size=10).pack(side="left", padx=4)
        self.button(b, "Empty the weak fits", self.clear_weak, size=10).pack(side="left", padx=4)
        self.button(b, "Re-pick every slot", self.refill_all, size=10).pack(side="left", padx=4)
        self.slot_note = self.label(top, "Empty slot = BO7's own operator line plays there.  Double-click = play.  "
                                         "Select several slots (Ctrl/Shift) to change them at once.", size=9)
        self.slot_note.pack(anchor="w", pady=(4, 0))
        rp.add(top, minsize=260, height=430)
        # lines + swap
        bot = tk.Frame(rp, bg=BG)
        lc = tk.Frame(bot, bg=CARD, padx=10, pady=6)
        lc.pack(side="left", fill="both", expand=True, padx=(0, 6))
        g = tk.Frame(lc, bg=CARD)
        g.pack(fill="x")
        self.lines_head = tk.Label(g, text="The hero's lines", bg=CARD, fg=FG, font=F(13, True))
        self.lines_head.pack(side="left")
        tk.Label(g, text="   drag a line onto a slot above, or select it and press USE", bg=CARD, fg=DIM, font=F(9)).pack(side="left")
        lf2, self.lines = self.tree(lc, [("moment", "BO3 moment", 120, False), ("text", "Words", 380, True),
                                         ("src", "From", 150, False), ("used", "Used", 50, False)], height=4)     # 8 rows pushed the USE button out of the window
        lf2.pack(fill="both", expand=True, pady=(4, 4))
        self.lines.bind("<Double-1>", lambda e: self.play_line())
        self.lines.bind("<ButtonPress-1>", self.drag_start)
        self.lines.bind("<B1-Motion>", self.drag_move)
        self.lines.bind("<ButtonRelease-1>", self.drag_drop)
        b = tk.Frame(lc, bg=CARD)
        b.pack(fill="x")
        self.button(b, "Play", self.play_line, size=10).pack(side="left", padx=(0, 4))
        self.button(b, "USE for the selected slot(s)", self.use_line, "#2f7d4f", 10).pack(side="left", padx=4)
        self.button(b, "Re-read our BO3 lines", self.refresh_lines, size=10).pack(side="left", padx=4)
        sc = tk.Frame(bot, bg=CARD, padx=10, pady=6, width=360)
        sc.pack(side="left", fill="y")
        tk.Label(sc, text="Who voices this operator", bg=CARD, fg=FG, font=F(13, True)).pack(anchor="w")
        self.wrap_sw = self.label(sc, "Move this hero to another BO7 operator. If that operator has a hero, the two swap. "
                                      "Each slot keeps the line picked for the same BO7 moment. This also updates "
                                      "hero_vo_assign_real.json and the Character Maker's voice link when you SAVE.",
                                  size=9, wraplength=330)
        self.wrap_sw.pack(anchor="w")
        self.swap_to = ttk.Combobox(sc, state="readonly", width=44)
        self.swap_to.pack(anchor="w", pady=6)
        self.button(sc, "Move / swap the hero", self.swap, size=10).pack(anchor="w")
        self.link_lab = self.label(sc, "", size=9, wraplength=330)
        self.link_lab.pack(anchor="w", pady=(8, 0))
        rp.add(bot, minsize=200)
        pw.add(right, minsize=700)

    def build_bo3(self, tab):
        pw = tk.PanedWindow(tab, orient="horizontal", bg=BG, sashwidth=6, bd=0)
        pw.pack(fill="both", expand=True, pady=(6, 0))
        left = tk.Frame(pw, bg=BG)
        f = tk.Frame(left, bg=BG)
        f.pack(fill="x", pady=(0, 6))
        tk.Label(f, text="Search", bg=BG, fg=DIM, font=F(10)).pack(side="left")
        self.sp_search = tk.Entry(f, width=20, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=F(11))
        self.sp_search.pack(side="left", padx=(4, 10))
        self.sp_search.bind("<KeyRelease>", lambda e: self.fill_speakers())
        self.only_bad = tk.BooleanVar(value=False)
        tk.Checkbutton(f, text="only characters with a problem", variable=self.only_bad, command=self.fill_speakers, bg=BG,
                       fg=FG, selectcolor=BG, activebackground=BG, activeforeground=FG, font=F(10)).pack(side="left")
        lf, self.sp_tree = self.tree(left, [("#0", "Character", 250, True), ("n", "Lines", 60, False),
                                            ("bad", "Problems", 75, False)], height=22)
        lf.pack(fill="both", expand=True)
        self.sp_tree.bind("<<TreeviewSelect>>", self.on_speaker)
        pw.add(left, minsize=360, width=430)
        right = tk.Frame(pw, bg=BG)
        sc = tk.Frame(right, bg=CARD, padx=12, pady=8)
        sc.pack(fill="x", pady=(0, 8))
        tk.Label(sc, text="BO3 sound bank", bg=CARD, fg=FG, font=F(13, True)).pack(anchor="w")
        self.bo3_sum = self.wrap(self.label(sc, "reading ...", FG, 10, wraplength=900))
        self.bo3_sum.pack(anchor="w")
        g = tk.Frame(sc, bg=CARD)
        g.pack(fill="x", pady=(6, 0))
        tk.Label(g, text="Port doctor for", bg=CARD, fg=DIM, font=F(10)).pack(side="left")
        self.doc_map = ttk.Combobox(g, state="readonly", width=16, values=[n for n, _ in DOCTOR_MAPS])
        self.doc_map.current(2)
        self.doc_map.pack(side="left", padx=4)
        self.button(g, "Sound checks (fast)", lambda: self.doctor("alias_caps,szc_once"), size=10).pack(side="left", padx=4)
        self.button(g, "Script + sound names (slow, 1-2 min)", lambda: self.doctor("script_refs,alias_caps,szc_once"),
                    size=10).pack(side="left", padx=4)
        self.button(g, "Check again", self.load_bo3, size=10).pack(side="left", padx=4)
        lc = tk.Frame(right, bg=CARD, padx=12, pady=8)
        lc.pack(fill="both", expand=True)
        self.sp_head = tk.Label(lc, text="Pick a character on the left", bg=CARD, fg=FG, font=F(13, True), anchor="w")
        self.sp_head.pack(fill="x")
        self.sp_info = self.wrap(self.label(lc, "", size=9, wraplength=900))
        self.sp_info.pack(anchor="w")
        tf, self.bl = self.tree(lc, [("map", "Map", 130, False), ("moment", "Moment", 110, False), ("text", "Words", 360, True),
                                     ("status", "Status", 330, False), ("src", "From", 160, False)], height=18)
        tf.pack(fill="both", expand=True, pady=(4, 4))
        self.bl.bind("<Double-1>", lambda e: self.play_bo3())
        b = tk.Frame(lc, bg=CARD)
        b.pack(fill="x")
        self.button(b, "Play", self.play_bo3, size=10).pack(side="left", padx=(0, 4))
        self.button(b, "Stop", self.player.stop, size=10).pack(side="left", padx=4)
        self.label(b, "  Read only: this tab never changes the BO3 project. Red = nobody hears that line on that map.",
                   size=9).pack(side="left")
        pw.add(right, minsize=700)

    # ------------------------------------------------------------------ plumbing
    def log(self, s, tag=None):
        if tag is None:
            tag = "err" if ("FAIL" in s or "ERROR" in s or "refus" in s.lower()) else None
        self.txt.insert("end", s + "\n", tag or ())
        self.txt.see("end")

    def pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.log(val)
                elif kind == "call":
                    val()
        except queue.Empty:
            pass
        self.root.after(120, self.pump)

    def bg(self, work, done=None, what="working"):
        """run work() in a thread; done(result) back in the window"""
        if self.busy:
            messagebox.showinfo(APP, "Still busy - wait for the job to finish.")
            return
        self.busy = True
        self.state_lab.configure(text=what.upper() + " ...")

        def run():
            try:
                res = work()
            except Exception as e:
                self.q.put(("log", traceback.format_exc()))
                res = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}

            def fin():
                self.busy = False
                self.set_dirty()
                if done:
                    done(res)
            self.q.put(("call", fin))
        threading.Thread(target=run, daemon=True).start()

    def qlog(self, s):
        self.q.put(("log", s))

    def set_dirty(self):
        d = bool(self.m and self.m.pending())
        if not self.busy:
            self.state_lab.configure(text="UNSAVED CHANGES - press SAVE" if d else "")
        self.b_undo.configure(text=("Undo: " + self.undo[-1][0][:38]) if self.undo else "Undo last change")
        return d

    # ------------------------------------------------------------------ load
    def load(self):
        try:
            self.m = V.Model(self.paths)
        except Exception as e:
            traceback.print_exc()
            messagebox.showerror(APP, "Could not read the voice files:\n\n%s" % e)
            self.root.destroy()
            return
        for s in self.m.messages:
            self.log(s, "warn" if "first start" in s or "automatic" in s else None)
        self.inst = self.m.installed()
        self.fill_ops()
        n_sel = sum(1 for o in self.m.ops.values() if o["selectable"])
        self.log("%d operator packs (%d operators BO7 lets you pick), %d heroes with BO3 lines, %d packs installed in Kronos. "
                 "Pick an operator on the left." % (len(self.m.plan["ops"]), n_sel, len(self.m.heroes), len(self.inst)), "ok")
        old = [f for f, i in self.inst.items() if i["rule"] in ("bank", "mixed")]
        if old:
            self.log("NOTE: %d installed pack(s) still use the old 63-bit file names (%s). About half of their files have "
                     "the wrong name for Kronos. BUILD & INSTALL each one to fix it." % (len(old), ", ".join(old)), "warn")
        run = V.bo7_running()
        if run:
            self.log("BO7 is running (%s): you can edit, SAVE and BUILD; INSTALL / UNINSTALL wait until the game is closed."
                     % ", ".join(run), "warn")
        rows = self.m.op_rows()
        if rows:
            self.ops_tree.selection_set(rows[0])
            self.ops_tree.see(rows[0])
        self.set_dirty()
        self.root.after(300, self.load_bo3)

    def reload(self):
        if self.busy:
            return
        if self.set_dirty() and not messagebox.askyesno(APP, "Drop the unsaved changes and read the files again?"):
            return
        self.undo.clear()
        self.cur = None
        self.load()

    # ------------------------------------------------------------------ BO7: operators
    def op_values(self, op):
        o = self.m.ops[op]
        c = self.m.coverage(op)
        folders = [f for f, i in self.inst.items() if op in i["ops"]]
        if not folders:
            inst = "no"
        else:
            rules = {self.inst[f]["rule"] for f in folders}
            inst = "OLD NAMES" if rules & {"bank", "mixed"} else "yes"
            if len(folders) > 1:
                inst += " x%d" % len(folders)
        return (o["name"] or "-", c["hero_display"] or "(free)", "%d/%d" % (c["filled"], c["slots"]) if c["hero"] else "-", inst)

    def fill_ops(self):
        q = self.search.get().strip().lower()
        self.ops_tree.delete(*self.ops_tree.get_children())
        for op in self.m.op_rows():
            vals = self.op_values(op)
            if q and q not in (op + " " + " ".join(vals)).lower():
                continue
            tag = () if self.m.ops[op]["selectable"] else ("dim",)
            self.ops_tree.insert("", "end", iid=op, text=op, values=vals, tags=tag)
        if self.cur and self.ops_tree.exists(self.cur):
            self.ops_tree.selection_set(self.cur)

    def update_op_row(self, op):
        if self.ops_tree.exists(op):
            self.ops_tree.item(op, values=self.op_values(op))

    def on_op(self, _e=None):
        sel = self.ops_tree.selection()
        if not sel:
            return
        self.cur = sel[0]
        self.show_op()

    def show_op(self):
        op, m = self.cur, self.m
        if not op:
            return
        o = m.ops[op]
        hero = m.hero_of(op)
        pick = "BO7 lets you pick this operator" if o["selectable"] else "BO7 has NO pick for this operator - nobody hears this pack"
        self.head.configure(text="%s   on   %s (%s)" % (m.hero_display(hero) if hero else "(no hero)", o["name"] or op, op))
        if hero:
            c = m.coverage(op)
            self.cov_lab.configure(text=m.coverage_text(op), fg=GREEN if c["filled"] == c["slots"] else AMB)
            pk = m.pack_json(op)
            built = ("built: %d files, %s names" % (len(pk.get("files", [])), "full 64-bit" if pk.get("hash_rule") == "full64"
                                                    else "OLD 63-bit")) if pk and pk.get("hero") == hero else "not built for this hero yet"
            folders = [f for f, i in self.inst.items() if op in i["ops"]]
            inst = ("installed in Kronos: " + ", ".join("%s (%d files, %s names)" % (f, self.inst[f]["files"], self.inst[f]["rule"])
                                                        for f in folders)) if folders else "not installed in Kronos"
            self.info_lab.configure(text="%s.   %d good, %d close, %d weak fits, %d empty%s.   Zombies-mode slots filled %d of %d.   "
                                         "Uses %d of the hero's %d lines.\n%s.   %s." % (
                pick, c["exact"], c["related"], c["generic"], c["empty"],
                (", %d whose line is gone" % c["missing"]) if c["missing"] else "", c["zm_filled"], c["zm_slots"],
                c["distinct"], c["hero_lines"], built, inst))
        else:
            self.cov_lab.configure(text="No hero on this operator", fg=AMB)
            self.info_lab.configure(text=pick + ".   Pick an operator that has a hero and use 'Move / swap the hero' to put one here.")
        # group filter values
        groups = sorted({s["group"] for s in o["slots"]}, key=lambda g: V.GROUP_ORDER.index(g) if g in V.GROUP_ORDER else 99)
        keep = self.grp_f.get()
        self.grp_keys = groups
        self.grp_f.configure(values=["All moments"] + [V.group_label(g) for g in groups])
        self.grp_f.set(keep if keep in self.grp_f.cget("values") else "All moments")
        self.fill_slots()
        self.fill_lines()
        # swap targets
        tg = []
        for x in sorted(m.ops, key=lambda x: (not m.ops[x]["selectable"], m.hero_of(x) is None, x)):
            if x == op or not m.ops[x]["slots"]:
                continue
            h = m.hero_of(x)
            tg.append("%s - %s%s (%s)" % (x, m.ops[x]["name"] or x, "" if m.ops[x]["selectable"] else " [no pick]",
                                          m.hero_display(h) if h else "free"))
        self.swap_to.configure(values=tg)
        self.swap_to.set("")
        links = m.characters_linked(op)
        self.link_lab.configure(text=("Character Maker link: " + ", ".join("%s (#%d)" % (n, i) for i, n in links)) if links
                                else "Character Maker link: no hero row points at %s yet." % op)

    def slot_rows(self):
        op, m = self.cur, self.m
        e = m.plan["ops"].get(op)
        rows = []
        for s in m.ops[op]["slots"]:
            lid = e["slots"].get(s["alias"]) if e else None
            q = m.quality(op, s["alias"], lid) if e else "empty"
            rows.append((s, lid, q))
        order = {g: i for i, g in enumerate(V.GROUP_ORDER)}
        rows.sort(key=lambda r: (order.get(r[0]["group"], 99), V.event_label(r[0]["events"][0])))
        return rows

    def fill_slots(self):
        if not self.cur:
            return
        op, m = self.cur, self.m
        sel = set(self.slots.selection())
        y = self.slots.yview()[0]
        self.slots.delete(*self.slots.get_children())
        gi = self.grp_f.current()
        gkey = self.grp_keys[gi - 1] if gi and gi > 0 else None
        show = self.show_f.current()
        hero = m.hero_of(op)
        idx = m.line_index.get(hero, {})
        n = 0
        for s, lid, q in self.slot_rows():
            if gkey and s["group"] != gkey:
                continue
            if show == 1 and q not in ("empty", "missing"):
                continue
            if show == 2 and q != "generic":
                continue
            if show == 3 and not s["zm"]:
                continue
            ev = V.event_label(s["events"][0]) + (" (+%d more)" % (len(s["events"]) - 1) if len(s["events"]) > 1 else "")
            line = idx.get(lid, {}).get("text") if lid else None
            text = line or ("(line %s is gone)" % lid if lid else "(empty - BO7's own line plays)")
            tag = {"exact": "good", "related": "close", "generic": "weak", "empty": "empty", "missing": "empty"}[q]
            self.slots.insert("", "end", iid=s["alias"], values=(V.group_label(s["group"]), ev, text, FIT_WORD[q],
                                                                 "Zombies" if s["zm"] else "all modes"), tags=(tag,))
            n += 1
        keep = [a for a in sel if self.slots.exists(a)]
        if keep:
            self.slots.selection_set(keep)
        self.slots.yview_moveto(y)
        self.slot_count.configure(text="%d shown of %d slots" % (n, len(m.ops[op]["slots"])))

    def on_slot(self):
        sel = self.slots.selection()
        if len(sel) == 1 and self.cur:
            lid = self.m.plan["ops"].get(self.cur, {}).get("slots", {}).get(sel[0])
            if lid and self.lines.exists(lid):
                self.lines.selection_set(lid)
                self.lines.see(lid)

    def fill_lines(self):
        op, m = self.cur, self.m
        self.lines.delete(*self.lines.get_children())
        hero = m.hero_of(op)
        if not hero:
            self.lines_head.configure(text="The hero's lines")
            return
        use = m.line_use(op)
        h = m.heroes.get(hero, {})
        self.lines_head.configure(text="%s's lines (%d)" % (m.hero_display(hero), len(h.get("lines", []))))
        for l in sorted(h.get("lines", []), key=lambda l: (l["event"], l.get("text", ""))):
            src = os.path.basename(os.path.dirname(l["wav"])) if l.get("src") == "wav name" else (l.get("src") or "")
            if l.get("src") == "voices.json":
                src = "voices.json"
            self.lines.insert("", "end", iid=l["id"], values=(V.bo3_event_label(l["event"]), l.get("text", ""), src,
                                                              use.get(l["id"], 0)),
                              tags=() if use.get(l["id"]) else ("dim",))

    # ------------------------------------------------------------------ BO7: edits (all undoable)
    def change(self, desc, fn):
        if not self.m:
            return None
        snap = self.m.snapshot()
        res = fn()
        if self.m.snapshot() == snap:
            self.log("nothing changed")
            return res
        self.undo.append((desc, snap))
        self.log("changed - " + desc)
        self.after_change()
        return res

    def after_change(self, all_rows=False):
        if all_rows:
            self.fill_ops()
        elif self.cur:
            self.update_op_row(self.cur)
        self.show_op()
        self.set_dirty()

    def do_undo(self):
        if self.busy:
            return
        if not self.undo:
            self.log("nothing to undo")
            return
        desc, snap = self.undo.pop()
        self.m.restore_snapshot(snap)
        self.log("undone - " + desc, "warn")
        self.fill_ops()
        self.after_change(all_rows=True)

    def sel_slots(self):
        sel = list(self.slots.selection())
        if not sel:
            messagebox.showinfo(APP, "Select one or more slots in the list first.")
        return sel

    def hero_or_warn(self):
        if not self.cur or not self.m.hero_of(self.cur):
            messagebox.showinfo(APP, "This operator has no hero. Pick one with a hero, or move a hero here first.")
            return None
        return self.m.hero_of(self.cur)

    def assign(self, aliases, lid):
        op = self.cur
        text = self.m.line_index[self.m.hero_of(op)].get(lid, {}).get("text", lid)
        self.change("%s: %d slot(s) -> %s" % (op, len(aliases), text[:40]),
                    lambda: [self.m.set_slot(op, a, lid) for a in aliases])

    def use_line(self):
        if not self.hero_or_warn():
            return
        ls = self.lines.selection()
        if not ls:
            messagebox.showinfo(APP, "Select a line in the hero's list first.")
            return
        sel = self.sel_slots()
        if sel:
            self.assign(sel, ls[0])

    def clear_slots(self):
        if not self.hero_or_warn():
            return
        sel = self.sel_slots()
        if sel:
            op = self.cur
            self.change("%s: %d slot(s) emptied" % (op, len(sel)), lambda: [self.m.set_slot(op, a, None) for a in sel])

    def autofill(self, mode):
        if not self.hero_or_warn():
            return
        op = self.cur
        n = self.change("%s: auto-filled empty slots (%s)" % (op, "good + close fits" if mode == "fit" else "any line"),
                        lambda: self.m.autofill(op, mode))
        if n == 0 and mode == "fit":
            self.log("no empty slot has a good or close line of this hero; '...also with weak fits' fills them with any line", "warn")

    def clear_weak(self):
        if not self.hero_or_warn():
            return
        op = self.cur
        self.change("%s: weak fits emptied" % op, lambda: self.m.clear_generic(op))

    def refill_all(self):
        if not self.hero_or_warn():
            return
        if not messagebox.askyesno(APP, "Throw away every choice for %s and let the tool pick every slot again "
                                        "(same rules as the first build)? Undo can bring it back." % self.cur):
            return
        op = self.cur
        self.change("%s: every slot picked again" % op, lambda: self.m.refill_all(op))

    def swap(self):
        if not self.hero_or_warn():
            return
        v = self.swap_to.get()
        if not v:
            messagebox.showinfo(APP, "Pick the operator to move this hero to (the list under 'Who voices this operator').")
            return
        to = v.split(" - ")[0].strip()
        frm, m = self.cur, self.m
        ha, hb = m.hero_of(frm), m.hero_of(to)
        msg = "%s moves from %s to %s.%s\n\nEach slot keeps the line picked for the same BO7 moment; slots that have no " \
              "match are filled automatically.%s\n\nOn SAVE this also changes hero_vo_assign_real.json and the Character " \
              "Maker's voice link. The operator portraits follow hero_vo_assign_real.json: rebuild them with 'Rebuild " \
              "operator portraits' in the Character Maker (BO7 closed). Go ahead?" % (
                  m.hero_display(ha), frm, to, ("\n%s moves from %s to %s." % (m.hero_display(hb), to, frm)) if hb else "",
                  "" if m.ops[to]["selectable"] else "\n\nWARNING: BO7 has no pick for %s, so nobody will hear %s there." % (to, m.hero_display(ha)))
        if not messagebox.askyesno(APP, msg):
            return
        res = self.change("%s <-> %s" % (frm, to), lambda: m.move_hero(frm, to))
        if res:
            self.log(res, "ok")
        self.cur = to
        self.fill_ops()
        if self.ops_tree.exists(to):
            self.ops_tree.selection_set(to)
            self.ops_tree.see(to)
        self.show_op()

    # drag a line onto a slot
    def drag_start(self, e):
        row = self.lines.identify_row(e.y)
        self.drag = (row, e.x_root, e.y_root, False) if row else None

    def drag_move(self, e):
        if not self.drag:
            return
        row, x, y, moving = self.drag
        if not moving and abs(e.x_root - x) + abs(e.y_root - y) > 8:
            self.drag = (row, x, y, True)
            self.root.configure(cursor="hand2")
            self.log("dragging a line - drop it on a slot above (on a selected slot = all selected slots)")
        if self.drag[3]:
            w = self.root.winfo_containing(e.x_root, e.y_root)
            if w is self.slots:
                r = self.slots.identify_row(e.y_root - self.slots.winfo_rooty())
                if r:
                    self.slots.focus(r)

    def drag_drop(self, e):
        d, self.drag = self.drag, None
        self.root.configure(cursor="")
        if not d or not d[3]:
            return
        w = self.root.winfo_containing(e.x_root, e.y_root)
        if w is not self.slots:
            self.log("dropped outside the slot list - nothing changed")
            return
        r = self.slots.identify_row(e.y_root - self.slots.winfo_rooty())
        if not r:
            return
        sel = list(self.slots.selection())
        targets = sel if r in sel else [r]
        if self.hero_or_warn():
            self.assign(targets, d[0])

    # ------------------------------------------------------------------ playback
    def play_file(self, path, what):
        if not path or not os.path.isfile(path):
            self.log("no file to play for %s" % what, "warn")
            return
        try:
            self.player.play(path)
            self.log("playing %s  (%s)" % (what, path))
        except Exception as e:
            self.log("could not play %s: %s" % (path, e), "err")

    def play_slot(self):
        sel = self.slots.selection()
        if not sel or not self.cur:
            return
        lid = self.m.plan["ops"].get(self.cur, {}).get("slots", {}).get(sel[0])
        if not lid:
            self.log("that slot is empty - BO7's own line plays there (it cannot be played from here)", "warn")
            return
        l = self.m.line_index[self.m.hero_of(self.cur)].get(lid)
        self.play_file(l and l["wav"], l and l.get("text", ""))

    def play_built(self):
        sel = self.slots.selection()
        if not sel or not self.cur:
            return
        pk = self.m.pack_json(self.cur)
        if not pk:
            self.log("no pack built for %s yet" % self.cur, "warn")
            return
        s = self.m.ops[self.cur]["by_alias"][sel[0]]
        folder = os.path.join(self.m.p.packs, self.cur, pk["folder"])
        for name in (V.kronos_name(s["full"]), V.kronos_name(s["alias"])):
            p = os.path.join(folder, name)
            if os.path.isfile(p):
                self.play_file(p, "the built file %s" % name)
                return
        self.log("the built pack has no file for this slot (empty there, or not built since the change)", "warn")

    def play_line(self):
        ls = self.lines.selection()
        if not ls or not self.cur:
            return
        l = self.m.line_index[self.m.hero_of(self.cur)].get(ls[0])
        self.play_file(l and l["wav"], l and l.get("text", ""))

    # ------------------------------------------------------------------ save / build / install
    def save(self, quiet=False):
        if self.busy or not self.m:
            return False
        todo = self.m.pending()
        if not todo:
            if not quiet:
                messagebox.showinfo(APP, "Nothing changed - nothing to save.")
            return True
        names = "\n".join("  %s  (%s)" % (p, w) for p, w in todo)
        warn = ""
        if any(p == self.m.p.characters for p, _ in todo) and V.character_maker_running():
            warn = "\n\nThe Character Maker is open. Close it without saving after this, or its next SAVE puts the old " \
                   "voice links back."
        if not messagebox.askyesno(APP, "These files will be written (a backup goes to <backups> first):\n\n%s%s\n\nGo ahead?"
                                        % (names, warn)):
            return False
        r = self.m.save(log=self.log)
        if not r["ok"]:
            self.log("SAVE STOPPED - nothing written:\n" + r["error"], "err")
            messagebox.showerror(APP, "Not saved:\n\n" + r["error"])
            return False
        self.log("SAVED. Backup: %s" % r["backup"], "ok")
        if any(p == self.m.p.assign for p, _ in todo):
            self.log("Hero <-> operator changed: rebuild the operator portraits in the Character Maker ('Rebuild operator "
                     "portraits', BO7 closed) so the faces match the voices.", "warn")
        self.set_dirty()
        return True

    def build_ops(self, install=False, ops=None):
        if self.busy or not self.m:
            return
        ops = ops or ([self.cur] if self.cur else [])
        ops = [o for o in ops if self.m.hero_of(o)]
        if not ops:
            messagebox.showinfo(APP, "Pick an operator that has a hero first.")
            return
        if self.m.pending():
            if not messagebox.askyesno(APP, "BUILD reads the saved files. Save your changes first?"):
                return
            if not self.save(quiet=True):
                return
        if install:
            run = V.bo7_running()
            if run:
                if not messagebox.askyesno(APP, "BO7 is running (%s), so INSTALL has to wait until the game is closed.\n\n"
                                                "Build the pack now anyway (install later with BUILD & INSTALL again)?" % ", ".join(run)):
                    return
                install = False
        m = self.m

        def work():
            r = m.build(ops, log=self.qlog)
            if not r["ok"] or not install:
                return r
            r["budget"] = self.budget_check(ops)   # 12-01: what the new packs cost in Assets\Audio, before installing
            return r

        def work_install():
            r = {"ok": True}
            for op in ops:
                ri = m.install(op, log=self.qlog)
                if not ri["ok"]:
                    return ri
                if ri.get("note"):
                    r.setdefault("notes", []).append(ri["note"])
            r["installed"] = True
            return r

        def built(r):
            if not r.get("ok") or not install:
                return done(r)
            b = r.get("budget") or {}
            v = b.get("verdict", "UNKNOWN")
            self.log("SOUND BUDGET before install: %s  %s" % (v, b.get("meter", b.get("error", ""))),
                     "ok" if v == "SAFE" else "err")
            if v != "SAFE" and not messagebox.askyesno(
                    APP, "Sound budget after installing %s: %s\n\n%s\n\nToo much decoded audio in kronos\\Assets\\Audio "
                         "crashes BO7 at load. Install anyway?" % (", ".join(ops), v, b.get("meter", b.get("error", ""))),
                    icon="warning"):
                r["budget_stop"] = True
                return done(r)
            self.bg(work_install, done, "installing")

        def done(r):
            self.inst = m.installed()
            self.fill_ops()
            self.show_op()
            if not r.get("ok"):
                self.log("STOPPED: " + (r.get("error") or "?"), "err")
                messagebox.showerror(APP, r.get("error") or "stopped")
                return
            msg = "Built %s." % ", ".join(ops)
            if r.get("budget_stop"):
                msg += " NOT installed: stopped at the sound budget check (%s)." % r["budget"].get("verdict")
            elif r.get("installed"):
                msg += " Installed in Kronos. Start BO7, play Zombies as that operator and listen (poi_reg.log shows " \
                       "'audio: hash_... ->' lines for the files Kronos took)."
            else:
                msg += " Not installed (press BUILD & INSTALL when BO7 is closed)."
            for n in r.get("notes", []):
                msg += "\n" + n
            self.log(msg, "ok")
            messagebox.showinfo(APP, msg)
        self.bg(work, built, "building")

    # ------------------------------------------------------------------ 12-01 sound budget (sound_budget.py)
    def budget_check(self, ops):
        """worker thread: sound_budget.check on the built pack folders of ops. A folder that replaces an installed one
        is netted out (the old copy leaves Assets\\Audio). -> check() dict with the net verdict + meter."""
        try:
            import sound_budget as SB
            m = self.m
            new, old = set(), set()
            for op in ops:
                pk = m.pack_json(op) or {}
                folder = pk.get("folder")
                if folder:
                    new.add(os.path.join(m.p.packs, op, folder))
                    here = os.path.join(m.p.kronos_audio, folder)
                    if os.path.isdir(here):
                        old.add(here)
                for f, i in m.installed_for(op).items():
                    old.add(i.get("path") or os.path.join(m.p.kronos_audio, f))
            self.qlog("sound budget check of %d pack folder(s) (replaces %d installed):" % (len(new), len(old)))
            base = SB.scan(log=None)
            r = SB.check(sorted(new), log=self.qlog, base=base)
            if old:
                freed = SB.check(sorted(old), log=None, base=base)["added_samples"]
                r["new_total"] -= freed
                r["headroom_after"] += freed
                r["verdict"] = SB.verdict_for(r["new_total"])
                r["meter"] = SB.meter_text(r)
                self.qlog("net of the replaced installed copies (-%d samples): %s" % (freed, r["verdict"]))
            return r
        except Exception as e:  # noqa: BLE001  (a failed check must not hide the install question)
            self.qlog(traceback.format_exc())
            return {"verdict": "UNKNOWN", "error": "sound budget check failed: %s" % e}

    def sound_budget(self):
        def work():
            import sound_budget as SB
            return SB.scan(log=self.qlog)

        def done(r):
            if not r or "meter" not in r:
                self.log("Sound budget: FAILED %s" % (r or {}).get("error", ""), "err")
                return
            self.log("SOUND BUDGET: %s  %s" % (r.get("verdict", "?"), r["meter"]), "ok" if r.get("verdict") == "SAFE" else "err")
            messagebox.showinfo(APP, "Installed audio in kronos\\Assets\\Audio: %s\n\n%s" % (r.get("verdict", "?"), r["meter"]))
        self.bg(work, done, "sound budget")

    def build_install(self):
        if getattr(self, "v_target", None) is not None and self.v_target.get() != "BO7":
            return self.export_bo3()
        self.build_ops(install=True)

    def export_bo3(self):
        """Target BO3: every hero's lines -> BO3 alias csv + VO hooks in staging (never BO3 / Kronos / the game)"""
        if GT.is_other(self.v_target.get()):        # WaW / BO1: aliases + _zm_bw_vo.gsc (oldcod_content_gen)
            return GT.gui_export(self.root, 'voice_maker', self.v_target.get(), log=self.log, app=APP)
        if self.m and getattr(self, "dirty", False):
            self.qlog("note: unsaved slot picks - the BO3 export reads the SAVED plan (vo_plan.json)")

        def work():
            import voice_bo3_export
            return voice_bo3_export.export(say=self.qlog)

        def done(r):
            if not r or r.get("ok") is False:
                self.log("ERROR BO3 export failed: %s" % (r or {}).get("error"))
                return
            self.log("BO3: %d aliases, %d hooks -> %s (README.txt; %d can't map). %s" % (
                r["aliases"], r["hooks"], r["out"], len(r["cant_map"]), (r.get("budget") or {}).get("text", "")), "ok")
            messagebox.showinfo(APP, "%d voice aliases in %d hooks written to\n%s\n\n%d could not map (cant_map.txt)."
                                % (r["aliases"], r["hooks"], r["out"], len(r["cant_map"])))
        self.bg(work, done, "exporting for BO3")

    def build_all(self):
        if not self.m:
            return
        ops = [op for op in self.m.plan["ops"]]
        if messagebox.askyesno(APP, "Build all %d packs into %s (about a minute; nothing is installed)?" % (len(ops), self.m.p.packs)):
            self.build_ops(install=False, ops=ops)

    def install_all(self):
        if not self.m:
            return
        ops = [op for op in self.m.op_rows() if self.m.ops[op]["selectable"] and self.m.hero_of(op)]
        if messagebox.askyesno(APP, "Build and install the packs of all %d operators BO7 lets you pick (%s)?\n\nOld installed "
                                    "packs of those operators are backed up and replaced. BO7 must be closed." % (len(ops), ", ".join(ops))):
            self.build_ops(install=True, ops=ops)

    def uninstall(self):
        if self.busy or not self.cur:
            return
        op, m = self.cur, self.m
        found = m.installed_for(op)
        if not found:
            messagebox.showinfo(APP, "%s has no pack installed in Kronos." % op)
            return
        if not messagebox.askyesno(APP, "Remove %s from kronos\\Assets\\Audio? (a backup is made first; BO7 then plays its own "
                                        "voice for %s)" % (", ".join(found), op)):
            return

        def done(r):
            self.inst = m.installed()
            self.fill_ops()
            self.show_op()
            if r.get("ok"):
                self.log("uninstalled %s. %s" % (op, ("Backup: " + r["backup"]) if r.get("backup") else r.get("note", "")), "ok")
            else:
                self.log("STOPPED: " + r.get("error", "?"), "err")
                messagebox.showerror(APP, r.get("error", "?"))
        self.bg(lambda: m.uninstall(op, log=self.qlog), done, "uninstalling")

    def refresh_lines(self):
        if self.busy or not self.m:
            return
        if self.m.pending():
            messagebox.showinfo(APP, "SAVE (or Undo) your changes first - re-reading the lines reloads everything.")
            return
        if not messagebox.askyesno(APP, "Read our BO3 voice lines again (bo3_vo_pack.py lines -> data\\bo3_hero_vo_lines.json, "
                                        "backup first)? Do this after new lines were added to the BO3 project."):
            return
        m = self.m

        def done(r):
            ok, b = r if isinstance(r, tuple) else (False, None)
            self.log(("lines read again (backup %s)" % b) if ok else "re-reading the lines failed", "ok" if ok else "err")
            self.reload()
        self.bg(lambda: m.refresh_lines(log=self.qlog), done, "reading lines")

    def export(self):
        if not self.m:
            return
        try:
            files, tsv = self.m.export(bo3=self.bo3)
        except Exception as e:
            messagebox.showerror(APP, str(e))
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(tsv)
        self.log("exported %s (the table is also on the clipboard: paste it into the sheet)" % ", ".join(files), "ok")
        if messagebox.askyesno(APP, "Written:\n%s\n\nThe coverage table is on the clipboard too (paste into the sheet).\n\n"
                                    "Open the folder?" % "\n".join(files)):
            os.startfile(os.path.dirname(files[0]))

    def restore(self):
        if self.busy or not self.m:
            return
        b = self.m.last_backup()
        if not b:
            messagebox.showinfo(APP, "No Voice Maker data backup yet.")
            return
        if not messagebox.askyesno(APP, "Put back the data files as they were before the last SAVE?\n\n%s\n\nYour unsaved "
                                        "edits are dropped. (Built and installed packs are not changed: build again "
                                        "afterwards.)" % b):
            return
        n = self.m.restore(b, log=lambda s: self.log(s, "warn"))
        self.undo.clear()
        self.load()
        messagebox.showinfo(APP, "Restored %d file(s)." % n)

    # ------------------------------------------------------------------ BO3 tab
    def on_tab(self, _e=None):
        pass

    def load_bo3(self):
        if self.busy:
            self.root.after(1000, self.load_bo3)
            return
        self.bo3_sum.configure(text="reading the BO3 voice lines and checking the WAV files (first time ~30 s) ...")

        def work():
            return V.BO3Voices(self.paths.bo3, self.paths.cache)

        def done(b):
            if isinstance(b, dict):
                self.bo3_sum.configure(text="could not read the BO3 project: %s" % b.get("error"))
                return
            self.bo3 = b
            s = b.summary()
            caps = ",  ".join("%s %d/%d%s%s" % (c["file"].replace("zm_outbreak_aliases", "aliases"), c["lines"], c["cap"],
                                                " OVER" if c["over"] else (" near" if c["lines"] > c["cap"] * 0.95 else ""),
                                                "" if c["in_szc"] or not c["needs_szc"] else " NOT IN .szc")
                              for c in s["csvs"])
            self.bo3_sum.configure(text="%d voice lines of %d characters on 4 maps.  %d lines nobody hears (red).\nAlias CSV "
                                        "lines (cap 4,000 each, every zm_outbreak_aliases*.csv once in the .szc): %s" % (
                                            s["lines"], s["speakers"], s["lines_with_errors"], caps),
                                   fg=RED if s["lines_with_errors"] else FG)
            self.fill_speakers()
            self.log("BO3 voice check: %d lines, %d with a problem." % (s["lines"], s["lines_with_errors"]),
                     "warn" if s["lines_with_errors"] else "ok")
        self.bg(work, done, "checking BO3 voices")

    def fill_speakers(self):
        if not self.bo3:
            return
        q = self.sp_search.get().strip().lower()
        self.sp_tree.delete(*self.sp_tree.get_children())
        for sp in self.bo3.speakers():
            ls = self.bo3.by_speaker[sp]
            bad = sum(1 for l in ls if l["problems"])
            if self.only_bad.get() and not bad:
                continue
            name = self.bo3.speaker_name(sp)
            if q and q not in (name + " " + sp).lower():
                continue
            err = any(p[0] == "ERR" for l in ls for p in l["problems"])
            self.sp_tree.insert("", "end", iid=sp, text=name, values=(len(ls), bad or ""),
                                tags=("err",) if err else ("warn",) if bad else ())
        if self.cur_sp and self.sp_tree.exists(self.cur_sp):
            self.sp_tree.selection_set(self.cur_sp)

    def on_speaker(self, _e=None):
        sel = self.sp_tree.selection()
        if not sel:
            return
        sp = self.cur_sp = sel[0]
        ls = self.bo3.by_speaker[sp]
        self.sp_head.configure(text="%s  -  %d lines" % (self.bo3.speaker_name(sp), len(ls)))
        hero = self.bo3.hero_of_speaker.get(sp)
        op = self.m.op_of(hero) if (self.m and hero) else None
        maps = sorted({l["map"] for l in ls})
        films = sorted({l["film"].split(",")[0][:60] for l in ls if l.get("film")})
        self.sp_info.configure(text="Speaker id '%s'.  Maps: %s.  Source: %s.%s" % (
            sp, ", ".join(maps), "; ".join(films[:3]) or "?",
            ("   BO7: these lines feed the %s pack on %s." % (self.m.hero_display(hero), op)) if op else
            ("   BO7: no BO7 pack uses this speaker." if self.m else "")))
        self.bl.delete(*self.bl.get_children())
        for i, l in enumerate(sorted(ls, key=lambda l: (not l["problems"], l["map"], l["event"]))):
            st = "; ".join(p[1] for p in l["problems"]) or ("ok (%.1f s)" % l["dur"] if l["dur"] else "ok")
            tag = "err" if any(p[0] == "ERR" for p in l["problems"]) else "warn" if l["problems"] else ()
            self.bl.insert("", "end", iid="%s|%d" % (l["id"], i), values=(l["map"], V.bo3_event_label(l["event"]),
                                                                       l["text"], st, (l.get("film") or "")[:60]),
                           tags=(tag,) if tag else ())
        self._bl_lines = {"%s|%d" % (l["id"], i): l for i, l in enumerate(sorted(ls, key=lambda l: (not l["problems"], l["map"], l["event"])))}

    def play_bo3(self):
        sel = self.bl.selection()
        if not sel:
            return
        l = self._bl_lines.get(sel[0])
        if l:
            self.play_file(l["wav"], l["text"])

    def doctor(self, only):
        name = self.doc_map.get()
        key = dict(DOCTOR_MAPS).get(name, "harvest_feast")
        self.log("port doctor (%s) on %s ... (read only)" % (only, name))

        def done(r):
            code, text = r if isinstance(r, tuple) else (2, r.get("error"))
            for line in (text or "").splitlines():
                self.log(line, "err" if line.startswith("FAIL") else "warn" if line.startswith("WARN") else
                         "ok" if line.startswith(("PASS", "RESULT PASS")) else None)
            self.log("port doctor exit %d" % code, "ok" if code == 0 else "err")
        self.bg(lambda: V.run_doctor(self.paths, key, only, log=self.qlog), done, "port doctor")

    # ------------------------------------------------------------------ help / close
    def help(self):
        messagebox.showinfo("Help", (
            "LEFT: every BO7 operator that has a pack (white = BO7 lets you pick it). Pick one.\n\n"
            "RIGHT, top: every BO7 voice slot of that operator - the moment (perk drink, box, downed ...), the BO7 event and "
            "the line of ours that plays there. Double-click to hear it. 'Play the built file' plays what the game gets.\n\n"
            "CHANGE A SLOT: drag a line from the hero's list onto a slot, or select slot(s) + a line and press USE. "
            "'Empty the slot(s)' = BO7's own line plays there. 'Auto-fill empty slots' fills empties with the best fitting, "
            "least used line of the same hero.\n\n"
            "WHO VOICES WHICH OPERATOR: 'Move / swap the hero' moves this hero to another operator (the two swap).\n\n"
            "Every change can be undone (Undo last change, or Ctrl+Z).\n\n"
            "SAVE: writes data\\voice_maker\\vo_plan.json (+ hero_vo_assign_real.json and the Character Maker's voice link "
            "if those changed), after a backup in <backups>.\n"
            "BUILD & INSTALL: builds the pack (bo3_vo_pack.py; file names = full 64-bit FNV) into <voices> "
            "and copies it into Kronos (install_pack.ps1). Refused while BO7 runs. Uninstall removes it again.\n"
            "Export coverage: a CSV + table for the sheet (also put on the clipboard).\n\n"
            "BO3 VOICE CHECK tab (read only): every character's BO3 lines on every map. Red = nobody hears it there: no alias "
            "row, WAV missing, silent WAV, or the map's zone_strip drops it (like the Thanksgiving Starkiller lines before "
            "11-29). The port doctor buttons run bo3_port_doctor.py from Settings > Paths (optional, read only).\n\n" + LIMITS))

    def on_close(self):
        if self.busy:
            messagebox.showinfo("Busy", "Still working - wait for it to finish.")
            return
        if self.m and self.m.pending() and not messagebox.askyesno("Unsaved changes", "You have changes that are not saved. Close anyway?"):
            return
        self.player.stop()
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.25)
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
