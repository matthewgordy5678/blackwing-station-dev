"""Blackwing EE Maker - make Easter eggs and boss fights for Blackwing Station on BO7 (Kronos) without code.
Double-click (or: py -3 ee_maker.pyw). main pc helper EE MAKER, 11-29. Tkinter only.

  data\\ee\\<map>.json   one Easter egg per BO7 map (steps + boss fight), see tools\\ee_core.py
  1. Check            every step reachable from step 1, numbers, AI types, positions on the BO7 navmesh (geo probe grid)
  2. Put it in the game     checks + acts compile + 0 GetZero, backup to <backups>\\<MMDD_HHMM>_eemaker\\, then writes
                      mods\\blackwing_menu\\scripts\\zm_blackwing_ee_data.gsc and kronos\\blackwing_ee\\<map>.json
  Test in BO7         Put it in the game + the test switch ON (kronos\\blackwing_ee_cfg\\settings.json): the next match on that
                      map starts the Easter egg at the chosen step with debug markers. It never starts the game.
  Target: BO3         (next to Put it in the game) Put it in the game exports the open Easter egg as a Black Ops III script instead:
                      tools\\ee_bo3_export.py -> D:\\zm_bo7_staging\\bo3_export\\ee\\<map>\\ (BO7 output unchanged)
  12-01 ANY MAP       any map key (BO7 zm_sat_*, BO3 stock zm_giant / zm_zod ..., custom + our maps): our steps run
                      BESIDE the map's own Easter egg (Easter egg tab: start now / at a round / after the stock EE);
                      the map's own quest spots show as grey X "occupied" on the Map tab (right-click mode adds one).
  Songs tab           BO3-style SONG Easter eggs: N hidden items (hold USE / shoot / melee) at spots you click, a sound +
                      effect per item, optional order + reset rules, one-time or repeatable, music on / off -> a song
                      (an existing BO7 alias: the sound budget is full) + a reward. A step with trigger 'song' waits for it.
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
from tkinter import messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ee_core as E  # noqa: E402
import ee_switch  # noqa: E402
import game_targets as GT  # noqa: E402

APP = "Blackwing EE Maker"
BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"


def fnum(s, default=0.0):
    try:
        return float(str(s).strip())
    except (TypeError, ValueError):
        return default


def nice(v):
    v = float(v or 0)
    return ("%d" % v) if v == int(v) else ("%g" % v)


class App:
    PLACE_MODES = ("the selected step", "the boss arena", "a new item of the selected song",
                   "the selected song item", "a stock quest spot (occupied)")

    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.geometry("1400x880")
        root.minsize(1100, 700)
        root.configure(bg=BG)
        self.q = queue.Queue()
        self.pump_after = None
        self.busy = False
        self.d = None
        self.cur = None
        self.lock = False
        self.dirty = False
        self.grids = []
        self.cells = []
        self.view = {"cx": 0.0, "cy": 0.0, "scale": 0.05}
        self.style()
        self.build_ui()
        self.root.bind("<Destroy>", self._cancel_pump, add="+")
        self.pump()
        maps = E.list_maps()
        if maps:
            self.map_v.set(maps[0])
            self.open_map(maps[0])
        else:
            self.status("No Easter eggs yet: press 'Port BO3 Harvest' or 'New Easter egg'.")

    # ---------------------------------------------------------------- style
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
        s.configure("Dim.TLabel", foreground=DIM)
        s.configure("Head.TLabel", font=("Segoe UI", 15, "bold"), foreground=ACCENT)
        s.configure("TButton", background="#334155", foreground=FG, padding=(10, 5))
        s.map("TButton", background=[("active", "#475569"), ("disabled", "#2a303b")])
        s.configure("Accent.TButton", background="#0e7490", font=("Segoe UI", 10, "bold"))
        s.map("Accent.TButton", background=[("active", "#0891b2")])
        s.configure("New.TButton", background="#15803d", font=("Segoe UI", 11, "bold"))
        s.map("New.TButton", background=[("active", "#16a34a")])
        s.configure("Red.TButton", background="#9b2c2c", font=("Segoe UI", 10, "bold"))
        s.map("Red.TButton", background=[("active", "#b83232")])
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

    # ---------------------------------------------------------------- layout
    def build_ui(self):
        r = self.root
        bar = ttk.Frame(r)
        bar.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Label(bar, text="Map:").pack(side="left")
        self.map_v = tk.StringVar()
        self.map_cb = ttk.Combobox(bar, textvariable=self.map_v, values=E.list_maps(), state="readonly", width=22)
        self.map_cb.pack(side="left", padx=(4, 8))
        self.map_cb.bind("<<ComboboxSelected>>", lambda e: self.open_map(self.map_v.get()))
        ttk.Button(bar, text="+ New Easter egg", style="New.TButton", command=self.new_ee).pack(side="left")
        ttk.Button(bar, text="Port BO3 Harvest", command=lambda: self.port("harvest")).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="Port Blackwing Director", command=lambda: self.port("director")).pack(side="left", padx=(6, 0))
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(bar, text="Save", command=self.save).pack(side="left")
        ttk.Button(bar, text="1. Check", command=self.check).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="2. Put it in the game", style="Accent.TButton", command=self.write).pack(side="left", padx=(6, 0))
        # 12-01 Target: BO7 (as always) / BO3 = Put it in the game exports the open Easter egg as a BO3 script to staging
        ttk.Label(bar, text="Target:").pack(side="left", padx=(8, 2))
        self.target = tk.StringVar(value=GT.initial_target("ee_maker"))
        ttk.Combobox(bar, textvariable=self.target, values=GT.labels_for("ee_maker"), state="readonly", width=7).pack(side="left")
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Label(bar, text="start at step").pack(side="left")
        self.start_v = tk.StringVar(value="1")
        ttk.Spinbox(bar, from_=1, to=999, textvariable=self.start_v, width=4).pack(side="left", padx=4)
        ttk.Button(bar, text="Test in BO7", style="New.TButton", command=self.test).pack(side="left")
        ttk.Button(bar, text="Test switch OFF", style="Red.TButton", command=self.test_off).pack(side="left", padx=(6, 0))
        self.sw_lbl = ttk.Label(bar, text="", style="Dim.TLabel")
        self.sw_lbl.pack(side="left", padx=10)
        self.st_lbl = ttk.Label(r, text="", style="Dim.TLabel")
        self.st_lbl.pack(fill="x", padx=12)

        main = ttk.Frame(r)
        main.pack(fill="both", expand=True, padx=10, pady=8)
        left = ttk.Frame(main, width=360)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        ttk.Label(left, text="Steps (in play order)", style="Head.TLabel").pack(anchor="w")
        tf = ttk.Frame(left)
        tf.pack(fill="both", expand=True, pady=4)
        self.tree = ttk.Treeview(tf, columns=("trig",), show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="#  Step")
        self.tree.heading("trig", text="Trigger")
        self.tree.column("#0", width=250)
        self.tree.column("trig", width=80)
        vsb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_tree)
        self.tree.tag_configure("bad", foreground=BAD)
        self.tree.tag_configure("warn", foreground=WARN)
        bb = ttk.Frame(left)
        bb.pack(fill="x")
        for t, c in (("+ Step", self.add_step), ("Copy", self.dup_step), ("Delete", self.del_step), ("Up", lambda: self.move(-1)),
                     ("Down", lambda: self.move(1))):
            ttk.Button(bb, text=t, command=c, width=7).pack(side="left", padx=(0, 4), pady=4)

        self.nb = ttk.Notebook(main)
        self.nb.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.tab_step, self.tab_map, self.tab_boss, self.tab_songs, self.tab_ee, self.tab_log = (ttk.Frame(self.nb) for _ in range(6))
        for t, n in ((self.tab_step, "Step"), (self.tab_map, "Map (top-down)"), (self.tab_boss, "Boss fight"),
                     (self.tab_songs, "Songs"), (self.tab_ee, "Easter egg"), (self.tab_log, "Checks / log")):
            self.nb.add(t, text=n)
        self.build_step_tab()
        self.build_map_tab()
        self.build_boss_tab()
        self.build_songs_tab()
        self.build_ee_tab()
        self.build_log_tab()
        r.protocol("WM_DELETE_WINDOW", self.on_close)
        self.paint_switch()

    def row(self, parent, r, label, widget, hint=""):
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w", padx=(10, 6), pady=3)
        widget.grid(row=r, column=1, sticky="we", pady=3)
        if hint:
            ttk.Label(parent, text=hint, style="Dim.TLabel", wraplength=420, justify="left").grid(row=r, column=2, sticky="w", padx=8)

    def build_step_tab(self):
        f = self.tab_step
        f.columnconfigure(1, weight=1)
        self.sv = {k: tk.StringVar() for k in ("id", "name", "hint", "trigger", "x", "y", "z", "radius", "count", "seconds",
                                               "item", "needs", "colour", "rk", "rv", "next", "song")}
        self.sv["marker"] = tk.BooleanVar(value=True)
        ttk.Label(f, text="Step", style="Head.TLabel").grid(row=0, column=0, columnspan=3, sticky="w", padx=10, pady=(8, 4))
        self.row(f, 1, "Id", ttk.Entry(f, textvariable=self.sv["id"]), "short name for 'next' (letters, digits, _)")
        self.row(f, 2, "Name", ttk.Entry(f, textvariable=self.sv["name"]), "big title shown when the step starts")
        self.row(f, 3, "Hint text", ttk.Entry(f, textvariable=self.sv["hint"]), "what to do (shown under the title)")
        cb = ttk.Combobox(f, textvariable=self.sv["trigger"], values=list(E.TRIGGERS), state="readonly")
        self.row(f, 4, "Trigger", cb)
        self.trig_help = ttk.Label(f, text="", style="Dim.TLabel", wraplength=420, justify="left")
        self.trig_help.grid(row=4, column=2, sticky="w", padx=8)
        pf = ttk.Frame(f)
        for k in ("x", "y", "z"):
            ttk.Label(pf, text=k).pack(side="left")
            ttk.Entry(pf, textvariable=self.sv[k], width=10).pack(side="left", padx=(2, 8))
        self.row(f, 5, "Position", pf, "or click on the Map tab (offsets from the anchor in 'anchor' mode)")
        self.row(f, 6, "Radius", ttk.Entry(f, textvariable=self.sv["radius"]), "how close (units; kill/survive: 0 = anywhere)")
        self.row(f, 7, "Count", ttk.Entry(f, textvariable=self.sv["count"]), "kills / hits / round number (-N = N more rounds)")
        self.row(f, 8, "Seconds", ttk.Entry(f, textvariable=self.sv["seconds"]), "hold time / survive time / auto delay")
        self.row(f, 9, "Item given", ttk.Entry(f, textvariable=self.sv["item"]), "optional: the item this step gives")
        self.row(f, 10, "Needs item", ttk.Entry(f, textvariable=self.sv["needs"]), "optional: checked against earlier steps")
        self.row(f, 11, "Marker colour", ttk.Combobox(f, textvariable=self.sv["colour"], values=E.COLOURS, state="readonly"))
        self.row(f, 12, "Show marker", ttk.Checkbutton(f, variable=self.sv["marker"]))
        rf = ttk.Frame(f)
        ttk.Combobox(rf, textvariable=self.sv["rk"], values=list(E.REWARDS), state="readonly", width=10).pack(side="left")
        ttk.Entry(rf, textvariable=self.sv["rv"], width=30).pack(side="left", padx=6)
        self.row(f, 13, "Reward", rf, "points: amount | powerup: " + ", ".join(E.POWERUPS) + " | perk | text: the message")
        self.next_cb = ttk.Combobox(f, textvariable=self.sv["next"])
        self.row(f, 14, "Next step", self.next_cb, "empty = the step below; 'end' = finish the Easter egg here")
        self.song_cb = ttk.Combobox(f, textvariable=self.sv["song"])
        self.row(f, 15, "Song", self.song_cb, "trigger 'song' only: the song (Songs tab) this step waits for; empty = every song")
        self.src_lbl = ttk.Label(f, text="", style="Dim.TLabel", wraplength=900, justify="left")
        self.src_lbl.grid(row=16, column=0, columnspan=3, sticky="w", padx=10, pady=(10, 0))
        for v in self.sv.values():
            v.trace_add("write", lambda *a: self.form_changed())

    def build_map_tab(self):
        f = self.tab_map
        top = ttk.Frame(f)
        top.pack(fill="x", padx=8, pady=6)
        self.place_v = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="Click places", variable=self.place_v).pack(side="left")
        self.place_boss_v = tk.BooleanVar(value=False)      # kept for older code paths: mode 'boss arena' sets it
        self.mode_v = tk.StringVar(value=self.PLACE_MODES[0])
        mcb = ttk.Combobox(top, textvariable=self.mode_v, values=self.PLACE_MODES, state="readonly", width=30)
        mcb.pack(side="left", padx=6)
        mcb.bind("<<ComboboxSelected>>", lambda e: self.place_boss_v.set(self.mode_v.get() == "the boss arena"))
        ttk.Button(top, text="Fit view", command=self.fit_view).pack(side="left", padx=8)
        self.map_info = ttk.Label(top, text="", style="Dim.TLabel")
        self.map_info.pack(side="left", padx=8)
        self.cv = tk.Canvas(f, bg="#0d0f14", highlightthickness=0)
        self.cv.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.cv.bind("<Configure>", lambda e: self.draw_map())
        self.cv.bind("<Button-1>", self.map_click)
        self.cv.bind("<ButtonPress-3>", self.pan_start)
        self.cv.bind("<B3-Motion>", self.pan_move)
        self.cv.bind("<MouseWheel>", self.zoom)
        self.cv.bind("<Motion>", self.map_motion)
        ttk.Label(f, text="Left click: select / place.  Right drag: move the view.  Wheel: zoom.  Grey squares = BO7 navmesh "
                          "(geo probe grid), lighter = higher.  Numbers = step order.  Purple S1.. = song items.  Grey X "
                          "with a ring = the map's OWN quest spot (occupied: keep ours outside the ring).",
                  style="Dim.TLabel").pack(anchor="w", padx=10, pady=(0, 6))

    def build_boss_tab(self):
        f = self.tab_boss
        f.columnconfigure(1, weight=1)
        self.bv = {k: tk.StringVar() for k in ("name", "ai", "fb", "hp", "hpp", "x", "y", "z", "r", "scale", "rk", "rv", "st", "et")}
        self.bv["lock"] = tk.BooleanVar(value=True)
        self.bv["on"] = tk.BooleanVar(value=False)
        ttk.Label(f, text="Boss fight", style="Head.TLabel").grid(row=0, column=0, sticky="w", padx=10, pady=(8, 4))
        ttk.Checkbutton(f, text="This Easter egg has a boss fight (a step with the 'boss' trigger starts it)",
                        variable=self.bv["on"]).grid(row=0, column=1, columnspan=2, sticky="w")
        self.row(f, 1, "Name", ttk.Entry(f, textvariable=self.bv["name"]))
        self.ai_cb = ttk.Combobox(f, textvariable=self.bv["ai"], values=[t for t in E.ai_types() if E.is_boss_type(t)])
        self.row(f, 2, "BO7 AI type", self.ai_cb, "BO7's own boss / special AI (it must be loaded on that map)")
        self.row(f, 3, "Fallback types", ttk.Entry(f, textvariable=self.bv["fb"]), "comma list, tried when the first is not loaded")
        self.row(f, 4, "Health", ttk.Entry(f, textvariable=self.bv["hp"]), "for 1 player")
        self.row(f, 5, "+ health per player", ttk.Entry(f, textvariable=self.bv["hpp"]), "added for each extra player")
        pf = ttk.Frame(f)
        for k in ("x", "y", "z"):
            ttk.Label(pf, text=k).pack(side="left")
            ttk.Entry(pf, textvariable=self.bv[k], width=10).pack(side="left", padx=(2, 8))
        self.row(f, 6, "Arena centre", pf, "or tick 'boss arena' on the Map tab and click")
        self.row(f, 7, "Arena radius", ttk.Entry(f, textvariable=self.bv["r"]))
        self.row(f, 8, "Lockdown", ttk.Checkbutton(f, variable=self.bv["lock"]),
                 "players who leave the circle are put back inside (BO7 has no new walls)")
        self.row(f, 9, "Size", ttk.Entry(f, textvariable=self.bv["scale"]), "1 = normal")
        rf = ttk.Frame(f)
        ttk.Combobox(rf, textvariable=self.bv["rk"], values=list(E.REWARDS), state="readonly", width=10).pack(side="left")
        ttk.Entry(rf, textvariable=self.bv["rv"], width=30).pack(side="left", padx=6)
        self.row(f, 10, "Reward", rf)
        self.row(f, 11, "Start text", ttk.Entry(f, textvariable=self.bv["st"]))
        self.row(f, 12, "End text", ttk.Entry(f, textvariable=self.bv["et"]))
        ttk.Label(f, text="Phases (from full health down)", style="Head.TLabel").grid(row=13, column=0, columnspan=3, sticky="w", padx=10, pady=(12, 2))
        pf2 = ttk.Frame(f)
        pf2.grid(row=14, column=0, columnspan=3, sticky="nsew", padx=10)
        f.rowconfigure(14, weight=1)
        cols = ("pct", "name", "ability", "value", "every", "adds", "n", "text")
        self.ph = ttk.Treeview(pf2, columns=cols, show="headings", height=6)
        for c, t, w in zip(cols, ("health %", "name", "ability", "value", "every s", "adds type", "adds", "text"),
                           (70, 160, 90, 60, 60, 240, 50, 300)):
            self.ph.heading(c, text=t)
            self.ph.column(c, width=w)
        self.ph.pack(side="left", fill="both", expand=True)
        self.ph.bind("<Double-1>", lambda e: self.edit_phase())
        pb = ttk.Frame(f)
        pb.grid(row=15, column=0, columnspan=3, sticky="w", padx=10, pady=4)
        ttk.Button(pb, text="+ Phase", command=self.add_phase).pack(side="left")
        ttk.Button(pb, text="Edit", command=self.edit_phase).pack(side="left", padx=4)
        ttk.Button(pb, text="Delete", command=self.del_phase).pack(side="left")
        ttk.Label(pb, text="  abilities: " + "; ".join("%s = %s" % kv for kv in E.ABILITIES.items()),
                  style="Dim.TLabel", wraplength=900).pack(side="left", padx=8)
        for v in self.bv.values():
            v.trace_add("write", lambda *a: self.boss_changed())

    # ---------------------------------------------------------------- 12-01 songs (BO3-style song Easter eggs)
    def build_songs_tab(self):
        f = self.tab_songs
        f.columnconfigure(1, weight=1)
        self.gcur, self.icur = None, None
        top = ttk.Frame(f)
        top.grid(row=0, column=0, columnspan=3, sticky="we", padx=10, pady=(8, 2))
        ttk.Label(top, text="Song Easter eggs", style="Head.TLabel").pack(side="left")
        self.song_list = ttk.Combobox(top, state="readonly", width=24)
        self.song_list.pack(side="left", padx=10)
        self.song_list.bind("<<ComboboxSelected>>", lambda e: self.pick_song(self.song_list.current()))
        ttk.Button(top, text="+ Song", style="New.TButton", command=self.add_song).pack(side="left")
        ttk.Button(top, text="Delete song", command=self.del_song).pack(side="left", padx=6)
        ttk.Label(f, text="Runs from the match start beside the steps (and beside the map's own quest): find every item -> "
                          "the song plays. Place items on the Map tab (mode 'a new item of the selected song').",
                  style="Dim.TLabel", wraplength=1000).grid(row=1, column=0, columnspan=3, sticky="w", padx=10)
        self.gv = {k: tk.StringVar() for k in ("id", "name", "activate", "hold", "radius", "reset", "cool", "alias", "music",
                                               "fb", "dn", "rk", "rv", "tf", "td", "credit", "audio", "bo3_alias", "bo3_fb")}
        for k in ("ordered", "repeat", "hide"):
            self.gv[k] = tk.BooleanVar(value=False)
        r = 2
        self.row(f, r, "Id", ttk.Entry(f, textvariable=self.gv["id"]), "a 'song' step names this")
        self.row(f, r + 1, "Name", ttk.Entry(f, textvariable=self.gv["name"]))
        self.row(f, r + 2, "Activate by", ttk.Combobox(f, textvariable=self.gv["activate"], values=list(E.SONG_ACTIVATE),
                                                       state="readonly"), "; ".join("%s: %s" % kv for kv in E.SONG_ACTIVATE.items()))
        hf = ttk.Frame(f)
        ttk.Label(hf, text="hold s").pack(side="left")
        ttk.Entry(hf, textvariable=self.gv["hold"], width=6).pack(side="left", padx=(2, 10))
        ttk.Label(hf, text="radius").pack(side="left")
        ttk.Entry(hf, textvariable=self.gv["radius"], width=6).pack(side="left", padx=2)
        self.row(f, r + 3, "Hold / radius", hf, "use: seconds to hold (0 = a press); radius 0 = default (use 60, shoot 30)")
        of = ttk.Frame(f)
        ttk.Checkbutton(of, text="in order", variable=self.gv["ordered"]).pack(side="left")
        ttk.Label(of, text="  reset").pack(side="left")
        ttk.Combobox(of, textvariable=self.gv["reset"], values=list(E.SONG_RESET), state="readonly", width=12).pack(side="left", padx=4)
        ttk.Checkbutton(of, text="repeatable", variable=self.gv["repeat"]).pack(side="left", padx=(10, 0))
        ttk.Label(of, text=" cooldown s").pack(side="left")
        ttk.Entry(of, textvariable=self.gv["cool"], width=6).pack(side="left", padx=2)
        ttk.Checkbutton(of, text="hide found items", variable=self.gv["hide"]).pack(side="left", padx=(10, 0))
        self.row(f, r + 4, "Rules", of, "; ".join("%s: %s" % kv for kv in E.SONG_RESET.items()))
        self.alias_cb = ttk.Combobox(f, textvariable=self.gv["alias"])
        self.row(f, r + 5, "Song (BO7 alias)", self.alias_cb, "an existing BO7 music alias (costs no sound budget)")
        mf = ttk.Frame(f)
        ttk.Combobox(mf, textvariable=self.gv["music"], values=list(E.SONG_MUSIC), state="readonly", width=5).pack(side="left")
        ttk.Label(mf, text="  credit").pack(side="left")
        ttk.Entry(mf, textvariable=self.gv["credit"], width=40).pack(side="left", padx=4)
        self.row(f, r + 6, "Music", mf, "off = no song (items + reward only); credit = 'Now playing: ...'")
        self.fb_cb = ttk.Combobox(f, textvariable=self.gv["fb"], values=[a for a, _m, _w in E.BO7_FEEDBACK_ALIASES])
        self.row(f, r + 7, "Per-item sound", self.fb_cb, "played to everyone when an item is found")
        self.row(f, r + 8, "Done stinger", ttk.Combobox(f, textvariable=self.gv["dn"], values=[""] + [a for a, _m, _w in E.BO7_FEEDBACK_ALIASES]),
                 "optional sound before the song")
        af = ttk.Frame(f)
        ttk.Entry(af, textvariable=self.gv["audio"], width=50).pack(side="left")
        ttk.Button(af, text="Check budget", command=self.check_song_audio).pack(side="left", padx=6)
        self.row(f, r + 9, "Own audio (.ogg)", af, "optional replacement: checked against tools\\sound_budget.py (nearly full)")
        bf = ttk.Frame(f)
        ttk.Entry(bf, textvariable=self.gv["bo3_alias"], width=26).pack(side="left")
        ttk.Label(bf, text="chime").pack(side="left", padx=(8, 2))
        ttk.Entry(bf, textvariable=self.gv["bo3_fb"], width=26).pack(side="left")
        self.row(f, r + 10, "BO3 song / chime", bf, "Target BO3 (owner's aliases: zmb_outbreak_song / zmb_outbreak_log_chime)")
        rf = ttk.Frame(f)
        ttk.Combobox(rf, textvariable=self.gv["rk"], values=list(E.REWARDS), state="readonly", width=10).pack(side="left")
        ttk.Entry(rf, textvariable=self.gv["rv"], width=20).pack(side="left", padx=6)
        self.row(f, r + 11, "Reward (first play)", rf)
        tf = ttk.Frame(f)
        ttk.Entry(tf, textvariable=self.gv["tf"], width=20).pack(side="left")
        ttk.Label(tf, text="  done text").pack(side="left")
        ttk.Entry(tf, textvariable=self.gv["td"], width=50).pack(side="left", padx=4)
        self.row(f, r + 12, "Found text", tf, "'<found text> 2 of 3'")
        ttk.Label(f, text="Items (in order when 'in order' is on)", style="Head.TLabel").grid(row=r + 13, column=0, columnspan=3,
                                                                                             sticky="w", padx=10, pady=(10, 2))
        itf = ttk.Frame(f)
        itf.grid(row=r + 14, column=0, columnspan=3, sticky="nsew", padx=10)
        f.rowconfigure(r + 14, weight=1)
        cols = ("n", "pos", "yaw", "model", "fx", "bo3")
        self.items_tv = ttk.Treeview(itf, columns=cols, show="headings", height=5, selectmode="browse")
        for c, h, w in zip(cols, ("#", "position", "yaw", "BO7 model (empty = effect only)", "fx", "BO3 model (empty = radio on crate)"),
                           (30, 200, 50, 300, 70, 250)):
            self.items_tv.heading(c, text=h)
            self.items_tv.column(c, width=w)
        self.items_tv.pack(side="left", fill="both", expand=True)
        self.items_tv.bind("<<TreeviewSelect>>", self.on_item)
        ib = ttk.Frame(f)
        ib.grid(row=r + 15, column=0, columnspan=3, sticky="w", padx=10, pady=4)
        self.iv = {k: tk.StringVar() for k in ("model", "fx", "yaw", "bo3")}
        ttk.Label(ib, text="model").pack(side="left")
        self.model_cb = ttk.Combobox(ib, textvariable=self.iv["model"], width=34)
        self.model_cb.pack(side="left", padx=3)
        ttk.Label(ib, text="fx").pack(side="left")
        ttk.Combobox(ib, textvariable=self.iv["fx"], values=list(E.SONG_FX), state="readonly", width=8).pack(side="left", padx=3)
        ttk.Label(ib, text="yaw").pack(side="left")
        ttk.Entry(ib, textvariable=self.iv["yaw"], width=5).pack(side="left", padx=3)
        ttk.Label(ib, text="BO3 model").pack(side="left")
        ttk.Entry(ib, textvariable=self.iv["bo3"], width=22).pack(side="left", padx=3)
        ttk.Button(ib, text="Apply to item", command=self.apply_item).pack(side="left", padx=4)
        ttk.Button(ib, text="+ Item", command=self.add_item).pack(side="left", padx=4)
        ttk.Button(ib, text="Delete item", command=self.del_item).pack(side="left")
        for k, v in self.gv.items():
            v.trace_add("write", lambda *a: self.song_changed())

    def _song(self):
        sg = E.songs_of(self.d) if self.d else []
        return sg[self.gcur] if (self.gcur is not None and 0 <= self.gcur < len(sg)) else None

    def fill_songs(self):
        if not self.d:
            return
        sg = E.songs_of(self.d)
        self.song_list.config(values=["%d  %s" % (i + 1, g.get("id")) for i, g in enumerate(sg) if isinstance(g, dict)])
        m = self.d["map"]
        self.alias_cb.config(values=["%s" % a for a, _w, _t in E.song_aliases(m)])
        self.model_cb.config(values=[""] + [n for n, _s in E.song_props(m)])
        g = self._song()
        self.lock = True
        if g is not None:
            self.song_list.current(self.gcur)
            rw = g.get("reward") or {}
            for k, v in {"id": g.get("id", ""), "name": g.get("name", ""), "activate": g.get("activate", "use"),
                         "hold": nice(g.get("hold_s", 0)), "radius": nice(g.get("radius", 0)), "reset": g.get("reset", "none"),
                         "cool": nice(g.get("cooldown_s", 120)), "alias": g.get("alias", ""), "music": g.get("music", "on"),
                         "fb": g.get("feedback_alias", ""), "dn": g.get("done_alias", ""), "rk": rw.get("kind", "none"),
                         "rv": str(rw.get("value", "")), "tf": g.get("found_text", ""), "td": g.get("done_text", ""),
                         "credit": g.get("credit", ""), "audio": g.get("audio_file", ""),
                         "bo3_alias": g.get("bo3_alias", ""), "bo3_fb": g.get("bo3_feedback_alias", "")}.items():
                self.gv[k].set(v)
            for k, key in (("ordered", "ordered"), ("repeat", "repeat"), ("hide", "hide_found")):
                self.gv[k].set(bool(g.get(key, k == "hide")))
        else:
            self.song_list.set("")
            for k, v in self.gv.items():
                v.set(False if k in ("ordered", "repeat", "hide") else "")
        self.lock = False
        self.fill_items()

    def fill_items(self):
        self.items_tv.delete(*self.items_tv.get_children())
        g = self._song()
        for i, it in enumerate((g or {}).get("items") or []):
            p = it.get("pos") or [0, 0, 0]
            self.items_tv.insert("", "end", iid=str(i), values=(i + 1, "%s %s %s" % tuple(nice(c) for c in p[:3]),
                                                                nice(it.get("yaw", 0)), it.get("model", ""),
                                                                it.get("fx", "glow"), it.get("bo3_model", "")))
        if g and self.icur is not None and self.icur < len(g.get("items") or []):
            self.lock = True
            self.items_tv.selection_set(str(self.icur))
            self.lock = False

    def pick_song(self, i):
        self.gcur = i if i >= 0 else None
        self.icur = None
        self.fill_songs()
        self.draw_map()

    def on_item(self, e=None):
        if self.lock:
            return
        sel = self.items_tv.selection()
        g = self._song()
        if not sel or not g:
            return
        self.icur = int(sel[0])
        it = g["items"][self.icur]
        self.iv["model"].set(it.get("model", ""))
        self.iv["fx"].set(it.get("fx", "glow"))
        self.iv["yaw"].set(nice(it.get("yaw", 0)))
        self.iv["bo3"].set(it.get("bo3_model", ""))
        self.draw_map()

    def song_changed(self):
        if self.lock or not self.d:
            return
        g = self._song()
        if g is None:
            return
        v = {k: x.get() for k, x in self.gv.items()}
        g.update(id=v["id"].strip(), name=v["name"], activate=v["activate"] or "use", hold_s=fnum(v["hold"]),
                 radius=fnum(v["radius"]), ordered=bool(v["ordered"]), reset=v["reset"] or "none", repeat=bool(v["repeat"]),
                 cooldown_s=fnum(v["cool"], 120), hide_found=bool(v["hide"]), alias=v["alias"].strip(),
                 music=v["music"] or "on", feedback_alias=v["fb"].strip(), done_alias=v["dn"].strip(),
                 reward={"kind": v["rk"] or "none", "value": v["rv"]}, found_text=v["tf"], done_text=v["td"],
                 credit=v["credit"], audio_file=v["audio"].strip(), bo3_alias=v["bo3_alias"].strip(),
                 bo3_feedback_alias=v["bo3_fb"].strip())
        self.dirty = True
        self.root.title(APP + " - " + self.d["map"] + " *")

    def add_song(self):
        if not self.d:
            return
        sg = self.d.setdefault("songs", [])
        used = {g.get("id") for g in sg if isinstance(g, dict)}
        n = len(sg) + 1
        while "song%d" % n in used:
            n += 1
        cx, cy = self.view["cx"], self.view["cy"]
        g = E.new_song(n, self.d["map"], E.local_from_world(self.d, cx, cy, 0.0))
        g["id"] = "song%d" % n
        sg.append(g)
        self.gcur, self.icur = len(sg) - 1, None
        self.dirty = True
        self.fill_songs()
        self.refresh_tree()
        self.draw_map()
        self.status("song %s added with 3 items around the view centre: move them on the Map tab" % g["id"])

    def del_song(self):
        g = self._song()
        if g is None or not messagebox.askyesno(APP, "Delete song %s?" % g.get("id")):
            return
        del self.d["songs"][self.gcur]
        if not self.d["songs"]:
            del self.d["songs"]
        self.gcur = 0 if E.songs_of(self.d) else None
        self.icur = None
        self.dirty = True
        self.fill_songs()
        self.refresh_tree()
        self.draw_map()

    def add_item(self, pos=None):
        g = self._song()
        if g is None:
            messagebox.showinfo(APP, "Make or pick a song first (Songs tab).")
            return
        its = g.setdefault("items", [])
        if pos is None:
            pos = list(its[-1]["pos"]) if its else E.local_from_world(self.d, self.view["cx"], self.view["cy"], 0.0)
            pos = [pos[0] + 150.0, pos[1], pos[2]]
        it = E.new_song_item(pos)
        if its:
            it.update(model=its[-1].get("model", ""), fx=its[-1].get("fx", "glow"), bo3_model=its[-1].get("bo3_model", ""))
        its.append(it)
        self.icur = len(its) - 1
        self.dirty = True
        self.fill_items()
        self.draw_map()

    def del_item(self):
        g = self._song()
        if g is None or self.icur is None or self.icur >= len(g.get("items") or []):
            return
        del g["items"][self.icur]
        self.icur = None
        self.dirty = True
        self.fill_items()
        self.draw_map()

    def apply_item(self):
        g = self._song()
        if g is None or self.icur is None or self.icur >= len(g.get("items") or []):
            messagebox.showinfo(APP, "Pick an item in the list first.")
            return
        it = g["items"][self.icur]
        it.update(model=self.iv["model"].get().strip(), fx=self.iv["fx"].get() or "glow", yaw=fnum(self.iv["yaw"].get()),
                  bo3_model=self.iv["bo3"].get().strip())
        how = E.model_on_map(it["model"], self.d["map"])
        self.dirty = True
        self.fill_items()
        self.status("item %d: model %s (%s)" % (self.icur + 1, it["model"] or "none - effect only",
                                                 {"zone": "loaded with this map", "known": "spawnable on every Zombies map",
                                                  "forge": "only in a Forge pool: may not show", "unknown": "not in the Asset Hub index",
                                                  "": "-"}.get(how, how)))

    def check_song_audio(self):
        g = self._song()
        if g is None or not g.get("audio_file"):
            messagebox.showinfo(APP, "Type the path of an .ogg first.")
            return
        lv, txt = E._budget_note(g["audio_file"])
        self.say(("warn  " if lv == "warn" else "ERROR ") + txt)
        messagebox.showinfo(APP, txt)

    def build_ee_tab(self):
        f = self.tab_ee
        f.columnconfigure(1, weight=1)
        self.ev = {k: tk.StringVar() for k in ("id", "name", "title", "mode", "ax", "ay", "az", "yaw", "follow", "st", "et", "rk", "rv")}
        ttk.Label(f, text="Easter egg", style="Head.TLabel").grid(row=0, column=0, sticky="w", padx=10, pady=(8, 4))
        self.row(f, 1, "Id", ttk.Entry(f, textvariable=self.ev["id"]))
        self.row(f, 2, "Name", ttk.Entry(f, textvariable=self.ev["name"]))
        self.row(f, 3, "Map title", ttk.Entry(f, textvariable=self.ev["title"]), "just for us (the BO7 map key is the file name)")
        self.row(f, 4, "Positions are", ttk.Combobox(f, textvariable=self.ev["mode"], values=list(E.FRAMES), state="readonly"),
                 "; ".join("%s: %s" % kv for kv in E.FRAMES.items()))
        af = ttk.Frame(f)
        for k in ("ax", "ay", "az"):
            ttk.Entry(af, textvariable=self.ev[k], width=10).pack(side="left", padx=(0, 6))
        ttk.Label(af, text="yaw").pack(side="left")
        ttk.Entry(af, textvariable=self.ev["yaw"], width=6).pack(side="left", padx=4)
        self.row(f, 5, "Anchor (BO7 world)", af, "anchor mode: where the layout's 0 0 0 lands, and its turn")
        self.row(f, 6, "Anchor follows", ttk.Combobox(f, textvariable=self.ev["follow"], values=list(E.FOLLOWS), state="readonly"),
                 "; ".join("%s: %s" % kv for kv in E.FOLLOWS.items()))
        self.row(f, 7, "Start text", ttk.Entry(f, textvariable=self.ev["st"]))
        self.row(f, 8, "End text", ttk.Entry(f, textvariable=self.ev["et"]))
        rf = ttk.Frame(f)
        ttk.Combobox(rf, textvariable=self.ev["rk"], values=list(E.REWARDS), state="readonly", width=10).pack(side="left")
        ttk.Entry(rf, textvariable=self.ev["rv"], width=30).pack(side="left", padx=6)
        self.row(f, 9, "Final reward", rf)
        # 12-01 any map: beside the map's own Easter egg
        ttk.Label(f, text="Beside the map's own Easter egg", style="Head.TLabel").grid(row=10, column=0, columnspan=3,
                                                                                    sticky="w", padx=10, pady=(12, 2))
        self.kind_lbl = ttk.Label(f, text="", style="Dim.TLabel")
        self.kind_lbl.grid(row=11, column=0, columnspan=3, sticky="w", padx=10)
        self.cv_ = {"stock": tk.BooleanVar(value=False), "start": tk.StringVar(value="now"), "round": tk.StringVar(value="0"),
                    "flag": tk.StringVar(value="")}
        self.row(f, 12, "Map has its own EE", ttk.Checkbutton(f, variable=self.cv_["stock"]),
                 "on: our markers should be red, checks warn about overlaps with the map's own quest spots")
        self.row(f, 13, "Our steps start", ttk.Combobox(f, textvariable=self.cv_["start"], values=list(E.START_MODES),
                                                       state="readonly"), "; ".join("%s: %s" % kv for kv in E.START_MODES.items()))
        self.row(f, 14, "Start round", ttk.Entry(f, textvariable=self.cv_["round"]), "round mode / after_stock fallback (0 = none)")
        self.row(f, 15, "Stock flag (BO3)", ttk.Entry(f, textvariable=self.cv_["flag"]),
                 "BO3 export: the map's own level flag that means its Easter egg is done (BO7: dvar bw_ee_stock_done 1)")
        self.ee_src = ttk.Label(f, text="", style="Dim.TLabel", wraplength=1000, justify="left")
        self.ee_src.grid(row=16, column=0, columnspan=3, sticky="w", padx=10, pady=10)
        for v in list(self.ev.values()) + list(self.cv_.values()):
            v.trace_add("write", lambda *a: self.ee_changed())

    def build_log_tab(self):
        self.log = tk.Text(self.tab_log, bg="#0d0f14", fg=FG, font=("Consolas", 10), wrap="word", bd=0)
        sb = ttk.Scrollbar(self.tab_log, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True, padx=6, pady=6)
        self.log.tag_configure("bad", foreground=BAD)
        self.log.tag_configure("warn", foreground=WARN)
        self.log.tag_configure("good", foreground=GOOD)

    # ---------------------------------------------------------------- helpers
    def status(self, t):
        self.st_lbl.config(text=t)

    def say(self, t):
        tag = "bad" if t.startswith(("ERROR", "FAIL", "NOT ")) else "warn" if t.startswith("warn") else \
            "good" if t.startswith(("OK", "DONE", "written")) else ""
        self.log.insert("end", t + "\n", tag)
        self.log.see("end")

    def pump(self):
        try:
            if not self.root.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            while True:
                fn, args = self.q.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        try:
            if self.root.winfo_exists():
                self.pump_after = self.root.after(100, self.pump)
        except tk.TclError:
            self.pump_after = None

    def _cancel_pump(self, event=None):
        if event is not None and event.widget is not self.root:
            return
        if self.pump_after is not None:
            try:
                self.root.after_cancel(self.pump_after)
            except tk.TclError:
                pass
            self.pump_after = None

    def bg(self, work, done):
        if self.busy:
            messagebox.showinfo(APP, "Please wait - something is still running.")
            return
        self.busy = True

        def run():
            try:
                res = work()
            except Exception as e:  # noqa: BLE001
                res = e
            self.q.put((self._done, (done, res)))
        threading.Thread(target=run, daemon=True).start()

    def _done(self, done, res):
        self.busy = False
        done(res)

    def paint_switch(self):
        v = ee_switch.read_store()
        if v is None:
            self.sw_lbl.config(text="test switch: OFF", foreground=DIM)
        else:
            self.sw_lbl.config(text="test switch: ON (%s, step %s)" % (v.get("map") or "map's own", v.get("start")), foreground=WARN)

    # ---------------------------------------------------------------- open / save
    def open_map(self, m):
        if self.dirty and self.d and not messagebox.askyesno(APP, "Unsaved changes in %s. Drop them?" % self.d["map"]):
            self.map_v.set(self.d["map"])
            return
        try:
            self.d = E.load(m)
        except (OSError, ValueError) as e:
            messagebox.showerror(APP, "Cannot read %s: %s" % (m, e))
            return
        self.dirty = False
        self.grids = E.nav_grids(m)
        self.cells = E.nav_cells(self.grids)
        self.cur = 0 if self.d["steps"] else None
        self.fill_ee()
        self.fill_boss()
        self.gcur, self.icur = (0 if E.songs_of(self.d) else None), None
        self.fill_songs()
        self.refresh_tree()
        self.fill_step()
        self.fit_view()
        self.status("%s: %d steps, boss %s, navmesh cells %d%s" % (m, len(self.d["steps"]), (self.d.get("boss") or {}).get("name", "none"),
                                                                     len(self.cells), "" if self.cells else " (no geo probe grid for this map)"))

    def save(self, quiet=False):
        if not self.d:
            return False
        p = E.save(self.d)
        self.dirty = False
        if not quiet:
            self.status("saved " + p)
        self.root.title(APP + " - " + self.d["map"])
        return True

    def new_ee(self):
        m = simpledialog.askstring(APP, "Map name - ANY map (12-01): BO7 level.script (zm_sat_firefly, zm_sat_ruby, "
                                        "zm_sat_scarab ...), a BO3 map (zm_giant, zm_zod ... use Target BO3) or a custom "
                                        "/ our map key. On a map with its own Easter egg ours runs beside it "
                                        "(red markers).",
                                   parent=self.root)
        if not m:
            return
        m = m.strip().lower()
        if m in E.list_maps():
            messagebox.showinfo(APP, "%s already has an Easter egg: opening it." % m)
        else:
            E.save(E.new_ee_any(m))
        self.map_cb.config(values=E.list_maps())
        self.map_v.set(m)
        self.dirty = False
        self.open_map(m)

    def port(self, which):
        target = "zm_sat_firefly" if which == "harvest" else "zm_sat_ruby"
        if target in E.list_maps() and not messagebox.askyesno(APP, "Remake data\\ee\\%s.json from the BO3 files?\n"
                                                                   "Your edits to it are replaced." % target):
            return
        try:
            d = E.port_harvest() if which == "harvest" else E.port_director()
        except (OSError, ValueError) as e:
            messagebox.showerror(APP, "Cannot port %s: source files not found on this PC.\n%s" % (which, e))
            return
        self.dirty = False
        self.map_cb.config(values=E.list_maps())
        self.map_v.set(d["map"])
        self.open_map(d["map"])
        self.say("ported %s: %d steps + boss %s (read only from the BO3 project)" % (d["map"], len(d["steps"]), d["boss"]["name"]))

    # ---------------------------------------------------------------- step list
    def refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        if not self.d:
            return
        pr = E.problems(self.d, self.grids)
        for i, s in enumerate(self.d["steps"]):
            tag = ()
            key = "(%s)" % s["id"]
            if any(lv == "error" and key in t for lv, t in pr):
                tag = ("bad",)
            elif any(key in t for lv, t in pr):
                tag = ("warn",)
            self.tree.insert("", "end", iid=str(i), text="%2d  %s" % (i + 1, s["name"][:40]), values=(s["trigger"],), tags=tag)
        if self.cur is not None and self.cur < len(self.d["steps"]):
            self.lock = True
            self.tree.selection_set(str(self.cur))
            self.tree.see(str(self.cur))
            self.lock = False
        self.next_cb.config(values=[""] + [s["id"] for s in self.d["steps"]] + ["end"])
        self.song_cb.config(values=[""] + [g.get("id") for g in E.songs_of(self.d) if isinstance(g, dict)])

    def on_tree(self, e=None):
        if self.lock:
            return
        sel = self.tree.selection()
        if sel:
            self.cur = int(sel[0])
            self.fill_step()
            self.draw_map()

    def add_step(self):
        if not self.d:
            return
        s = E.new_step(len(self.d["steps"]) + 1)
        ids = {x["id"] for x in self.d["steps"]}
        n = len(self.d["steps"]) + 1
        while s["id"] in ids:
            n += 1
            s["id"] = "s%02d" % n
        if self.cur is not None:
            s["pos"] = list(self.d["steps"][self.cur]["pos"])
        at = (self.cur + 1) if self.cur is not None else len(self.d["steps"])
        self.d["steps"].insert(at, s)
        self.cur = at
        self.changed()

    def dup_step(self):
        if self.cur is None:
            return
        s = copy.deepcopy(self.d["steps"][self.cur])
        s["id"] = s["id"] + "_copy"
        self.d["steps"].insert(self.cur + 1, s)
        self.cur += 1
        self.changed()

    def del_step(self):
        if self.cur is None or not messagebox.askyesno(APP, "Delete step %d?" % (self.cur + 1)):
            return
        del self.d["steps"][self.cur]
        self.cur = min(self.cur, len(self.d["steps"]) - 1) if self.d["steps"] else None
        self.changed()

    def move(self, dv):
        if self.cur is None:
            return
        j = self.cur + dv
        if 0 <= j < len(self.d["steps"]):
            st = self.d["steps"]
            st[self.cur], st[j] = st[j], st[self.cur]
            self.cur = j
            self.changed()

    def changed(self):
        self.dirty = True
        self.root.title(APP + " - " + self.d["map"] + " *")
        self.refresh_tree()
        self.fill_step()
        self.draw_map()

    # ---------------------------------------------------------------- step form
    def fill_step(self):
        self.lock = True
        s = self.d["steps"][self.cur] if (self.d and self.cur is not None and self.cur < len(self.d["steps"])) else None
        if s:
            vals = {"id": s["id"], "name": s["name"], "hint": s.get("hint", ""), "trigger": s["trigger"],
                    "x": nice(s["pos"][0]), "y": nice(s["pos"][1]), "z": nice(s["pos"][2]), "radius": nice(s.get("radius", 0)),
                    "count": str(s.get("count", 1)), "seconds": nice(s.get("seconds", 0)), "item": s.get("item", ""),
                    "needs": s.get("needs", ""), "colour": s.get("colour", "yellow"), "rk": s["reward"].get("kind", "none"),
                    "rv": str(s["reward"].get("value", "")), "next": s.get("next", ""), "song": s.get("song", "")}
            for k, v in vals.items():
                self.sv[k].set(v)
            self.sv["marker"].set(bool(s.get("marker", True)))
            self.trig_help.config(text=E.TRIGGERS.get(s["trigger"], ""))
            self.src_lbl.config(text="Source: " + str(s.get("source", "made in the EE Maker")))
        else:
            for k, v in self.sv.items():
                v.set(True if k == "marker" else "")
        self.lock = False

    def form_changed(self):
        if self.lock or not self.d or self.cur is None:
            return
        s = self.d["steps"][self.cur]
        v = {k: x.get() for k, x in self.sv.items()}
        s.update(id=v["id"].strip(), name=v["name"], hint=v["hint"], trigger=v["trigger"] or "interact",
                 pos=[fnum(v["x"]), fnum(v["y"]), fnum(v["z"])], radius=fnum(v["radius"]),
                 count=int(fnum(v["count"], 1)), seconds=fnum(v["seconds"]), item=v["item"], needs=v["needs"],
                 colour=v["colour"] or "yellow", next=v["next"].strip(), marker=bool(v["marker"]),
                 reward={"kind": v["rk"] or "none", "value": v["rv"]})
        if v["song"].strip() or "song" in s:
            s["song"] = v["song"].strip()
        self.trig_help.config(text=E.TRIGGERS.get(s["trigger"], ""))
        self.dirty = True
        self.root.title(APP + " - " + self.d["map"] + " *")
        it = str(self.cur)
        if self.tree.exists(it):
            self.tree.item(it, text="%2d  %s" % (self.cur + 1, s["name"][:40]), values=(s["trigger"],))
        self.draw_map()

    # ---------------------------------------------------------------- EE + boss forms
    def fill_ee(self):
        self.lock = True
        d, fr = self.d, self.d["frame"]
        a = fr.get("anchor", [0, 0, 0])
        for k, v in {"id": d["id"], "name": d["name"], "title": d.get("map_title", ""), "mode": fr.get("mode", "world"),
                     "ax": nice(a[0]), "ay": nice(a[1]), "az": nice(a[2]), "yaw": nice(fr.get("yaw", 0)),
                     "follow": fr.get("follow", "-"), "st": d.get("start_text", ""), "et": d.get("end_text", ""),
                     "rk": d["reward"].get("kind", "none"), "rv": str(d["reward"].get("value", ""))}.items():
            self.ev[k].set(v)
        src = d.get("source") or {}
        self.ee_src.config(text=("Source: %s  |  %s" % (src.get("bo3", "made in the EE Maker"), fr.get("note", ""))).strip(" |"))
        co = E.coexist_of(d)
        self.cv_["stock"].set(bool(co.get("stock_ee")))
        self.cv_["start"].set(co.get("start", "now"))
        self.cv_["round"].set(str(co.get("start_round") or 0))
        self.cv_["flag"].set(co.get("stock_flag") or "")
        self.kind_lbl.config(text="%s: %s; known own-quest spots: %d" % (d["map"], E.map_kind(d["map"]),
                                                                        len(E.stock_spots(d["map"]))))
        self.lock = False

    def ee_changed(self):
        if self.lock or not self.d:
            return
        v = {k: x.get() for k, x in self.ev.items()}
        self.d.update(id=v["id"].strip(), name=v["name"], map_title=v["title"], start_text=v["st"], end_text=v["et"],
                      reward={"kind": v["rk"] or "none", "value": v["rv"]})
        self.d["frame"].update(mode=v["mode"] or "world", anchor=[fnum(v["ax"]), fnum(v["ay"]), fnum(v["az"])],
                               yaw=fnum(v["yaw"]), follow=v["follow"] or "-")
        co = {"stock_ee": bool(self.cv_["stock"].get()), "start": self.cv_["start"].get() or "now",
              "start_round": int(fnum(self.cv_["round"].get())), "stock_flag": self.cv_["flag"].get().strip()}
        if "coexist" in self.d or co != {k: E.coexist_of(self.d).get(k) for k in co}:
            self.d["coexist"] = co
        self.dirty = True
        self.draw_map()

    def fill_boss(self):
        self.lock = True
        b = self.d.get("boss")
        self.bv["on"].set(bool(b))
        b = b or E.new_boss()
        p = b["arena"]["pos"]
        for k, v in {"name": b["name"], "ai": b["ai_type"], "fb": ", ".join(b.get("fallbacks") or []),
                     "hp": str(b["health_base"]), "hpp": str(b.get("health_per_player", 0)), "x": nice(p[0]), "y": nice(p[1]),
                     "z": nice(p[2]), "r": nice(b["arena"].get("radius", 0)), "scale": nice(b.get("scale", 1)),
                     "rk": b["reward"].get("kind", "none"), "rv": str(b["reward"].get("value", "")),
                     "st": b.get("start_text", ""), "et": b.get("end_text", "")}.items():
            self.bv[k].set(v)
        self.bv["lock"].set(bool(b.get("lockdown", True)))
        self._boss_cache = b
        self.fill_phases()
        self.lock = False

    def fill_phases(self):
        self.ph.delete(*self.ph.get_children())
        b = self.d.get("boss") or self._boss_cache
        for i, p in enumerate(b.get("phases") or []):
            self.ph.insert("", "end", iid=str(i), values=(nice(p["health_pct"]), p.get("name", ""), p.get("ability", "none"),
                                                          nice(p.get("value", 0)), nice(p.get("every_s", 10)),
                                                          p.get("adds_type", ""), p.get("adds_count", 0), p.get("text", "")))

    def boss_changed(self):
        if self.lock or not self.d:
            return
        if not self.bv["on"].get():
            if self.d.get("boss"):
                self._boss_cache = self.d["boss"]
            self.d["boss"] = None
            self.dirty = True
            self.draw_map()
            return
        b = self.d.get("boss") or self._boss_cache
        v = {k: x.get() for k, x in self.bv.items()}
        b.update(name=v["name"], ai_type=v["ai"].strip(), fallbacks=[t.strip() for t in v["fb"].split(",") if t.strip()],
                 health_base=int(fnum(v["hp"], 100)), health_per_player=int(fnum(v["hpp"])), lockdown=bool(v["lock"]),
                 scale=fnum(v["scale"], 1), reward={"kind": v["rk"] or "none", "value": v["rv"]}, start_text=v["st"],
                 end_text=v["et"])
        b["arena"] = {"pos": [fnum(v["x"]), fnum(v["y"]), fnum(v["z"])], "radius": fnum(v["r"])}
        self.d["boss"] = b
        self.dirty = True
        self.draw_map()

    def phase_dialog(self, p):
        w = tk.Toplevel(self.root)
        w.title("Boss phase")
        w.configure(bg=BG)
        w.transient(self.root)
        f = ttk.Frame(w)
        f.pack(padx=12, pady=12)
        vs = {k: tk.StringVar(value=str(p.get(k, ""))) for k in ("health_pct", "name", "ability", "value", "every_s", "adds_type", "adds_count", "text")}
        rows = (("health_pct", "Starts at health %", None), ("name", "Name", None), ("ability", "Ability", list(E.ABILITIES)),
                ("value", "Ability value", None), ("every_s", "Every (seconds)", None),
                ("adds_type", "Adds AI type", E.ai_types()), ("adds_count", "Adds each time", None), ("text", "Text", None))
        for i, (k, lab, opts) in enumerate(rows):
            ttk.Label(f, text=lab).grid(row=i, column=0, sticky="w", pady=3)
            wdg = ttk.Combobox(f, textvariable=vs[k], values=opts, width=50) if opts else ttk.Entry(f, textvariable=vs[k], width=52)
            wdg.grid(row=i, column=1, sticky="we", pady=3)
        res = {}

        def ok():
            res.update(health_pct=fnum(vs["health_pct"].get(), 50), name=vs["name"].get(), ability=vs["ability"].get() or "none",
                       value=fnum(vs["value"].get()), every_s=fnum(vs["every_s"].get(), 10), adds_type=vs["adds_type"].get().strip(),
                       adds_count=int(fnum(vs["adds_count"].get())), text=vs["text"].get())
            w.destroy()
        ttk.Button(f, text="OK", style="Accent.TButton", command=ok).grid(row=len(rows), column=1, sticky="e", pady=8)
        w.grab_set()
        self.root.wait_window(w)
        return res or None

    def _boss(self):
        if not self.d.get("boss"):
            self.bv["on"].set(True)
        return self.d["boss"]

    def add_phase(self):
        b = self._boss()
        last = b["phases"][-1]["health_pct"] if b.get("phases") else 100
        p = self.phase_dialog({"health_pct": max(1, int(last) - 33) if b.get("phases") else 100, "name": "Phase %d" % (len(b["phases"]) + 1),
                               "ability": "shockwave", "value": 40, "every_s": 12, "adds_type": "sat_spawner_zombie_base_zm",
                               "adds_count": 3, "text": ""})
        if p:
            b["phases"].append(p)
            b["phases"].sort(key=lambda x: -float(x["health_pct"]))
            self.dirty = True
            self.fill_phases()

    def edit_phase(self):
        sel = self.ph.selection()
        if not sel:
            return
        b = self._boss()
        i = int(sel[0])
        p = self.phase_dialog(b["phases"][i])
        if p:
            b["phases"][i] = p
            b["phases"].sort(key=lambda x: -float(x["health_pct"]))
            self.dirty = True
            self.fill_phases()

    def del_phase(self):
        sel = self.ph.selection()
        if sel and self.d.get("boss"):
            del self.d["boss"]["phases"][int(sel[0])]
            self.dirty = True
            self.fill_phases()

    # ---------------------------------------------------------------- map view
    def w2c(self, x, y):
        W, H = self.cv.winfo_width(), self.cv.winfo_height()
        s = self.view["scale"]
        return W / 2 + (x - self.view["cx"]) * s, H / 2 - (y - self.view["cy"]) * s

    def c2w(self, px, py):
        W, H = self.cv.winfo_width(), self.cv.winfo_height()
        s = self.view["scale"]
        return self.view["cx"] + (px - W / 2) / s, self.view["cy"] - (py - H / 2) / s

    def points(self):
        pts = []
        for i, s in enumerate(self.d["steps"] if self.d else []):
            x, y, z = E.world_xy(self.d, s["pos"])
            pts.append((i, x, y, z, s))
        return pts

    def fit_view(self):
        if not self.d:
            return
        gp = [w for _g, _i, w in E.song_world_points(self.d)]
        xs = [p[1] for p in self.points()] + [c[0] for c in self.cells] + [w[0] for w in gp]
        ys = [p[2] for p in self.points()] + [c[1] for c in self.cells] + [w[1] for w in gp]
        if self.d.get("boss"):
            x, y, _z = E.world_xy(self.d, self.d["boss"]["arena"]["pos"])
            xs.append(x)
            ys.append(y)
        if not xs:
            return
        self.root.update_idletasks()
        W, H = max(self.cv.winfo_width(), 200), max(self.cv.winfo_height(), 200)
        self.view["cx"], self.view["cy"] = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        span = max(max(xs) - min(xs), max(ys) - min(ys), 500)
        self.view["scale"] = 0.9 * min(W, H) / span
        self.draw_map()

    def draw_map(self):
        cv = self.cv
        cv.delete("all")
        if not self.d:
            return
        s = self.view["scale"]
        if self.cells:
            zs = [c[2] for c in self.cells]
            z0, z1 = min(zs), max(zs)
            for x, y, z, st in self.cells:
                a, b = self.w2c(x - st / 2, y + st / 2)
                c, d = self.w2c(x + st / 2, y - st / 2)
                if c < 0 or a > cv.winfo_width() or d < 0 or b > cv.winfo_height():
                    continue
                g = int(55 + 90 * ((z - z0) / (z1 - z0) if z1 > z0 else 0.5))
                cv.create_rectangle(a, b, c, d, fill="#%02x%02x%02x" % (g, g, g + 10), outline="")
        fr = self.d["frame"]
        if fr.get("mode") == "anchor":
            ax, ay = self.w2c(fr["anchor"][0], fr["anchor"][1])
            cv.create_line(ax - 10, ay, ax + 10, ay, fill=ACCENT)
            cv.create_line(ax, ay - 10, ax, ay + 10, fill=ACCENT)
            cv.create_text(ax + 12, ay - 10, text="anchor (%s)" % fr.get("follow", "-"), fill=ACCENT, anchor="w", font=("Segoe UI", 8))
        b = self.d.get("boss")
        if b:
            x, y, _z = E.world_xy(self.d, b["arena"]["pos"])
            cx, cy = self.w2c(x, y)
            r = float(b["arena"].get("radius", 0)) * s
            cv.create_oval(cx - r, cy - r, cx + r, cy + r, outline=BAD, width=2, dash=(6, 4))
            cv.create_text(cx, cy - r - 8, text="ARENA: " + b["name"], fill=BAD, font=("Segoe UI", 9, "bold"))
        pts = self.points()
        for k in range(len(pts) - 1):
            a, b2 = self.w2c(pts[k][1], pts[k][2]), self.w2c(pts[k + 1][1], pts[k + 1][2])
            cv.create_line(a[0], a[1], b2[0], b2[1], fill="#3a4252", arrow="last")
        for i, x, y, z, st in pts:
            cx, cy = self.w2c(x, y)
            col = E.COLOUR_HEX.get(st.get("colour"), "#ffc83c")
            rr = float(st.get("radius", 0)) * s
            if rr > 6 and st["trigger"] in ("kill", "survive", "collect", "interact", "shoot"):
                cv.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, outline=col, dash=(2, 3))
            big = i == self.cur
            rad = 11 if big else 8
            cv.create_oval(cx - rad, cy - rad, cx + rad, cy + rad, fill=col if st.get("marker", True) else PANEL,
                           outline="white" if big else "#111", width=3 if big else 1)
            cv.create_text(cx, cy, text=str(i + 1), fill="#000" if st.get("marker", True) else FG, font=("Segoe UI", 8, "bold"))
            if big:
                cv.create_text(cx + 14, cy, text=st["name"], fill=FG, anchor="w", font=("Segoe UI", 9, "bold"))
        # 12-01: the map's own quest spots (occupied) + our song items
        for sp in E.stock_spots(self.d["map"]):
            cx, cy = self.w2c(sp["pos"][0], sp["pos"][1])
            rr = E.OVERLAP_R * s
            cv.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, outline="#6b7280", dash=(3, 3))
            cv.create_line(cx - 7, cy - 7, cx + 7, cy + 7, fill="#d1d5db", width=2)
            cv.create_line(cx - 7, cy + 7, cx + 7, cy - 7, fill="#d1d5db", width=2)
            cv.create_text(cx + 9, cy + 9, text=sp["name"][:28], fill="#9ca3af", anchor="w", font=("Segoe UI", 7))
        for gi, ii, w in E.song_world_points(self.d):
            cx, cy = self.w2c(w[0], w[1])
            sel = gi == self.gcur
            big = sel and ii == self.icur
            rad = 9 if big else 7
            cv.create_rectangle(cx - rad, cy - rad, cx + rad, cy + rad, fill="#b450ff" if sel else "#5b3a7a",
                                outline="white" if big else "#111", width=3 if big else 1)
            cv.create_text(cx, cy, text="%d" % (ii + 1), fill="white", font=("Segoe UI", 7, "bold"))
            if ii == 0:
                g = E.songs_of(self.d)[gi]
                cv.create_text(cx + 12, cy - 10, text="song " + str(g.get("id")), fill="#d8b4fe", anchor="w",
                               font=("Segoe UI", 8, "bold"))

    def map_click(self, e):
        if not self.d:
            return
        mode = self.mode_v.get() if hasattr(self, "mode_v") else self.PLACE_MODES[0]
        if self.place_v.get() and mode in self.PLACE_MODES[2:]:
            self.map_click_any(e, mode)
            return
        for gi, ii, w in E.song_world_points(self.d):     # select a song item
            cx, cy = self.w2c(w[0], w[1])
            if ((cx - e.x) ** 2 + (cy - e.y) ** 2) ** 0.5 < 10:
                self.gcur, self.icur = gi, ii
                self.fill_songs()
                self.draw_map()
                self.status("song %s item %d" % (E.songs_of(self.d)[gi].get("id"), ii + 1))
                return
        best, bd = None, 13
        for i, x, y, z, st in self.points():
            cx, cy = self.w2c(x, y)
            dd = ((cx - e.x) ** 2 + (cy - e.y) ** 2) ** 0.5
            if dd < bd:
                best, bd = i, dd
        if best is not None and not self.place_boss_v.get():
            self.cur = best
            self.refresh_tree()
            self.fill_step()
            self.draw_map()
            return
        wx, wy = self.c2w(e.x, e.y)
        zc = self.nav_z(wx, wy)
        if self.place_boss_v.get():
            b = self._boss()
            z = (zc - (self.d["frame"]["anchor"][2] if self.d["frame"]["mode"] == "anchor" else 0)) if zc is not None else b["arena"]["pos"][2]
            b["arena"]["pos"] = E.local_from_world(self.d, wx, wy, round(z, 1))
            self.fill_boss()
            self.dirty = True
            self.draw_map()
            return
        if self.place_v.get() and self.cur is not None:
            st = self.d["steps"][self.cur]
            z = (zc - (self.d["frame"]["anchor"][2] if self.d["frame"]["mode"] == "anchor" else 0) + 16) if zc is not None else st["pos"][2]
            st["pos"] = E.local_from_world(self.d, wx, wy, round(z, 1))
            self.fill_step()
            self.dirty = True
            self.draw_map()

    def map_click_any(self, e, mode):
        """12-01 modes: add / move a song item, or mark a stock quest spot (occupied)"""
        wx, wy = self.c2w(e.x, e.y)
        zc = self.nav_z(wx, wy)
        za = self.d["frame"]["anchor"][2] if self.d["frame"]["mode"] == "anchor" else 0
        z = round((zc - za + 8) if zc is not None else 0.0, 1)
        if mode == self.PLACE_MODES[4]:
            name = simpledialog.askstring(APP, "Name of the map's own quest spot here (e.g. 'mq radio 1'):", parent=self.root)
            if not name:
                return
            p = E.add_stock_spot(self.d["map"], name.strip(), [wx, wy, zc if zc is not None else 0.0], "EE Maker click")
            self.say("OK  stock quest spot '%s' saved to %s" % (name, p))
            self.draw_map()
            return
        g = self._song()
        if g is None:
            messagebox.showinfo(APP, "Make or pick a song first (Songs tab, '+ Song').")
            return
        pos = E.local_from_world(self.d, wx, wy, z)
        if mode == self.PLACE_MODES[2]:
            self.add_item(pos)
        elif self.icur is not None and self.icur < len(g.get("items") or []):
            g["items"][self.icur]["pos"] = pos
            self.dirty = True
            self.fill_items()
            self.draw_map()
        else:
            messagebox.showinfo(APP, "Pick the item to move (click it, or select it on the Songs tab).")

    def nav_z(self, wx, wy):
        best, bd = None, 1e18
        for x, y, z, st in self.cells:
            dd = (x - wx) ** 2 + (y - wy) ** 2
            if dd < bd and dd <= st * st:
                best, bd = z, dd
        return best

    def map_motion(self, e):
        if not self.d:
            return
        wx, wy = self.c2w(e.x, e.y)
        r = E.nav_test(self.grids, wx, wy) if self.grids else "no navmesh data"
        self.map_info.config(text="world %d %d  |  navmesh: %s" % (wx, wy, r))

    def pan_start(self, e):
        self._pan = (e.x, e.y, self.view["cx"], self.view["cy"])

    def pan_move(self, e):
        x0, y0, cx, cy = self._pan
        s = self.view["scale"]
        self.view["cx"] = cx - (e.x - x0) / s
        self.view["cy"] = cy + (e.y - y0) / s
        self.draw_map()

    def zoom(self, e):
        wx, wy = self.c2w(e.x, e.y)
        f = 1.2 if e.delta > 0 else 1 / 1.2
        self.view["scale"] *= f
        nx, ny = self.c2w(e.x, e.y)
        self.view["cx"] += wx - nx
        self.view["cy"] += wy - ny
        self.draw_map()

    # ---------------------------------------------------------------- check / write / test
    def check(self):
        if not self.d:
            return
        self.save(quiet=True)
        self.nb.select(self.tab_log)
        self.log.delete("1.0", "end")
        pr = E.problems(self.d, self.grids)
        on = sum(1 for s in self.d["steps"] if self.grids and E.nav_test(self.grids, *E.world_xy(self.d, s["pos"])[:2]) in ("on", "near"))
        self.say("== %s: %d steps, boss %s; steps on / next to the navmesh: %d" % (self.d["map"], len(self.d["steps"]),
                                                                              (self.d.get("boss") or {}).get("name", "none"), on))
        for lv, t in pr:
            self.say(("ERROR " if lv == "error" else "warn  ") + t)
        errs = sum(1 for lv, _t in pr if lv == "error")
        self.say("OK  no errors (warnings are only advice)" if not errs else "NOT READY: %d error(s)" % errs)
        self.refresh_tree()
        self.status("check: %d error(s), %d warning(s)" % (errs, len(pr) - errs))

    def write(self, then=None):
        if not self.d:
            return
        if then is None and self.target.get() == "BO3":
            self.write_bo3()
            return
        if then is None and GT.is_other(self.target.get()):
            self.save(quiet=True)
            GT.gui_export(self.root, "ee_maker", self.target.get(), log=self.say, app=APP)
            return
        self.save(quiet=True)
        self.nb.select(self.tab_log)
        self.log.delete("1.0", "end")
        self.say("Writing every Easter egg in data\\ee (checks + compile first)...")
        lines = []

        def work():
            return E.write_to_mod(log=lines.append)

        def done(res):
            for ln in lines:
                self.say(ln)
            if isinstance(res, Exception):
                self.say("FAIL  " + repr(res))
                res = False
            self.status("Put it in the game: " + ("done" if res else "NOT written (see Checks / log)"))
            if res and then:
                then()
        self.bg(work, done)

    def write_bo3(self):
        """Target BO3: tools\\ee_bo3_export.py -> D:\\zm_bo7_staging\\bo3_export\\ee\\<map>\\ (T7 GSC, zone line,
        README with the step points). Nothing in the BO7 mod or any BO3 map / mod is touched."""
        import contextlib
        import io
        import ee_bo3_export as X3
        self.save(quiet=True)
        self.nb.select(self.tab_log)
        self.log.delete("1.0", "end")
        d = copy.deepcopy(self.d)
        self.say("BO3 target: exporting %s as a Black Ops III script (checks + acts bo3 compile)..." % d["map"])
        buf = io.StringIO()

        def work():
            with contextlib.redirect_stdout(buf):
                return X3.export_ee(d, None, E.path_of(d["map"]))

        def done(res):
            for ln in buf.getvalue().splitlines():
                if not ln.startswith("RESULT "):
                    self.say(ln)
            if isinstance(res, Exception):
                self.say("FAIL  " + repr(res))
                res = 1
            out = X3.RESULT.get("out", "")
            self.say(("DONE  BO3 Easter egg written to %s (install steps in README.md)" % out) if res == 0 else
                     "NOT written cleanly - see the lines above")
            self.status("BO3 export: " + ("done -> " + out if res == 0 else "problems (see log)"))
        self.bg(work, done)

    def test(self):
        if not self.d:
            return
        start = int(fnum(self.start_v.get(), 1))
        m = self.d["map"]

        def after():
            ee_switch.turn_on(m, start, True)
            self.paint_switch()
            self.say("OK  test switch ON: %s from step %d with debug markers" % (m, start))
            messagebox.showinfo(APP, "Ready to test.\n\nStart BO7 yourself and load a Zombies match on %s.\n"
                                     "The Easter egg starts at step %d with debug markers (grey = next steps).\n"
                                     "Console: bw_ee_skip 1 finishes a step.\n\nTurn the test switch OFF when done "
                                     "(button 'Test switch OFF')." % (m, start))
        self.write(then=after)

    def test_off(self):
        ee_switch.turn_off()
        self.paint_switch()
        self.say("OK  test switch OFF (the next match runs no Easter egg)")

    def on_close(self):
        if self.dirty and self.d:
            a = messagebox.askyesnocancel(APP, "Save the changes to %s?" % self.d["map"])
            if a is None:
                return
            if a:
                self.save(quiet=True)
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
