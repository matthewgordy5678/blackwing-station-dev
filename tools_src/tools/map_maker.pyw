"""Blackwing MAP MAKER - our BO3 maps playable in BO7, edited in a window. main pc helper MAP MAKER, 11-29.
Double-click (or: py -3 map_maker.pyw). Tkinter only. The work is done by tools\\map_maker_core.py, which calls the
proven port tools (bo3_room_to_bo7_geo.py tiler, harvest_pack.py builder + switch); nothing is copied here.

  Open Harvest     loads Harvest Feast (saved project data\\maps\\harvest.json, or fresh from the current pack)
  Canvas           top-down BO3 map over the BO7 host (zm_sat_firefly = Ashes of the Damned): navmesh cells and
                   map brushes from the geo probe. Wheel = zoom, right / middle drag = pan.
  Tools            Select / move (drag; Shift = no snap), Draw wall (drag a line: auto-tiled with the proven
                   unturned BO7 brushes), Add (buy spot, perk, spawn, prop, door), Delete (or the Delete key).
  Live checks      entities per room vs the free budget, doorways blocked, every room reachable, spawns free,
                   host navmesh under the rooms / edited walls.
  Build pack       saves, then harvest_pack.py's builder makes mods\\blackwing_harvest_test (compile + GetZero check).
  Test in BO7      turns the pack's switch on / off (the main session starts the game; this tool never does).
  BO3 assets       every BO3 model of the map with its BO7 stand-in (tools\\bo3_asset_port.py when present), override.
  12-01            Validate tab (problems, click = select), undo + redo, room clipboard (copy a room, paste it into
                   another project as a new draft; budget + id checks), BO7 room tests (Prepare BO7 Test / Import test
                   results / self-test fails from kronos\\geo_port_dbg), last project reopens, faster redraw.
                   Keys: S select, W wall, A add, X delete tool, F fit, Esc cancel, arrows nudge (Shift = 1 unit),
                   Ctrl+Z / Ctrl+Y undo / redo, Ctrl+S save, Ctrl+O open, Ctrl+C / Ctrl+V copy / paste room, F5 checks,
                   F1 key list.
  12-01 r3         Reachability layer (start / behind door X / via pad / unreachable, map_import._room_doors), the
                   unreachable rooms + likely reason in Validate, Fix links... (proposals, never auto-applied), Split
                   over-budget rooms (map_import.fit_rooms on a copy), Nav survey layer (host navmesh coverage +
                   zombie spawns on / off it), spawn_placer on selected rooms, Make it ready (tools\\map_ready.py:
                   validate -> fixes -> dedupe -> spawns -> wall check -> look score -> staging build -> dry-run test).
"""
import copy
import csv
import io
import json
import os
import queue
import re
import subprocess
import sys
import threading
import traceback
import uuid
import tkinter as tk
from contextlib import redirect_stdout
from tkinter import filedialog, messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
sys.path.insert(0, HERE)
import map_asset_names
import map_maker_core as M  # noqa: E402
import map_reach as MR  # noqa: E402  12-01 r3 reachability / link fixes / room split / nav survey overlay

APP = "Blackwing Map Maker"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
VENV_PY = bw_paths.python312()  # blank = use this Python

BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"
CANVAS_BG = "#11151c"

LAYERS = [  # key, label, default on
    ("nav", "BO7 navmesh (host)", True),
    ("brush", "BO7 map brushes (host)", False),
    ("rooms", "Rooms (streaming)", True),
    ("walls", "Walls (BO3 collision boxes)", True),
    ("tiles", "Collision tiles (BO7 brushes)", True),
    ("doors", "Doors + prices", True),
    ("buys", "Buy spots", True),
    ("perks", "Perk machines", True),
    ("zombie_spawns", "Zombie spawns", True),
    ("player_spawns", "Player spawns", True),
    ("props", "Props (visual only)", False),
    ("pads", "Teleport pads (imported levels)", True),
    ("reach", "Reachability: how you get in (r3)", False),
    ("navsurvey", "Nav survey coverage + spawns on/off (r3)", False),
]
EDIT_LAYERS = ("doors", "buys", "perks", "zombie_spawns", "player_spawns", "props", "walls", "rooms")
ADD_KINDS = ["wall-buy", "mystery box", "wunderfizz", "armor wall", "perk machine", "zombie spawn", "player spawn",
             "prop", "door (runs along x)", "door (runs along y)"]


def py_cmd():
    if getattr(sys, "frozen", False):
        # packaged exe: bw_paths turns [this exe, script.py ...] into a run of the copy packed inside the exe
        return [sys.executable, "-I"]
    if os.path.isfile(VENV_PY):
        return [VENV_PY, "-I"]
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        exe = exe[:-5] + ".exe"
    return [exe, "-I"]


def fnum(s, default=None):
    try:
        return float(str(s).strip())
    except (TypeError, ValueError):
        return default


# ===================================================================================================== picker
class Picker(tk.Toplevel):
    """search box + list over map_maker_core.asset_search (Asset Browser API when it exists, else our data)"""

    def __init__(self, app, kind, title, on_pick, start=""):
        super().__init__(app.root)
        self.title(title)
        self.configure(bg=BG)
        self.geometry("620x520")
        self.kind, self.on_pick = kind, on_pick
        self.transient(app.root)
        self.q = tk.StringVar(value=start)
        e = ttk.Entry(self, textvariable=self.q)
        e.pack(fill="x", padx=10, pady=(10, 4))
        ttk.Label(self, text="Type words to filter. Double-click or OK to pick.", style="Dim.TLabel").pack(anchor="w", padx=10)
        self.lb = tk.Listbox(self, bg=PANEL, fg=FG, selectbackground="#0e7490", font=("Consolas", 10), activestyle="none")
        self.lb.pack(fill="both", expand=True, padx=10, pady=6)
        row = ttk.Frame(self)
        row.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(row, text="OK", style="Accent.TButton", command=self.ok).pack(side="right")
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        self.rows = []
        self.q.trace_add("write", lambda *a: self.fill())
        self.lb.bind("<Double-Button-1>", lambda e: self.ok())
        e.bind("<Return>", lambda e: self.ok())
        self.fill()
        e.focus_set()

    def fill(self):
        self.rows = M.asset_search(self.kind, self.q.get())
        self.lb.delete(0, "end")
        for _n, lab in self.rows:
            self.lb.insert("end", lab)
        if self.rows:
            self.lb.selection_set(0)

    def ok(self):
        sel = self.lb.curselection()
        if not sel:
            return
        name = self.rows[sel[0]][0]
        self.destroy()
        self.on_pick(name)


# ===================================================================================================== app
class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.geometry("1500x900")
        root.configure(bg=BG)
        self.proj, self.path, self.dirty = None, None, False
        self.undo = []
        self.redo = []                    # 12-01 redo stack (cleared by every new edit)
        self.marks = []                   # 12-01 failing walls from BO7 tests: (wall id, label, bo7 [x, y] or None)
        self.problems = []                # 12-01 Validate tab rows
        self.clip = M.load_clipboard()    # 12-01 room clipboard (also in data\\maps\\_room_clipboard.json)
        self.paste_mode = False
        self.last_handoff = ""
        self._redraw_job = None
        self._geo_cache = {}
        self._rev = 0                     # r3: bumped by every check run (overlay caches key on it)
        self.ready_win = None
        self.sel = None                   # (layer, id)
        self.scale, self.vx, self.vy = 0.12, -2600.0, 3200.0
        self.plan, self.catfull, self.res = None, None, None
        self.check_job = None
        self.drag = None
        self.q = queue.Queue()
        self.busy = False
        self.source_asset_index = {}
        self.source_asset_names = {}
        self.source_asset_root = ""
        self.port_bundle_path = ""
        self.style()
        self.build_ui()
        self.root.after(100, self.pump)
        saved = M.load_prefs().get("last") or ""      # 12-01: reopen the last project
        if not os.path.isfile(saved):
            saved = os.path.join(M.MAPS_DIR, "harvest.json")
        if os.path.isfile(saved):
            self.root.after(200, lambda: self.open_path(saved))

    # ------------------------------------------------------------------ look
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
        s.configure("Head.TLabel", font=("Segoe UI", 14, "bold"), foreground=ACCENT)
        s.configure("Good.TLabel", foreground=GOOD)
        s.configure("Warn.TLabel", foreground=WARN)
        s.configure("Bad.TLabel", foreground=BAD)
        s.configure("TButton", background="#334155", foreground=FG, padding=(10, 5))
        s.map("TButton", background=[("active", "#475569"), ("disabled", "#2a303b")], foreground=[("disabled", "#6b7487")])
        s.configure("Accent.TButton", background="#0e7490", font=("Segoe UI", 10, "bold"))
        s.map("Accent.TButton", background=[("active", "#0891b2")])
        s.configure("Go.TButton", background="#15803d", font=("Segoe UI", 10, "bold"))
        s.map("Go.TButton", background=[("active", "#16a34a")])
        s.configure("TEntry", fieldbackground=PANEL, foreground=FG, insertcolor=FG)
        s.configure("TCombobox", fieldbackground=PANEL, foreground=FG, arrowcolor=FG)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)])
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.configure("TRadiobutton", background=BG, foreground=FG)
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background="#2a303b", foreground=DIM, padding=(12, 5))
        s.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", FG)])
        s.configure("TLabelframe", background=BG, foreground=FG)
        s.configure("TLabelframe.Label", background=BG, foreground=ACCENT)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24)
        s.map("Treeview", background=[("selected", "#0e7490")])
        s.configure("Treeview.Heading", background="#2a303b", foreground=FG)
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)

    def build_ui(self):
        top = ttk.Frame(self.root)
        top.pack(fill="x", padx=8, pady=6)
        ttk.Label(top, text="MAP MAKER", style="Head.TLabel").pack(side="left", padx=(0, 12))
        ttk.Button(top, text="Open Harvest", style="Accent.TButton", command=self.open_harvest).pack(side="left")
        ttk.Button(top, text="Import map...", style="Go.TButton", command=self.import_map).pack(side="left", padx=4)
        ttk.Button(top, text="From game tool...", command=self.import_from_source).pack(side="left")  # 11-30 import_sources.py
        ttk.Button(top, text="Open...", command=self.open_dialog).pack(side="left", padx=4)
        ttk.Button(top, text="Save", command=self.save).pack(side="left")
        ttk.Button(top, text="Undo", command=self.do_undo).pack(side="left", padx=(4, 0))
        ttk.Button(top, text="Redo", command=self.do_redo).pack(side="left", padx=4)
        ttk.Button(top, text="Map settings", command=self.settings).pack(side="left")
        # Local, read-only map checks. Keep the existing manual BO7 switch separate.
        from pathlib import Path
        local_tools = Path.home() / '.abacusai-bot' / 'session-home'
        if (local_tools / 'bo7-runner-integration' / 'run_barn_test.py').is_file():
            from map_tools_local import add_menu
            add_menu(self, top, ttk, bw_paths.kronos, local_tools)
        self.b_test = ttk.Button(top, text="Test in BO7: ?", command=self.toggle_test)
        self.b_test.pack(side="right")
        ttk.Button(top, text="Build pack", style="Go.TButton", command=self.build_pack).pack(side="right", padx=4)
        ttk.Button(top, text="Re-tile all", command=self.retile_all).pack(side="right")
        ttk.Button(top, text="Port preflight", command=self.show_full_map_preflight).pack(side="right", padx=4)
        ttk.Button(top, text="BO7 paths", command=self.show_port_pathways).pack(side="right", padx=4)
        ttk.Button(top, text="3D export", command=self.export_3d).pack(side="right", padx=4)   # 11-30 visual bundle + bw_models
        # 12-01 Test / Build row: one-button BO7 test runner (dry run first), imported-map picker, nav survey mod
        top2 = ttk.Frame(self.root)
        top2.pack(fill="x", padx=8, pady=(0, 6))
        ttk.Button(top2, text="Nav survey mod...", command=self.nav_survey_mod).pack(side="right", padx=4)
        ttk.Button(top2, text="Pick imported map", command=self.pick_imported_map).pack(side="right", padx=4)
        ttk.Button(top2, text="Test in BO7: REAL run...", command=lambda: self.test_runner(real=True)).pack(side="right", padx=4)
        ttk.Button(top2, text="Test in BO7 (one button)", style="Accent.TButton",
                   command=lambda: self.test_runner(real=False)).pack(side="right", padx=4)
        ttk.Label(top2, text="Test / build:", style="Dim.TLabel").pack(side="right", padx=(0, 4))
        self.status = ttk.Label(self.root, text="Open Harvest to start.", style="Dim.TLabel")
        self.status.pack(side="bottom", fill="x", padx=8, pady=(0, 4))

        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True, padx=8)
        left = ttk.Frame(body, width=230)
        left.pack(side="left", fill="y")
        lf = ttk.LabelFrame(left, text="Tool")
        lf.pack(fill="x", pady=(0, 8))
        self.tool = tk.StringVar(value="select")
        for k, t in (("select", "Select / move"), ("wall", "Draw wall"), ("add", "Add"), ("delete", "Delete")):
            ttk.Radiobutton(lf, text=t, value=k, variable=self.tool).pack(anchor="w", padx=6)
        self.add_kind = tk.StringVar(value=ADD_KINDS[0])
        ttk.Combobox(lf, textvariable=self.add_kind, values=ADD_KINDS, state="readonly", width=24).pack(padx=6, pady=4)
        self.snap = tk.IntVar(value=8)
        sr = ttk.Frame(lf)
        sr.pack(fill="x", padx=6, pady=(0, 6))
        ttk.Label(sr, text="Snap").pack(side="left")
        ttk.Combobox(sr, textvariable=self.snap, values=[1, 4, 8, 16, 32, 64], width=5).pack(side="left", padx=4)
        lg = ttk.LabelFrame(left, text="Layers")
        lg.pack(fill="x")
        self.lv = {}
        for k, t, on in LAYERS:
            v = tk.BooleanVar(value=on)
            self.lv[k] = v
            ttk.Checkbutton(lg, text=t, variable=v, command=self.redraw).pack(anchor="w", padx=6)
        ttk.Button(left, text="Fit map in view", command=self.fit_view).pack(fill="x", pady=8)
        cb = ttk.LabelFrame(left, text="Room clipboard")
        cb.pack(fill="x", pady=(0, 8))
        cbr = ttk.Frame(cb)
        cbr.pack(fill="x", padx=4, pady=4)
        ttk.Button(cbr, text="Copy room", command=self.copy_room).pack(side="left", fill="x", expand=True)
        ttk.Button(cbr, text="Paste room...", command=self.paste_room_start).pack(side="left", fill="x", expand=True, padx=(4, 0))
        self.clip_lab = ttk.Label(cb, style="Dim.TLabel", wraplength=210, justify="left")
        self.clip_lab.pack(fill="x", padx=4, pady=(0, 4))
        self.show_clip()
        self.legend = ttk.Label(left, style="Dim.TLabel", wraplength=220, justify="left", text=(
            "Grey = BO3 wall box. Green = BO7 collision tile. Orange = door (price). Teal cells = BO7 navmesh. "
            "$ = wall-buy, ? = box, W = Wunderfizz, A = armor wall, P = perk, red x = zombie spawn, blue = player "
            "spawn. Room label = tiles / free entities. Reachability: green start, amber behind door(s), cyan via pad, "
            "red unreachable. Nav survey: blue cells = host navmesh; spawn x green on it, red off, grey unsurveyed."))
        self.legend.pack(fill="x")

        right = ttk.Frame(body, width=420)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        self.nb = ttk.Notebook(right)
        self.nb.pack(fill="both", expand=True)
        self.t_props = ttk.Frame(self.nb)
        self.t_checks = ttk.Frame(self.nb)
        self.t_assets = ttk.Frame(self.nb)
        self.t_log = ttk.Frame(self.nb)
        self.nb.add(self.t_props, text="Selected")
        self.nb.add(self.t_checks, text="Checks")
        self.t_valid = ttk.Frame(self.nb)
        self.nb.add(self.t_valid, text="Validate")
        self.nb.add(self.t_assets, text="BO3 assets")
        self.nb.add(self.t_log, text="Log")
        self.checks = tk.Text(self.t_checks, bg=PANEL, fg=FG, wrap="word", font=("Segoe UI", 10), relief="flat",
                              height=10)    # r3: small, so the tool boxes below keep their room
        self.checks.pack(fill="both", expand=True, padx=4, pady=4)
        for lv, col in (("ok", GOOD), ("warn", WARN), ("bad", BAD), ("info", DIM)):
            self.checks.tag_configure(lv, foreground=col)
        self.b_full_check = ttk.Button(self.t_checks, text="Full check on the exact BO3 navmesh", command=self.full_check)
        self.b_full_check.pack(fill="x", padx=4, pady=4)
        self.full_check_note = ttk.Label(self.t_checks, style="Dim.TLabel", wraplength=380, justify="left")
        self.full_check_note.pack(fill="x", padx=8, pady=(0, 6))
        ng = ttk.LabelFrame(self.t_checks, text="Map tools (12-01)")
        ng.pack(fill="x", padx=4, pady=(0, 6))
        for i, (t, fn) in enumerate((("Wall Piece Check", self.wall_piece_check), ("Look score", self.look_score),
                                     ("Look score (all maps)", self.look_score_all), ("3D side-by-side...", self.look_3d),
                                     ("Nav fit (dry run)", self.nav_fit), ("Auto zombie spawns", self.auto_spawns),
                                     ("Publish safety scan...", self.publish_scan))):
            ttk.Button(ng, text=t, command=fn).grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        ng.columnconfigure(0, weight=1)
        ng.columnconfigure(1, weight=1)
        r3 = ttk.LabelFrame(self.t_checks, text="Routes, budget, spawns (12-01 r3)")
        r3.pack(fill="x", padx=4, pady=(0, 6))
        for i, (t, fn) in enumerate((("Fix links...", self.fix_links), ("Split over-budget rooms", self.split_rooms),
                                     ("Spawns: selected rooms...", self.spawns_selected),
                                     ("Show reach + nav layers", self.show_r3_layers))):
            ttk.Button(r3, text=t, command=fn).grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        ttk.Button(r3, text="MAKE IT READY (checklist, never installs)", style="Go.TButton",
                   command=self.make_ready).grid(row=2, column=0, columnspan=2, sticky="ew", padx=2, pady=2)
        r3.columnconfigure(0, weight=1)
        r3.columnconfigure(1, weight=1)
        rt = ttk.LabelFrame(self.t_checks, text="BO7 room tests (12-01)")
        rt.pack(fill="x", padx=4, pady=(0, 6))
        for i, (t, fn) in enumerate((("Prepare BO7 Test...", self.prepare_bo7_room_test),
                                     ("Import test results...", self.import_bo7_room_test),
                                     ("Self-test fails (dbg)...", self.selftest_marks),
                                     ("Clear wall marks", self.clear_marks))):
            ttk.Button(rt, text=t, command=fn).grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        rt.columnconfigure(0, weight=1)
        rt.columnconfigure(1, weight=1)
        ttk.Button(self.t_checks, text="Save preflight report...", command=self.save_preflight_report).pack(fill="x", padx=4, pady=(0, 4))
        ttk.Button(self.t_checks, text="Export portable handoff bundle...", command=self.export_handoff_bundle).pack(
            fill="x", padx=4, pady=(0, 4))
        ttk.Button(self.t_checks, text="Export Validated Handoff...", command=self.export_validated_handoff).pack(
            fill="x", padx=4, pady=(0, 4))
        ttk.Button(self.t_checks, text="Prepare Hina BO3 FastFile manifest...",
                   command=self.prepare_hina_input_manifest).pack(fill="x", padx=4, pady=(0, 4))
        ttk.Button(self.t_checks, text="Build BO3 → MW2019 → BO7 route handoff...",
                   command=self.open_hina_route_converter).pack(fill="x", padx=4, pady=(0, 4))
        ttk.Button(self.t_checks, text="Inspect map package...", command=self.inspect_map_package).pack(
            fill="x", padx=4, pady=(0, 4))
        ttk.Button(self.t_checks, text="Check 3D model bundle...", command=self.check_model_bundle).pack(
            fill="x", padx=4, pady=(0, 4))
        ttk.Button(self.t_checks, text="Write BO7 mesh-stream prototype...",
                   command=self.write_mesh_stream_prototype).pack(fill="x", padx=4, pady=(0, 4))
        self.log = tk.Text(self.t_log, bg=PANEL, fg=FG, wrap="none", font=("Consolas", 9), relief="flat")
        self.log.pack(fill="both", expand=True, padx=4, pady=4)
        self.build_assets_tab()
        self.build_validate_tab()

        self.cv = tk.Canvas(body, bg=CANVAS_BG, highlightthickness=0)
        self.cv.pack(side="left", fill="both", expand=True, padx=6)
        self.cv.bind("<ButtonPress-1>", self.on_press)
        self.cv.bind("<B1-Motion>", self.on_motion)
        self.cv.bind("<ButtonRelease-1>", self.on_release)
        for b in ("2", "3"):
            self.cv.bind("<ButtonPress-%s>" % b, self.pan_start)
            self.cv.bind("<B%s-Motion>" % b, self.pan_move)
        self.cv.bind("<MouseWheel>", self.on_wheel)
        self.cv.bind("<Motion>", self.on_hover)
        self.cv.bind("<Configure>", lambda e: self.redraw_soon())
        for b in ("2", "3"):
            self.cv.bind("<ButtonRelease-%s>" % b, lambda e: self.redraw_soon())
        self.root.bind("<Delete>", lambda e: None if self.typing(e) else self.delete_sel())
        self.bind_keys()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.refresh_test_button()

    def build_assets_tab(self):
        f = self.t_assets
        self.asset_src = ttk.Label(f, style="Dim.TLabel", wraplength=400, justify="left")
        self.asset_src.pack(fill="x", padx=4, pady=4)
        cols = ("n", "path", "bo7", "score", "ov")
        self.at = ttk.Treeview(f, columns=cols, show="tree headings", height=20)
        self.at.heading("#0", text="BO3 model")
        self.at.column("#0", width=150)
        for c, t, w in (("n", "#", 28), ("path", "path", 70), ("bo7", "BO7 stand-in", 130), ("score", "score", 46),
                        ("ov", "override", 90)):
            self.at.heading(c, text=t)
            self.at.column(c, width=w, stretch=(c == "bo7"))
        self.at.pack(fill="both", expand=True, padx=4)
        self.at.bind("<Double-Button-1>", lambda e: self.asset_override())
        self.at.bind("<<TreeviewSelect>>", lambda e: self.asset_info())
        self.asset_why = ttk.Label(f, style="Dim.TLabel", wraplength=400, justify="left")
        self.asset_why.pack(fill="x", padx=4, pady=2)
        row = ttk.Frame(f)
        row.pack(fill="x", padx=4, pady=4)
        ttk.Button(row, text="Override pick...", command=self.asset_override).pack(side="left")
        ttk.Button(row, text="Clear override", command=self.asset_clear).pack(side="left", padx=4)
        ttk.Button(row, text="Show on map", command=self.asset_show).pack(side="left")
        scan_row = ttk.Frame(f)
        scan_row.pack(fill="x", padx=4, pady=(0, 3))
        ttk.Button(scan_row, text="Scan source asset folder...", command=self.scan_source_asset_folder).pack(fill="x")
        ttk.Button(scan_row, text="Scan source folder with hash name tables...",
                   command=lambda: self.scan_source_asset_folder(with_names=True)).pack(fill="x", pady=(3, 0))
        report_row = ttk.Frame(f)
        report_row.pack(fill="x", padx=4, pady=(0, 4))
        ttk.Button(report_row, text="Export asset dependency CSV...", command=self.export_asset_dependencies).pack(fill="x")
        ttk.Button(f, text="Convert matched BO3 props to GLB previews...", command=self.export_real_art_previews).pack(
            fill="x", padx=4, pady=(0, 4))
        ttk.Button(f, text="Export directional sprites from model...", command=self.export_sprites).pack(
            fill="x", padx=4, pady=(0, 4))
        ttk.Button(f, text="Render GLB preview with GrayWolf...", command=self.export_graywolf_preview).pack(
            fill="x", padx=4, pady=(0, 4))
        ttk.Button(f, text="Export experimental Ashes fence test...", command=self.export_fence_probe).pack(
            fill="x", padx=4, pady=(0, 4))

        ttk.Button(f, text="Export experimental Ashes fence test by hash...",
                   command=lambda: self.export_fence_probe(by_hash=True)).pack(fill="x", padx=4, pady=(0, 4))

    def export_sprites(self):
        source = filedialog.askopenfilename(parent=self.root, title="Choose a model to render",
                                            filetypes=[("Model", "*.glb *.gltf *.cast")])
        if not source:
            return
        parent = filedialog.askdirectory(parent=self.root, title="Choose where to save the sprite folder")
        if not parent:
            return
        output = os.path.join(parent, os.path.splitext(os.path.basename(source))[0] + "_sprites")
        views = messagebox.askyesnocancel(APP, "Render 16 directions? Choose No for 8.\n\n"
                                        "Requires Blender. This exports transparent PNGs for offline use. "
                                        "Displaying them in the BO7 world is unverified.", parent=self.root)
        if views is None:
            return
        cmd = py_cmd() + [os.path.join(HERE, "sprite_export.py"), source, output,
                          "--views", "16" if views else "8"]
        self.run_cmd(cmd, "Export directional sprites")

    def export_graywolf_preview(self):
        source = filedialog.askopenfilename(parent=self.root, title="Choose a GLB to preview",
                                            filetypes=[("GLB model", "*.glb")])
        if not source:
            return
        exe = bw_paths.graywolf()
        if not os.path.isfile(exe):
            exe = filedialog.askopenfilename(parent=self.root, title="Choose GrayWolf.exe",
                                             filetypes=[("GrayWolf", "GrayWolf.exe")])
        if not exe:
            return
        output = filedialog.asksaveasfilename(parent=self.root, title="Save GrayWolf preview",
                                             initialfile=os.path.splitext(os.path.basename(source))[0] + "_preview.png",
                                             defaultextension=".png", filetypes=[("PNG image", "*.png")])
        if output:
            cmd = py_cmd() + [os.path.join(HERE, "sprite_export.py"), source, output, "--graywolf", exe]
            self.run_cmd(cmd, "Render GrayWolf preview")

    def export_fence_probe(self, *, by_hash=False):
        status = "The hash filename is awaiting an in-game result.\n" if by_hash else ""
        messagebox.showinfo(APP, "The named PNG loaded on Kronos v1.42. The Ashes fence looked unchanged.\n"
                            + status + "\nThis option exports a test ZIP using your PNG.",
                            parent=self.root)
        source = filedialog.askopenfilename(parent=self.root, title="Choose an original PNG",
                                            filetypes=[("PNG image", "*.png")])
        if not source:
            return
        output = filedialog.asksaveasfilename(parent=self.root, title="Save experimental fence test ZIP",
                                             initialfile=("bw_ashes_fence_hash_probe.zip" if by_hash
                                                          else "bw_ashes_fence_probe.zip"),
                                             defaultextension=".zip",
                                             filetypes=[("ZIP archive", "*.zip")])
        if output:
            cmd = py_cmd() + [os.path.join(HERE, "world_texture_probe.py"), source, output]
            if by_hash:
                cmd.append("--by-hash")
            self.run_cmd(cmd, "Export experimental fence test")

    # ------------------------------------------------------------------ worker
    def pump(self):
        try:
            while True:
                fn, args = self.q.get_nowait()
                try:
                    fn(*args)
                except Exception as e:  # noqa: BLE001
                    self.logln("error: %s" % e)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def run_cmd(self, cmd, title, done=None):
        if self.busy:
            messagebox.showinfo(APP, "Please wait - something is still running.")
            return
        self.busy = True
        self.nb.select(self.t_log)
        self.logln("> %s" % title)
        self.set_status(title + " ...")

        def work():
            code, lines = -1, []
            try:
                p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", creationflags=NOWIN)
                for ln in p.stdout:
                    lines.append(ln.rstrip("\n"))
                    self.q.put((self.logln, (ln.rstrip("\n"),)))
                code = p.wait()
            except OSError as e:
                self.q.put((self.logln, ("could not start: %s" % e,)))
            self.q.put((self._done, (title, code, lines, done)))

        threading.Thread(target=work, daemon=True).start()

    def _done(self, title, code, lines, done):
        self.busy = False
        self.set_status("%s: %s" % (title, "done" if code == 0 else "FAILED (exit %s) - see Log" % code))
        if done:
            done(code, lines)

    def logln(self, s):
        self.log.insert("end", s + "\n")
        self.log.see("end")

    def set_status(self, s):
        self.status.configure(text=s)

    # ------------------------------------------------------------------ 12-01 in-process tool runner
    def qlog(self, *a):
        """thread-safe log(...) for the tool modules (they call log(text))."""
        self.q.put((self.logln, (" ".join(str(x) for x in a),)))

    def run_fn(self, title, fn, done=None):
        """fn(log) in a worker thread, its log lines into the Log tab; done(result) back in the window."""
        if self.busy:
            messagebox.showinfo(APP, "Please wait - something is still running.")
            return
        self.busy = True
        self.nb.select(self.t_log)
        self.logln("> %s" % title)
        self.set_status(title + " ...")

        def work():
            res, err = None, None
            try:
                res = fn(self.qlog)
            except (Exception, SystemExit) as e:  # noqa: BLE001  (the tool modules raise SystemExit for user errors)
                err = "%s: %s" % (type(e).__name__, e)
                if not isinstance(e, SystemExit):
                    self.qlog(traceback.format_exc().rstrip())
            self.q.put((self._fn_done, (title, res, err, done)))
        threading.Thread(target=work, daemon=True).start()

    def _fn_done(self, title, res, err, done):
        self.busy = False
        if err:
            self.logln("%s FAILED: %s" % (title, err))
            self.set_status("%s: FAILED - see Log" % title)
            messagebox.showerror(APP, "%s failed:\n%s" % (title, err))
            return
        self.set_status("%s: done" % title)
        if done:
            done(res)

    @staticmethod
    def tool(name):
        import importlib
        return importlib.import_module(name)

    def need_proj(self):
        if not self.proj:
            messagebox.showinfo(APP, "Open a map project first.")
            return None
        return copy.deepcopy(self.proj)

    def need_saved_path(self):
        """tools that read the project file: save first (asks when there are unsaved edits)."""
        if not self.proj:
            messagebox.showinfo(APP, "Open a map project first.")
            return None
        if self.dirty or not self.path or not os.path.isfile(self.path):
            if not messagebox.askyesno(APP, "This tool reads the saved project file. Save the project now?"):
                return None
            self.save()
        return self.path

    def wall_piece_check(self):
        proj = self.need_proj()
        if proj is None:
            return

        def done(r):
            n = len(r.get("warnings", []))
            self.set_status("Wall piece check: %s" % ("OK" if r.get("ok") else "%d warning(s) - see Log" % n))
        self.run_fn("Wall Piece Check", lambda log: self.tool("wall_piece_check").check(proj, log), done)

    def wall_check_before_build(self, proj):
        """non-blocking: the build goes on; warnings land in the Log and the Checks tab."""
        def work():
            try:
                r = self.tool("wall_piece_check").check(proj, lambda *a: self.qlog("[wall check] " + " ".join(map(str, a))))
            except (Exception, SystemExit) as e:  # noqa: BLE001
                self.qlog("[wall check] skipped: %s" % e)
                return
            if not r.get("ok"):
                self.q.put((self._wall_warn, (r.get("warnings", []),)))
        threading.Thread(target=work, daemon=True).start()

    def _wall_warn(self, warnings):
        self.checks.insert("end", "WALL PIECE CHECK (before build): %d warning(s)\n" % len(warnings), "warn")
        for w in warnings[:8]:
            self.checks.insert("end", "!   %s\n" % w, "warn")
        self.checks.insert("end", "\n")

    def look_score(self):
        proj = self.need_proj()
        if proj is None:
            return
        self.run_fn("Look score", lambda log: self.tool("lookalike").score(proj, log),
                    lambda r: self.set_status("Look score %s: %.1f / 100 (rooms lowest first in Log)" % (
                        r.get("map", "?"), float(r.get("score", 0) or 0))))

    def look_score_all(self):
        self.run_fn("Look score (all maps)", lambda log: self.tool("lookalike").score_all(log=log),
                    lambda r: self.set_status("Look score: %d maps scored - see Log" % len(r or [])))

    def look_3d(self):
        proj = self.need_proj()
        if proj is None:
            return
        ids = [r["id"] for r in proj.get("rooms", [])]
        start = self.sel[1] if self.sel and self.sel[0] == "rooms" else (ids[0] if ids else "")
        room = simpledialog.askstring(APP, "Room id for the 3D side-by-side (Blender render, a few minutes):\n\n%s%s" % (
            ", ".join(ids[:40]), " ..." if len(ids) > 40 else ""), initialvalue=start, parent=self.root)
        if not room:
            return
        room = room.strip()

        def done(r):
            png = (r or {}).get("pair") or (r or {}).get("bo3")
            if png and os.path.isfile(png):
                self.logln("  opening %s" % png)
                os.startfile(png)
        self.run_fn("3D side-by-side %s" % room, lambda log: self.tool("lookalike").preview3d(proj, room, log), done)

    def nav_fit(self):
        proj = self.need_proj()
        if proj is None:
            return
        self.run_fn("Nav fit (dry run)", lambda log: self.tool("nav_survey").fit(proj, log))

    def auto_spawns(self):
        path = self.need_saved_path()
        if not path:
            return
        if not messagebox.askyesno(APP, "Add zombie spawns (2 per room, on the host navmesh) and write them to a COPY of "
                                        "this project (<name>_spawns.json)? The open project is not changed."):
            return

        def done(r):
            r = r or {}
            dst = r.get("written")
            self.set_status("Auto zombie spawns: %d added" % len(r.get("added", [])))
            if dst and os.path.isfile(dst) and messagebox.askyesno(
                    APP, "%d zombie spawns added.\nCopy written:\n%s\n\nOpen the copy now?" % (len(r.get("added", [])), dst)):
                if self.confirm_discard():
                    self.open_path(dst)
            elif not dst:
                messagebox.showinfo(APP, "No copy written (no room needed spawns?) - see the Log tab.")
        self.run_fn("Auto zombie spawns", lambda log: self.tool("spawn_placer").place(
            path, per_room=2, dry_run=False, log=log), done)

    def publish_scan(self):
        folder = filedialog.askdirectory(parent=self.root, title="Folder to scan before publishing")
        if not folder:
            return
        ps = self.tool("publish_safety")

        def work(log):
            rep = ps.scan([folder])
            log(ps.format_report(rep))
            return rep

        def done(rep):
            fn = {"PASS": messagebox.showinfo, "BLOCKED": messagebox.showerror}.get(rep["verdict"], messagebox.showwarning)
            fn(APP, "Publish safety scan: %s\n%s\n\nDetails in the Log tab." % (rep["verdict"], folder))
        self.run_fn("Publish safety scan", work, done)

    def test_runner(self, real=False):
        path = self.need_saved_path()
        if not path:
            return
        try:
            tr = self.tool("bo7_test_runner")
            dflt = tr.HOST_ROWS.get(self.proj.get("bo7map"))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "bo7_test_runner could not be loaded:\n%s" % e)
            return
        row = simpledialog.askstring(APP, "Select Match row for %s (blank = %s, the default for this host):" % (
            self.proj.get("bo7_title") or self.proj.get("bo7map"), dflt), parent=self.root)
        if row is None:
            return
        try:
            row = int(row) if row.strip() else None
        except ValueError:
            messagebox.showerror(APP, "The row must be a number.")
            return
        if real and not messagebox.askyesno(APP, "REAL test run: this backs up and installs the pack, STARTS BO7, clicks "
                                                 "into the match, watches it and restores afterwards.\n\nHold Esc for 2 s to "
                                                 "stop it. Close other apps first.\n\nStart the real run now?",
                                            icon="warning"):
            return

        handoff = None
        if self.last_handoff and os.path.isdir(self.last_handoff) and messagebox.askyesno(
                APP, "Also fill the BO7 room test prepared this session?\n\n%s\n\nThe runner writes results.json there; "
                     "use 'Import test results...' afterwards." % self.last_handoff):
            handoff = self.last_handoff

        def work(log):
            plan = tr.make_plan(project=path, row=row, handoff=handoff)
            return tr.run(plan, dry_run=not real, log=log)

        def done(res):
            v = (res or {}).get("verdict", "?")
            self.set_status("Test in BO7 (%s): %s" % ("real" if real else "dry run", v))
            messagebox.showinfo(APP, "Test in BO7 %s: %s\n\nSteps and preflight in the Log tab.%s" % (
                "real run" if real else "DRY RUN", v,
                "" if real else "\nNothing was changed. Use 'Test in BO7: REAL run...' to start the game."))
        self.run_fn("Test in BO7 (%s)" % ("REAL run" if real else "dry run"), work, done)

    def pick_imported_map(self):
        try:
            self.tool("map_pick").open_window(self.root)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Could not open the imported-map picker:\n%s" % e)

    def nav_survey_mod(self):
        proj = self.need_proj()
        if proj is None:
            return
        if not messagebox.askyesno(APP, "Write + compile the nav survey test mod for %s over this map's area (+1024)?\n\n"
                                        "It is written to staging only (not installed, BO7 is not started)." % proj["bo7map"]):
            return

        def done(r):
            r = r or {}
            messagebox.showinfo(APP, "Nav survey mod written:\n%s\n%d x %d cells, %s pass(es), ~%s s in game, compiled: %s\n"
                                "Results will land in %s" % (r.get("mod_dir"), r.get("cols", 0), r.get("rows", 0),
                                                             r.get("passes"), r.get("est_seconds"), r.get("compiled"),
                                                             r.get("store")))
        self.run_fn("Nav survey mod", lambda log: self.tool("nav_survey").build_for_project(proj, log=log), done)

    # ------------------------------------------------------------------ project
    def open_harvest(self):
        saved = os.path.join(M.MAPS_DIR, "harvest.json")
        if not self.confirm_discard():
            return
        if os.path.isfile(saved) and messagebox.askyesno(
                APP, "Open your saved Harvest project?\n\nYes = saved project (data\\maps\\harvest.json)\n"
                     "No = start fresh from the current Harvest pack"):
            self.open_path(saved)
            return
        try:
            proj = M.new_project(M.HARVEST)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Could not read the Harvest pack:\n%s" % e)
            return
        self.set_project(proj, saved)
        self.dirty = True
        self.fit_view()
        self.set_status("Harvest Feast loaded fresh from %s. Save to keep it." % os.path.basename(proj["base_plan"]))

    def open_dialog(self):
        if not self.confirm_discard():
            return
        p = filedialog.askopenfilename(initialdir=M.MAPS_DIR, filetypes=[("Map Maker project", "*.json")])
        if p:
            self.open_path(p)

    def open_path(self, p):
        try:
            proj = M.load_project(p)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Could not open %s:\n%s" % (p, e))
            return
        self.set_project(proj, p)
        self.fit_view()
        self.set_status("Opened %s" % p)

    def set_project(self, proj, path):
        self.proj, self.path, self.undo, self.sel, self.dirty = proj, path, [], None, False
        self.redo, self.marks, self.paste_mode, self._geo_cache = [], [], False, {}
        if path and os.path.isfile(path):
            M.save_prefs(last=os.path.abspath(path))
        # A source-folder scan is map-specific; never carry it across projects into a handoff report.
        self.source_asset_index = {}
        self.source_asset_names = {}
        self.source_asset_root = ""
        self.port_bundle_path = ""
        self.root.title("%s - %s on %s" % (APP, proj["title"], proj.get("bo7_title", proj["bo7map"])))
        imported = proj.get("builder") == "import_pack"
        self.b_full_check.configure(state="disabled" if imported else "normal")
        self.full_check_note.configure(text=(
            "Imported maps use the selected BO7 host map's navmesh. Use the regular Checks summary and in-game self-test; "
            "the exact BO3 navmesh check applies only to Harvest/BO3 projects."
            if imported else "This slower full check uses the exact BO3 navmesh for Harvest/BO3 projects."))
        self.fill_assets()
        self.show_props()
        self.refresh_test_button()
        self.recheck(now=True)

    def save(self):
        if not self.proj:
            return False
        self.path = M.save_project(self.proj, self.path)
        M.save_prefs(last=os.path.abspath(self.path))
        self.dirty = False
        self.set_status("Saved %s" % self.path)
        return True

    def confirm_discard(self):
        if self.proj and self.dirty:
            r = messagebox.askyesnocancel(APP, "Save your changes first?")
            if r is None:
                return False
            if r:
                self.save()
        return True

    def quit(self):
        if self.confirm_discard():
            self.root.destroy()

    def edit(self, note):
        """call BEFORE changing self.proj"""
        self.undo.append(copy.deepcopy(self.proj))
        del self.undo[:-60]
        self.redo = []
        self.dirty = True
        self.proj.setdefault("log", []).append("%s %s" % (M.now(), note))

    def _restore(self, proj, what):
        self.proj = proj
        self.dirty = True
        if self.sel and self.find(*self.sel) is None:
            self.sel = None
        self.show_props()
        self.fill_assets()
        self.recheck(now=True)
        self.set_status("%s (%d more undo, %d redo)" % (what, len(self.undo), len(self.redo)))

    def do_undo(self):
        if not self.proj or not self.undo:
            return
        self.redo.append(copy.deepcopy(self.proj))
        self._restore(self.undo.pop(), "Undone")

    def do_redo(self):
        if not self.proj or not self.redo:
            return
        self.undo.append(copy.deepcopy(self.proj))
        self._restore(self.redo.pop(), "Redone")

    # ------------------------------------------------------------------ checks
    def recheck(self, now=False):
        if self.check_job:
            self.root.after_cancel(self.check_job)
            self.check_job = None
        if now:
            self._recheck()
        else:
            self.check_job = self.root.after(250, self._recheck)

    def _recheck(self):
        self.check_job = None
        if not self.proj:
            return
        self._rev += 1
        try:
            self.plan, self.catfull = M.derive_plan(self.proj)
            self.res = M.run_checks(self.proj, self.plan, self.catfull)
        except Exception as e:  # noqa: BLE001
            self.res = {"lines": [("bad", "check failed: %s" % e)], "room_tiles": {}, "free": 0}
        self.checks.delete("1.0", "end")
        for lv, t in self.res["lines"]:
            self.checks.insert("end", {"ok": "OK  ", "warn": "!   ", "bad": "X   ", "info": "-   "}[lv] + t + "\n\n", lv)
        bad = sum(1 for lv, _t in self.res["lines"] if lv == "bad")
        warn = sum(1 for lv, _t in self.res["lines"] if lv == "warn")
        self.run_validate()
        self.set_status("%s | %d tiles | checks: %d problem(s), %d warning(s) | validate: %d%s" % (
            self.proj["title"], self.res.get("total_tiles", 0), bad, warn, len(self.problems),
            " | unsaved" if self.dirty else ""))
        self.redraw()

    def full_check(self):
        if not self.proj:
            return
        self.set_status("Full navmesh check running (about 10-30 s) ...")
        proj = copy.deepcopy(self.proj)

        def work():
            try:
                nav = M.full_nav_check(proj)
            except Exception as e:  # noqa: BLE001
                nav = {"error": str(e)}
            self.q.put((self._full_done, (nav,)))
        threading.Thread(target=work, daemon=True).start()

    def _full_done(self, nav):
        self.checks.insert("end", "FULL CHECK (exact BO3 navmesh, harvest_pack.nav_check)\n", "info")
        if "error" in nav:
            self.checks.insert("end", "X   %s\n\n" % nav["error"], "bad")
        else:
            un = nav["rooms_unreached_doors_open"]
            zs = nav["zombie_spawns_unreachable_tiles"]
            self.checks.insert("end", "%s   %d of %d BO3 navmesh cells reachable with our tiles (BO3: %d); %d lost "
                               "under tiles, %d free but cut off; rooms unreached: %s; zombie spawns cut off: %d\n\n" % (
                                   "X" if (un or zs or nav["lost_cut_off"]) else "OK", nav["reach_tiles_doors_open"],
                                   nav["nav_cells"], nav["reach_bo3_doors_open"], nav["lost_covered"],
                                   nav["lost_cut_off"], ", ".join(un) or "none", len(zs)),
                               "bad" if (un or zs) else ("warn" if nav["lost_cut_off"] else "ok"))
        self.nb.select(self.t_checks)
        self.set_status("Full check done.")

    def save_preflight_report(self):
        """Save the current offline checks as a handoff; this is not a build or runtime pass."""
        if not self.proj or not self.res:
            messagebox.showinfo(APP, "Open a project and wait for its Checks summary before saving a report.")
            return
        project = self.proj
        result = self.res
        lines = result.get("lines", [])
        bad = sum(1 for level, _ in lines if level == "bad")
        warn = sum(1 for level, _ in lines if level == "warn")
        room_tiles = result.get("room_tiles", {})
        biggest = max(room_tiles.items(), key=lambda item: item[1]) if room_tiles else ("none", 0)
        budget = project.get("budget", {})
        build_type = project.get("builder", "unknown")
        state = "BLOCKED: %d check error(s)" % bad if bad else (
            "REVIEW: %d warning(s); runtime validation still required" % warn if warn else
            "NO STATIC CHECK ERRORS; build and in-game validation still required")
        report = [
            "BLACKWING MAP MAKER — PREFLIGHT REPORT",
            "Generated: %s" % M.now(),
            "",
            "Status: %s" % state,
            "Project: %s (%s)" % (project.get("title", "untitled"), project.get("map", "unknown")),
            "Host: %s (%s)" % (project.get("bo7_title") or project.get("bo7map", "unknown"), project.get("bo7map", "unknown")),
            "Builder: %s" % build_type,
            "Source: %s" % project.get("import", {}).get("source", "project data / BO3 map"),
            "Rooms: %d | doors: %d | zombie spawns: %d | player spawns: %d" % (
                len(project.get("rooms", [])), len(project.get("doors", [])),
                len(project.get("zombie_spawns", [])), len(project.get("player_spawns", []))),
            "Buy spots: %d | perks: %d | props: %d" % (
                len(project.get("buys", [])), len(project.get("perks", [])), len(project.get("props", []))),
            "Tiles: %s | entity budget per room: %s free (cap %s - base %s - visible %s)" % (
                result.get("total_tiles", "unknown"), result.get("free", "unknown"),
                budget.get("cap", "unknown"), budget.get("base", "unknown"), budget.get("visible", "unknown")),
            "Largest room: %s (%s tiles)" % biggest,
            "",
            "OFFLINE CHECK RESULTS (these do not prove BO7 runtime success):",
        ]
        for level, message in lines:
            report.append("[%s] %s" % (level.upper(), message))
        report.extend((
            "",
            "Runtime gate: build/compile the pack, test it on its matching BO7 host, then test an unrelated map.",
            "Imported maps are host-map overlays. This report does not validate native geometry, source materials, or BO7 loading.",
        ))
        default_name = "%s_preflight.txt" % (project.get("map") or "map")
        path = filedialog.asksaveasfilename(
            title="Save map preflight report", initialdir=M.MAPS_DIR, initialfile=default_name,
            defaultextension=".txt", filetypes=[("Text report", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(report) + "\n")
        except OSError as e:
            messagebox.showerror(APP, "Could not save the preflight report:\n%s" % e)
            return
        self.set_status("Preflight report saved: %s" % path)
        messagebox.showinfo(APP, "Saved preflight report:\n%s" % path)

    def inspect_map_package(self):
        path = filedialog.askopenfilename(
            title="Inspect map package", filetypes=[("Map packages", "*.zip *.rar *.7z *.ff"),
                                                    ("Fastfiles", "*.ff")])
        if path:
            cmd = py_cmd() + [os.path.join(HERE, "map_package_inspect.py"), path]
            self.run_cmd(cmd, "Inspect map package")

    def export_handoff_bundle(self):
        if not self.proj:
            return
        default_name = "%s_handoff.zip" % (self.proj.get("map") or "map")
        path = filedialog.asksaveasfilename(
            title="Export portable map handoff bundle", initialfile=default_name,
            defaultextension=".zip", filetypes=[("Map handoff ZIP", "*.zip"), ("All files", "*.*")])
        if not path:
            return
        if not self.save():
            return

        def done(code, lines):
            if code == 0:
                messagebox.showinfo(APP, "Portable handoff bundle saved:\n%s\n\nSee the Log tab for included/missing source and visual files." % path)
            else:
                messagebox.showerror(APP, "Could not create the handoff bundle. See the Log tab.")

        cmd = py_cmd() + [os.path.join(HERE, "map_handoff_package.py"), self.path, "--out", path]
        if self.source_asset_root and os.path.isdir(self.source_asset_root):
            cmd += ["--asset-root", self.source_asset_root]
            if messagebox.askyesno(
                    APP, "Include the matched source model, texture and material files in the ZIP?\n\n"
                         "Only filename matches for this map's placed BO3 asset list are copied. The entire scanned folder "
                         "is never copied. This may increase the ZIP size."):
                cmd.append("--include-source-assets")
        self.run_cmd(cmd, "Export handoff bundle", done)

    def export_validated_handoff(self):
        if not self.proj or self.busy:
            return
        if self.dirty or not self.path or not os.path.isfile(self.path):
            messagebox.showinfo(APP, "Save the project, then run Export Validated Handoff again.")
            return
        map_key = str(self.proj.get("map") or "map")
        if map_key != "imp_harvest_lf":
            messagebox.showinfo(APP, "Validated handoff is currently tested and enabled only for Harvest Feast.")
            return
        environment = os.path.expanduser("~/.abacusai-bot/session-home/bo7-loader-handoff/HARVEST_BARN_ENVIRONMENT_TRIAL.zip")
        if not os.path.isfile(environment):
            environment = filedialog.askopenfilename(title="Select the private Harvest Barn environment trial ZIP",
                                                       filetypes=[("Environment trial ZIP", "*.zip")])
            if not environment:
                return
        barrel_trial = None
        barrel_field_map = None
        stock_bindings = None
        native_trace = None
        if messagebox.askyesno(APP, "Include the verified bw_barrel offline stream experiment?\n\n"
                                   "This adds the source barrel and diagnostic geometry streams. It is not a native BO7 package and cannot load in game."):
            barrel_trial = filedialog.askopenfilename(title="Select the private Harvest barrel handoff ZIP",
                                                      filetypes=[("Harvest barrel handoff ZIP", "*.zip")])
            if not barrel_trial:
                return
            evidence_dir = os.path.expanduser("~/.abacusai-bot/session-home/bo7-loader-handoff")
            if messagebox.askyesno(APP, "Include the offline stock comparisons?\n\n"
                                       "These compare saved BO7 reader/export evidence with the barrel streams. They do not prove native material handles or runtime loading."):
                barrel_field_map = filedialog.askopenfilename(title="Select the matching bw_barrel BO7 field map",
                                                              initialdir=evidence_dir,
                                                              filetypes=[("Barrel field map", "BW_BARREL_BO7_FIELD_MAP.json"), ("JSON", "*.json")])
                if not barrel_field_map:
                    return
                stock_bindings = filedialog.askopenfilename(title="Select the verified BO7 stock two-material reference",
                                                            initialdir=evidence_dir,
                                                            filetypes=[("Two-material binding reference", "BO7_STOCK_TWO_MATERIAL_BINDINGS.json"), ("JSON", "*.json")])
                if not stock_bindings:
                    return
                if messagebox.askyesno(APP, "Include the partial Firefly archive trace?\n\n"
                                           "It contains read-only archive matches, but does not identify native surface-to-material ordering."):
                    native_trace = filedialog.askopenfilename(title="Select the partial Firefly two-material trace",
                                                              initialdir=evidence_dir,
                                                              filetypes=[("Native trace", "BO7_NATIVE_TWO_MATERIAL_TRACE.json"), ("JSON", "*.json")])
                    if not native_trace:
                        return
        path = filedialog.asksaveasfilename(title="Export Validated Handoff (private, offline only)",
                                            initialfile="Harvest_Validated_Offline.zip", defaultextension=".zip",
                                            filetypes=[("Offline ZIP", "*.zip")])
        if not path:
            return
        if os.path.lexists(path):
            messagebox.showerror(APP, "Choose a new filename. Validated export does not replace existing files.")
            return

        def done(code, lines):
            receipt = next((ln for ln in reversed(lines) if ln.startswith("Validated handoff: ")), "")
            if code == 0 and receipt and os.path.isfile(path):
                messagebox.showinfo(APP, "%s\n\n%s\n\nContains source artwork. Keep this ZIP private." % (receipt, path))
            else:
                messagebox.showerror(APP, "Validated handoff did not complete. See the Log tab for details.")

        cmd = py_cmd() + [os.path.join(HERE, "validated_map_handoff.py"), self.path,
                          "--out", path, "--environment", environment]
        if barrel_trial:
            cmd += ["--barrel-trial", barrel_trial]
        if barrel_field_map:
            cmd += ["--barrel-field-map", barrel_field_map]
        if stock_bindings:
            cmd += ["--stock-bindings", stock_bindings]
        if native_trace:
            cmd += ["--native-trace", native_trace]
        self.run_cmd(cmd, "Export Validated Handoff", done)

    def prepare_hina_input_manifest(self):
        """Index an existing BO3 fastfile bundle for future ZoneTool use; do not copy or alter it."""
        project_key = str(self.proj.get("map") or "") if self.proj else ""
        host = str(self.proj.get("bo7map") or "") if self.proj else ""
        usermap = filedialog.askdirectory(parent=self.root, title="Choose the BO3 usermap folder containing zone\\*.ff and zone\\*.xpak")
        if not usermap:
            return
        name = os.path.basename(os.path.normpath(usermap)) or "bo3_map"
        path = filedialog.asksaveasfilename(parent=self.root, title="Save local Hina input manifest",
                                            initialfile=name + "_hina_candidate.json", defaultextension=".json",
                                            filetypes=[("JSON manifest", "*.json")])
        if not path:
            return
        if os.path.lexists(path):
            messagebox.showerror(APP, "Choose a new filename. The manifest tool never replaces existing files.")
            return
        def done(code, lines):
            result = "\n".join(lines) if lines else "(no output)"
            if code == 0:
                messagebox.showinfo(APP, "Local FastFile inventory saved. This only records candidate input files; Hina's ZoneTool is not run and BO7 loading is not verified.\n\n" + result)
            else:
                messagebox.showerror(APP, "Could not prepare the Hina input manifest.\n\n" + result)
        cmd = py_cmd() + [os.path.join(HERE, "prepare_hina_input.py"), usermap, "--out", path]
        if project_key:
            cmd += ["--project-key", project_key]
        if host:
            cmd += ["--host", host]
        self.run_cmd(cmd, "Prepare Hina BO3 FastFile manifest", done)

    def open_hina_route_converter(self):
        """Open the offline converter with optional BO3 FastFile fingerprinting."""
        script = os.path.join(HERE, "bo3_to_bo7_offline_converter.pyw")
        if not os.path.isfile(script):
            messagebox.showerror(APP, "The route handoff tool is missing:\n" + script)
            return
        try:
            subprocess.Popen(py_cmd() + [script], cwd=HERE,
                             creationflags=NOWIN, close_fds=True)
        except OSError as exc:
            messagebox.showerror(APP, "Could not open the BO3 route handoff tool.\n\n" + str(exc))

    def check_model_bundle(self):
        """Run tools/model_bundle_check.py on the current project's bw_models output (offline only)."""
        if not self.proj:
            return
        if not self.save():
            return
        try:
            import visual_bundle as VB
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Could not load visual_bundle: %s" % e)
            return
        try:
            source = VB.source_mesh(self.proj, project_path=self.path)
            bundle_dir = VB.default_out(self.proj, source)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Could not locate visual bundle output: %s" % e)
            return
        bw_models_dir = os.path.join(bundle_dir, "bw_models")
        index_path = os.path.join(bw_models_dir, "index.json")
        if not os.path.isfile(index_path):
            messagebox.showinfo(APP, "No bw_models output found yet.\n\nRun 3D export first (it creates %s)." % bw_models_dir)
            return

        def done(code, lines):
            text = "\n".join(lines) if lines else "(no output)"
            if code == 0:
                messagebox.showinfo(APP, "3D model bundle check passed.\n\n%s" % text)
            else:
                messagebox.showwarning(APP, "3D model bundle check found problems.\n\n%s" % text)
            self.nb.select(self.t_checks)

        self.run_cmd(py_cmd() + [os.path.join(HERE, "model_bundle_check.py"), "check", bw_models_dir],
                     "Check 3D model bundle", done)

    def write_mesh_stream_prototype(self):
        """Encode a single GLB into verified, explicitly non-loadable BO7-style mesh streams."""
        source = filedialog.askopenfilename(parent=self.root, title="Choose a single-mesh GLB or barrel handoff ZIP",
                                            filetypes=[("GLB or ZIP", "*.glb *.zip"), ("All files", "*.*")])
        if not source:
            return
        parent = filedialog.askdirectory(parent=self.root, title="Choose a parent folder for the new prototype output")
        if not parent:
            return
        stem = os.path.splitext(os.path.basename(source))[0]
        safe_stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", stem).strip("._") or "model"
        target = os.path.join(parent, safe_stem + "_bo7_mesh_streams")
        if os.path.lexists(target):
            messagebox.showerror(APP, "Choose another parent folder; the prototype never overwrites existing output.")
            return

        def done(code, lines):
            result = "\n".join(lines) if lines else "(no output)"
            if code == 0:
                messagebox.showinfo(APP, "Offline BO7-style stream prototype created.\n\n%s\n\n"
                                    "This is not a native XSUB/zone or a loadable BO7 model. Unknown meshlet culling "
                                    "metadata, native model/material records, and a supported loader remain unresolved."
                                    % (result + "\nOutput: " + target))
            else:
                messagebox.showerror(APP, "Mesh-stream prototype failed. See Log for details.\n\n" + result)
            self.nb.select(self.t_checks)

        self.run_cmd(py_cmd() + [os.path.join(HERE, "bo7_mesh_stream_lab.py"), source, target],
                     "Write BO7 mesh-stream prototype", done)

    # ------------------------------------------------------------------ view
    def w2s(self, x, y):
        return (x - self.vx) * self.scale, (self.vy - y) * self.scale

    def s2w(self, sx, sy):
        return self.vx + sx / self.scale, self.vy - sy / self.scale

    def fit_view(self):
        if not self.proj:
            return
        xs = [r["bounds"]["x0"] for r in self.proj["rooms"]] + [r["bounds"]["x1"] for r in self.proj["rooms"]]
        ys = [r["bounds"]["y0"] for r in self.proj["rooms"]] + [r["bounds"]["y1"] for r in self.proj["rooms"]]
        W, H = max(200, self.cv.winfo_width()), max(200, self.cv.winfo_height())
        pad = 300
        self.scale = min(W / (max(xs) - min(xs) + 2 * pad), H / (max(ys) - min(ys) + 2 * pad))
        self.vx = (min(xs) + max(xs)) / 2 - W / 2 / self.scale
        self.vy = (min(ys) + max(ys)) / 2 + H / 2 / self.scale
        self.redraw()

    def on_wheel(self, e):
        f = 1.2 if e.delta > 0 else 1 / 1.2
        wx, wy = self.s2w(e.x, e.y)
        self.scale = max(0.01, min(8.0, self.scale * f))
        self.vx, self.vy = wx - e.x / self.scale, wy + e.y / self.scale
        self.redraw_soon()

    def pan_start(self, e):
        self.pan = (e.x, e.y)

    def pan_move(self, e):
        dx, dy = e.x - self.pan[0], e.y - self.pan[1]
        self.pan = (e.x, e.y)
        self.vx -= dx / self.scale
        self.vy += dy / self.scale
        self.cv.move("all", dx, dy)

    def on_hover(self, e):
        if not self.proj:
            return
        x, y = self.s2w(e.x, e.y)
        rid = M.room_at(self.proj["rooms"], x, y)
        x7, y7, _z = M.to_bo7(self.proj, x, y)
        self.cv.delete("hud")
        self.cv.create_text(8, 8, anchor="nw", fill=DIM, font=("Consolas", 9), tags="hud",
                            text="BO3 %d %d  |  BO7 %d %d  |  %s%s" % (
                                x, y, x7, y7, rid or "outside rooms",
                                "  |  PASTE: click the spot for the room centre (Esc = cancel)" if self.paste_mode else ""))
        if self.paste_mode and self.clip:
            self.cv.delete("ghost")
            b = self.clip["room"]["bounds"]
            hx, hy = (b["x1"] - b["x0"]) / 2.0, (b["y1"] - b["y0"]) / 2.0
            x, y = self.snapv(x), self.snapv(y)
            self.cv.create_rectangle(*self.w2s(x - hx, y + hy), *self.w2s(x + hx, y - hy), outline="#e879f9", width=2,
                                     dash=(6, 3), tags="ghost")

    # ------------------------------------------------------------------ drawing
    def poly(self, cx, cy, hx, hy, yaw=0.0):
        pts = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = M.geo.rot_z((sx * hx, sy * hy, 0.0), yaw)
            pts += list(self.w2s(cx + p[0], cy + p[1]))
        return pts

    def redraw_soon(self):
        """12-01: many redraw requests (wheel ticks, resizes, pan end) -> one redraw when the window is idle"""
        if self._redraw_job is None:
            self._redraw_job = self.root.after_idle(self._redraw_idle)

    def _redraw_idle(self):
        self._redraw_job = None
        self.redraw()

    def view_box(self, pad=48):
        """the world (BO3) rectangle on screen, padded by pad pixels: (x0, y0, x1, y1)"""
        W, H = max(1, self.cv.winfo_width()), max(1, self.cv.winfo_height())
        x0, y1 = self.s2w(-pad, -pad)
        x1, y0 = self.s2w(W + pad, H + pad)
        return x0, y0, x1, y1

    def _cached(self, key, make):
        c = self._geo_cache.get(key[0])
        if c is not None and c[0] == key[1:]:
            return c[1]
        v = make()
        self._geo_cache[key[0]] = (key[1:], v)
        return v

    def _nav_geo(self, P, bg):
        """host navmesh cells as BO3-space quads + their bounding boxes, made once per anchor / yaw (12-01)"""
        def make():
            st = bg["step"] / 2.0
            out = []
            for x7, y7, _z in bg["cells"]:
                pts = []
                for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    b3 = M.from_bo7(P, x7 + sx * st, y7 + sy * st)
                    pts.append((b3[0], b3[1]))
                xs, ys = [q[0] for q in pts], [q[1] for q in pts]
                out.append((min(xs), min(ys), max(xs), max(ys), pts))
            return out
        return self._cached(("nav", id(bg), tuple(P["anchor_bo7"]), tuple(P["anchor_bo3"]), P.get("yaw", 0)), make)

    def _tile_geo(self):
        """collision tiles as 2D boxes (x0, y0, x1, y1, door), made once per derived plan (12-01)"""
        plan, catfull = self.plan, self.catfull

        def make():
            out = []
            for r in plan["rooms"]:
                for t in r["tiles"]:
                    if t["cls"] not in catfull:
                        continue
                    c, axes, hs = M.geo.tile_obb(t, catfull[t["cls"]])
                    ex = sum(abs(axes[j][0]) * hs[j] for j in range(3))
                    ey = sum(abs(axes[j][1]) * hs[j] for j in range(3))
                    out.append((c[0] - ex, c[1] - ey, c[0] + ex, c[1] + ey, t["flag"].startswith("d:")))
            return out
        return self._cached(("tiles", id(plan), id(catfull)), make)

    def redraw(self):
        cv = self.cv
        cv.delete("all")
        if not self.proj:
            cv.create_text(40, 40, anchor="nw", fill=DIM, font=("Segoe UI", 14),
                           text="Click  Open Harvest  to load Harvest Feast.")
            return
        P = self.proj
        sel = self.sel
        on = {k: v.get() for k, v in self.lv.items()}
        sc, vx, vy = self.scale, self.vx, self.vy
        X0, Y0, X1, Y1 = self.view_box()

        def vis(x0, y0, x1, y1):
            return x1 >= X0 and x0 <= X1 and y1 >= Y0 and y0 <= Y1

        def vis_pt(x, y, r=64.0):
            return X0 - r <= x <= X1 + r and Y0 - r <= y <= Y1 + r

        bg = M.host_background(P["bo7map"])
        if bg and on["nav"]:
            for x0, y0, x1, y1, pts in self._nav_geo(P, bg):
                if x1 < X0 or x0 > X1 or y1 < Y0 or y0 > Y1:
                    continue
                cv.create_polygon([v for q in pts for v in ((q[0] - vx) * sc, (vy - q[1]) * sc)],
                                  fill="#123a3a", outline="#1b4f4f")
        if bg and on["brush"]:
            for b in bg["brushes"]:
                c3 = M.from_bo7(P, b["origin"][0], b["origin"][1])
                r = max(b["full"][0], b["full"][1])
                if not vis(c3[0] - r, c3[1] - r, c3[0] + r, c3[1] + r):
                    continue
                cv.create_polygon(self.poly(c3[0], c3[1], b["full"][0] / 2, b["full"][1] / 2, b["yaw"] - P.get("yaw", 0)),
                                  fill="", outline="#5b6478", dash=(2, 2))
        if on.get("navsurvey"):           # 12-01 r3: nav_survey.load_navmap coverage (runs of cells, cached)
            for x0, y0, x1, y1, pts in self._survey_geo(P):
                if x1 < X0 or x0 > X1 or y1 < Y0 or y0 > Y1:
                    continue
                cv.create_polygon([v for q in pts for v in ((q[0] - vx) * sc, (vy - q[1]) * sc)],
                                  fill="#1e3a5f", outline="")
        how = self.reach_how() if on.get("reach") else None
        if how:                           # 12-01 r3: rooms tinted by how you reach them
            for r in P["rooms"]:
                b = r["bounds"]
                if not vis(b["x0"], b["y0"], b["x1"], b["y1"]):
                    continue
                k = how.get(r["id"], ("unreachable", []))[0]
                cv.create_rectangle((b["x0"] - vx) * sc, (vy - b["y1"]) * sc, (b["x1"] - vx) * sc, (vy - b["y0"]) * sc,
                                    fill=MR.HOW_COLORS[k], stipple="gray25", outline="")
        free = (self.res or {}).get("room_cap", (self.res or {}).get("free", 0))
        rt = (self.res or {}).get("room_tiles", {})
        if on["rooms"]:
            for r in P["rooms"]:
                b = r["bounds"]
                if not vis(b["x0"], b["y0"], b["x1"], b["y1"]):
                    continue
                x0, y0 = self.w2s(b["x0"], b["y1"])
                x1, y1 = self.w2s(b["x1"], b["y0"])
                n = rt.get(r["id"], 0)
                col = BAD if n > free else (WARN if n > 0.9 * free else "#64748b")
                extra = ""
                if how:
                    k, drs = how.get(r["id"], ("unreachable", []))
                    col = MR.HOW_COLORS[k]
                    extra = ("  " + ("via " + "+".join(drs[-2:]) if drs else ("pad" if k == "pad" else ""))
                             if k in ("door", "pad") else ("  UNREACHABLE" if k == "unreachable" else ""))
                tag = ("o", "rooms|" + r["id"])
                s = sel == ("rooms", r["id"])
                cv.create_rectangle(x0, y0, x1, y1, outline=ACCENT if s else col,
                                    width=2 if s else 1, dash=(4, 3), tags=tag)
                # 12-01: labels only where they fit (a zoomed-out import was a pile of overlapping "n/free" texts)
                if s or ((x1 - x0) > 70 and (not r["id"].startswith("way_") or self.scale > 0.3)):
                    cv.create_text(x0 + 4, y0 + 3, anchor="nw", fill=col, font=("Segoe UI", 9, "bold"),
                                   text="%s  %d/%d%s" % (r["name"] if self.scale > 0.15 else r["id"], n, free, extra),
                                   tags=tag)
        if on["tiles"] and self.plan and self.catfull:
            tiny = 2.5 / sc        # 12-01 level of detail: a tile under 2.5 px is hidden (the wall box shows there)
            hidden = 0
            for x0, y0, x1, y1, door in self._tile_geo():
                if x1 < X0 or x0 > X1 or y1 < Y0 or y0 > Y1:
                    continue
                if x1 - x0 < tiny and y1 - y0 < tiny and not door:
                    hidden += 1
                    continue
                cv.create_rectangle((x0 - vx) * sc, (vy - y1) * sc, (x1 - vx) * sc, (vy - y0) * sc,
                                    fill="", outline="#c2410c" if door else "#16a34a")
            if hidden:
                cv.create_text(8, max(40, cv.winfo_height() - 8), anchor="sw", fill=DIM, font=("Segoe UI", 8),
                               text="%d collision tiles too small to see at this zoom: zoom in to show them" % hidden)
        if on["walls"]:
            for w in P["walls"]:
                if w["purpose"] == "door":
                    continue
                c, h = w["center"], w["half"]
                r = max(h[0], h[1]) * 1.42
                if not vis(c[0] - r, c[1] - r, c[0] + r, c[1] + r):
                    continue
                s = sel == ("walls", w["id"])
                col = {"wall": "#94a3b8", "block": "#64748b", "platform": "#a8906a"}.get(w["purpose"], "#94a3b8")
                if w.get("src") not in ("bo3", "imported", "fence", "chunk fence"):
                    col = "#e879f9"       # drawn / pasted / moved / edited (12-01: imported walls stay grey)
                if not w.get("yaw"):
                    cv.create_rectangle((c[0] - h[0] - vx) * sc, (vy - c[1] - h[1]) * sc, (c[0] + h[0] - vx) * sc,
                                        (vy - c[1] + h[1]) * sc, fill=col, outline=ACCENT if s else "",
                                        width=3 if s else 1, tags=("o", "walls|" + w["id"]))
                else:
                    cv.create_polygon(self.poly(c[0], c[1], h[0], h[1], w.get("yaw", 0)),
                                      fill=col, outline=ACCENT if s else "", width=3 if s else 1,
                                      tags=("o", "walls|" + w["id"]))
        if on["doors"]:
            for d in P["doors"]:
                c, h = d["trigger"]["center"], d["trigger"]["half"]
                if not vis(c[0] - h[0] - 256, c[1] - h[1] - 256, c[0] + h[0] + 256, c[1] + h[1] + 256):
                    continue
                s = sel == ("doors", d["id"])
                tag = ("o", "doors|" + d["id"])
                for w in M.door_slabs(P, d["id"]):
                    cv.create_polygon(self.poly(w["center"][0], w["center"][1], w["half"][0], w["half"][1]),
                                      fill="#f97316", tags=tag)
                cv.create_rectangle(*self.w2s(c[0] - h[0], c[1] + h[1]), *self.w2s(c[0] + h[0], c[1] - h[1]),
                                    outline=ACCENT if s else "#facc15", width=3 if s else 1, tags=tag)
                sx, sy = self.w2s(c[0], c[1])
                cv.create_text(sx, sy - 10, fill="#fde68a", font=("Segoe UI", 9, "bold"),
                               text="%d" % d["price"], tags=tag)
        marks = []
        if on["buys"]:
            for b in P["buys"]:
                marks.append(("buys", b, {"wall-buy": "$", "mystery box": "?", "wunderfizz": "W", "armor wall": "A"}
                              .get(b["kind"], "B"), "#22d3ee"))
        if on["perks"]:
            for p in P["perks"]:
                marks.append(("perks", p, "P", "#a78bfa"))
        for layer, o, ch, col in marks:
            if not vis_pt(o["pos"][0], o["pos"][1]):
                continue
            sx, sy = self.w2s(o["pos"][0], o["pos"][1])
            s = sel == (layer, o["id"])
            tag = ("o", "%s|%s" % (layer, o["id"]))
            cv.create_oval(sx - 8, sy - 8, sx + 8, sy + 8, fill=col, outline=ACCENT if s else "", width=3, tags=tag)
            cv.create_text(sx, sy, text=ch, fill="#0b0f14", font=("Segoe UI", 8, "bold"), tags=tag)
        if on["zombie_spawns"]:
            zst = self.spawn_states(P) if on.get("navsurvey") else None     # r3: on / off the host navmesh
            zcol = {"on": "#4ade80", "off": "#ef4444", "unknown": "#9ca3af"}
            for z in P["zombie_spawns"]:
                if not vis_pt(z["pos"][0], z["pos"][1]):
                    continue
                sx, sy = self.w2s(z["pos"][0], z["pos"][1])
                s = sel == ("zombie_spawns", z["id"])
                tag = ("o", "zombie_spawns|" + z["id"])
                c = zcol.get(zst.get(z["id"]), "#ef4444") if zst is not None else "#ef4444"
                cv.create_rectangle(sx - 6, sy - 6, sx + 6, sy + 6, outline=ACCENT if s else "", fill="", tags=tag)
                cv.create_line(sx - 5, sy - 5, sx + 5, sy + 5, fill=c, width=2, tags=tag)
                cv.create_line(sx - 5, sy + 5, sx + 5, sy - 5, fill=c, width=2, tags=tag)
        if on["player_spawns"]:
            for p in P["player_spawns"]:
                if not vis_pt(p["pos"][0], p["pos"][1]):
                    continue
                sx, sy = self.w2s(p["pos"][0], p["pos"][1])
                s = sel == ("player_spawns", p["id"])
                cv.create_oval(sx - 4, sy - 4, sx + 4, sy + 4, fill="#3b82f6", outline=ACCENT if s else "",
                               width=2, tags=("o", "player_spawns|" + p["id"]))
        if on["props"]:
            for p in P["props"]:
                if not vis_pt(p["pos"][0], p["pos"][1], 400.0):
                    continue
                sx, sy = self.w2s(p["pos"][0], p["pos"][1])
                s = sel == ("props", p["id"]) or getattr(self, "hl_model", None) == p.get("bo3_model")
                tag = ("o", "props|" + p["id"])
                cv.create_rectangle(sx - 3, sy - 3, sx + 3, sy + 3, fill="#fbbf24" if s else "#78716c", outline="", tags=tag)
                if self.scale > 0.45 or s:
                    cv.create_text(sx + 5, sy, anchor="w", fill="#d6d3d1", font=("Segoe UI", 7), tags=tag,
                                   text="%s -> %s" % (p.get("bo3_model") or "(BO7)", M.prop_stand_in(P, p) or "none"))
        if on.get("pads"):
            for pd in P.get("pads", []):
                ax_, ay_ = self.w2s(pd["a"][0], pd["a"][1])
                bx_, by_ = self.w2s(pd["b"][0], pd["b"][1])
                col = "#22d3ee" if str(pd.get("why", "")).startswith("ramp") else "#0e7490"
                cv.create_line(ax_, ay_, bx_, by_, fill=col, dash=(4, 3))
                for qx, qy in ((ax_, ay_), (bx_, by_)):
                    cv.create_oval(qx - 6, qy - 6, qx + 6, qy + 6, outline="#22d3ee", width=2)
        # 12-01: failing walls from BO7 room tests / the import self-test (red outline + where the player got through)
        for wid, label, pos in self.marks:
            w = self.find("walls", wid)
            if w is None:
                continue
            c, h = w["center"], w["half"]
            cv.create_polygon(self.poly(c[0], c[1], max(h[0], 6 / sc), max(h[1], 6 / sc), w.get("yaw", 0)),
                              fill="", outline=BAD, width=3, tags=("o", "walls|" + wid))
            cx, cy = self.w2s(c[0], c[1])
            tx, ty = cx, cy
            if pos:
                b3 = M.from_bo7(P, pos[0], pos[1])
                tx, ty = self.w2s(b3[0], b3[1])
                cv.create_line(cx, cy, tx, ty, fill=BAD, dash=(3, 3))
                cv.create_oval(tx - 5, ty - 5, tx + 5, ty + 5, fill=BAD, outline="#ffffff")
            cv.create_text(tx + 8, ty - 8, text=label, fill=BAD, anchor="sw", font=("Segoe UI", 8, "bold"))
        # BO3 anchor = where the host spawns in BO7
        ax, ay = self.w2s(P["anchor_bo3"][0], P["anchor_bo3"][1])
        cv.create_oval(ax - 7, ay - 7, ax + 7, ay + 7, outline="#f8fafc", width=2)
        # r3 overlay legends (top right)
        lines = []
        if how:
            c = {}
            for k, _d in how.values():
                c[k] = c.get(k, 0) + 1
            lines.append(("Reach: start %d | behind doors %d | via pad %d | UNREACHABLE %d" % (
                c.get("start", 0), c.get("door", 0), c.get("pad", 0), c.get("unreachable", 0)),
                BAD if c.get("unreachable") else GOOD))
        if on.get("navsurvey") and on["zombie_spawns"]:
            zs = self.spawn_states(P) or {}
            lines.append(("Zombie spawns on host navmesh %d | off %d | not surveyed %d" % (
                sum(1 for v in zs.values() if v == "on"), sum(1 for v in zs.values() if v == "off"),
                sum(1 for v in zs.values() if v == "unknown")), DIM))
        Wc = max(200, cv.winfo_width())
        for k, (t, col) in enumerate(lines):
            cv.create_text(Wc - 8, 8 + 16 * k, anchor="ne", text=t, fill=col, font=("Segoe UI", 9, "bold"))

    # ------------------------------------------------------------------ 12-01 r3 overlay data
    def reach_how(self):
        """{room id: (start | door | pad | unreachable, [doors])} from the last validate (map_reach.reach_map)"""
        rm = (self.res or {}).get("reach_map")
        if rm is None and self.proj:
            try:
                rm = self._cached(("reach", self._rev, id(self.proj)), lambda: MR.reach_map(self.proj))
            except Exception as e:  # noqa: BLE001
                self.set_status("reachability failed: %s" % e)
                return None
        return (rm or {}).get("how")

    def _navmap(self, P):
        try:
            return MR.navmap(P["bo7map"])
        except Exception as e:  # noqa: BLE001
            self.set_status("nav survey data failed: %s" % e)
            return None

    def _survey_geo(self, P):
        nm = self._navmap(P)
        if nm is None:
            return []
        return self._cached(("survey", id(nm), tuple(P["anchor_bo7"]), tuple(P["anchor_bo3"]), P.get("yaw", 0)),
                            lambda: MR.nav_runs(P, nm))

    def spawn_states(self, P):
        nm = self._navmap(P)
        if nm is None:
            return None
        return self._cached(("spnav", id(nm), self._rev, id(P)), lambda: MR.spawn_nav_states(P, nm))

    def show_r3_layers(self):
        for k in ("reach", "navsurvey"):
            self.lv[k].set(True)
        self.redraw()
        self.set_status("Reachability + nav survey layers on (left panel, Layers).")

    # ------------------------------------------------------------------ 12-01 r3 tools
    def fix_links(self):
        if not self.proj:
            return
        try:
            rm = MR.reach_map(self.proj)
            fx = MR.propose_link_fixes(self.proj, rm)
            why = MR.unreachable_reasons(self.proj, rm)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Route check failed:\n%s" % e)
            return
        w = tk.Toplevel(self.root)
        w.title("Fix links - %s" % self.proj["title"])
        w.configure(bg=BG)
        w.geometry("860x560")
        ttk.Label(w, style="Head.TLabel", text="Fix links").pack(anchor="w", padx=8, pady=(8, 0))
        ttk.Label(w, style="Dim.TLabel", wraplength=830, justify="left", text=(
            "%d rooms: start %d, behind doors %d, via pad %d, UNREACHABLE %d. Proposals for the obvious cases only "
            "(a door listing one room, overlapping rooms, a pad end outside every room). Nothing changes until you "
            "apply. Unreachable rooms with their likely reason are in the Validate tab (kind 'unreachable')." % (
                len(self.proj["rooms"]), rm["counts"]["start"], rm["counts"]["door"], rm["counts"]["pad"],
                rm["counts"]["unreachable"]))).pack(fill="x", padx=8, pady=4)
        lb = tk.Listbox(w, selectmode="extended", bg=PANEL, fg=FG, selectbackground="#0e7490", font=("Consolas", 9),
                        relief="flat", height=14)
        lb.pack(fill="both", expand=True, padx=8, pady=4)
        for f in fx:
            lb.insert("end", f["text"])
        lb.select_set(0, "end")
        if not fx:
            lb.insert("end", "(no obvious fix: see the reasons below / the Validate tab)")
        tx = tk.Text(w, bg=PANEL, fg=DIM, height=8, font=("Consolas", 9), relief="flat", wrap="none")
        tx.pack(fill="x", padx=8, pady=4)
        for rid, ws in why.items():
            tx.insert("end", "%-10s %s\n" % (rid, " ; ".join(ws[:2])))
        row = ttk.Frame(w)
        row.pack(fill="x", padx=8, pady=8)

        def chosen():
            return [fx[i] for i in lb.curselection() if i < len(fx)]

        def apply_open():
            sel = chosen()
            if not sel:
                return
            before = rm["counts"]["unreachable"]
            self.edit("link fixes (%d)" % len(sel))
            MR.apply_fixes(self.proj, sel)
            self.recheck(now=True)
            after = MR.reach_map(self.proj)["counts"]["unreachable"]
            w.destroy()
            self.lv["reach"].set(True)
            self.redraw()
            messagebox.showinfo(APP, "%d link fix(es) applied (Ctrl+Z undoes them).\nUnreachable rooms: %d -> %d" % (
                len(sel), before, after))

        def apply_copy():
            sel = chosen()
            if not sel:
                return
            P = copy.deepcopy(self.proj)
            MR.apply_fixes(P, sel)
            after = MR.reach_map(P)["counts"]["unreachable"]
            P["map"] = (P["map"] + "_lk")[:40]
            P["title"] = P.get("title", P["map"]) + " (links fixed)"
            base = self.path or os.path.join(M.MAPS_DIR, self.proj["map"] + ".json")
            dst = M.save_project(P, os.path.splitext(base)[0] + "_links.json")
            w.destroy()
            if messagebox.askyesno(APP, "Copy written:\n%s\nUnreachable rooms: %d -> %d\n\nOpen the copy now?" % (
                    dst, rm["counts"]["unreachable"], after)) and self.confirm_discard():
                self.open_path(dst)
        ttk.Button(row, text="Apply selected to this project (undo)", style="Go.TButton", command=apply_open).pack(side="left")
        ttk.Button(row, text="Apply selected to a COPY...", command=apply_copy).pack(side="left", padx=6)
        ttk.Button(row, text="Close", command=w.destroy).pack(side="right")

    def split_rooms(self):
        proj = self.need_proj()
        if proj is None:
            return
        if proj.get("builder") == "harvest_pack":
            messagebox.showinfo(APP, "Harvest pack projects keep the harvest_pack rooms. Split works on imported projects.")
            return
        base = self.path or os.path.join(M.MAPS_DIR, proj["map"] + ".json")

        def work(log):
            P, b, a = MR.split_over_budget(proj, log=log)
            if not b["over"]:
                return {"before": b, "after": a, "written": None}
            P["map"] = (P["map"] + "_split")[:40]
            P["title"] = P.get("title", P["map"]) + " (rooms split)"
            return {"before": b, "after": a, "written": M.save_project(P, os.path.splitext(base)[0] + "_split.json")}

        def done(r):
            b, a = r["before"], r["after"]
            txt = ("Rooms %d -> %d\nOver the %s-tile budget: %d -> %d\nBiggest room: %d -> %d tiles\nTiles: %d -> %d" % (
                b["rooms"], a["rooms"], b["cap"], len(b["over"]), len(a["over"]), b["biggest"], a["biggest"], b["tiles"],
                a["tiles"]))
            self.set_status("Split over-budget rooms: %d -> %d over" % (len(b["over"]), len(a["over"])))
            if not r["written"]:
                messagebox.showinfo(APP, "No room is over the budget - nothing to split.\n\n" + txt)
            elif messagebox.askyesno(APP, "Split done on a COPY (the open project is unchanged):\n%s\n\n%s\n\n"
                                          "Open the copy now?" % (r["written"], txt)) and self.confirm_discard():
                self.open_path(r["written"])
        self.run_fn("Split over-budget rooms", work, done)

    def spawns_selected(self):
        proj = self.need_proj()
        if proj is None:
            return
        if self.sel and self.sel[0] == "rooms":
            dflt = self.sel[1]
        else:
            zs = {z.get("room") for z in proj.get("zombie_spawns", [])}
            dflt = ", ".join(r["id"] for r in proj["rooms"] if r["id"] not in zs and not r["id"].startswith("way_"))
        ids = simpledialog.askstring(APP, "spawn_placer on these rooms only (comma separated; 2 per room on the host "
                                          "navmesh). Added to this project as one undo step:", initialvalue=dflt,
                                     parent=self.root)
        if not ids:
            return
        want = [x.strip() for x in ids.replace(";", ",").split(",") if x.strip()]
        known = {r["id"] for r in proj["rooms"]}
        bad = [x for x in want if x not in known]
        if bad:
            messagebox.showerror(APP, "Unknown room(s): %s" % ", ".join(bad))
            return

        def done(r):
            added, skipped = r
            if added:
                self.edit("spawn_placer on %d room(s): %d spawns" % (len(want), len(added)))
                self.proj.setdefault("zombie_spawns", []).extend(added)
                self.recheck(now=True)
            msg = "%d zombie spawn(s) added in %d room(s)." % (len(added), len({o['room'] for o in added}))
            if skipped:
                msg += "\n\nSkipped:\n" + "\n".join("%s: %s" % (s["room"], s["reason"]) for s in skipped[:12])
            self.set_status("Spawns for selected rooms: %d added" % len(added))
            messagebox.showinfo(APP, msg)
        self.run_fn("spawn_placer (%d rooms)" % len(want), lambda log: MR.spawns_for_rooms(proj, want, 2, log), done)

    def make_ready(self):
        proj = self.need_proj()
        if proj is None:
            return
        if self.busy:
            messagebox.showinfo(APP, "Please wait - something is still running.")
            return
        import map_ready as MRD
        if self.ready_win is not None:
            try:
                self.ready_win.destroy()
            except tk.TclError:
                pass
        w = tk.Toplevel(self.root)
        self.ready_win = w
        w.title("Make it ready - %s" % proj["title"])
        w.configure(bg=BG)
        w.geometry("760x420")
        ttk.Label(w, style="Head.TLabel", text="Make it ready").pack(anchor="w", padx=8, pady=(8, 0))
        ttk.Label(w, style="Dim.TLabel", wraplength=730, justify="left", text=(
            "Works on a copy (data\\maps\\%s.json). Stops at the first error. Never installs: staging build + Test in "
            "BO7 DRY RUN only. Details in the Log tab." % MRD.ready_key(proj))).pack(fill="x", padx=8, pady=4)
        rows = []
        box = ttk.Frame(w)
        box.pack(fill="both", expand=True, padx=8, pady=4)
        for i, name in enumerate(MRD.STEPS):
            ic = ttk.Label(box, text="[ ]", width=6, style="Dim.TLabel")
            ic.grid(row=i, column=0, sticky="w", pady=2)
            ttk.Label(box, text=name, width=22).grid(row=i, column=1, sticky="w")
            tl = ttk.Label(box, text="", style="Dim.TLabel", wraplength=470, justify="left")
            tl.grid(row=i, column=2, sticky="w")
            rows.append((ic, tl))
        foot = ttk.Label(w, text="running ...", style="Dim.TLabel")
        foot.pack(fill="x", padx=8, pady=(0, 8))
        styles = {"run": ("[..]", "Warn.TLabel"), "ok": ("[OK]", "Good.TLabel"), "warn": ("[!]", "Warn.TLabel"),
                  "error": ("[X]", "Bad.TLabel"), "skip": ("[-]", "Dim.TLabel")}

        def step(i, st, txt):
            try:
                ic, tl = rows[i]
                t, sty = styles.get(st, ("[?]", "Dim.TLabel"))
                ic.configure(text=t, style=sty)
                tl.configure(text=txt, style=sty if st in ("error", "warn") else "Dim.TLabel")
            except tk.TclError:
                pass

        def ask(title, text):
            ev, box_ = threading.Event(), {}

            def q():
                box_["v"] = messagebox.askyesno(APP + " - " + title, text, parent=w if w.winfo_exists() else self.root)
                ev.set()
            self.q.put((q, ()))
            ev.wait()
            return box_.get("v", False)

        def work(log):
            return MRD.run(proj, ask=ask, log=log, on_step=lambda i, st, t: self.q.put((step, (i, st, t))))

        def done(r):
            ok = r.get("ok")
            try:
                foot.configure(text=("READY: copy %s built in staging, dry-run test passed. Nothing was installed." if ok
                                     else "STOPPED at the first error (copy: %s).") % (r.get("copy") or "not written"),
                               style="Good.TLabel" if ok else "Bad.TLabel")
            except tk.TclError:
                pass
            self.set_status("Make it ready: %s" % ("READY" if ok else "stopped - see the checklist"))
            if r.get("copy") and os.path.isfile(r["copy"]):
                ttk.Button(w, text="Open the ready copy", command=lambda: self.confirm_discard() and self.open_path(r["copy"])
                           ).pack(pady=(0, 8))
        self.run_fn("Make it ready", work, done)

    # ------------------------------------------------------------------ objects
    def find(self, layer, oid):
        if not self.proj:
            return None
        for o in self.proj.get(layer, []):
            if o["id"] == oid:
                return o
        return None

    def hit(self, e):
        items = self.cv.find_overlapping(e.x - 4, e.y - 4, e.x + 4, e.y + 4)
        best = None
        for it in reversed(items):
            for tg in self.cv.gettags(it):
                if "|" in tg:
                    layer, oid = tg.split("|", 1)
                    rank = EDIT_LAYERS.index(layer) if layer in EDIT_LAYERS else 99
                    if best is None or rank < best[0]:
                        best = (rank, layer, oid)
        return (best[1], best[2]) if best else None

    def snapv(self, v):
        try:
            s = int(self.snap.get())
        except (tk.TclError, ValueError):
            s = 8
        return round(v / s) * s if s > 1 else v

    def on_press(self, e):
        if not self.proj:
            return
        t = self.tool.get()
        wx, wy = self.s2w(e.x, e.y)
        self.cv.focus_set()           # 12-01: keys go to the map, not the last entry box
        if self.paste_mode:
            self.paste_at(self.snapv(wx), self.snapv(wy))
            return
        if t == "wall":
            self.drag = ("wall", wx, wy)
            return
        if t == "add":
            self.add_at(wx, wy)
            return
        h = self.hit(e)
        if t == "delete":
            if h:
                self.sel = h
                self.delete_sel()
            return
        self.sel = h
        self.show_props()
        self.redraw()
        if h and h[0] != "rooms":
            self.drag = ("move", wx, wy, e.x, e.y, 0.0, 0.0)

    def on_motion(self, e):
        if not self.drag:
            return
        wx, wy = self.s2w(e.x, e.y)
        if self.drag[0] == "wall":
            self.cv.delete("tmp")
            x0, y0 = self.w2s(self.drag[1], self.drag[2])
            self.cv.create_line(x0, y0, e.x, e.y, fill="#e879f9", width=3, tags="tmp")
            ln = ((wx - self.drag[1]) ** 2 + (wy - self.drag[2]) ** 2) ** 0.5
            self.cv.create_text(e.x + 10, e.y, anchor="w", fill="#e879f9", text="%d units" % ln, tags="tmp")
            return
        _k, x0, y0, sx0, sy0, _dx, _dy = self.drag
        free = bool(e.state & 0x0001)
        dx, dy = wx - x0, wy - y0
        if not free:
            dx, dy = self.snapv(dx), self.snapv(dy)
        self.drag = ("move", x0, y0, sx0, sy0, dx, dy)
        layer, oid = self.sel
        tag = "%s|%s" % (layer, oid)
        cur = self.cv.coords(self.cv.find_withtag(tag)[0]) if self.cv.find_withtag(tag) else None
        if cur is not None:
            # move the drawn items to the new spot (redraw on release)
            if not hasattr(self, "_moved"):
                self._moved = (0.0, 0.0)
            px, py = dx * self.scale - self._moved[0], -dy * self.scale - self._moved[1]
            self.cv.move(tag, px, py)
            self._moved = (dx * self.scale, -dy * self.scale)

    def on_release(self, e):
        d, self.drag = self.drag, None
        self._moved = (0.0, 0.0)
        if not d:
            return
        if d[0] == "wall":
            self.cv.delete("tmp")
            wx, wy = self.s2w(e.x, e.y)
            snap = 0 if (e.state & 0x0001) else max(1, int(self.snap.get() or 8))
            boxes = M.wall_boxes_from_line(d[1], d[2], wx, wy, 16.0, snap)
            if not boxes:
                return
            self.edit("draw wall (%d piece%s)" % (len(boxes), "" if len(boxes) == 1 else "s"))
            last = None
            for cx, cy, hx, hy in boxes:
                last = M.add_wall(self.proj, cx, cy, hx, hy)
            self.sel = ("walls", last["id"])
            self.show_props()
            self.recheck()
            return
        _k, _x0, _y0, _sx, _sy, dx, dy = d
        if abs(dx) < 0.01 and abs(dy) < 0.01:
            return
        layer, oid = self.sel
        o = self.find(layer, oid)
        if o is None:
            return
        self.edit("move %s %s by %g %g" % (layer, oid, dx, dy))
        M.move_obj(self.proj, layer, o, dx, dy)
        self.show_props()
        self.recheck()

    def add_at(self, x, y):
        k = self.add_kind.get()
        x, y = self.snapv(x), self.snapv(y)
        P = self.proj
        rid = M.nearest_room(P["rooms"], x, y)
        fz = M.room_by_id(P, rid)["bounds"]["floor_z"] if rid else 0.0

        def place(layer, obj, note):
            self.edit(note)
            P[layer].append(obj)
            self.sel = (layer, obj["id"])
            self.show_props()
            self.recheck()

        if k.startswith("door"):
            self.edit("add door")
            d, _w = M.add_door(P, x, y, "x" if "along x" in k else "y")
            self.sel = ("doors", d["id"])
            self.show_props()
            self.recheck()
        elif k in M.BUY_KINDS:
            o = {"id": M.new_id(P, "buy"), "kind": k, "what": "", "price": {"mystery box": 950, "wunderfizz": 1500,
                                                                             "armor wall": 2000}.get(k, 500),
                 "pos": [x, y, fz], "yaw": 0.0, "room": rid}
            if k == "wall-buy":
                Picker(self, "weapon", "Pick the wall-buy weapon",
                       lambda n: (o.update(what=n), place("buys", o, "add wall-buy %s" % n)))
            else:
                place("buys", o, "add %s" % k)
        elif k == "perk machine":
            o = {"id": M.new_id(P, "perk"), "perk": "", "name": "", "pos": [x, y, fz], "yaw": 0.0, "room": rid}
            Picker(self, "perk", "Pick the perk", lambda n: (o.update(perk=n, name=n), place("perks", o, "add perk %s" % n)))
        elif k == "zombie spawn":
            place("zombie_spawns", {"id": M.new_id(P, "zs"), "pos": [x, y, fz], "room": rid, "kind": "riser_location"},
                  "add zombie spawn")
        elif k == "player spawn":
            place("player_spawns", {"id": M.new_id(P, "ps"), "pos": [x, y, fz + 28], "yaw": 90.0, "room": rid},
                  "add player spawn")
        elif k == "prop":
            o = {"id": M.new_id(P, "prop"), "bo3_model": "", "bo7_model": "", "pos": [x, y, fz], "yaw": 0.0,
                 "scale": 1.0, "room": rid}
            Picker(self, "model", "Pick a BO7 model for the prop",
                   lambda n: (o.update(bo7_model=n), place("props", o, "add prop %s" % n)))

    def delete_sel(self):
        if not self.sel or self.sel[0] == "rooms":
            return
        o = self.find(*self.sel)
        if o is None:
            return
        if self.sel[0] == "doors" and not messagebox.askyesno(APP, "Delete door %s and its slab walls?" % o["id"]):
            return
        self.edit("delete %s %s" % self.sel)
        M.delete_obj(self.proj, self.sel[0], o)
        self.sel = None
        self.show_props()
        self.recheck()

    # ------------------------------------------------------------------ 12-01 keys
    @staticmethod
    def typing(e):
        """True when the key went to a text field (then the map shortcuts stay out of the way)"""
        w = getattr(e, "widget", None)
        return isinstance(w, (tk.Entry, ttk.Entry, tk.Text, ttk.Combobox, tk.Listbox, tk.Spinbox))

    def bind_keys(self):
        R = self.root

        def k(seq, fn, plain=False):
            def h(e):
                if plain and self.typing(e):
                    return None
                fn()
                return "break"
            R.bind(seq, h)
        k("<Control-z>", self.do_undo)
        k("<Control-y>", self.do_redo)
        k("<Control-Z>", self.do_redo)            # Ctrl+Shift+Z
        k("<Control-s>", self.save)
        k("<Control-o>", self.open_dialog)
        k("<Control-c>", self.copy_room, plain=True)
        k("<Control-v>", self.paste_room_start, plain=True)
        k("<F5>", lambda: self.recheck(now=True))
        k("<F1>", self.show_keys)
        for key, tool in (("s", "select"), ("w", "wall"), ("a", "add"), ("x", "delete")):
            k("<KeyPress-%s>" % key, lambda t=tool: self.set_tool(t), plain=True)
        k("<KeyPress-f>", self.fit_view, plain=True)
        k("<Escape>", self.escape, plain=True)
        for key, (dx, dy) in (("Left", (-1, 0)), ("Right", (1, 0)), ("Up", (0, 1)), ("Down", (0, -1))):
            k("<%s>" % key, lambda d=(dx, dy): self.nudge(d[0], d[1], False), plain=True)
            k("<Shift-%s>" % key, lambda d=(dx, dy): self.nudge(d[0], d[1], True), plain=True)

    def set_tool(self, t):
        self.tool.set(t)
        self.set_status("Tool: %s" % t)

    def escape(self):
        if self.paste_mode:
            self.paste_mode = False
            self.cv.delete("ghost")
            self.set_status("Paste cancelled.")
            return
        if self.drag:
            self.drag = None
            self.cv.delete("tmp")
            self.redraw()
            return
        if self.sel:
            self.sel = None
            self.show_props()
            self.redraw()

    def nudge(self, dx, dy, fine):
        """arrow keys move the selection by the snap step (Shift: 1 unit); one undo step each"""
        if not self.proj or not self.sel or self.sel[0] == "rooms":
            return
        o = self.find(*self.sel)
        if o is None:
            return
        try:
            st = 1 if fine else max(1, int(self.snap.get()))
        except (tk.TclError, ValueError):
            st = 8
        self.edit("nudge %s %s by %d %d" % (self.sel[0], self.sel[1], dx * st, dy * st))
        M.move_obj(self.proj, self.sel[0], o, dx * st, dy * st)
        self.show_props()
        self.recheck()
        self.redraw()

    def show_keys(self):
        messagebox.showinfo(APP, "Keys (when not typing in a box):\n\n"
                                 "S / W / A / X   tool: select, draw wall, add, delete\n"
                                 "Arrows          move the selection by the snap step (Shift = 1 unit)\n"
                                 "Delete          delete the selection\n"
                                 "F               fit the map in view\n"
                                 "Esc             cancel paste / drag, clear the selection\n"
                                 "Ctrl+Z / Ctrl+Y (Ctrl+Shift+Z)   undo / redo\n"
                                 "Ctrl+S / Ctrl+O save / open\n"
                                 "Ctrl+C / Ctrl+V copy the selected room / paste it (click the spot)\n"
                                 "F5              run the checks now\n"
                                 "Wheel = zoom, right / middle drag = pan.")

    # ------------------------------------------------------------------ 12-01 validate tab
    def build_validate_tab(self):
        f = self.t_valid
        row = ttk.Frame(f)
        row.pack(fill="x", padx=4, pady=4)
        ttk.Label(row, text="Show").pack(side="left")
        self.v_filter = tk.StringVar(value="all")
        self.v_combo = ttk.Combobox(row, textvariable=self.v_filter, state="readonly", width=18, values=["all"])
        self.v_combo.pack(side="left", padx=4)
        self.v_combo.bind("<<ComboboxSelected>>", lambda e: self.fill_problems())
        ttk.Button(row, text="Re-check", command=lambda: self.recheck(now=True)).pack(side="right")
        ttk.Button(row, text="Fix links...", command=self.fix_links).pack(side="right", padx=4)   # 12-01 r3
        self.v_sum = ttk.Label(f, style="Dim.TLabel", wraplength=400, justify="left")
        self.v_sum.pack(fill="x", padx=6)
        self.vt = ttk.Treeview(f, columns=("lv", "kind", "text"), show="headings", height=22)
        for c, t, w in (("lv", "", 44), ("kind", "kind", 90), ("text", "problem (click = select)", 300)):
            self.vt.heading(c, text=t)
            self.vt.column(c, width=w, stretch=(c == "text"))
        for lv, col in (("bad", BAD), ("warn", WARN), ("info", DIM)):
            self.vt.tag_configure(lv, foreground=col)
        self.vt.pack(fill="both", expand=True, padx=4, pady=4)
        self.vt.bind("<<TreeviewSelect>>", lambda e: self.on_problem())
        ttk.Label(f, style="Dim.TLabel", wraplength=400, justify="left", text=(
            "Duplicate ids, rooms over the per-room tile budget, rooms with no zombie spawns, doors that do not open "
            "two rooms, overlapping drawn / moved walls, items naming a missing room. Updates after every edit.")).pack(
            fill="x", padx=6, pady=(0, 6))

    def run_validate(self):
        if not self.proj:
            self.problems = []
        else:
            try:
                self.problems = M.validate(self.proj, self.res or {})
            except Exception as e:  # noqa: BLE001
                self.problems = [{"level": "bad", "kind": "error", "text": "validation failed: %s" % e,
                                  "layer": None, "id": None}]
        kinds = sorted({p["kind"] for p in self.problems})
        self.v_combo.configure(values=["all", "bad only"] + kinds)
        if self.v_filter.get() not in ["all", "bad only"] + kinds:
            self.v_filter.set("all")
        self.fill_problems()

    def fill_problems(self):
        self.vt.delete(*self.vt.get_children())
        flt = self.v_filter.get()
        shown = 0
        for i, p in enumerate(self.problems):
            if flt == "bad only" and p["level"] != "bad":
                continue
            if flt not in ("all", "bad only") and p["kind"] != flt:
                continue
            shown += 1
            if shown > 1500:
                break
            self.vt.insert("", "end", iid=str(i), values=({"bad": "X", "warn": "!", "info": "-"}.get(p["level"], ""),
                                                          p["kind"], p["text"]), tags=(p["level"],))
        nb = sum(1 for p in self.problems if p["level"] == "bad")
        nw = sum(1 for p in self.problems if p["level"] == "warn")
        self.v_sum.configure(text="%d problem(s): %d bad, %d warning(s)%s" % (
            len(self.problems), nb, nw, "" if shown <= 1500 else " (first 1500 shown; filter by kind)"))
        try:
            self.nb.tab(self.t_valid, text="Validate (%d)" % (nb + nw))
        except tk.TclError:
            pass

    def on_problem(self):
        s = self.vt.selection()
        if not s:
            return
        p = self.problems[int(s[0])]
        if p.get("layer") and p.get("id") is not None:
            self.focus_obj(p["layer"], p["id"])

    def focus_obj(self, layer, oid):
        """select an object and centre the view on it (keeps the zoom unless it is far out)"""
        o = self.find(layer, oid)
        if o is None:
            return
        if layer == "rooms":
            b = o["bounds"]
            x, y = (b["x0"] + b["x1"]) / 2.0, (b["y0"] + b["y1"]) / 2.0
        elif layer == "walls":
            x, y = o["center"][0], o["center"][1]
        elif layer == "doors":
            x, y = o["trigger"]["center"][0], o["trigger"]["center"][1]
        else:
            x, y = o["pos"][0], o["pos"][1]
        if layer in ("props",):
            self.lv["props"].set(True)
        self.sel = (layer, oid)
        W, H = max(200, self.cv.winfo_width()), max(200, self.cv.winfo_height())
        self.scale = max(self.scale, 0.25)
        self.vx, self.vy = x - W / 2 / self.scale, y + H / 2 / self.scale
        self.show_props()
        self.redraw()

    # ------------------------------------------------------------------ 12-01 room clipboard
    def show_clip(self):
        c = self.clip
        self.clip_lab.configure(text=("Empty. Select a room, Copy room (Ctrl+C)." if not c else
                                      "%s / %s: %d walls, %d props, %d buys, %d perks, %d spawns" % (
                                          c.get("source"), c["room"]["id"], len(c["layers"].get("walls", [])),
                                          len(c["layers"].get("props", [])), len(c["layers"].get("buys", [])),
                                          len(c["layers"].get("perks", [])),
                                          len(c["layers"].get("zombie_spawns", [])) + len(c["layers"].get("player_spawns", [])))))

    def copy_room(self):
        if not self.proj:
            return
        if not self.sel or self.sel[0] != "rooms":
            messagebox.showinfo(APP, "Select a room on the map first (click its dashed outline or label).")
            return
        try:
            self.clip = M.copy_room(self.proj, self.sel[1])
        except (ValueError, OSError) as e:
            messagebox.showerror(APP, "Could not copy the room:\n%s" % e)
            return
        self.show_clip()
        self.set_status("Room %s copied (saved to %s). Open another project and Paste room." % (
            self.sel[1], M.CLIPBOARD_FILE))

    def paste_room_start(self):
        if not self.proj:
            messagebox.showinfo(APP, "Open the project to paste into first.")
            return
        self.clip = self.clip or M.load_clipboard()
        self.show_clip()
        if not self.clip:
            messagebox.showinfo(APP, "The room clipboard is empty: select a room in a project and Copy room.")
            return
        self.paste_mode = True
        self.set_status("Paste room %s: click the spot for its centre (Esc cancels). The result is a NEW draft file; "
                        "this project is not changed." % self.clip["room"]["id"])

    def paste_at(self, x, y):
        self.paste_mode = False
        self.cv.delete("ghost")
        P = self.proj
        rid = M.nearest_room(P["rooms"], x, y)
        fz = M.room_by_id(P, rid)["bounds"].get("floor_z", 0.0) if rid else self.clip["room"]["bounds"].get("floor_z", 0.0)
        z = simpledialog.askfloat(APP, "Floor height (z) for the pasted room at %d %d?\n(nearest room %s has floor %g)" % (
            x, y, rid or "-", fz), initialvalue=fz, parent=self.root)
        if z is None:
            return
        try:
            draft, rep = M.paste_room(P, self.clip, [x, y, z])
        except ValueError as e:
            if "overlap" not in str(e) or not messagebox.askyesno(APP, "%s\n\nPaste there anyway?" % e):
                if "overlap" not in str(e):
                    messagebox.showerror(APP, "Paste failed:\n%s" % e)
                return
            draft, rep = M.paste_room(P, self.clip, [x, y, z], allow_overlap=True)
        cnt = ", ".join("%d %s" % (n, k.replace("_", " ")) for k, n in rep["counts"].items() if n)
        msg = "Room %s pasted as %s (%s).\nTiles %s of %s allowed per room.%s%s" % (
            rep["source"], rep["room"], cnt or "empty", rep["tiles"] if rep["tiles"] is not None else "?",
            rep["cap"] or "?", "\n\nOVER THE PER-ROOM BUDGET: BO7 would run out of entities when this room streams in."
            if rep["over_budget"] else "", ("\n\n" + "\n".join(rep["notes"][:8])) if rep["notes"] else "")
        if rep["over_budget"]:
            if not messagebox.askyesno(APP, msg + "\n\nSave the draft anyway?", icon="warning"):
                return
        folder = os.path.dirname(self.path) if self.path else M.MAPS_DIR
        dst = os.path.join(folder, draft["map"] + ".json")
        n = 2
        while os.path.exists(dst):
            dst = os.path.join(folder, "%s_%d.json" % (draft["map"], n))
            n += 1
        if not self.confirm_discard():
            return
        M.save_project(draft, dst)
        self.logln("room paste -> %s\n  %s" % (dst, msg.replace("\n", "\n  ")))
        self.open_path(dst)
        self.focus_obj("rooms", rep["room"])
        if not rep["over_budget"]:
            messagebox.showinfo(APP, msg + "\n\nNew draft saved and opened:\n%s" % dst)

    # ------------------------------------------------------------------ 12-01 BO7 room tests (AbacusAI, reviewed)
    def bo7_test_room(self):
        if not self.proj or self.busy:
            return None
        if self.dirty or not self.path or not os.path.isfile(self.path):
            if not messagebox.askyesno(APP, "Room tests read the SAVED project. Save it now?"):
                return None
            self.save()
        if self.sel and self.sel[0] == "rooms":
            return self.sel[1]
        if self.sel and self.sel[0] != "rooms":
            o = self.find(*self.sel)
            if o is not None and o.get("room"):
                return o["room"]
        if len(self.proj["rooms"]) == 1:
            return self.proj["rooms"][0]["id"]
        messagebox.showinfo(APP, "Select a room (or something in it) on the map first.")
        return None

    def prepare_bo7_room_test(self):
        room = self.bo7_test_room()
        if room is None:
            return
        build = filedialog.askopenfilename(parent=self.root, title="Select the existing BO7 build file to fingerprint "
                                                                   "(the pack .zip / .gsc / bundle)")
        if not build:
            return
        parent = filedialog.askdirectory(parent=self.root, title="Choose where to create the room test folder")
        if not parent:
            return
        try:
            folder = M.prepare_room_test(self.path, room, build, parent)
        except FileExistsError:
            messagebox.showerror(APP, "A test for this room and this exact build already exists in that folder.")
            return
        except (OSError, ValueError, KeyError, TypeError) as e:
            messagebox.showerror(APP, "Could not prepare the BO7 test:\n%s" % e)
            return
        self.last_handoff = folder
        self.logln("room test handoff: %s" % folder)
        messagebox.showinfo(APP, "Test handoff for room %s:\n%s\n\nhandoff.json + results.template.json. Copy the template "
                                 "to results.json and record the walk test (or let 'Test in BO7' fill it). Nothing was "
                                 "built, installed or launched." % (room, folder))

    def import_bo7_room_test(self):
        if not self.proj:
            return
        path = filedialog.askopenfilename(parent=self.root, title="Select results.json from the room test folder",
                                          initialdir=self.last_handoff or None, filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            rep = M.import_room_results(self.proj, path, self.path)
        except (OSError, ValueError, KeyError, TypeError) as e:
            messagebox.showerror(APP, "Could not import BO7 test results:\n%s" % e)
            return
        self.marks = [(w, c, p) for w, c, p in rep["fails"]]
        self.nb.select(self.t_checks)
        self.checks.insert("1.0", "\n")
        lines = []
        for r in rep["rows"]:
            tag = {"Pass": "ok", "Fail": "bad", "Inconclusive": "warn"}[r["status"]]
            lines.append(("%s  %s%s\n    %s\n" % (r["status"].upper(), r["id"], " at %s" % r["position"] if r.get("position")
                                                 else "", r.get("note", "")), tag))
        for w in rep["warnings"]:
            lines.append(("!   %s\n" % w, "warn"))
        lines.append(("BO7 ROOM TEST %s (%s), build %s...: %d pass, %d fail, %d inconclusive\n" % (
            rep["room"], rep["date"] or "no date", rep["build_sha256"][:12],
            sum(r["status"] == "Pass" for r in rep["rows"]), sum(r["status"] == "Fail" for r in rep["rows"]),
            sum(r["status"] == "Inconclusive" for r in rep["rows"])), "info"))
        for t, tag in reversed(lines):
            self.checks.insert("1.0", t, tag)
        self.redraw()
        if rep["fails"]:
            self.focus_obj("walls", rep["fails"][0][0])
        self.set_status("Room test imported: %d failing wall(s) marked red on the map." % len(rep["fails"]))

    def selftest_marks(self):
        """failing walls from the import self-test: kronos\\geo_port_dbg\\<map>.json, or a pasted summary line"""
        if not self.proj:
            return
        d = M.selftest_dbg(self.proj["map"])
        text = simpledialog.askstring(APP, "Self-test summary line (blank = read %s):\n\n%s" % (
            d["path"], d["selftest"] or "(no summary stored for %s)" % self.proj["map"]), parent=self.root)
        if text is None:
            return
        marks, parsed, d = M.selftest_fail_marks(self.proj, text.strip() or None)
        self.marks = marks
        self.redraw()
        if parsed:
            msg = "walls %d/%d blocked, door %s, pad %s, nav rooms %d/%d; failing walls: %s" % (
                parsed["walls_blocked"], parsed["walls_tested"], parsed["door"], parsed["pad"], parsed["nav_ok"],
                parsed["nav_rooms"], ", ".join("%s x%d" % kv for kv in parsed["fail_walls"].items()) or "not named")
        else:
            msg = "no self-test summary found"
        self.checks.insert("1.0", "SELF-TEST %s: %s; %d wall(s) marked\n\n" % (self.proj["map"], msg, len(marks)),
                           "bad" if marks else "info")
        self.nb.select(self.t_checks)
        if marks:
            self.focus_obj("walls", marks[0][0])
        self.set_status("Self-test: %s" % msg)

    def clear_marks(self):
        self.marks = []
        self.redraw()

    # ------------------------------------------------------------------ properties
    def show_props(self):
        f = self.t_props
        for c in f.winfo_children():
            c.destroy()
        if not self.proj:
            return
        if not self.sel:
            ttk.Label(f, text="Click something on the map.", style="Dim.TLabel").pack(anchor="w", padx=8, pady=8)
            self.map_summary(f)
            return
        layer, oid = self.sel
        o = self.find(layer, oid)
        if o is None:
            return
        ttk.Label(f, text="%s  %s" % (layer.replace("_", " ").upper(), oid), style="Head.TLabel").pack(anchor="w", padx=8, pady=6)
        g = ttk.Frame(f)
        g.pack(fill="x", padx=8)
        self.fields = {}

        def row(label, key, value, picker=None, ro=False):
            r = len(self.fields)
            ttk.Label(g, text=label).grid(row=r, column=0, sticky="w", pady=2)
            v = tk.StringVar(value=str(value))
            e = ttk.Entry(g, textvariable=v, width=26, state="readonly" if ro else "normal")
            e.grid(row=r, column=1, sticky="we", padx=4)
            if picker:
                ttk.Button(g, text="Pick", command=lambda: Picker(self, picker[0], picker[1], lambda n: v.set(n),
                                                                  v.get())).grid(row=r, column=2)
            self.fields[key] = v

        if layer == "rooms":
            n = (self.res or {}).get("room_tiles", {}).get(oid, 0)
            nav = (self.res or {}).get("nav", {}).get(oid, {})
            for lab, val in (("Name", o["name"]), ("Zone", o["zone"]), ("Tiles", "%d of %d free" % (n, self.res["free"])),
                             ("Host navmesh", "%s on, %s off, %s not surveyed" % (nav.get("nav", "?"), nav.get("none", "?"),
                                                                                  nav.get("unknown", "?"))),
                             ("Floor", "%s x %s at z %s" % (o["bounds"]["x1"] - o["bounds"]["x0"],
                                                           o["bounds"]["y1"] - o["bounds"]["y0"], o["bounds"]["floor_z"]))):
                row(lab, lab, val, ro=True)
            ttk.Label(f, style="Dim.TLabel", wraplength=390, justify="left", text=(
                "Rooms stream one at a time in BO7: each must fit the free entities alone. Rooms are not moved here; "
                "their size comes from the BO3 map.")).pack(anchor="w", padx=8, pady=6)
            return
        if layer == "walls":
            row("Purpose (wall/block/platform/door)", "purpose", o["purpose"])
            row("Centre x", "x", o["center"][0])
            row("Centre y", "y", o["center"][1])
            row("Half length x", "hx", o["half"][0])
            row("Half length y", "hy", o["half"][1])
            row("Bottom z", "z0", o["band"][0])
            row("Top z", "z1", o["band"][1])
            row("Room", "room", o["room"], ro=True)
            row("Source", "src", o.get("src", ""), ro=True)
            tiles = [t for r in (self.plan or {}).get("rooms", []) for t in r["tiles"] if t["box"] == oid]
            ttk.Label(f, style="Dim.TLabel", wraplength=390, justify="left", text=(
                "%d BO7 collision tiles (%s). Tiles never turn: only unturned task_col / perk_machine_choice_clip "
                "clones block the player in BO7." % (len(tiles), ", ".join(sorted(set(t["cls"] for t in tiles))) or "-")
            )).pack(anchor="w", padx=8, pady=4)
        elif layer == "doors":
            row("Price", "price", o["price"])
            row("Trigger x", "x", o["trigger"]["center"][0])
            row("Trigger y", "y", o["trigger"]["center"][1])
            row("Zone A", "za", o["zone_a"], ro=True)
            row("Zone B", "zb", o["zone_b"], ro=True)
            if o.get("why"):
                row("Found as", "why", o["why"], ro=True)
            ttk.Label(f, text="Opens these rooms (pick 2, Ctrl-click):").pack(anchor="w", padx=8, pady=(6, 0))
            self.opens = tk.Listbox(f, selectmode="multiple", height=10, bg=PANEL, fg=FG, selectbackground="#0e7490",
                                    exportselection=False)
            ids = [r["id"] for r in self.proj["rooms"] if not r["id"].startswith("way_")]
            for i, rid in enumerate(ids):
                self.opens.insert("end", "%s  (%s)" % (rid, M.room_by_id(self.proj, rid)["zone"]))
                if rid in o["opens"]:
                    self.opens.selection_set(i)
            self.opens_ids = ids
            self.opens.pack(fill="x", padx=8)
            ttk.Label(f, style="Dim.TLabel", wraplength=390, justify="left", text=(
                "%d slab wall(s) block the doorway until bought; dragging the door moves them too. The collision pack "
                "opens a door when the play layer's door with the same zone pair is bought; prices go to "
                "data\\maps\\<map>_play.json for the play layer." % len(M.door_slabs(self.proj, oid)))).pack(
                anchor="w", padx=8, pady=4)
        elif layer == "buys":
            row("Kind", "kind", o["kind"])
            row("What (weapon)", "what", o["what"], ("weapon", "Pick a weapon"))
            row("Price", "price", o["price"])
            row("x", "x", o["pos"][0])
            row("y", "y", o["pos"][1])
            ttk.Label(f, style="Dim.TLabel", text="Kinds: " + ", ".join(M.BUY_KINDS)).pack(anchor="w", padx=8)
        elif layer == "perks":
            row("Perk", "perk", o["perk"], ("perk", "Pick a perk"))
            row("Name", "name", o.get("name", ""))
            row("x", "x", o["pos"][0])
            row("y", "y", o["pos"][1])
        elif layer in ("zombie_spawns", "player_spawns"):
            row("x", "x", o["pos"][0])
            row("y", "y", o["pos"][1])
            row("z", "z", o["pos"][2])
        elif layer == "props":
            pa = M.port_asset(o["bo3_model"], self.proj["map"], self.proj["bo7map"]) if o.get("bo3_model") else {}
            row("BO3 asset", "bo3", o.get("bo3_model") or "(placed here)", ro=True)
            row("Stand-in now", "now", M.prop_stand_in(self.proj, o) or "none", ro=True)
            row("Port path / score", "pp", "%s / %s" % (pa.get("path", "-"), pa.get("score", "-")), ro=True)
            row("This prop's BO7 model", "bo7_model", o.get("bo7_model", ""), ("model", "Pick a BO7 model"))
            row("x", "x", o["pos"][0])
            row("y", "y", o["pos"][1])
            row("Yaw", "yaw", o.get("yaw", 0))
            row("Scale", "scale", o.get("scale", 1.0))
            ttk.Label(f, style="Dim.TLabel", wraplength=390, justify="left", text=(
                "Props are visual only (BO7 props never block). Empty BO7 model = use the BO3 asset's stand-in (BO3 "
                "assets tab overrides it for every copy).")).pack(anchor="w", padx=8, pady=4)
        g.columnconfigure(1, weight=1)
        br = ttk.Frame(f)
        br.pack(fill="x", padx=8, pady=8)
        ttk.Button(br, text="Apply", style="Accent.TButton", command=self.apply_props).pack(side="left")
        ttk.Button(br, text="Delete", command=self.delete_sel).pack(side="left", padx=6)

    def map_summary(self, f):
        P = self.proj
        txt = ("%s on %s (%s)\n\n%d rooms, %d walls, %d doors, %d buy spots, %d perks, %d zombie spawns, %d player "
               "spawns, %d props\n\nBase plan: %s\nProbe: %s\nBO3 assets: %s\nTest switch: %s" % (
                   P["title"], P.get("bo7_title"), P["bo7map"], len(P["rooms"]), len(P["walls"]), len(P["doors"]),
                   len(P["buys"]), len(P["perks"]), len(P["zombie_spawns"]), len(P["player_spawns"]), len(P["props"]),
                   P["base_plan"], M.probe_path(P["bo7map"]), M.asset_port_source(), self.test_state_text()))
        ttk.Label(f, text=txt, wraplength=390, justify="left").pack(anchor="w", padx=8, pady=4)

    def apply_props(self):
        layer, oid = self.sel
        o = self.find(layer, oid)
        F = {k: v.get().strip() for k, v in self.fields.items()}
        self.edit("edit %s %s" % (layer, oid))
        try:
            if layer == "walls":
                if F["purpose"] not in ("wall", "block", "platform", "door"):
                    raise ValueError("purpose must be wall, block, platform or door")
                o["purpose"] = F["purpose"]
                o["center"][0], o["center"][1] = float(F["x"]), float(F["y"])
                o["half"][0], o["half"][1] = max(1.0, float(F["hx"])), max(1.0, float(F["hy"]))
                o["band"] = [float(F["z0"]), float(F["z1"])]
                o["room"] = M.nearest_room(self.proj["rooms"], o["center"][0], o["center"][1])
                if o.get("src") == "bo3":
                    o["src"] = "bo3 edited"
            elif layer == "doors":
                o["price"] = int(float(F["price"]))
                dx = float(F["x"]) - o["trigger"]["center"][0]
                dy = float(F["y"]) - o["trigger"]["center"][1]
                if dx or dy:
                    M.move_obj(self.proj, "doors", o, dx, dy)
                picked = [self.opens_ids[i] for i in self.opens.curselection()]
                if picked and picked != o["opens"]:
                    if len(picked) != 2:
                        raise ValueError("a door opens exactly 2 rooms (Ctrl-click two)")
                    M.set_door_opens(self.proj, o, picked)
            elif layer == "buys":
                if F["kind"] not in M.BUY_KINDS:
                    raise ValueError("kind must be one of: " + ", ".join(M.BUY_KINDS))
                o.update(kind=F["kind"], what=F["what"], price=int(float(F["price"])))
                M.move_obj(self.proj, layer, o, float(F["x"]) - o["pos"][0], float(F["y"]) - o["pos"][1])
            elif layer == "perks":
                o.update(perk=F["perk"], name=F["name"])
                M.move_obj(self.proj, layer, o, float(F["x"]) - o["pos"][0], float(F["y"]) - o["pos"][1])
            elif layer in ("zombie_spawns", "player_spawns"):
                o["pos"][2] = float(F["z"])
                M.move_obj(self.proj, layer, o, float(F["x"]) - o["pos"][0], float(F["y"]) - o["pos"][1])
            elif layer == "props":
                o.update(bo7_model=F["bo7_model"], yaw=float(F["yaw"]), scale=float(F["scale"]))
                M.move_obj(self.proj, layer, o, float(F["x"]) - o["pos"][0], float(F["y"]) - o["pos"][1])
        except (ValueError, KeyError) as e:
            self.proj = self.undo.pop()
            messagebox.showerror(APP, "Not applied: %s" % e)
            return
        self.show_props()
        self.recheck()

    # ------------------------------------------------------------------ BO3 assets
    def fill_assets(self):
        self.at.delete(*self.at.get_children())
        if not self.proj:
            return
        self.asset_src.configure(text="Stand-ins from %s. Double-click a row to override the pick for every copy in "
                                      "this map." % M.asset_port_source())
        for a in M.bo3_assets(self.proj):
            self.at.insert("", "end", iid=a["bo3"], text=a["bo3"], values=(
                a["count"], a["path"], a["override"] or a["bo7_name"] or "-", a["score"], a["override"] and "yes" or ""))

    def asset_info(self):
        s = self.at.selection()
        if s:
            r = M.port_asset(s[0], self.proj["map"], self.proj["bo7map"])
            self.asset_why.configure(text="%s: %s (%s)" % (s[0], r.get("reason", ""), r.get("from", "")))

    def asset_override(self):
        s = self.at.selection()
        if not s:
            return
        name = s[0]

        def pick(n):
            self.edit("override %s -> %s" % (name, n))
            self.proj.setdefault("asset_overrides", {})[name] = n
            self.fill_assets()
            self.redraw()
        Picker(self, "model", "BO7 stand-in for %s" % name, pick)

    def asset_clear(self):
        s = self.at.selection()
        if s and s[0] in self.proj.get("asset_overrides", {}):
            self.edit("clear override %s" % s[0])
            del self.proj["asset_overrides"][s[0]]
            self.fill_assets()
            self.redraw()

    def asset_show(self):
        s = self.at.selection()
        if s:
            self.hl_model = s[0]
            self.lv["props"].set(True)
            self.redraw()

    def scan_source_asset_folder(self, *, with_names=False):
        """Index candidate source files by model/texture stem; never parses or installs them."""
        if not self.proj:
            return
        root = filedialog.askdirectory(parent=self.root, title="Choose an extracted source asset folder")
        if not root:
            return
        tables = ()
        if with_names:
            tables = filedialog.askopenfilenames(parent=self.root, title="Choose hash,name CSV tables",
                                                 filetypes=[("Hash name CSV", "*.csv")])
            if not tables:
                return
        project = self.proj
        assets = [asset.get("bo3", "") for asset in M.bo3_assets(project)]
        self.set_status("Indexing source model and texture filenames ...")

        def work():
            formats = {
                ".xmodel_export": ("model", "CoD text model export"),
                ".cast": ("model", "Cast model export"),
                ".obj": ("model", "Wavefront OBJ"),
                ".glb": ("model", "glTF binary"),
                ".gltf": ("model", "glTF JSON"),
                ".mtl": ("material", "Wavefront material reference"),
                ".png": ("texture", "PNG texture"),
                ".tga": ("texture", "TGA texture"),
                ".dds": ("texture", "DDS texture"),
            }
            index = {}
            try:
                for current, dirs, names in os.walk(root):
                    dirs[:] = [d for d in dirs if d.lower() not in (".git", "node_modules", "__pycache__")]
                    for name in names:
                        ext = os.path.splitext(name)[1].lower()
                        if ext not in formats:
                            continue
                        stem = name[:-len(ext)].casefold()
                        index.setdefault(stem, []).append({
                            "path": os.path.join(current, name),
                            "kind": formats[ext][0],
                            "format": formats[ext][1],
                        })
                file_count = sum(map(len, index.values()))
                names = map_asset_names.load_names(tables, [*index, *assets]) if tables else {}
                resolved = map_asset_names.apply_aliases(index, names)
                for items in index.values():
                    items.sort(key=lambda item: (item["format"], item["path"].casefold()))
                self.q.put((self._source_asset_scan_done, (project, root, index, names, file_count, resolved)))
            except (OSError, UnicodeError, csv.Error) as exc:
                self.q.put((self._source_asset_scan_failed, (str(exc),)))

        threading.Thread(target=work, daemon=True).start()

    def _source_asset_scan_done(self, project, root, index, names, file_count, resolved):
        if self.proj is not project:
            return
        self.source_asset_root = root
        self.source_asset_index = index
        self.source_asset_names = names
        assets = M.bo3_assets(project)
        matches = [map_asset_names.matched_files(index, asset.get("bo3", ""), names) for asset in assets]
        model_matches = sum(any(item["kind"] == "model" for item in items) for items in matches)
        texture_matches = sum(any(item["kind"] == "texture" for item in items) for items in matches)
        material_matches = sum(any(item["kind"] == "material" for item in items) for items in matches)
        self.asset_src.configure(text=(
            "Stand-ins from %s. Source folder indexed: %s (%d filenames; model stems %d/%d, texture stems %d, "
            "material stems %d; hashed filenames resolved %d). Report scope: placed BO3 prop models only." %
            (M.asset_port_source(), root, file_count, model_matches, len(assets),
             texture_matches, material_matches, resolved)))
        self.set_status("Source filenames indexed: %d model, %d texture, %d material stem matches." %
                        (model_matches, texture_matches, material_matches))

    def _source_asset_scan_failed(self, error):
        self.set_status("Source asset scan failed.")
        messagebox.showerror(APP, "Could not scan that folder:\n%s" % error)

    def export_asset_dependencies(self):
        """Export the source-to-BO7 stand-in inventory, including unresolved future assets."""
        if not self.proj:
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Export map asset dependency report",
            initialfile="%s_asset_dependencies.csv" % (self.proj.get("map") or "map"),
            defaultextension=".csv",
            filetypes=[("CSV spreadsheet", "*.csv")],
        )
        if not path:
            return
        fields = ("map", "host_map", "dependency_scope", "source_model", "source_model_resolved_name", "placements", "route_now", "bo7_standin",
                  "match_score", "match_reason", "match_source", "override", "source_file_formats",
                  "source_model_status", "source_model_paths", "source_texture_count", "source_texture_paths",
                  "source_material_paths", "limitation")
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                for asset in M.bo3_assets(self.proj):
                    route = asset.get("path", "future")
                    override = asset.get("override", "")
                    source_model = asset.get("bo3", "")
                    source_files = map_asset_names.matched_files(
                        self.source_asset_index, source_model, self.source_asset_names)
                    resolved = self.source_asset_names.get(map_asset_names.asset_hash(source_model), "")
                    if resolved.startswith(("=", "+", "-", "@")):
                        resolved = "'" + resolved
                    source_models = [item for item in source_files if item["kind"] == "model"]
                    source_textures = [item for item in source_files if item["kind"] == "texture"]
                    source_materials = [item for item in source_files if item["kind"] == "material"]
                    writer.writerow({
                        "map": self.proj.get("title") or self.proj.get("map", ""),
                        "host_map": self.proj.get("bo7_title") or self.proj.get("bo7map", ""),
                        "dependency_scope": "placed BO3 prop models from Map Maker asset list",
                        "source_model": source_model,
                        "source_model_resolved_name": resolved,
                        "placements": asset.get("count", 0),
                        "route_now": route,
                        "bo7_standin": override or asset.get("bo7_name", ""),
                        "match_score": asset.get("score", 0),
                        "match_reason": asset.get("reason", ""),
                        "match_source": asset.get("from", ""),
                        "override": override,
                        "source_file_formats": "; ".join(sorted({item["format"] for item in source_files})),
                        "source_model_status": "candidate file found" if source_models else "not found",
                        "source_model_paths": "; ".join(item["path"] for item in source_models),
                        "source_texture_count": len(source_textures),
                        "source_texture_paths": "; ".join(item["path"] for item in source_textures),
                        "source_material_paths": "; ".join(item["path"] for item in source_materials),
                        "limitation": ("BO7 stand-in; not the source model" if route == "substitute"
                                       else "source asset retained for a future supported loader"),
                    })
        except OSError as exc:
            messagebox.showerror(APP, "Could not write the dependency report:\n%s" % exc)
            return
        source_status = ("Source filenames matched from %s." % self.source_asset_root
                         if self.source_asset_index else "No source folder scan has been run.")
        messagebox.showinfo(APP, "Asset dependency CSV saved:\n%s\n\n%s\nFile matches are filename-based; this does not validate or load those assets." %
                            (path, source_status))

    def export_real_art_previews(self):
        """Convert exact-name source model matches to offline GLBs; does not install or load them in BO7."""
        if not self.proj or not self.path:
            return
        if not self.source_asset_root or not os.path.isdir(self.source_asset_root):
            messagebox.showinfo(APP, "Run Scan source asset folder... first and choose the folder containing extracted BO3 model exports.")
            return
        if not messagebox.askyesno(
                APP,
                "Convert exact-name matches for the placed BO3 props to GLB previews?\n\n"
                "This reads the selected source folder and writes previews plus a manifest under the map-export workspace. "
                "It does not modify the source files, install assets, or make BO7 load them. Existing previews with the "
                "same model names will be replaced."):
            return
        self.save()
        cmd = py_cmd() + [os.path.join(HERE, "bo3_real_art_preview.py"), self.path,
                          "--source-root", self.source_asset_root]

        def done(code, lines):
            summary = next((line for line in reversed(lines) if line.startswith("SUMMARY:")), "See the Log tab for the report.")
            if code == 0:
                messagebox.showinfo(APP, "Offline real-art previews finished.\n\n%s\n\nThese GLBs are for visual review and handoff; BO7 still needs a supported model loader/linker to show them in a match." % summary)
            else:
                messagebox.showerror(APP, "Real-art preview conversion failed. See the Log tab.\n\n%s" % summary)
        self.run_cmd(cmd, "Convert placed BO3 source models to GLB previews", done)

    # ------------------------------------------------------------------ settings
    def settings(self):
        if not self.proj:
            return
        P = self.proj
        w = tk.Toplevel(self.root)
        w.title("Map settings")
        w.configure(bg=BG)
        w.transient(self.root)
        vals = {}
        rows = (("BO7 anchor x y z (where the BO3 start lands)", "anchor", " ".join("%g" % v for v in P["anchor_bo7"])),
                ("Layout yaw (0/90/180/270; background only)", "yaw", P.get("yaw", 0)),
                ("Entity cap", "cap", P["budget"]["cap"]), ("Host map entities", "base", P["budget"]["base"]),
                ("Visible layer entities", "visible", P["budget"]["visible"]),
                ("Stream radius", "radius", P["budget"]["radius"]))
        for i, (lab, k, v) in enumerate(rows):
            ttk.Label(w, text=lab).grid(row=i, column=0, sticky="w", padx=8, pady=3)
            vals[k] = tk.StringVar(value=str(v))
            ttk.Entry(w, textvariable=vals[k], width=24).grid(row=i, column=1, padx=8)
        ttk.Label(w, text=P.get("anchor_note", ""), style="Dim.TLabel", wraplength=480).grid(
            row=len(rows), column=0, columnspan=2, padx=8, pady=6, sticky="w")

        def ok():
            try:
                a = [float(t) for t in vals["anchor"].get().replace(",", " ").split()][:3]
                if len(a) != 3:
                    raise ValueError("anchor needs x y z")
                yaw = int(float(vals["yaw"].get())) % 360
                b = {k: int(float(vals[k].get())) for k in ("cap", "base", "visible", "radius")}
            except ValueError as e:
                messagebox.showerror(APP, str(e), parent=w)
                return
            self.edit("map settings")
            P["anchor_bo7"], P["yaw"] = a, yaw
            P["budget"].update(b)
            w.destroy()
            self.recheck(now=True)
        def auto():
            res = M.auto_anchor(P)
            if res is None:
                messagebox.showinfo(APP, "No probe navmesh for %s yet." % P["bo7map"], parent=w)
                return
            lines = ["Now: %.0f%% of room floor on navmesh (start room %.0f%%)" % (
                100 * res["current"]["total"], 100 * res["current"]["start"])]
            for y, r in sorted(res["per_yaw"].items()):
                lines.append("yaw %d: %.0f%% (start room %.0f%%) at %s" % (
                    y, 100 * r["score"]["total"], 100 * r["score"]["start"], " ".join("%g" % v for v in r["anchor_bo7"])))
            b0 = res["best_yaw0"]
            if not messagebox.askyesno(APP, "\n".join(lines) + "\n\nUse the best yaw 0 spot (%.0f%%)?\n(Other yaws would "
                                       "turn every tile, which loses BO7 player collision.) It is also written where "
                                       "harvest_pack build reads it; press Build pack after." % (100 * b0["score"]["total"]),
                                       parent=w):
                return
            self.edit("auto anchor")
            p, _out = M.apply_auto_anchor(P, res)
            vals["anchor"].set(" ".join("%g" % v for v in P["anchor_bo7"]))
            vals["yaw"].set("0")
            self.logln("auto anchor -> %s (%s)" % (P["anchor_bo7"], p))
            self.recheck(now=True)
        ttk.Button(w, text="Auto anchor", command=auto).grid(row=len(rows) + 1, column=0, sticky="w", padx=8, pady=8)
        ttk.Button(w, text="OK", style="Accent.TButton", command=ok).grid(row=len(rows) + 1, column=1, sticky="e", padx=8, pady=8)

    # ------------------------------------------------------------------ build / test
    def build_pack(self):
        if not self.proj:
            return
        if self.proj.get("builder") not in ("harvest_pack", "import_pack"):
            messagebox.showinfo(APP, "This project has no pack builder.")
            return
        bad = [t for lv, t in (self.res or {}).get("lines", []) if lv == "bad"]
        if bad and not messagebox.askyesno(APP, "The checks found problems:\n\n- %s\n\nBuild anyway?" % "\n- ".join(bad[:6])):
            return
        self.save()
        self.wall_check_before_build(copy.deepcopy(self.proj))   # 12-01: warning only, never stops the build

        def done(code, lines):
            self.refresh_test_button()
            messagebox.showinfo(APP, "Pack built and checked (compile, GetZero 0). Next: Test in BO7." if code == 0
                                else "Build FAILED - see the Log tab.")
        self.run_cmd(py_cmd() + [os.path.join(HERE, "map_maker_core.py"), "build", self.path], "Build pack", done)

    def show_full_map_preflight(self, manifest_path="", from_export=False):
        if not self.proj:
            messagebox.showinfo(APP, "Open a map project first.", parent=self.root)
            return
        import full_map_preflight as port
        from tkinter.scrolledtext import ScrolledText

        path = manifest_path or self.port_bundle_path
        lookup = (lambda name: map_asset_names.matched_files(self.source_asset_index, name, self.source_asset_names)) if self.source_asset_root else None
        try:
            if path:
                report = port.audit_manifest(self.proj, path, asset_lookup=lookup)
            else:
                report = port.audit(self.proj, asset_lookup=lookup)
            body = port.text(report)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.port_bundle_path = ""
            body = "Bundle not checked: %s\n\n%s" % (exc, port.text(port.audit(self.proj, asset_lookup=lookup)))
        else:
            self.port_bundle_path = path
        if from_export:
            self.log.insert("end", "\n" + body + "\n")
            self.log.see("end")
            return

        win = tk.Toplevel(self.root)
        win.title("Full Map Port Preflight (Offline)")
        win.geometry("900x650")
        tools = ttk.Frame(win, padding=8)
        tools.pack(fill="x")
        def choose_bundle():
            selected = filedialog.askopenfilename(parent=win, title="Choose the matching visual bundle manifest.json",
                                                   filetypes=[("Bundle manifest", "manifest.json")])
            if selected:
                win.destroy()
                self.show_full_map_preflight(selected)
        ttk.Button(tools, text="Check a visual bundle…", command=choose_bundle).pack(side="left")
        for label, filename in (("Barrel Writer", "barrel_writer_studio.pyw"), ("Barrel Preview", "prop_preview.pyw"),
                                ("Barrel Validator", "barrel_validate_studio.pyw")):
            ttk.Button(tools, text=label, command=lambda f=filename, t=label: self.run_cmd(
                py_cmd() + [os.path.join(HERE, f)], t)).pack(side="left", padx=4)
        display = ScrolledText(win, wrap="word", padx=12, pady=12, bg=PANEL, fg=FG)
        display.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        display.insert("1.0", body)
        display.configure(state="disabled")

    def export_3d(self):
        """11-30: OFFLINE 3D export - the real source meshes per room in BO7 world coordinates (visual_bundle.py), then
        BO7-ready model data with LODs, collision and texture sets (model_convert.py). Writes only under the map export
        folder; nothing is installed or loaded in the game."""
        if not self.proj:
            return
        self.save()
        project_path = self.path
        export_project = self.proj
        barn_preview = (self.proj.get("map") == "imp_harvest_lf" and self.proj.get("yaw", 0) == 0
                        and sum(r.get("id") == "barn" for r in self.proj.get("rooms", [])) == 1)
        colour_summary = ""
        manifest_path = ""

        def open_barn():
            def previewed(code, _lines):
                if code != 0:
                    messagebox.showwarning(APP, "The 3D export is intact, but the Barn preview could not open. See Log for details.")

            self.run_cmd(py_cmd() + [os.path.join(HERE, "harvest_barn_preview", "build_and_open.py"),
                                     os.path.dirname(HERE), project_path, manifest_path],
                         "3D export: offline Barn preview", previewed)

        def finish_export(last, check_summary, check_ok):
            if not check_ok:
                messagebox.showwarning(APP, "3D export files were written. The model bundle check did not pass.\n\n%s\nSee Log for details." % check_summary)
                return
            if manifest_path and self.proj is export_project:
                self.show_full_map_preflight(manifest_path, from_export=True)
            summary = "3D export done (offline data, not loaded by BO7 yet).\n\n%s\n%s\n%s" % (last, colour_summary, check_summary)
            if barn_preview and manifest_path and self.proj is export_project and os.path.isfile(os.path.join(HERE, "harvest_barn_preview", "build_and_open.py")):
                if messagebox.askyesno(APP, summary + "\n\nOpen the textured Barn preview now?"):
                    open_barn()
            else:
                messagebox.showinfo(APP, summary)

        def converted(code, lines):
            last = next((ln for ln in reversed(lines) if ln.startswith("bw_models")), "")
            if code != 0:
                messagebox.showinfo(APP, "3D export: the model conversion FAILED - see the Log tab.\n%s" % colour_summary)
                return

            def checked(check_code, check_lines):
                result = next((ln for ln in reversed(check_lines) if ln.startswith("model_bundle_check: ")), "")
                uv_warnings = sum(ln.startswith("!") and "UVs damaged" in ln for ln in check_lines)
                summary = result or "Model bundle check incomplete (no summary received)."
                if uv_warnings:
                    summary += "\nUV damage warnings: %d. See Log for rooms, LODs, and counts." % uv_warnings
                else:
                    summary += "\nSee Log for check details."
                finish_export(last, summary, check_code == 0 and bool(result))

            self.run_cmd(py_cmd() + [os.path.join(HERE, "model_bundle_check.py"), "check",
                                     os.path.join(os.path.dirname(manifest_path), "bw_models")],
                         "3D export: check model bundle", checked)

        def exported(code, lines):
            nonlocal colour_summary, manifest_path
            if code != 0:
                messagebox.showinfo(APP, "3D export FAILED - see the Log tab.")
                return
            colour_summary = next((ln for ln in reversed(lines) if ln.startswith("base-colour check:")),
                                  "Base-colour check unavailable.") + " (See Log for details.)"
            prefix = "visual bundle manifest: "
            manifest_path = next((ln[len(prefix):] for ln in reversed(lines) if ln.startswith(prefix)), "")
            if not manifest_path or not os.path.isfile(manifest_path):
                messagebox.showwarning(APP, "3D export did not return a readable visual bundle manifest. See Log.")
                return
            self.run_cmd(py_cmd() + [os.path.join(HERE, "model_convert.py"), "convert", manifest_path],
                         "3D export: models (LODs, collision, textures)", converted)
        self.run_cmd(py_cmd() + [os.path.join(HERE, "visual_bundle.py"), "export", project_path],
                     "3D export: visual bundle (rooms in BO7 coordinates)", exported)

    def show_port_pathways(self):
        """Explain which map content the current BO7/Kronos path can actually load."""
        text = (
            "PLAYABLE IN BO7 NOW\n"
            "• Build pack makes a scripted overlay on a selected BO7 host map.\n"
            "• The overlay can use BO7 props as visible stand-ins, BO7 collision brushes, "
            "doors/buy/perk/spawn logic, and the host map's own ground and zombie navmesh.\n"
            "• This gives a playable approximation of the imported layout; it is not a new native map.\n\n"
            "SOURCE CONTENT TO KEEP FOR A FUTURE LOADER\n"
            "• 3D export writes the imported room meshes in BO7 coordinates and converted model "
            "reference data (LODs, collision and textures) under the map-export workspace.\n"
            "• Those exports are offline assets. Current Kronos does not load custom map meshes, "
            "materials, world zones, or a custom navmesh, so exporting them does not make them appear in game.\n\n"
            "PUBLIC TOOL CHECK\n"
            "• Hina's current public progress describes a BOIII → MW2019 → BO7 route with streamed assets, BO3 models/effects, lighting, map entities and gameplay conversion in development. No downloadable BO7 build or exact input contract is public yet.\n"
            "• Public x64 ZoneTool supports BO3/T7 dumping only; it is not a BO7 linker.\n"
            "• Atian's BO7 support lists selected script/operator/audio pools, not map geometry.\n\n"
            "SUGGESTED WORKFLOW\n"
            "1. Import a map mesh and add marker data where needed.\n"
            "2. Use Checks to fix blocked rooms, unreachable areas and placements outside the host navmesh.\n"
            "3. Build pack, then test one room/section on its BO7 host map.\n"
            "4. In BO3 assets, scan an extracted source folder and export the dependency CSV.\n"
            "5. Run 3D export to preserve the source visuals. Use Write BO7 mesh-stream prototype... to experiment with known streamed geometry fields and verify them offline.\n"
            "6. Prepare the BO3 FastFile manifest for the future ZoneTool route.\n\n"
            "See docs/bo7_map_asset_pathways.md for public sources, Hina's BO7 progress links, the handoff bundle, and the current loader boundary."
        )
        messagebox.showinfo(APP + " — BO7 paths", text)

    def import_map(self, path=None, preset=None):
        """one click: mesh file -> rooms / walls / spawns / props -> best host + auto anchor -> project opened.
        11-30: path / preset (title, units, up, markers, ground) come from 'From game tool...' (import_sources.py)."""
        preset = preset or {}
        if path is None and not self.confirm_discard():
            return
        p = path or filedialog.askopenfilename(
            title="Choose a map mesh or BO3 Radiant source",
            filetypes=[("Map files", "*.map *.obj *.glb *.gltf *.cast *.semodel *.xmodel_export *.psk *.pskx *.fbx "
                                     "*.usda *.usd *.usdc *.usdz *.ply *.stl *.dae *.abc *.uemodel"),
                       ("All files", "*.*")])
        if not p:
            return
        if os.path.splitext(p)[1].lower() == ".map":
            self.import_from_source(p)
            return
        w = tk.Toplevel(self.root)
        w.title("Import map")
        w.configure(bg=BG)
        w.transient(self.root)
        v = {"title": tk.StringVar(value=preset.get("title") or os.path.splitext(os.path.basename(p))[0]),
             "units": tk.StringVar(value=preset.get("units", "auto")), "up": tk.StringVar(value=preset.get("up", "auto")),
             "floor_facing": tk.StringVar(value="auto"), "markers": tk.StringVar(value=preset.get("markers", "")),
             "margin": tk.StringVar(value="384"), "ground": tk.StringVar(value=preset.get("ground", "auto"))}
        crop_on = tk.BooleanVar(value=False)
        crop_values = [tk.StringVar(value="") for _ in range(4)]
        rows = (("Title", "title", None), ("Units (auto: metres if small)", "units", ["auto", "m", "cm", "in"]),
                ("Up axis (auto: Y for obj / glb)", "up", ["auto", "y", "z"]),
                ("Floor face direction (auto detects export winding)", "floor_facing", ["auto", "up", "down"]),
                ("Markers JSON (start, zombie spots, doors, props, optional area crop)", "markers", None),
                ("Ground margin around the map (units)", "margin", None),
                ("Ground plane around it (off for ships / interiors)", "ground", ["auto", "on", "off"]))
        for i, (lab, k, opts) in enumerate(rows):
            ttk.Label(w, text=lab).grid(row=i, column=0, sticky="w", padx=8, pady=3)
            if opts:
                ttk.Combobox(w, textvariable=v[k], values=opts, state="readonly", width=30).grid(row=i, column=1, padx=8)
            else:
                ttk.Entry(w, textvariable=v[k], width=34).grid(row=i, column=1, padx=8)
        ttk.Button(w, text="...", command=lambda: v["markers"].set(filedialog.askopenfilename(
            parent=w, filetypes=[("Markers", "*.json")]) or v["markers"].get())).grid(row=4, column=2, padx=4)
        crop_row = len(rows)
        ttk.Checkbutton(w, text="Use play-area crop (game units)", variable=crop_on).grid(
            row=crop_row, column=0, sticky="w", padx=8, pady=3)
        crop_frame = ttk.Frame(w)
        crop_frame.grid(row=crop_row, column=1, sticky="w", padx=8, pady=3)
        crop_entries = []
        for idx, var in enumerate(crop_values):
            entry = ttk.Entry(crop_frame, textvariable=var, width=9, state="disabled")
            entry.grid(row=0, column=idx, padx=(0, 4))
            crop_entries.append(entry)
        ttk.Label(w, style="Dim.TLabel", text="x0   y0   x1   y1; source outside the box is discarded").grid(
            row=crop_row + 1, column=1, sticky="w", padx=8)

        def set_crop_state(*_args):
            state = "normal" if crop_on.get() else "disabled"
            for entry in crop_entries:
                entry.configure(state=state)

        crop_on.trace_add("write", set_crop_state)
        ttk.Label(w, style="Dim.TLabel", wraplength=520, justify="left", text=(
            "What you get in BO7: invisible collision walls (BO7 brush clones) where the map's walls are, BO7 "
            "look-alike props, zombies on the host map's own ground and navmesh. The map's own look (models, "
            "textures, lighting) can't be loaded into BO7 yet. Crop bounds are in converted game units; using them "
            "with markers creates a separate cropped marker copy and leaves your original file unchanged.")).grid(
                row=crop_row + 2, column=0, columnspan=3, padx=8, pady=6)

        def go():
            key = map_key(v["title"].get())
            out = os.path.join(M.MAPS_DIR, key + ".json")
            area = None
            if crop_on.get():
                raw_area = [item.get().strip() for item in crop_values]
                if not all(raw_area):
                    messagebox.showerror(APP, "Enter all four crop bounds: x0, y0, x1, y1.", parent=w)
                    return
                try:
                    area = [float(item) for item in raw_area]
                except ValueError:
                    messagebox.showerror(APP, "Crop bounds must be numbers.", parent=w)
                    return
                if area[2] <= area[0] or area[3] <= area[1]:
                    messagebox.showerror(APP, "Crop bounds need x1 > x0 and y1 > y0.", parent=w)
                    return
            cmd = py_cmd() + [os.path.join(HERE, "map_import.py"), "import", p, "--name", key, "--title", v["title"].get(),
                              "--units", v["units"].get(), "--up", v["up"].get(), "--margin", v["margin"].get() or "384",
                              "--floor-facing", v["floor_facing"].get(), "--ground-plane", v["ground"].get(),
                              "--out", out]
            if v["markers"].get():
                markers_path = v["markers"].get()
                if area is not None:
                    try:
                        with open(markers_path, encoding="utf-8") as f:
                            markers_data = json.load(f)
                    except (OSError, ValueError) as e:
                        messagebox.showerror(APP, "Could not read the marker JSON to apply the crop:\n%s" % e, parent=w)
                        return
                    if not isinstance(markers_data, dict):
                        messagebox.showerror(APP, "Marker JSON must contain an object at its top level.", parent=w)
                        return
                    markers_data["area"] = area
                    os.makedirs(M.MAPS_DIR, exist_ok=True)
                    markers_path = os.path.join(M.MAPS_DIR, "%s_markers_crop_%s.json" % (key, uuid.uuid4().hex[:8]))
                    try:
                        with open(markers_path, "w", encoding="utf-8", newline="\n") as f:
                            json.dump(markers_data, f, ensure_ascii=False, indent=2)
                            f.write("\n")
                    except OSError as e:
                        messagebox.showerror(APP, "Could not save the cropped marker copy:\n%s" % e, parent=w)
                        return
                cmd += ["--markers", markers_path]
            elif area is not None:
                cmd += ["--area"] + [str(value) for value in area]
            w.destroy()
            self.run_cmd(cmd, "Import map", lambda code, lines: self.open_path(out) if code == 0 else
                         messagebox.showerror(APP, "Import failed - see the Log tab."))
        ttk.Button(w, text="Import", style="Go.TButton", command=go).grid(
            row=crop_row + 3, column=1, sticky="e", padx=8, pady=8)

    def import_from_source(self, path=None):
        """Read a source map or tool export, then open Import map with its units and markers."""
        if path is None and not self.confirm_discard():
            return
        try:
            import import_sources as S
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "tools\\import_sources.py could not be loaded: %s" % e)
            return
        keys = list(S.SOURCES)
        labels = [S.SOURCES[k][0] for k in keys]
        w = tk.Toplevel(self.root)
        w.title("Import from a game tool")
        w.configure(bg=BG)
        w.transient(self.root)
        v = {"src": tk.StringVar(value=labels[0]), "path": tk.StringVar(value=path or ""), "models": tk.StringVar(),
             "units": tk.StringVar(value="auto"), "sky": tk.BooleanVar(value=False),
             "ents": tk.BooleanVar(value=True), "crop": tk.BooleanVar(value=True), "found": tk.StringVar(value="")}
        ttk.Label(w, text="Source game / tool").grid(row=0, column=0, sticky="w", padx=8, pady=4)
        ttk.Combobox(w, textvariable=v["src"], values=labels, state="readonly", width=70).grid(
            row=0, column=1, columnspan=3, sticky="w", padx=8)
        how = tk.Text(w, height=9, width=96, wrap="word", bg=PANEL, fg=FG, relief="flat", font=("Segoe UI", 9))
        how.grid(row=1, column=0, columnspan=4, padx=8, pady=4, sticky="we")

        def key():
            return keys[labels.index(v["src"].get())] if v["src"].get() in labels else "auto"

        def show_how(*_a):
            k = key()
            lab, eng, text, pick = S.SOURCES[k]
            how.configure(state="normal")
            how.delete("1.0", "end")
            how.insert("end", "%s   [engine: %s]   pick: %s\n\n%s" % (lab, eng, pick, text))
            how.configure(state="disabled")
        v["src"].trace_add("write", show_how)
        show_how()

        def detect(*_a):
            p = v["path"].get().strip()
            if not p or not os.path.exists(p):
                v["found"].set("")
                return
            try:
                r = S.detect(p)
            except Exception as e:  # noqa: BLE001
                v["found"].set("detect failed: %s" % e)
                return
            if r["source"]:
                v["found"].set("Looks like: %s\nMain file: %s%s" % (S.SOURCES[r["source"]][0], r["main"],
                               ("\nEntities: %s" % r["entities"]) if r.get("entities") else ""))
                if key() == "auto":
                    v["src"].set(S.SOURCES[r["source"]][0])
            else:
                v["found"].set("Not recognised: %s. Pick the Source game by hand." % " ".join(r["notes"]))

        ttk.Label(w, text="Export (file or folder)").grid(row=2, column=0, sticky="w", padx=8, pady=3)
        pe = ttk.Entry(w, textvariable=v["path"], width=70)
        pe.grid(row=2, column=1, sticky="w", padx=8)
        pe.bind("<Return>", detect)
        pe.bind("<FocusOut>", detect)
        ttk.Button(w, text="File...", command=lambda: (v["path"].set(filedialog.askopenfilename(parent=w, filetypes=[
            ("Tool exports", "*.glb *.gltf *.obj *.map *.cast *.semodel *.xmodel_export *.psk *.pskx *.usda *.usd "
                             "*.usdc *.usdz *.fbx *.json *.ply *.stl *.dae *.abc *.uemodel *.wld"),
            ("All files", "*.*")]) or v["path"].get()), detect())).grid(row=2, column=2, padx=2)
        ttk.Button(w, text="Folder...", command=lambda: (v["path"].set(filedialog.askdirectory(parent=w) or v["path"].get()),
                                                         detect())).grid(row=2, column=3, padx=2)
        ttk.Label(w, textvariable=v["found"], style="Dim.TLabel", wraplength=700, justify="left").grid(
            row=3, column=0, columnspan=4, sticky="w", padx=8)
        ttk.Label(w, text="Models folder (Radiant .map / FModel JSON)").grid(row=4, column=0, sticky="w", padx=8, pady=3)
        ttk.Entry(w, textvariable=v["models"], width=70).grid(row=4, column=1, sticky="w", padx=8)
        ttk.Button(w, text="Folder...", command=lambda: v["models"].set(
            filedialog.askdirectory(parent=w) or v["models"].get())).grid(row=4, column=2, padx=2)
        ttk.Label(w, text="Units of the export").grid(row=5, column=0, sticky="w", padx=8, pady=3)
        ttk.Combobox(w, textvariable=v["units"], values=["auto", "m", "cm", "in"], state="readonly", width=10).grid(
            row=5, column=1, sticky="w", padx=8)
        opts = ttk.Frame(w)
        opts.grid(row=6, column=0, columnspan=4, sticky="w", padx=8, pady=3)
        ttk.Checkbutton(opts, text="Spawns / perks / doors from the map's entities", variable=v["ents"]).pack(side="left")
        ttk.Checkbutton(opts, text="Crop to the play area (spawns + 2048)", variable=v["crop"]).pack(side="left", padx=10)
        ttk.Checkbutton(opts, text="Keep the sky", variable=v["sky"]).pack(side="left")
        ttk.Label(w, style="Dim.TLabel", wraplength=700, justify="left", text=(
            "Only reads files a tool already wrote: no game is started or read here. Closed formats (FBX, USD, ...) go "
            "through Blender in the background. Then the normal Import dialog opens with units, up axis and markers "
            "filled in.")).grid(row=7, column=0, columnspan=4, sticky="w", padx=8, pady=4)

        def go():
            p = v["path"].get().strip()
            if not p or not os.path.exists(p):
                messagebox.showinfo(APP, "Pick the exported file or folder first.", parent=w)
                return
            name = map_key(os.path.splitext(os.path.basename(p.rstrip("\\/")))[0])[4:] or "map"
            out = os.path.join(bw_paths.map_export(), "_sources", name)
            cmd = py_cmd() + [os.path.join(HERE, "import_sources.py"), "convert", p, "--source", key(), "--name", name,
                              "--out", out, "--units", v["units"].get()]
            if v["models"].get().strip():
                cmd += ["--models", v["models"].get().strip()]
            if v["sky"].get():
                cmd.append("--keep-sky")
            if not v["ents"].get():
                cmd.append("--no-markers")
            if not v["crop"].get():
                cmd.append("--no-crop")
            w.destroy()

            def converted(code, lines):
                res = dict(ln.split("=", 1) for ln in lines if ln.startswith("RESULT_") and "=" in ln)
                if code != 0 or not res.get("RESULT_OBJ"):
                    messagebox.showerror(APP, "Reading the export failed - see the Log tab.\n\n%s" % next(
                        (ln for ln in reversed(lines) if ln.startswith("ERROR")), ""))
                    return
                self.import_map(res["RESULT_OBJ"], {"title": name.replace("_", " "), "units": res.get("RESULT_UNITS", "in"),
                                                    "up": res.get("RESULT_UP", "z"), "markers": res.get("RESULT_MARKERS", ""),
                                                    "ground": res.get("RESULT_GROUND", "auto")})
            self.run_cmd(cmd, "Read game-tool export", converted)
        ttk.Button(w, text="Read source, then Import...", style="Go.TButton", command=go).grid(
            row=8, column=3, sticky="e", padx=8, pady=8)
        if path:
            detect()

    def retile_all(self):
        if not self.proj:
            return
        if self.proj.get("builder") == "import_pack":
            messagebox.showinfo(APP, "Imported maps are tiled fresh on every check and build (newest probe catalog). "
                                     "To redo rooms and walls from the mesh, use Import map again.")
            return
        if self.proj.get("builder") != "harvest_pack":
            return
        if not messagebox.askyesno(APP, "Re-tile the whole map from the BO3 brushes with the newest probe catalog?\n\n"
                                        "This reruns harvest_pack.py build (about 30 s) and makes a new base plan. "
                                        "Your edits stay in the project; press Build pack afterwards to apply them."):
            return
        probe = M.probe_path(self.proj["bo7map"])
        cmd = py_cmd() + [os.path.join(HERE, "harvest_pack.py"), "build", "--radius", str(self.proj["budget"]["radius"])]
        if os.path.isfile(probe):
            cmd += ["--catalog", probe]
        self.run_cmd(cmd, "Re-tile all", lambda c, l: self.recheck(now=True))

    def test_state_text(self):
        try:
            with redirect_stdout(io.StringIO()):
                return M.switch_state(self.proj)
        except Exception as e:  # noqa: BLE001
            return "unknown (%s)" % e

    def refresh_test_button(self):
        st = self.test_state_text()
        self.b_test.configure(text="Test in BO7: %s" % ("ON" if st == "ON" else "OFF"))

    def toggle_test(self):
        if not self.proj:
            return
        on = self.test_state_text() == "ON"
        host = self.proj.get("bo7_title") or self.proj["bo7map"]
        if not on and not messagebox.askyesno(APP, "Switch the %s test pack ON for the next BO7 match?\n\n"
                                                   "This changes the test-pack switch; it does not start BO7. "
                                                   "For an imported map with the Our Maps selector, choose it in F7, then "
                                                   "open Select Match > Standard > Solo and start %s. Do not launch the "
                                                   "match directly from F7." % (self.proj["title"], host)):
            return
        st = False
        if not on and self.proj.get("builder") == "import_pack":
            st = messagebox.askyesno(APP, "Also run the automatic SELF-TEST in that match?\n\nAfter the first rooms load it "
                                          "traces 24 walls, buys the first door, jumps the first pad and checks the "
                                          "navmesh per room, then shows one summary line (also in the log as geo_" +
                                          self.proj["map"] + "_dbg). It moves you around for about 20 s.")
        buf = io.StringIO()
        with redirect_stdout(buf):
            M.switch("off" if on else "on", st, self.proj)
        self.logln(buf.getvalue())
        self.refresh_test_button()
        self.set_status("Test in BO7 is now %s." % ("OFF" if on else "ON"))


def map_key(title):
    import re
    k = re.sub(r"[^a-z0-9_]+", "_", title.lower()).strip("_")
    return ("imp_" + k)[:40].rstrip("_")


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
