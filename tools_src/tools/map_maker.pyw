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
  12-01 wave 2     Tools tab: Watch BO7 live / Replay last log / Auto-fix walls (tools\\map_live_results.py: wall pass /
                   fail colours, bad-spot dots, crash banner; fixes go to a _wallfix copy), Host wizard + Place levels
                   (tools\\host_wizard.py, copies only), 3D view (tools\\map_preview3d.py), Compare with...
                   (tools\\map_diff.py summary + picture), Make all maps ready (batch) over the current bundle.json.
                   Buyables tab (tools\\map_buyables.py: list, add / move / snap / remove on the map, checks into
                   Validate, Auto place -> _buyables copy). EE tab (tools\\map_ee_steps.py: steps on the map, checks,
                   data\\ee_steps store, export a copy for the EE Maker). Tooltips on every button, F1 help window,
                   Settings... (paths via bw_paths, Blender, default host per map, tile budget + live cap for checks).
  12-01 final      More tab: New map (import wizard), Auto doors + prices, Co-op check / Fix co-op spawns, History
                   (auto snapshot on every save, diff, restore), edit lock on the open project, Mood + zombies panel,
                   Room kits, Budget heat map, Minimap preview, Export to BO3 Radiant, Model Viewer. F1 lists them.
  12-01 h3         Easy path: File > New map... (From template via map_generate with a preview / Blank / Import), the
                   step bar (1 Layout .. 6 Test, status + click = the right tool), Advanced menu for the rarely used
                   tools, Open lists your maps (copies hidden), Map settings host picker (host_wizard.recommend), one
                   Test in BO7 button (dry run with the host's row, then asks), room floor / height / pads in the room
                   panel, perk machines vs the 30-machine limit, Tighten for yellow rooms, Help > Make your first map.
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
import csv
import io
import json
import math
import os
import queue
import random
import re
import subprocess
import sys
import threading
import traceback
import uuid
import tkinter as tk
from pathlib import Path
from contextlib import redirect_stdout
from tkinter import filedialog, messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
sys.path.insert(0, HERE)
import map_asset_names
import map_maker_core as M  # noqa: E402
import bo7_hybrid_surface as HS  # noqa: E402
import map_project_sync as MPS  # noqa: E402


def friend_pack_game_dir():
    """FRIEND-PACK-109: the cod25 folder of THIS PC (bw_paths config / detection), or None when it has no kronos folder"""
    try:
        g = bw_paths.cod25()
    except Exception:  # noqa: BLE001  a friend's PC may have no config yet: the window asks
        return None
    return g if g and os.path.isdir(os.path.join(g, "kronos")) else None


def friend_pack_check(pack_path, game_dir):
    """read-only: own_map_share.verify_friend_pack on this PC -> {match, lines, differences}"""
    import own_map_share as OMS
    return OMS.verify_friend_pack(OMS.load_friend_pack(pack_path), game_dir)
from bo7_native import modular_room_adapter as MRA  # noqa: E402
try:
    import validate_harden as _VH  # noqa: E402  12-01 validate harden (Muse, merged by Claude): safe_res, never free=0
except Exception:  # noqa: BLE001  without it _recheck falls back to the old fake res
    _VH = None
import map_reach as MR  # noqa: E402  12-01 r3 reachability / link fixes / room split / nav survey overlay
try:
    import validate_stale as VS  # noqa: E402  12-01 stale cached Validate rows
except Exception:  # noqa: BLE001  module ships beside map_maker.pyw; without it rows show unmarked (old behaviour)
    VS = None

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
    ("relic_spots", "Relic portals + trial places", True),
    ("props", "Props (visual only)", False),
    ("pads", "Teleport pads (imported levels)", True),
    ("reach", "Reachability: how you get in (r3)", False),
    ("navsurvey", "Nav survey coverage + spawns on/off (r3)", False),
    ("live", "Live BO7 results (watch / replay)", True),
    ("ee", "Easter egg steps", True),
]
EDIT_LAYERS = ("doors", "buys", "perks", "relic_spots", "zombie_spawns", "player_spawns", "props", "walls", "rooms")
# 12-01 h2: every buyable kind comes from map_buyables.KINDS ("buy: <label>") and is added through
# map_buyables.add_item (one path with the Buyables tab and B) - PaP + crafting table included
try:
    import map_buyables as _MB
    BUY_ADD = {"buy: " + v["label"]: k for k, v in _MB.KINDS.items()}
except Exception:  # noqa: BLE001
    BUY_ADD = {}
import map_relic_spots as _RS         # 12-03 relic portal places + the trial place
ADD_KINDS = list(BUY_ADD) + list(_RS.ADD_KINDS) + ["zombie spawn", "player spawn", "prop", "door (runs along x)", "door (runs along y)"]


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


def py_cmd_numpy():
    """py_cmd() for the steps that need numpy: the Python in the settings may be one without it"""
    first = py_cmd()
    if getattr(sys, "frozen", False):
        return first
    for cmd in [first] + [c + ["-I"] for c in bw_paths.python312_candidates(include_configured=False)]:
        try:
            if subprocess.run(cmd + ["-c", "import numpy, PIL"], capture_output=True, timeout=60, creationflags=NOWIN).returncode == 0:
                return cmd
        except (OSError, subprocess.SubprocessError):
            pass
    return first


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


# ===================================================================================================== 12-01 wave 2
# one-line tooltips for every button (old and new), by button text; a key ending in "*" matches the start of the text
TIPS = {
    "Open Harvest": "Load Harvest Feast (saved project or fresh from the current Harvest pack).",
    "Import map...": "Turn an .obj / .glb map from any game into a new project + an OFF-by-default test pack.",
    "From game tool...": "Import a map straight from a game source through import_sources.py.",
    "Open...": "Open a Map Maker project (.json) - Ctrl+O.",
    "Save": "Save the project - Ctrl+S.",
    "Undo": "Undo the last edit - Ctrl+Z.",
    "Redo": "Redo - Ctrl+Y.",
    "Map settings": "This map's anchor, yaw and entity budget (Auto anchor finds the best host spot).",
    "Settings...": "Tool settings: paths, default host per map, tile budget, live cap, Python / Blender.",
    "Help (F1)": "Keys and a short 'how to make a map ready' guide.",
    "Test in BO7:*": "Switch this map's test pack on / off for the next BO7 match (never starts BO7).",
    "Build pack": "Save, then build the test pack (compile + checks).",
    "Re-tile all": "Re-tile every wall with the current probe catalog (harvest_pack build).",
    "Port preflight": "Full-map port preflight report for a manifest / bundle.",
    "BO7 paths": "The BO7 port pathways and tools around this map.",
    "3D export": "Export the visual bundle + bw_models for the 3D route.",
    "Nav survey mod...": "Write + compile the nav survey test mod to staging (not installed).",
    "Pick imported map": "Pick which imported map the Our Maps selector loads.",
    "Test in BO7: REAL run...": "REAL test: installs, starts BO7, plays, restores. Asks first.",
    "Test in BO7 (one button)": "bo7_test_runner DRY RUN: preflight only, nothing changes.",
    "3D view": "Quick 3D view of this project (orbit / pan / zoom); opens on the selected room.",
    "Fit map in view": "Zoom so the whole map fits (F).",
    "Copy room": "Copy the selected room (walls, props, buys, spawns) to the room clipboard - Ctrl+C.",
    "Paste room...": "Paste the clipboard room into this project: click the spot - Ctrl+V.",
    "Full check on the exact BO3 navmesh": "Slow full reachability check on the BO3 navmesh (Harvest / BO3 only).",
    "Wall Piece Check": "Check every wall class against the proven BO7 blocking brushes.",
    "Look score": "How much the BO7 look-alike resembles the BO3 map (rooms lowest first in Log).",
    "Look score (all maps)": "Look score for every imported map.",
    "3D side-by-side...": "Blender render: BO3 room vs BO7 plan from the same camera.",
    "Nav fit (dry run)": "Best host anchors for rooms on navmesh (nothing written).",
    "Auto zombie spawns": "2 zombie spawns per room on the host navmesh, written to a copy.",
    "Publish safety scan...": "Scan a folder for things that must not be published.",
    "Fix links...": "Proposed door / room-edge / pad links for unreachable rooms (apply with undo or to a copy).",
    "Check ALL": "Run every check (budget, navmesh, start, doors, routes, buyables, co-op, wall pieces, look score, "
                 "what the build would change); problems first, rows with a Fix get one.",
    "Fix selected": "Run the selected row's auto-fix on this map as one undo step (or a copy when 'save as copy').",
    "Split (rooms over the budget)": "Split every room over the per-room budget (map_import.fit_rooms), one undo step.",
    "Split over-budget rooms": "Split rooms over the tile budget (map_import.fit_rooms) into a copy.",
    "Spawns: selected rooms...": "spawn_placer on chosen rooms only (one undo step).",
    "Show reach + nav layers": "Turn on the reachability + nav survey layers.",
    "MAKE IT READY (checklist, never installs)": "validate -> fixes -> dedupe -> spawns -> walls -> look -> staging build -> dry run, on a copy.",
    "Make all maps ready (batch)...": "Make it ready on every map in the current bundle, one by one (copies only, never installs).",
    "Prepare BO7 Test...": "Prepare a BO7 room test hand-off for the selected rooms.",
    "Import test results...": "Load BO7 room test results: failing walls go red.",
    "Self-test fails (dbg)...": "Mark the walls the in-game self-test let the player through (kronos geo_port_dbg).",
    "Clear wall marks": "Remove the red failing-wall marks.",
    "Save preflight report...": "Write the checks as a preflight report file.",
    "Export portable handoff bundle...": "Export a portable bundle for another PC / tool.",
    "Export Validated Handoff...": "Export the hand-off only when the checks pass.",
    "Prepare Hina BO3 FastFile manifest...": "Write the Hina FastFile input manifest for this map.",
    "Build BO3 → MW2019 → BO7 route handoff...": "Build the BO3 -> MW2019 -> BO7 route hand-off.",
    "Inspect map package...": "Look inside a map package folder / zip.",
    "Check 3D model bundle...": "Check a 3D model bundle for missing / bad files.",
    "Write BO7 mesh-stream prototype...": "Write the BO7 mesh-stream prototype files (offline).",
    "Re-check": "Run the checks + validation again now (F5).",
    "Override pick...": "Choose a different BO7 stand-in for the selected BO3 model.",
    "Clear override": "Back to the automatic BO7 stand-in.",
    "Show on map": "Highlight the props that use the selected BO3 model.",
    "Scan source asset folder...": "Scan a folder of source assets and match them to this map's models.",
    "Scan source folder with hash name tables...": "Same scan, also resolving hashed names.",
    "Export asset dependency CSV...": "Write every BO3 model + stand-in to a CSV.",
    "Convert matched BO3 props to GLB previews...": "Convert matched source props to GLB previews.",
    "Export directional sprites from model...": "Render 8 / 16 direction PNG sprites with Blender.",
    "Render GLB preview with GrayWolf...": "Render a GLB preview picture with GrayWolf.",
    "Export experimental Ashes fence test...": "Export the experimental Ashes fence texture test zip.",
    "Export experimental Ashes fence test by hash...": "Same fence test, file named by hash.",
    "Watch BO7 live": "Follow poi_reg.log + the self-test dbg while a match runs; draws results on the map.",
    "Replay last log": "Read the last poi_reg.log + dbg json from the start and draw the results.",
    "Auto-fix walls...": "Turn failed walls into fixes (dry run first), then write a _wallfix copy.",
    "Clear live marks": "Remove the live / replay results from the map.",
    "Host wizard...": "Rank the BO7 hosts for this map (rooms on navmesh, budget, arena) and use one on a copy.",
    "Place levels...": "Give each level its own spot on the host (dry run first), then write a _levels copy.",
    "Compare with...": "What changed between this project and another one (summary + picture).",
    "Add on map (click)": "Then click the map: adds the chosen buyable (wall kinds snap to the nearest wall).",
    "Move to click": "Then click the map: moves the selected buyable there.",
    "Snap to wall": "Move the selected buyable onto the nearest room wall, facing in.",
    "Remove": "Remove the selected item (undo with Ctrl+Z).",
    "Check buyables": "map_buyables checks into the Validate tab (kept on after edits).",
    "Auto place...": "Propose spots for missing buyables; accept writes a _buyables copy.",
    "Add step (click map)": "Then click the map: adds an EE step there, after the last step.",
    "Link to map (click)": "Then click the map: moves the selected step there (room follows).",
    "Apply step": "Store the edited fields in the selected step.",
    "Check steps": "EE step checks (ids, order, rooms, rewards) into the Validate tab.",
    "Save steps": "Save the steps to data\\ee_steps\\<map>.json (never the project or the EE Maker's live files).",
    "Export to EE Maker...": "Write an EE Maker file copy to a path you pick (live data\\ee files refused).",
    "Import from EE Maker...": "Replace the steps with an EE Maker file's steps.",
    "Show step types": "Show all 35 EE step types from the universal BO3 script catalog (or filtered by map).",
    "Show wonder weapon": "Show the wonder weapon configuration for this map from the universal catalog.",
    "Show boss": "Show the boss encounter configuration for this map from the universal catalog.",
    "Generate EE script": "Generate a complete EE GSC script using the universal catalog for this map.",
    "Export catalog": "Export the full BO3 script catalog (885 functions, 35 step types, 4 WW, 4 bosses) to JSON.",
    "All paths...": "The full shared Settings > Paths window (every tool's folders).",
    "Use this host (write a copy)": "Write a copy of the project on the chosen host + anchor.",
    "Set as default host for this map": "Remember this host for this map (Settings).",
    "Write the _levels copy": "Write the per-level placement as a copy (the project is unchanged).",
    "Write the _wallfix copy": "Write the wall fixes as a copy (the project is unchanged).",
    "Accept: write a COPY": "Write the project with these proposals as a _buyables copy.",
    "Open picture": "Open the diff picture (green added, red removed, yellow moved).",
    "Close": "Close this window.",
    "Cancel": "Close without changes.",
    "OK": "Apply and close.",
    "Auto anchor": "Find the anchor with the most room floor on the host navmesh.",
    "Apply": "Apply the edited values.",
    "Apply selected to this project (undo)": "Apply the chosen link fixes here (Ctrl+Z undoes).",
    "Apply selected to a COPY...": "Apply the chosen link fixes to a _links copy.",
    "Open the ready copy": "Open the _rd copy Make it ready wrote.",
    "One-Click: put this map into BO7...": "Opens this map in Blackwing One-Click Map: ready copy, checks, package, install after a question.",
    "Delete": "Delete the selection.",
    "...": "Browse for the file or folder.",
}


class Tip:
    """small hover tooltip (shows after 0.5 s)"""

    def __init__(self, w, text):
        self.w, self.text, self.top, self.job = w, text, None, None
        w.bind("<Enter>", self.sched, add="+")
        w.bind("<Leave>", self.hide, add="+")
        w.bind("<ButtonPress>", self.hide, add="+")

    def sched(self, _e=None):
        self.hide()
        self.job = self.w.after(500, self.show)

    def show(self):
        self.job = None
        try:
            x, y = self.w.winfo_rootx() + 12, self.w.winfo_rooty() + self.w.winfo_height() + 4
            self.top = tk.Toplevel(self.w)
            self.top.wm_overrideredirect(True)
            self.top.wm_geometry("+%d+%d" % (x, y))
            tk.Label(self.top, text=self.text, bg="#0f172a", fg=FG, relief="solid", bd=1, font=("Segoe UI", 9),
                     wraplength=420, justify="left", padx=6, pady=3).pack()
        except tk.TclError:
            self.top = None

    def hide(self, _e=None):
        if self.job:
            try:
                self.w.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        if self.top is not None:
            try:
                self.top.destroy()
            except tk.TclError:
                pass
            self.top = None


def tip_for(text):
    t = TIPS.get(text)
    if t:
        return t
    for k, v in TIPS.items():
        if k.endswith("*") and text.startswith(k[:-1]):
            return v
    return None


def apply_tips(widget, missing=None):
    """a tooltip on every button / check button under widget that has none yet (by its text)"""
    for w in widget.winfo_children():
        if isinstance(w, (ttk.Button, tk.Button, ttk.Checkbutton)) and not hasattr(w, "_bw_tip"):
            try:
                text = str(w.cget("text"))
            except tk.TclError:
                text = ""
            t = tip_for(text)
            if t is None and isinstance(w, (ttk.Button, tk.Button)) and text:
                if missing is not None:
                    missing.append(text)
                t = text.rstrip(".") + "."
            if t:
                w._bw_tip = Tip(w, t)
        apply_tips(w, missing)


HELP_TEXT = """KEYS (when not typing in a box)
  S / W / A / X     tool: select, draw wall, add, delete
  Arrows            move the selection by the snap step (Shift = 1 unit)
  Delete            delete the selection
  F                 fit the map in view
  Esc               cancel paste / drag / map click mode, clear the selection
  Ctrl+Z / Ctrl+Y   undo / redo (Ctrl+Shift+Z = redo)
  Ctrl+S / Ctrl+O   save / open
  Ctrl+C / Ctrl+V   copy the selected room / paste it (click the spot)
  F5                run the checks now
  F1                this help
  Wheel = zoom, right / middle drag = pan. Hover a button for a one-line tip.

HOW TO MAKE A MAP READY
  1. Open the project (Open... or Import map...). Check the host in Tools > Host wizard...; 'Use this host'
     writes a copy on the best host. Multi-level maps: Place levels... (dry run, then a _levels copy).
  2. Validate tab: fix the red rows first (click a row to jump to it). Fix links... for unreachable rooms,
     Split over-budget rooms for rooms over the tile budget (Settings: tile budget, live cap).
  3. Buyables tab: Check buyables, Auto place... for missing Pack-a-Punch / box / armor / Wunderfizz / perks.
  4. EE tab: add the Easter egg steps on the map, Check steps, Save steps, Export to EE Maker...
  5. Checks tab: MAKE IT READY (one map) or Tools > Make all maps ready (batch)... for the whole bundle.
     Both work on copies, stop at the first error and NEVER install (staging build + dry-run test only).
  6. After a real BO7 test: Tools > Replay last log (or Watch BO7 live while it runs) draws the wall
     results; Auto-fix walls... proposes fixes and writes a _wallfix copy.
  7. Compare with... shows what a copy changed (summary + picture) before you switch to it.
"""


class W2Mixin:
    """12-01 wave 2: live BO7 results, host wizard, level placement, 3D view, compare, buyables, EE steps, batch,
    tooltips, help and settings. Every write goes to a COPY or to the tools' own stores; nothing installs."""

    # ------------------------------------------------------------------ state
    def init_w2(self):
        self.live_w = None
        self.live_job = None
        self.live_results = None
        self.click_mode = None            # ("buy_add", kind) | ("buy_move", id) | ("ee_add",) | ("ee_link", sid)
        self.ee_steps, self.ee_dirty = [], False
        self.extra_checks = set()         # "buyables" / "ee" after their Check button
        self._buy_icons = None
        self.mm = M.mm_settings()
        self.live_reset()
        b = M.blender_path()
        if b and os.path.isfile(b) and not os.environ.get("BLENDER"):
            os.environ["BLENDER"] = b     # import_sources.find_blender / lookalike read it

    def live_reset(self):
        self.live = {"walls": {}, "dots": [], "crash": None, "counts": {}, "summary": None, "n": 0}

    def w2_project_changed(self):
        self.live_stop()
        self.live_reset()
        self.live_results = None
        self.click_mode = None
        self.extra_checks.discard("buyables")
        self.extra_checks.discard("ee")
        self.ee_steps, self.ee_dirty = [], False
        try:
            self.ee_steps = list(self.tmod("map_ee_steps").load(self.proj["map"]).get("steps") or [])
        except (OSError, ValueError, KeyError):
            pass
        except Exception as e:  # noqa: BLE001
            self.logln("EE steps not loaded: %s" % e)
        self.fill_ee()

    # ------------------------------------------------------------------ UI
    def build_tools_tab(self, f):
        lv = ttk.LabelFrame(f, text="Live BO7 results")
        lv.pack(fill="x", padx=4, pady=(4, 6))
        self.live_on = tk.BooleanVar(value=False)
        ttk.Checkbutton(lv, text="Watch BO7 live", variable=self.live_on, command=self.toggle_live).grid(
            row=0, column=0, sticky="w", padx=4, pady=2)
        for i, (t, fn) in enumerate((("Replay last log", self.replay_live), ("Auto-fix walls...", self.auto_fix_walls),
                                     ("Clear live marks", self.clear_live))):
            ttk.Button(lv, text=t, command=fn).grid(row=(i + 1) // 2, column=(i + 1) % 2, sticky="ew", padx=2, pady=2)
        lv.columnconfigure(0, weight=1)
        lv.columnconfigure(1, weight=1)
        self.live_lab = ttk.Label(lv, style="Dim.TLabel", wraplength=420, justify="left", text=(
            "Reads cod25\\poi_reg.log + kronos\\geo_port_dbg (never starts BO7). Walls green = blocked, red = player got "
            "through; red dots = bad spots, orange = jumped over."))
        self.live_lab.grid(row=3, column=0, columnspan=2, sticky="w", padx=4, pady=(0, 4))
        hb = ttk.LabelFrame(f, text="Host + levels")
        hb.pack(fill="x", padx=4, pady=(0, 6))
        ttk.Button(hb, text="Host wizard...", command=self.host_wizard).grid(row=0, column=0, sticky="ew", padx=2, pady=2)
        ttk.Button(hb, text="Place levels...", command=self.place_levels).grid(row=0, column=1, sticky="ew", padx=2,
                                                                              pady=2)
        hb.columnconfigure(0, weight=1)
        hb.columnconfigure(1, weight=1)
        vb = ttk.LabelFrame(f, text="View + compare")
        vb.pack(fill="x", padx=4, pady=(0, 6))
        ttk.Button(vb, text="3D view", command=self.view_3d).grid(row=0, column=0, sticky="ew", padx=2, pady=2)
        ttk.Button(vb, text="Compare with...", command=self.compare_with).grid(row=0, column=1, sticky="ew", padx=2,
                                                                              pady=2)
        vb.columnconfigure(0, weight=1)
        vb.columnconfigure(1, weight=1)
        ab = ttk.LabelFrame(f, text="All maps")
        ab.pack(fill="x", padx=4, pady=(0, 6))
        ttk.Button(ab, text="Make all maps ready (batch)...", style="Go.TButton", command=self.batch_ready).pack(
            fill="x", padx=2, pady=2)
        sb = ttk.LabelFrame(f, text="Settings + help")
        sb.pack(fill="x", padx=4, pady=(0, 6))
        ttk.Button(sb, text="Settings...", command=self.settings_page).grid(row=0, column=0, sticky="ew", padx=2, pady=2)
        ttk.Button(sb, text="Help (F1)", command=self.help_window).grid(row=0, column=1, sticky="ew", padx=2, pady=2)
        sb.columnconfigure(0, weight=1)
        sb.columnconfigure(1, weight=1)

    def build_buy_tab(self, f):
        MB = self.tmod("map_buyables")
        row = ttk.Frame(f)
        row.pack(fill="x", padx=4, pady=4)
        self.buy_kind = tk.StringVar(value="wallbuy")
        self.buy_kind_cb = ttk.Combobox(row, textvariable=self.buy_kind, values=list(MB.KINDS), state="readonly",
                                        width=12)
        self.buy_kind_cb.pack(side="left")
        self.buy_kind_cb.bind("<<ComboboxSelected>>", lambda e: self.buy_runtime())
        ttk.Button(row, text="Add on map (click)", command=self.buy_add_start).pack(side="left", padx=4)
        self.bt = ttk.Treeview(f, columns=("kind", "name", "price", "room"), show="tree headings", height=14)
        self.bt.heading("#0", text="id")
        self.bt.column("#0", width=70)
        for c, t, w in (("kind", "kind", 80), ("name", "weapon / perk", 130), ("price", "price", 50),
                        ("room", "room", 80)):
            self.bt.heading(c, text=t)
            self.bt.column(c, width=w, stretch=(c == "name"))
        self.bt.pack(fill="both", expand=True, padx=4)
        self.bt.bind("<<TreeviewSelect>>", lambda e: self.buy_selected())
        g = ttk.Frame(f)
        g.pack(fill="x", padx=4, pady=4)
        for i, (t, fn) in enumerate((("Move to click", self.buy_move_start), ("Snap to wall", self.buy_snap),
                                     ("Remove", self.buy_remove), ("Check buyables", self.buy_check),
                                     ("Auto place...", self.buy_auto))):
            ttk.Button(g, text=t, command=fn).grid(row=i // 3, column=i % 3, sticky="ew", padx=2, pady=2)
        for c in range(3):
            g.columnconfigure(c, weight=1)
        self.buy_lab = ttk.Label(f, style="Dim.TLabel", wraplength=430, justify="left")
        self.buy_lab.pack(fill="x", padx=6, pady=(0, 6))
        self.buy_runtime()

    def build_ee_tab(self, f):
        MEE = self.tmod("map_ee_steps")
        row = ttk.Frame(f)
        row.pack(fill="x", padx=4, pady=4)
        ttk.Button(row, text="Add step (click map)", command=self.ee_add_start).pack(side="left")
        ttk.Button(row, text="Link to map (click)", command=self.ee_link_start).pack(side="left", padx=4)
        ttk.Button(row, text="Remove", command=self.ee_remove).pack(side="left")
        self.et = ttk.Treeview(f, columns=("title", "trig", "room", "req"), show="tree headings", height=9)
        self.et.heading("#0", text="id")
        self.et.column("#0", width=46)
        for c, t, w in (("title", "title", 140), ("trig", "trigger", 64), ("room", "room", 80), ("req", "needs", 60)):
            self.et.heading(c, text=t)
            self.et.column(c, width=w, stretch=(c == "title"))
        self.et.pack(fill="both", expand=True, padx=4)
        self.et.bind("<<TreeviewSelect>>", lambda e: self.ee_selected())
        ed = ttk.Frame(f)
        ed.pack(fill="x", padx=4, pady=4)
        self.ee_vars = {}
        fields = (("Title", "title", None), ("Trigger", "trigger", MEE.TRIGGERS), ("Requires (ids)", "requires", None),
                  ("Gives item", "item", None), ("Hint", "hint", None), ("Reward", "reward_kind", MEE.REWARDS),
                  ("Reward value", "reward_value", None), ("Colour", "colour", MEE.COLOURS))
        for i, (lab, k, vals) in enumerate(fields):
            ttk.Label(ed, text=lab).grid(row=i, column=0, sticky="w", pady=1)
            v = tk.StringVar()
            self.ee_vars[k] = v
            if vals:
                ttk.Combobox(ed, textvariable=v, values=list(vals), state="readonly", width=30).grid(
                    row=i, column=1, sticky="ew", padx=4, pady=1)
            else:
                ttk.Entry(ed, textvariable=v, width=32).grid(row=i, column=1, sticky="ew", padx=4, pady=1)
        ed.columnconfigure(1, weight=1)
        g = ttk.Frame(f)
        g.pack(fill="x", padx=4, pady=(0, 4))
        for i, (t, fn) in enumerate((("Apply step", self.ee_apply), ("Check steps", self.ee_check),
                                     ("Save steps", self.ee_save), ("Export to EE Maker...", self.ee_export),
                                     ("Import from EE Maker...", self.ee_import))):
            ttk.Button(g, text=t, command=fn).grid(row=i // 3, column=i % 3, sticky="ew", padx=2, pady=2)
        for c in range(3):
            g.columnconfigure(c, weight=1)

        # Universal Script Catalog integration (Blocker 2)
        gc = ttk.Frame(f)
        gc.pack(fill="x", padx=4, pady=(0, 4))
        for i, (t, fn) in enumerate((("Show step types", self.ee_show_step_types),
                                     ("Show wonder weapon", self.ee_show_wonder_weapon),
                                     ("Show boss", self.ee_show_boss),
                                     ("Generate EE script", self.ee_generate_script),
                                     ("Export catalog", self.ee_export_catalog))):
            ttk.Button(gc, text=t, command=fn).grid(row=i // 3, column=i % 3, sticky="ew", padx=2, pady=2)
        for c in range(3):
            gc.columnconfigure(c, weight=1)

        self.ee_lab = ttk.Label(f, style="Dim.TLabel", wraplength=430, justify="left")
        self.ee_lab.pack(fill="x", padx=6, pady=(0, 6))

    # ------------------------------------------------------------------ map clicks (buyables / EE)
    def set_click(self, mode, text):
        self.click_mode = mode
        self.cv.focus_set()
        self.set_status("CLICK THE MAP: %s (Esc = cancel)" % text)

    def handle_click(self, x, y):
        mode, self.click_mode = self.click_mode, None
        try:
            if mode[0] == "buy_add":
                self.buy_add_at(mode[1], x, y)
            elif mode[0] == "buy_move":
                self.buy_move_to(mode[1], x, y)
            elif mode[0] == "ee_add":
                self.ee_add_at(x, y)
            elif mode[0] == "ee_link":
                self.ee_link_to(mode[1], x, y)
            elif mode[0] == "kit_place":            # 12-01 final wire: room kits
                self.kit_place_at(mode[1], x, y)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "That did not work:\n%s" % e)

    def _floor(self, x, y):
        rid = M.room_at(self.proj["rooms"], x, y) or M.nearest_room(self.proj["rooms"], x, y)
        r = M.room_by_id(self.proj, rid) if rid else None
        return rid, float(r["bounds"].get("floor_z", 0.0)) if r else 0.0

    # ------------------------------------------------------------------ buyables
    def buy_icon(self, kind):
        """record kind -> (glyph, colour) from map_buyables.icons() (falls back to the 11-29 glyphs)"""
        if self._buy_icons is None:
            self._buy_icons = {}
            try:
                MB = self.tmod("map_buyables")
                for ic in MB.icons():
                    rk = MB.KINDS.get(ic["kind"], {}).get("kind")
                    if rk:
                        self._buy_icons[rk] = (ic["glyph"], ic["colour"])
            except Exception:  # noqa: BLE001
                pass
        return self._buy_icons.get(kind) or ({"wall-buy": "$", "mystery box": "?", "wunderfizz": "W",
                                              "armor wall": "A"}.get(kind, "B"), "#22d3ee")

    def buy_runtime(self):
        try:
            MB = self.tmod("map_buyables")
            k = self.buy_kind.get()
            self.buy_lab.configure(text="%s in BO7: %s" % (MB.KINDS[k]["label"], MB.RUNTIME.get(k, "?")))
        except Exception:  # noqa: BLE001
            pass

    def fill_buys(self):
        if not hasattr(self, "bt"):
            return
        keep = self.bt.selection()
        self.bt.delete(*self.bt.get_children())
        if not self.proj:
            return
        MB = self.tmod("map_buyables")
        for it in MB.items(self.proj):
            if not it.get("id") or self.bt.exists(it["id"]):
                continue
            lab = MB.KINDS[it["key"]]["label"] if it["key"] in MB.KINDS else str(it["rec"].get("kind"))
            self.bt.insert("", "end", iid=it["id"], text=it["id"], values=(
                lab, it["perk"] or it["what"] or it["name"], "" if it["price"] is None else it["price"], it["room"]))
        keep = [k for k in keep if self.bt.exists(k)]
        if keep:
            self.bt.selection_set(keep)

    def buy_sel_id(self):
        s = self.bt.selection() if hasattr(self, "bt") else ()
        if s:
            return s[0]
        if self.sel and self.sel[0] in ("buys", "perks"):
            return self.sel[1]
        messagebox.showinfo(APP, "Select a buyable in the Buyables list (or on the map) first.")
        return None

    def buy_selected(self):
        s = self.bt.selection()
        if not s or not self.proj:
            return
        for lay in ("buys", "perks"):
            if self.find(lay, s[0]) is not None:
                if self.sel != (lay, s[0]):
                    self.focus_obj(lay, s[0])
                return

    def buy_add_start(self):
        if not self.proj:
            return
        MB = self.tmod("map_buyables")
        k = self.buy_kind.get()
        self.set_click(("buy_add", k), "where the new %s goes%s" % (
            MB.KINDS[k]["label"], " (snaps to the nearest wall)" if MB.KINDS[k]["on_wall"] else ""))

    def buy_add_at(self, k, x, y):
        MB = self.tmod("map_buyables")
        P = self.proj
        rid, fz = self._floor(x, y)
        x, y = self.snapv(x), self.snapv(y)
        pos, yaw = [x, y, fz + MB.KINDS[k]["z"]], 0.0
        if MB.KINDS[k]["on_wall"]:
            s = MB.snap_to_wall(P, x, y, k)
            if s:
                pos, yaw = [s[0], s[1], s[2]], s[3]

        def place(**kw):
            self.edit("add %s" % MB.KINDS[k]["label"])
            rec = MB.add_item(P, k, pos, yaw, **kw)
            self.sel = (MB.KINDS[k]["list"], rec["id"])
            self.show_props()
            self.recheck(now=True)
            self.set_status("Added %s %s in room %s." % (MB.KINDS[k]["label"], rec["id"], rec.get("room")))
        if k == "wallbuy":
            Picker(self, "weapon", "Pick the wall-buy weapon", lambda n: place(what=n))
        elif k == "perk":
            Picker(self, "perk", "Pick the perk", lambda n: place(perk=n))
        else:
            place()

    def buy_move_start(self):
        bid = self.buy_sel_id()
        if bid:
            self.set_click(("buy_move", bid), "the new spot for %s" % bid)

    def buy_move_to(self, bid, x, y):
        MB = self.tmod("map_buyables")
        it = next((i for i in MB.items(self.proj) if i["id"] == bid), None)
        if it is None:
            return
        _rid, fz = self._floor(x, y)
        k = it["key"] or "wallbuy"
        pos, yaw = [self.snapv(x), self.snapv(y), fz + MB.KINDS.get(k, MB.KINDS["wallbuy"])["z"]], None
        if MB.KINDS.get(k, {}).get("on_wall"):
            s = MB.snap_to_wall(self.proj, x, y, k)
            if s:
                pos, yaw = [s[0], s[1], s[2]], s[3]
        self.edit("move %s" % bid)
        MB.move_item(self.proj, bid, pos=pos, yaw=yaw)
        self.sel = (it["list"], bid)
        self.show_props()
        self.recheck(now=True)

    def buy_snap(self):
        bid = self.buy_sel_id()
        if not bid:
            return
        MB = self.tmod("map_buyables")
        it = next((i for i in MB.items(self.proj) if i["id"] == bid), None)
        if it is None:
            return
        s = MB.snap_to_wall(self.proj, it["pos"][0], it["pos"][1], it["key"] or "wallbuy")
        if not s:
            messagebox.showinfo(APP, "%s is outside every room." % bid)
            return
        self.edit("snap %s to wall" % bid)
        MB.move_item(self.proj, bid, pos=[s[0], s[1], s[2]], yaw=s[3])
        self.recheck(now=True)
        self.set_status("%s snapped to the wall (yaw %g)." % (bid, s[3]))

    def buy_remove(self):
        bid = self.buy_sel_id()
        if not bid:
            return
        self.edit("remove %s" % bid)
        self.tmod("map_buyables").remove_item(self.proj, bid)
        if self.sel and self.sel[1] == bid:
            self.sel = None
        self.show_props()
        self.recheck(now=True)

    def buy_check(self):
        if not self.proj:
            return
        self.extra_checks.add("buyables")
        self.run_validate()
        MB = self.tmod("map_buyables")
        c = MB.summary(MB.validate(self.proj))
        self.v_filter.set("all")
        self.fill_problems()
        self.nb.select(self.t_valid)
        self.set_status("Buyables: %d error(s), %d warning(s), %d note(s) - rows 'buy ...' in Validate." % (
            c.get("error", 0), c.get("warn", 0), c.get("info", 0)))

    def buy_auto(self):
        proj = self.need_proj()
        if proj is None:
            return
        MB = self.tmod("map_buyables")
        w = tk.Toplevel(self.root)
        w.title("Auto place buyables - %s" % proj["title"])
        w.configure(bg=BG)
        w.transient(self.root)
        ttk.Label(w, text="Kinds to propose (only what the map is missing):").pack(anchor="w", padx=8, pady=(8, 2))
        vs = {}
        for k in MB.AUTO_ORDER:
            vs[k] = tk.BooleanVar(value=True)
            ttk.Checkbutton(w, text="%s - %s" % (MB.KINDS[k]["label"], MB.RUNTIME[k].split(" - ")[0].split(";")[0]),
                            variable=vs[k]).pack(anchor="w", padx=12)

        def go():
            kinds = [k for k, v in vs.items() if v.get()]
            w.destroy()
            if kinds:
                self.run_fn("Auto place buyables (dry run)", lambda log: MB.auto_place(proj, kinds, dry_run=True),
                            lambda r: self._buy_auto_done(proj, r))
        row = ttk.Frame(w)
        row.pack(fill="x", padx=8, pady=8)
        ttk.Button(row, text="OK", style="Accent.TButton", command=go).pack(side="right")
        ttk.Button(row, text="Cancel", command=w.destroy).pack(side="right", padx=6)
        apply_tips(w)

    def _buy_auto_done(self, proj, r):
        MB = self.tmod("map_buyables")
        props, sk = r.get("proposals", []), r.get("skipped", [])
        w = tk.Toplevel(self.root)
        w.title("Auto place proposals - %s" % proj["title"])
        w.configure(bg=BG)
        w.geometry("900x480")
        c = MB.summary(r.get("issues", []))
        ttk.Label(w, style="Dim.TLabel", wraplength=870, justify="left", text=(
            "%d proposal(s), %d skipped. With them: %d error(s), %d warning(s). Nothing is written until you accept; "
            "accept writes a COPY (<project>_buyables.json)." % (len(props), len(sk), c.get("error", 0),
                                                                  c.get("warn", 0)))).pack(fill="x", padx=8, pady=6)
        tx = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 9), relief="flat", wrap="none")
        tx.pack(fill="both", expand=True, padx=8)
        for p in props:
            tx.insert("end", "%-10s %-8s %-22s room %-14s at %s  %s\n" % (
                p["key"], p["id"], (p.get("what") or p.get("perk") or "")[:22], p.get("room", ""),
                " ".join("%g" % v for v in p["pos"][:2]), p.get("why", "")))
        for k, why in sk:
            tx.insert("end", "SKIPPED %-10s %s\n" % (k, why))
        row = ttk.Frame(w)
        row.pack(fill="x", padx=8, pady=8)

        def accept():
            base = self.path or os.path.join(M.MAPS_DIR, proj["map"] + ".json")
            out = os.path.splitext(base)[0] + "_buyables.json"
            P = r["project"]
            P.setdefault("log", []).append("%s map_maker auto place: %d buyables proposed" % (M.now(), len(props)))
            try:
                dst = MB.save_copy(P, out, src=self.path)
            except (OSError, ValueError) as e:
                messagebox.showerror(APP, str(e), parent=w)
                return
            w.destroy()
            if messagebox.askyesno(APP, "Copy written:\n%s\n\nOpen the copy now?" % dst) and self.confirm_discard():
                self.open_path(dst)
        if props:
            ttk.Button(row, text="Accept: write a COPY", style="Go.TButton", command=accept).pack(side="left")
        ttk.Button(row, text="Close", command=w.destroy).pack(side="right")
        apply_tips(w)

    # ------------------------------------------------------------------ EE steps
    def fill_ee(self):
        if not hasattr(self, "et"):
            return
        keep = self.et.selection()
        self.et.delete(*self.et.get_children())
        for s in self.ee_steps:
            if self.et.exists(s["id"]):
                continue
            self.et.insert("", "end", iid=s["id"], text=s["id"], values=(
                s.get("title", ""), s.get("trigger", ""), s.get("room", ""), ",".join(s.get("requires", []))))
        keep = [k for k in keep if self.et.exists(k)]
        if keep:
            self.et.selection_set(keep)
        key = self.proj["map"] if self.proj else "-"
        self.ee_lab.configure(text="%d step(s)%s. Stored in data\\ee_steps\\%s.json (the project and the EE Maker's "
                                   "live files are never touched)." % (len(self.ee_steps), " - UNSAVED" if self.ee_dirty
                                                                       else "", key))

    def ee_step(self, sid=None):
        if sid is None:
            s = self.et.selection()
            sid = s[0] if s else None
        return next((x for x in self.ee_steps if x["id"] == sid), None)

    def ee_selected(self):
        s = self.ee_step()
        if not s:
            return
        rw = s.get("reward") or {}
        for k, v in (("title", s.get("title", "")), ("trigger", s.get("trigger", "")),
                     ("requires", ", ".join(s.get("requires", []))), ("item", s.get("item", "")),
                     ("hint", s.get("hint", "")), ("reward_kind", rw.get("kind", "none")),
                     ("reward_value", rw.get("value", "")), ("colour", s.get("colour", "yellow"))):
            self.ee_vars[k].set(v)
        p = s.get("pos") or [0, 0]
        W, H = max(200, self.cv.winfo_width()), max(200, self.cv.winfo_height())
        self.vx, self.vy = p[0] - W / 2 / self.scale, p[1] + H / 2 / self.scale
        self.lv["ee"].set(True)
        self.redraw()

    def ee_changed(self, note):
        self.ee_dirty = True
        self.fill_ee()
        if "ee" in self.extra_checks:
            self.run_validate()
        self.redraw()
        self.set_status(note)

    def ee_add_start(self):
        if self.proj:
            self.set_click(("ee_add",), "where the new Easter egg step happens")

    def ee_add_at(self, x, y):
        rid, fz = self._floor(x, y)
        s = self.tmod("map_ee_steps").add_step(self.ee_steps, self.proj, [x, y, fz], rid)
        self.ee_changed("EE step %s added in room %s." % (s["id"], rid))
        self.et.selection_set(s["id"])

    def ee_link_start(self):
        s = self.ee_step()
        if not s:
            messagebox.showinfo(APP, "Select a step in the EE list first.")
            return
        self.set_click(("ee_link", s["id"]), "the spot for step %s" % s["id"])

    def ee_link_to(self, sid, x, y):
        s = self.ee_step(sid)
        if not s:
            return
        rid, fz = self._floor(x, y)
        s["pos"], s["room"] = [round(x, 1), round(y, 1), round(fz, 1)], rid or ""
        self.ee_changed("EE step %s linked to room %s." % (sid, rid))

    def ee_remove(self):
        s = self.ee_step()
        if s and self.tmod("map_ee_steps").remove_step(self.ee_steps, s["id"]):
            self.ee_changed("EE step %s removed (whoever needed it now needs its requirements)." % s["id"])

    def ee_apply(self):
        s = self.ee_step()
        if not s:
            messagebox.showinfo(APP, "Select a step in the EE list first.")
            return
        v = {k: x.get().strip() for k, x in self.ee_vars.items()}
        s.update(title=v["title"] or s["id"], trigger=v["trigger"] or "interact", item=v["item"], hint=v["hint"],
                 colour=v["colour"] or "yellow",
                 requires=[r.strip() for r in v["requires"].replace(";", ",").split(",") if r.strip()],
                 reward={"kind": v["reward_kind"] or "none", "value": v["reward_value"]})
        self.ee_changed("EE step %s updated." % s["id"])

    def ee_check(self):
        if not self.proj:
            return
        self.extra_checks.add("ee")
        self.run_validate()
        MEE = self.tmod("map_ee_steps")
        c = MEE.summary(MEE.validate(self.proj, self.ee_steps))
        self.v_filter.set("all")
        self.fill_problems()
        self.nb.select(self.t_valid)
        self.set_status("EE steps: %d error(s), %d warning(s) - rows 'ee ...' in Validate." % (
            c.get("error", 0), c.get("warn", 0)))

    def ee_save(self):
        if not self.proj:
            return False
        MEE = self.tmod("map_ee_steps")
        try:
            p = MEE.save(MEE.doc_for(self.proj, self.ee_steps))
        except (OSError, ValueError) as e:
            messagebox.showerror(APP, "Could not save the steps:\n%s" % e)
            return False
        self.ee_dirty = False
        self.fill_ee()
        self.set_status("EE steps saved: %s" % p)
        return True

    def ee_export(self):
        if not self.proj:
            return
        if not self.ee_steps:
            messagebox.showinfo(APP, "No EE steps yet: Add step (click map) first.")
            return
        MEE = self.tmod("map_ee_steps")
        out = filedialog.asksaveasfilename(parent=self.root, title="Export the steps as an EE Maker file (a copy)",
                                           initialdir=os.path.join(M.PROTO, "data"),
                                           initialfile="%s_ee_from_%s.json" % (self.proj.get("bo7map", "map"),
                                                                               self.proj["map"]),
                                           defaultextension=".json", filetypes=[("EE Maker file", "*.json")])
        if not out:
            return
        if os.path.normcase(os.path.dirname(os.path.abspath(out))) == os.path.normcase(os.path.abspath(MEE.EE_LIVE_DIR)):
            messagebox.showerror(APP, "That is the EE Maker's live folder (data\\ee). Export to another folder and load "
                                      "it in the EE Maker yourself.")
            return
        try:
            p, probs = MEE.export(self.proj, self.ee_steps, out, overwrite=True)   # the save box asked about overwrite
        except (OSError, ValueError) as e:
            messagebox.showerror(APP, "Export failed:\n%s" % e)
            return
        for lv, t in probs:
            self.logln("EE Maker check %s: %s" % (lv, t))
        messagebox.showinfo(APP, "EE Maker file written:\n%s\n\n%d EE Maker check note(s) (Log tab)." % (p, len(probs)))

    def ee_import(self):
        if not self.proj:
            return
        p = filedialog.askopenfilename(parent=self.root, title="EE Maker file to bring in as steps",
                                       initialdir=os.path.join(M.PROTO, "data", "ee"), filetypes=[("EE Maker", "*.json")])
        if not p:
            return
        try:
            with open(p, encoding="utf-8-sig") as fh:
                steps = self.tmod("map_ee_steps").from_ee_maker(json.load(fh), self.proj)
        except (OSError, ValueError, KeyError, TypeError) as e:
            messagebox.showerror(APP, "Could not read it:\n%s" % e)
            return
        if self.ee_steps and not messagebox.askyesno(APP, "Replace the %d current step(s) with %d from that file?" % (
                len(self.ee_steps), len(steps))):
            return
        self.ee_steps = steps
        self.ee_changed("%d EE step(s) imported from %s (not saved yet)." % (len(steps), os.path.basename(p)))

    # ------------------------------------------------------------------ Universal Script Catalog integration (Blocker 2)
    def ee_show_step_types(self):
        """Show all available EE step types from the universal script catalog."""
        if not self.proj:
            return
        map_name = self.proj.get("map", "")
        steps = M.ee_get_map_step_types(map_name) if map_name else M.ee_get_step_types()
        if not steps:
            messagebox.showinfo(APP, "Universal script library not available or no step types found.")
            return
        w = tk.Toplevel(self.root)
        w.title("EE Step Types - %s" % (map_name or "All maps"))
        w.configure(bg=BG)
        w.geometry("800x600")
        w.transient(self.root)
        tv = ttk.Treeview(w, columns=("title", "kind", "cap", "words", "needs", "maps"), show="tree headings")
        tv.heading("#0", text="id")
        tv.column("#0", width=100)
        for c, t, wd in (("title", "title", 180), ("kind", "kind", 70), ("cap", "cap", 50),
                         ("words", "words", 150), ("needs", "needs", 100), ("maps", "maps used", 120)):
            tv.heading(c, text=t)
            tv.column(c, width=wd, stretch=(c in ("words", "maps")))
        tv.pack(fill="both", expand=True, padx=8, pady=8)
        for st in steps:
            tv.insert("", "end", iid=st["id"], text=st["id"], values=(
                st["title"], st["kind"], st["cap"], st["words"],
                ", ".join(st.get("needs", [])) if st.get("needs") else "",
                ", ".join(st.get("maps_used", [])) if st.get("maps_used") else ""))
        ttk.Button(w, text="Close", command=w.destroy).pack(pady=(0, 8))
        apply_tips(w)

    def ee_show_wonder_weapon(self):
        """Show wonder weapon configuration for this map."""
        if not self.proj:
            return
        map_name = self.proj.get("map", "")
        if not map_name:
            messagebox.showinfo(APP, "No map name in project.")
            return
        ww = M.ee_get_wonder_weapon(map_name)
        if not ww:
            messagebox.showinfo(APP, "No wonder weapon config for %s." % map_name)
            return
        w = tk.Toplevel(self.root)
        w.title("Wonder Weapon - %s" % map_name)
        w.configure(bg=BG)
        w.geometry("600x500")
        w.transient(self.root)
        tx = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 10), wrap="word")
        tx.pack(fill="both", expand=True, padx=8, pady=8)
        tx.insert("end", json.dumps(ww, indent=2))
        tx.configure(state="disabled")
        ttk.Button(w, text="Close", command=w.destroy).pack(pady=(0, 8))
        apply_tips(w)

    def ee_show_boss(self):
        """Show boss configuration for this map."""
        if not self.proj:
            return
        map_name = self.proj.get("map", "")
        if not map_name:
            messagebox.showinfo(APP, "No map name in project.")
            return
        boss = M.ee_get_boss(map_name)
        if not boss:
            messagebox.showinfo(APP, "No boss config for %s." % map_name)
            return
        w = tk.Toplevel(self.root)
        w.title("Boss - %s" % map_name)
        w.configure(bg=BG)
        w.geometry("600x500")
        w.transient(self.root)
        tx = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 10), wrap="word")
        tx.pack(fill="both", expand=True, padx=8, pady=8)
        tx.insert("end", json.dumps(boss, indent=2))
        tx.configure(state="disabled")
        ttk.Button(w, text="Close", command=w.destroy).pack(pady=(0, 8))
        apply_tips(w)

    def ee_generate_script(self):
        """Generate EE script from universal catalog for this project."""
        if not self.proj:
            return
        script = M.ee_generate_script(self.proj)
        if script.startswith("// Universal script library not available") or script.startswith("// No map name"):
            messagebox.showinfo(APP, script)
            return
        w = tk.Toplevel(self.root)
        w.title("Generated EE Script - %s" % self.proj.get("map", "map"))
        w.configure(bg=BG)
        w.geometry("900x700")
        w.transient(self.root)
        tx = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 9), wrap="none")
        tx.pack(fill="both", expand=True, padx=8, pady=8)
        tx.insert("end", script)
        tx.configure(state="disabled")
        row = ttk.Frame(w)
        row.pack(fill="x", padx=8, pady=(0, 8))
        def save_script():
            out = filedialog.asksaveasfilename(parent=w, title="Save EE script", defaultextension=".gsc",
                                               filetypes=[("GSC script", "*.gsc"), ("All files", "*.*")])
            if out:
                with open(out, "w", encoding="utf-8") as f:
                    f.write(script)
                self.set_status("EE script saved to %s" % out)
        ttk.Button(row, text="Save script...", style="Accent.TButton", command=save_script).pack(side="left")
        ttk.Button(row, text="Close", command=w.destroy).pack(side="right")
        apply_tips(w)

    def ee_export_catalog(self):
        """Export full BO3 script catalog to JSON."""
        out = filedialog.asksaveasfilename(parent=self.root, title="Export BO3 script catalog",
                                           initialdir=os.path.join(M.PROTO, "data"),
                                           initialfile="bo3_script_catalog.json",
                                           defaultextension=".json", filetypes=[("JSON", "*.json")])
        if not out:
            return
        ok, msg = M.ee_save_catalog_json(out)
        if ok:
            messagebox.showinfo(APP, msg)
        else:
            messagebox.showerror(APP, "Export failed:\n%s" % msg)
        self.set_status(msg)

    # ------------------------------------------------------------------ live results
    def toggle_live(self):
        if not self.live_on.get():
            self.live_stop()
            self.set_status("Watch BO7 live: off.")
            return
        path = self.need_saved_path()
        if not path:
            self.live_on.set(False)
            return
        try:
            LR = self.tmod("map_live_results")
            self.live_w = LR.LiveWatcher(path, on_event=None).start(from_start=False)
        except Exception as e:  # noqa: BLE001
            self.live_on.set(False)
            messagebox.showerror(APP, "Could not start the watcher:\n%s" % e)
            return
        self.live_lab.configure(text="Watching %s + geo_port_dbg\\%s.json (only what BO7 writes from now on)." % (
            LR.LOG_FILE, self.proj["map"]))
        self.set_status("Watch BO7 live: on (start the match yourself; this never starts BO7).")
        self.live_poll()

    def live_stop(self):
        if self.live_job:
            try:
                self.root.after_cancel(self.live_job)
            except tk.TclError:
                pass
            self.live_job = None
        if self.live_w is not None:
            try:
                self.live_results = self.live_w.results()
                self.live_w.stop(0.5)
            except Exception:  # noqa: BLE001
                pass
            self.live_w = None
        if hasattr(self, "live_on"):
            self.live_on.set(False)

    def live_poll(self):
        self.live_job = None
        w = self.live_w
        if w is None:
            return
        got = []
        try:
            while len(got) < 2000:
                got.append(w.queue.get_nowait())
        except queue.Empty:
            pass
        if got:
            for ev in got:
                self.live_event(ev, log=True)
            self.live_results = w.results()
            self.live_status()
            self.redraw_soon()
        self.live_job = self.root.after(400, self.live_poll)

    def live_event(self, ev, log=False):
        L = self.live
        t = ev.get("type")
        L["n"] += 1
        if t == "log_reset" or t == "match_start":
            keep = L["crash"] if t == "match_start" else None
            self.live_reset()
            self.live["crash"] = keep
            L = self.live
        if t == "wall_tile":
            wid = ev.get("wall") or ev.get("box")
            if wid and ev.get("result") in ("BLOCKS", "FAILS"):
                if ev["result"] == "FAILS":
                    L["walls"][wid] = "fail"
                elif L["walls"].get(wid) != "fail":
                    L["walls"][wid] = "pass"
            if ev.get("result") == "FAILS" and ev.get("pos"):
                L["dots"].append((ev["pos"][0], ev["pos"][1], BAD, "through %s" % (wid or "?")))
        elif t == "badspot" and ev.get("pos"):
            L["dots"].append((ev["pos"][0], ev["pos"][1], BAD, "bad spot %s" % (ev.get("wall") or "")))
            if ev.get("wall"):
                L["walls"][ev["wall"]] = "fail"
        elif t == "jump" and ev.get("result") == "Fail" and ev.get("pos"):
            L["dots"].append((ev["pos"][0], ev["pos"][1], "#fb923c", "jumped %s" % (ev.get("wall") or "")))
        elif t in ("unstuck", "zspawn"):
            L["counts"][t] = ev.get("n", 0)
            if ev.get("pos"):
                L["dots"].append((ev["pos"][0], ev["pos"][1], "#22d3ee" if t == "unstuck" else "#ef4444", t))
        elif t == "crash":
            L["crash"] = "CRASH %s%s%s" % (ev.get("code"), " at %s" % ev["at"] if ev.get("at") else "",
                                           " (%s)" % ev["where"] if ev.get("where") else "")
        elif t == "selftest_summary":
            L["summary"] = "self-test: walls %s/%s blocked, door %s, pad %s, nav rooms %s/%s" % (
                ev.get("walls_blocked"), ev.get("walls_tested"), ev.get("door"), ev.get("pad"), ev.get("nav_rooms"),
                ev.get("nav_total"))
        if log and t in ("crash", "selftest_summary", "match_start", "match_end", "log_start", "log_reset",
                         "doorway", "unstuck", "zspawn", "watch_error"):
            self.logln("[live] %s: %s" % (t, (ev.get("raw") or ev.get("text") or "")[:160]))

    def live_status(self):
        L = self.live
        nf = sum(1 for v in L["walls"].values() if v == "fail")
        txt = "%d events: walls %d blocked / %d FAILED, %d dots%s%s%s" % (
            L["n"], len(L["walls"]) - nf, nf, len(L["dots"]),
            "".join(", %s %s" % (k, v) for k, v in sorted(L["counts"].items())),
            "\n" + L["summary"] if L["summary"] else "", "\n" + L["crash"] if L["crash"] else "")
        try:
            self.live_lab.configure(text=txt)
        except tk.TclError:
            pass
        return txt

    def replay_live(self):
        path = self.need_saved_path()
        if not path:
            return
        LR = self.tmod("map_live_results")

        def work(log):
            w = LR.LiveWatcher(path, on_event=None)
            res = w.replay()
            evs = []
            try:
                while True:
                    evs.append(w.queue.get_nowait())
            except queue.Empty:
                pass
            log("replayed %s + %s: %d events" % (w.log_path, w.dbg_path, len(evs)))
            return res, evs

        def done(r):
            res, evs = r
            self.live_reset()
            for ev in evs:
                self.live_event(ev)
            self.live_results = res
            self.lv["live"].set(True)
            txt = self.live_status()
            self.redraw()
            self.set_status("Replay: " + txt.replace("\n", " | "))
        self.run_fn("Replay last log", work, done)

    def clear_live(self):
        self.live_reset()
        self.live_status()
        self.redraw()

    def auto_fix_walls(self):
        path = self.need_saved_path()
        if not path:
            return
        LR = self.tmod("map_live_results")
        results = self.live_w.results() if self.live_w is not None else self.live_results

        def done(rep):
            ws = rep.get("walls") or {}
            if not ws:
                messagebox.showinfo(APP, "No failed walls in the %s results - nothing to fix.\n(Unmatched rows: %d)" % (
                    "live / replay" if results else "last log", len(rep.get("unmatched", []))))
                return
            w = tk.Toplevel(self.root)
            w.title("Auto-fix walls (dry run) - %s" % self.proj["title"])
            w.configure(bg=BG)
            w.geometry("900x500")
            ttk.Label(w, style="Dim.TLabel", wraplength=870, justify="left", text=(
                "%d wall(s) with actions on %s. Nothing is written yet. 'Write the _wallfix copy' writes "
                "<project>_wallfix.json (raised tops + class swaps in the copy; switch_source store keys are listed "
                "for wall_piece_check.apply). The open project is never changed." % (len(ws), rep.get("host")))).pack(
                fill="x", padx=8, pady=6)
            tx = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 9), relief="flat", wrap="none")
            tx.pack(fill="both", expand=True, padx=8)
            for wid, info in ws.items():
                for a in info["actions"]:
                    tx.insert("end", "%-12s %-16s %s\n" % (wid, a["kind"], a["why"]))
            if rep.get("wall_piece_check"):
                tx.insert("end", "\nRun Wall Piece Check for classes: %s\n" % ", ".join(rep["wall_piece_check"]))
            row = ttk.Frame(w)
            row.pack(fill="x", padx=8, pady=8)

            def write():
                w.destroy()

                def written(r2):
                    out = r2.get("out")
                    if out and os.path.isfile(out) and messagebox.askyesno(
                            APP, "Copy written:\n%s\n\nOpen the copy now?" % out) and self.confirm_discard():
                        self.open_path(out)
                self.run_fn("Auto-fix walls (write copy)",
                            lambda log: LR.fix_walls(path, results, dry_run=False, log=log), written)
            ttk.Button(row, text="Write the _wallfix copy", style="Go.TButton", command=write).pack(side="left")
            ttk.Button(row, text="Close", command=w.destroy).pack(side="right")
            apply_tips(w)
        self.run_fn("Auto-fix walls (dry run)", lambda log: LR.fix_walls(path, results, dry_run=True, log=log), done)

    def draw_w2(self, cv, P, on, vis_pt):
        """live results + EE steps on the canvas; -> extra legend lines"""
        lines = []
        sc, vx, vy = self.scale, self.vx, self.vy
        L = self.live
        if on.get("live") and (L["walls"] or L["dots"]):
            wmap = {w["id"]: w for w in P.get("walls", [])} if L["walls"] else {}
            for wid, st in L["walls"].items():
                w = wmap.get(wid)
                if w is None:
                    continue
                c, h = w["center"], w["half"]
                if not vis_pt(c[0], c[1], max(h[0], h[1]) * 1.5):
                    continue
                cv.create_polygon(self.poly(c[0], c[1], max(h[0], 4 / sc), max(h[1], 4 / sc), w.get("yaw", 0)),
                                  fill="", outline=GOOD if st == "pass" else BAD, width=3 if st == "fail" else 2)
            for x, y, col, _lab in L["dots"]:
                if not vis_pt(x, y):
                    continue
                sx, sy = (x - vx) * sc, (vy - y) * sc
                cv.create_oval(sx - 4, sy - 4, sx + 4, sy + 4, fill=col, outline="#ffffff")
            nf = sum(1 for v in L["walls"].values() if v == "fail")
            lines.append(("Live: walls %d blocked / %d FAILED, %d dots%s" % (
                len(L["walls"]) - nf, nf, len(L["dots"]),
                "".join(", %s %s" % kv for kv in sorted(L["counts"].items()))), BAD if nf else GOOD))
        if on.get("live") and L["crash"]:
            Wc = max(200, cv.winfo_width())
            cv.create_rectangle(0, 28, Wc, 56, fill="#7f1d1d", outline="")
            cv.create_text(Wc / 2, 42, text=L["crash"] + "  (see Log)", fill="#ffffff", font=("Segoe UI", 11, "bold"))
        if on.get("ee") and self.ee_steps:
            ic = getattr(self.tmod("map_ee_steps"), "ICONS", {})
            pos = {s["id"]: s.get("pos") for s in self.ee_steps}
            for s in self.ee_steps:
                p = s.get("pos")
                if not p:
                    continue
                sx, sy = (p[0] - vx) * sc, (vy - p[1]) * sc
                for r in s.get("requires", []):
                    q = pos.get(r)
                    if q:
                        cv.create_line((q[0] - vx) * sc, (vy - q[1]) * sc, sx, sy, fill="#facc15", dash=(5, 3),
                                       arrow="last")
                if not vis_pt(p[0], p[1]):
                    continue
                g, col = ic.get(s.get("trigger"), ("?", "#facc15"))
                cv.create_polygon(sx, sy - 10, sx + 10, sy, sx, sy + 10, sx - 10, sy, fill=col, outline="#0b0f14")
                cv.create_text(sx, sy, text=g, fill="#0b0f14", font=("Segoe UI", 8, "bold"))
                cv.create_text(sx + 12, sy - 8, anchor="w", text=s["id"], fill="#fde68a", font=("Segoe UI", 8, "bold"))
        return lines

    # ------------------------------------------------------------------ host wizard + levels
    def host_wizard(self):
        path = self.need_saved_path()
        if not path:
            return
        HW = self.tmod("host_wizard")
        self.run_fn("Host wizard", lambda log: HW.recommend(path, log=log), lambda r: self._host_done(path, r))

    def _host_done(self, path, recs):
        picks = [r for r in recs if r.get("host")]
        skipped = [s for r in recs if not r.get("host") for s in r.get("skipped", [])]
        dflt = M.default_host(self.proj["map"])
        w = tk.Toplevel(self.root)
        w.title("Host wizard - %s" % self.proj["title"])
        w.configure(bg=BG)
        w.geometry("1100x520")
        ttk.Label(w, style="Head.TLabel", text="Host wizard").pack(anchor="w", padx=8, pady=(8, 0))
        ttk.Label(w, style="Dim.TLabel", wraplength=1070, justify="left", text=(
            "Best first. Now: %s. %s* = your default host (Settings). 'Use this host' writes a COPY on that host + "
            "anchor; the open project is unchanged.%s" % (
                self.proj.get("bo7_title") or self.proj["bo7map"], "" if dflt else "No default host set. ",
                ("  Skipped: " + "; ".join("%s (%s)" % (s["title"], s["why"]) for s in skipped)) if skipped else ""))
                  ).pack(fill="x", padx=8, pady=4)
        cols = ("host", "mode", "nav", "floor", "budget", "score", "notes")
        tv = ttk.Treeview(w, columns=cols, show="tree headings", height=12)
        tv.heading("#0", text="#")
        tv.column("#0", width=34, stretch=False)
        for c, t, wd in (("host", "host", 190), ("mode", "mode", 70), ("nav", "rooms on nav", 100),
                         ("floor", "floor / start", 100), ("budget", "budget (free/room, unit)", 150),
                         ("score", "score", 60), ("notes", "notes", 380)):
            tv.heading(c, text=t)
            tv.column(c, width=wd, stretch=(c == "notes"))
        tv.pack(fill="both", expand=True, padx=8, pady=4)
        for i, r in enumerate(picks):
            bd, bud = r.get("breakdown") or {}, (r.get("breakdown") or {}).get("budget") or {}
            tv.insert("", "end", iid=str(i), text=str(r.get("rank", i + 1)), values=(
                "%s%s (%s)" % ("* " if r["host"] == dflt else "", r["title"], r["host"]), r["mode"],
                "%s / %s" % (bd.get("rooms_on_nav", "-"), bd.get("rooms", "-")) if r.get("usable") else "-",
                "%.0f%% / %.0f%%" % (100 * bd.get("floor_on_nav", 0), 100 * bd.get("start_room", 0))
                if r.get("usable") else "-",
                "%s, %s" % (bud.get("free_per_room", "-"), bud.get("unit_cap", "-")),
                "%.3f" % r.get("score", 0), "; ".join(r.get("notes", [])) or ("" if r.get("usable") else "not usable")))
        if picks:
            tv.selection_set("0")
        row = ttk.Frame(w)
        row.pack(fill="x", padx=8, pady=8)

        def chosen():
            s = tv.selection()
            r = picks[int(s[0])] if s else None
            if r is None or not r.get("usable") or not r.get("anchor_bo7"):
                messagebox.showinfo(APP, "Pick a usable row first.", parent=w)
                return None
            return r

        def use():
            r = chosen()
            if not r:
                return
            try:
                dst = M.host_copy(M.load_project(path), r, path)
            except (OSError, ValueError) as e:
                messagebox.showerror(APP, str(e), parent=w)
                return
            w.destroy()
            if messagebox.askyesno(APP, "Copy on %s (%s) written:\n%s\n\nOpen the copy now?" % (
                    r["title"], r["mode"], dst)) and self.confirm_discard():
                self.open_path(dst)

        def set_default():
            r = chosen()
            if not r:
                return
            mm = M.mm_settings()
            mm["default_host"][self.proj["map"]] = r["host"]
            try:
                M.save_mm_settings(mm)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror(APP, "Could not save the setting:\n%s" % e, parent=w)
                return
            self.mm = M.mm_settings()
            messagebox.showinfo(APP, "Default host for %s: %s." % (self.proj["map"], r["title"]), parent=w)
        ttk.Button(row, text="Use this host (write a copy)", style="Go.TButton", command=use).pack(side="left")
        ttk.Button(row, text="Set as default host for this map", command=set_default).pack(side="left", padx=6)
        ttk.Button(row, text="Close", command=w.destroy).pack(side="right")
        apply_tips(w)

    def place_levels(self):
        path = self.need_saved_path()
        if not path:
            return
        HW = self.tmod("host_wizard")
        host = M.default_host(self.proj["map"]) or self.proj["bo7map"]
        self.run_fn("Place levels (dry run, %s)" % host,
                    lambda log: HW.place_levels(path, host=host, dry_run=True, log=log),
                    lambda r: self._levels_done(path, host, r))

    def _levels_done(self, path, host, r):
        HW = self.tmod("host_wizard")
        w = tk.Toplevel(self.root)
        w.title("Place levels (dry run) - %s" % self.proj["title"])
        w.configure(bg=BG)
        w.geometry("900x520")
        lk = r.get("links") or {}
        ttk.Label(w, style="Dim.TLabel", wraplength=870, justify="left", text=(
            "%s on %s: %d rooms, %d levels in %d groups. Rooms on host navmesh: BEFORE %d, AFTER %d (whole-map best %d). "
            "Links: %d teleport pads ok, %d kept, %d BROKEN. Nothing written yet." % (
                self.proj["map"], host, r.get("rooms", 0), r.get("levels", 0), r.get("groups", 0), r.get("before", 0),
                r.get("after", 0), r.get("whole_map_best", 0), lk.get("teleport_pads_ok", 0), len(lk.get("kept", [])),
                len(lk.get("broken", []))))).pack(fill="x", padx=8, pady=6)
        tx = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 9), relief="flat", wrap="none")
        tx.pack(fill="both", expand=True, padx=8)
        for x in r.get("placement", []):
            tx.insert("end", "levels %-12s %3d rooms: %3d -> %3d on nav  shift %s  %s\n" % (
                ",".join(map(str, x.get("levels", [])))[:12], x.get("rooms", 0), x.get("before", 0), x.get("after", 0),
                x.get("shift"), x.get("what", "")))
        for b in lk.get("broken", []):
            tx.insert("end", "BROKEN %s %s between levels %s (%s)\n" % (b["kind"], b["id"], b["levels"], b["why"]))
        row = ttk.Frame(w)
        row.pack(fill="x", padx=8, pady=8)

        def write():
            w.destroy()

            def written(r2):
                dst = r2.get("written")
                if dst and os.path.isfile(dst) and messagebox.askyesno(
                        APP, "Copy written:\n%s\nRooms on navmesh %d -> %d\n\nOpen the copy now?" % (
                            dst, r2.get("before", 0), r2.get("after", 0))) and self.confirm_discard():
                    self.open_path(dst)
            self.run_fn("Place levels (write copy)",
                        lambda log: HW.place_levels(path, host=host, dry_run=False, log=log), written)
        ttk.Button(row, text="Write the _levels copy", style="Go.TButton", command=write).pack(side="left")
        ttk.Button(row, text="Close", command=w.destroy).pack(side="right")
        apply_tips(w)

    # ------------------------------------------------------------------ 3D + compare
    def _proj_file(self):
        """the saved project file, or (unsaved edits) a temp copy of the in-memory project"""
        if not self.proj:
            messagebox.showinfo(APP, "Open a map project first.")
            return None
        if self.path and os.path.isfile(self.path) and not self.dirty:
            return self.path
        import tempfile
        p = os.path.join(tempfile.gettempdir(), "bw_map_maker_view_%s.json" % self.proj["map"])
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(self.proj, fh)
        return p

    def map_look(self):
        """12-04: own floors / walls / ceilings / doors, or the original BO3 look, as real BO7 models (map_look_gui.py)"""
        if not self._proj_file():
            return
        room = self.sel[1] if self.sel and self.sel[0] == "rooms" else None
        try:
            import map_look_gui
            map_look_gui.open_window(self.root, self.proj, M.KRONOS, room)
        except Exception as e:  # noqa: BLE001
            self.logln(traceback.format_exc())
            messagebox.showerror(APP, "The look window failed:\n%s" % e)

    def view_3d(self):
        p = self._proj_file()
        if not p:
            return
        room = self.sel[1] if self.sel and self.sel[0] == "rooms" else (
            (self.find(*self.sel) or {}).get("room") if self.sel else None)
        try:
            self.tmod("map_preview3d").open_preview(self.root, p, room=room)
        except Exception as e:  # noqa: BLE001
            self.logln(traceback.format_exc())
            messagebox.showerror(APP, "3D view failed:\n%s" % e)

    def preview_host_alignment(self):
        """Open a non-destructive 3D copy transformed from BO3 origin to configured host anchor."""
        if not self.proj:
            messagebox.showinfo(APP, "Open a map project first.")
            return
        source_anchor = self.proj.get("anchor_bo3")
        host_anchor = self.proj.get("anchor_bo7")
        if not (isinstance(source_anchor, (list, tuple)) and len(source_anchor) == 3
                and isinstance(host_anchor, (list, tuple)) and len(host_anchor) == 3):
            messagebox.showwarning(APP, "This project needs explicit anchor_bo3 and anchor_bo7 coordinates before an alignment preview can be generated.\n\nNo player-relative anchor will be guessed.")
            return
        try:
            source_unit = str((self.proj.get("import") or {}).get("units", "in"))
            settings = self.proj.get("coordinate_transform") or {}
            transform = MRA.MapCoordinateTransform(
                tuple(source_anchor), tuple(host_anchor), tuple(settings.get("position_offset", (0, 0, 0))),
                float(self.proj.get("yaw", 0.0)), float(settings.get("unit_scale", 1.0)),
                source_unit, "game_unit")
            preview = MRA.transform_map_maker_project(self.proj, transform)
            audit = preview["coordinate_preview"].get("alignment_audit", {})
            wall_audit = audit.get("visual_walls_without_collision_candidate", {})
            door_audit = audit.get("doorways", {})
            spawn_audit = audit.get("player_spawn_safety", {})
            nav_audit = audit.get("navigation_coordinates", {})
            reachability = audit.get("room_reachability", {})
            preview["title"] = str(self.proj.get("title", self.proj.get("map", "Map"))) + " — BO7 anchor alignment (offline preview)"
            import tempfile
            safe_map = re.sub(r"[^A-Za-z0-9_.-]", "_", str(self.proj.get("map", "map")))
            path = os.path.join(tempfile.gettempdir(), "bw_map_alignment_%s.json" % safe_map)
            with open(path, "w", encoding="utf-8") as stream:
                json.dump(preview, stream, ensure_ascii=False)
            room = self.sel[1] if self.sel and self.sel[0] == "rooms" else None
            self.tmod("map_preview3d").open_preview(self.root, path, room=room)
            self.logln("Opened offline host-anchor alignment preview; source project unchanged; runtime transform remains unverified.")
            self.logln("Alignment audit: %s; visual walls=%s; collision candidates=%s; doors=%s; player-spawn overlap candidates=%s; nav waypoints=%s. Missing source layers stay unknown; no runtime checks are certified." % (
                audit.get("status", "unknown"), wall_audit.get("wall_count", "unknown"),
                wall_audit.get("candidate_collision_count", "unknown"), door_audit.get("count", "unknown"),
                len(spawn_audit.get("possible_wall_overlaps", [])), nav_audit.get("waypoint_count", "unknown")))
            self.logln("Room graph (offline estimate): status=%s; rooms=%s; edges=%s; reachable=%s; unreachable=%s; source links=%s; unresolved links=%s." % (
                reachability.get("status", "unknown"), reachability.get("room_count", "unknown"),
                reachability.get("graph_edge_count", "unknown"), len(reachability.get("reachable_room_ids", [])),
                len(reachability.get("unreachable_room_ids", [])), len(reachability.get("transport_edges", [])),
                len(reachability.get("unresolved_transport_links", []))))
        except Exception as exc:  # noqa: BLE001
            self.logln(traceback.format_exc())
            messagebox.showerror(APP, "Could not build the alignment preview:\n%s" % exc)

    def compare_with(self):
        if not self.proj:
            messagebox.showinfo(APP, "Open a map project first.")
            return
        other = filedialog.askopenfilename(parent=self.root, initialdir=M.MAPS_DIR, title="Compare this project with...",
                                           filetypes=[("Map Maker project", "*.json")])
        if not other:
            return
        MD = self.tmod("map_diff")
        new = copy.deepcopy(self.proj) if (self.dirty or not self.path) else self.path
        ok_ = os.path.splitext(os.path.basename(other))[0]
        out = os.path.join(M.MAPS_DIR, "_diff", "%s__vs__%s.png" % (ok_, self.proj["map"]))

        def work(log):
            res = MD.diff(other, new)
            lines = []
            MD.report(res, log=lines.append)
            png = None
            try:
                os.makedirs(os.path.dirname(out), exist_ok=True)
                png = MD.render_diff_png(other, new, out_png=out, result=res)
            except Exception as e:  # noqa: BLE001
                lines.append("(picture failed: %s)" % e)
            return res, lines, png

        def done(r):
            res, lines, png = r
            w = tk.Toplevel(self.root)
            w.title("Compare - %s vs %s" % (ok_, self.proj["map"]))
            w.configure(bg=BG)
            w.geometry("900x560")
            ttk.Label(w, style="Dim.TLabel", wraplength=870, justify="left", text=(
                "OLD = %s\nNEW = this project%s. %d change(s)." % (other, " (unsaved edits)" if isinstance(new, dict)
                                                                    else "", res.get("total_changes", 0)))).pack(
                fill="x", padx=8, pady=6)
            tx = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 9), relief="flat", wrap="none")
            tx.pack(fill="both", expand=True, padx=8)
            tx.insert("end", "\n".join(lines))
            row = ttk.Frame(w)
            row.pack(fill="x", padx=8, pady=8)
            if png and os.path.isfile(png):
                ttk.Button(row, text="Open picture", style="Accent.TButton", command=lambda: os.startfile(png)).pack(
                    side="left")
                os.startfile(png)
            ttk.Button(row, text="Close", command=w.destroy).pack(side="right")
            apply_tips(w)
        self.run_fn("Compare with %s" % ok_, work, done)

    # ------------------------------------------------------------------ batch
    def batch_ready(self):
        b, packs = M.current_bundle()
        if not packs:
            messagebox.showinfo(APP, "No bundle.json found:\n" + "\n".join(M.BUNDLE_CANDIDATES))
            return
        if self.busy:
            messagebox.showinfo(APP, "Please wait - something is still running.")
            return
        if not messagebox.askyesno(APP, "Make it ready on all %d maps of\n%s\n\n%s\n\nOne by one: copies only "
                                        "(<map>_rd), offered fixes declined, staging build + DRY-RUN test. Never "
                                        "installs. This can take a while. Start?" % (
                                            len(packs), b, "\n".join("- " + p["title"] for p in packs))):
            return
        w = tk.Toplevel(self.root)
        w.title("Make all maps ready (batch)")
        w.configure(bg=BG)
        w.geometry("1000x380")
        ttk.Label(w, style="Dim.TLabel", text="Bundle: %s (details in the Log tab)" % b).pack(anchor="w", padx=8,
                                                                                               pady=6)
        tv = ttk.Treeview(w, columns=("title", "status", "text"), show="tree headings", height=10)
        tv.heading("#0", text="map")
        tv.column("#0", width=190)
        for c, t, wd in (("title", "title", 230), ("status", "result", 170), ("text", "details", 380)):
            tv.heading(c, text=t)
            tv.column(c, width=wd, stretch=(c == "text"))
        for lv_, col in (("ok", GOOD), ("bad", BAD), ("wait", DIM)):
            tv.tag_configure(lv_, foreground=col)
        tv.pack(fill="both", expand=True, padx=8, pady=4)
        for i, p in enumerate(packs):
            tv.insert("", "end", iid=str(i), text=p["key"], values=(p["title"], "waiting", ""), tags=("wait",))
        foot = ttk.Label(w, style="Dim.TLabel", text="running ...")
        foot.pack(fill="x", padx=8, pady=(0, 8))

        def upd(i, row):
            try:
                tv.item(str(i), values=(packs[i]["title"], row["status"], row["text"][:200]),
                        tags=("ok" if row["ok"] else "bad",))
            except tk.TclError:
                pass

        def done(rows):
            n = sum(1 for r in rows if r["ok"])
            try:
                foot.configure(text="%d of %d READY. Copies only, nothing installed." % (n, len(rows)),
                               style="Good.TLabel" if n == len(rows) else "Warn.TLabel")
            except tk.TclError:
                pass
            self.set_status("Batch make ready: %d of %d READY" % (n, len(rows)))
        self.run_fn("Make all maps ready (batch)", lambda log: M.batch_ready(
            [p["project"] for p in packs], log=log, on_item=lambda i, row: self.q.put((upd, (i, row)))), done)

    # ------------------------------------------------------------------ help + settings
    def help_window(self):
        w = tk.Toplevel(self.root)
        w.title("%s - help" % APP)
        w.configure(bg=BG)
        w.geometry("860x600")
        tx = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 10), relief="flat", wrap="word")
        tx.pack(fill="both", expand=True, padx=8, pady=8)
        tx.insert("end", HELP_TEXT)
        tx.configure(state="disabled")
        ttk.Button(w, text="Close", command=w.destroy).pack(pady=(0, 8))
        w.bind("<Escape>", lambda e: w.destroy())
        apply_tips(w)

    def settings_page(self):
        mm = M.mm_settings()
        cfg = bw_paths.load(refresh=True)
        w = tk.Toplevel(self.root)
        w.title("%s - Settings" % APP)
        w.configure(bg=BG)
        w.transient(self.root)
        ttk.Label(w, style="Head.TLabel", text="Settings").grid(row=0, column=0, columnspan=4, sticky="w", padx=8,
                                                                pady=(8, 0))
        ttk.Label(w, style="Dim.TLabel", text="Saved in %s (the shared tools config, key 'map_maker'). Blank path = "
                                              "default (shown right)." % bw_paths.settings_file(),
                  wraplength=860).grid(row=1, column=0, columnspan=4, sticky="w", padx=8, pady=(0, 6))
        keys = [("kronos_root", "BO7 Kronos folder", "dir", bw_paths.kronos_root),
                ("workbench", "Workbench", "dir", bw_paths.workbench),
                ("staging", "Staging", "dir", bw_paths.staging),
                ("python312", "Python 3.12", "exe", bw_paths.python312),
                ("blender", "Blender", "exe", lambda: M.blender_path())]
        pv, stl = {}, {}

        def recheck_row(k):
            v = pv[k].get().strip()
            r = M.check_paths({k: v})[0]
            shown = v
            if not v:
                try:
                    bw_paths._IGNORE.add(k)
                    shown = dict((x[0], x[3]) for x in keys)[k]() or ""
                except Exception:  # noqa: BLE001
                    shown = ""
                finally:
                    bw_paths._IGNORE.discard(k)
            ok = r[2] if v else (bool(shown) and os.path.exists(shown))
            stl[k].configure(text=("default: %s  " % (shown or "(off)") if not v else "") +
                             ("(ok)" if ok else "(%s)" % (r[3] if v else "missing")),
                             style="Good.TLabel" if ok else "Bad.TLabel")
        for i, (k, lab, kind, _fn) in enumerate(keys):
            r = i + 2
            ttk.Label(w, text=lab).grid(row=r, column=0, sticky="w", padx=8, pady=2)
            pv[k] = tk.StringVar(value=str(cfg.get(k, "") or ""))
            ttk.Entry(w, textvariable=pv[k], width=56).grid(row=r, column=1, sticky="ew", pady=2)

            def browse(k=k, kind=kind, lab=lab):
                p = (filedialog.askopenfilename(parent=w, title=lab, filetypes=[("Program", "*.exe")]) if kind == "exe"
                     else filedialog.askdirectory(parent=w, title=lab))
                if p:
                    pv[k].set(os.path.normpath(p))
            ttk.Button(w, text="...", width=3, command=browse).grid(row=r, column=2, padx=4)
            stl[k] = ttk.Label(w, style="Dim.TLabel", wraplength=330)
            stl[k].grid(row=r, column=3, sticky="w", padx=(0, 8))
            pv[k].trace_add("write", lambda *_a, k=k: recheck_row(k))
            recheck_row(k)
        r0 = len(keys) + 2
        ttk.Separator(w).grid(row=r0, column=0, columnspan=4, sticky="ew", padx=8, pady=6)
        tb = tk.StringVar(value=str(mm["tile_budget"]))
        lc = tk.StringVar(value=str(mm["live_cap"]))
        ttk.Label(w, text="Tile budget per room").grid(row=r0 + 1, column=0, sticky="w", padx=8)
        ttk.Entry(w, textvariable=tb, width=8).grid(row=r0 + 1, column=1, sticky="w")
        ttk.Label(w, text="Live cap (pieces per room)").grid(row=r0 + 2, column=0, sticky="w", padx=8)
        ttk.Entry(w, textvariable=lc, width=8).grid(row=r0 + 2, column=1, sticky="w")
        ttk.Label(w, style="Dim.TLabel", wraplength=330, text="Validate warns on rooms over these (kinds 'tile budget' "
                                                               "/ 'live cap').").grid(row=r0 + 1, column=3, rowspan=2,
                                                                                      sticky="w")
        key = self.proj["map"] if self.proj else ""
        dh = tk.StringVar(value=mm["default_host"].get(key, ""))
        ttk.Label(w, text="Default host for %s" % (key or "(no map open)")).grid(row=r0 + 3, column=0, sticky="w",
                                                                                padx=8, pady=4)
        ttk.Combobox(w, textvariable=dh, values=[""] + [h for h, _t in M.HOSTS_W2], state="readonly" if key else
                     "disabled", width=20).grid(row=r0 + 3, column=1, sticky="w")
        others = ", ".join("%s: %s" % kv for kv in sorted(mm["default_host"].items()) if kv[0] != key)
        ttk.Label(w, style="Dim.TLabel", wraplength=330, text="Used by Place levels and marked * in the Host wizard. "
                                                               + ("Others: " + others if others else "")).grid(
            row=r0 + 3, column=3, sticky="w")

        def save():
            try:
                t, c = int(tb.get()), int(lc.get())
                if t <= 0 or c <= 0:
                    raise ValueError("budgets must be above 0")
            except ValueError as e:
                messagebox.showerror(APP, "Budgets must be whole numbers above 0 (%s)." % e, parent=w)
                return
            paths = {k: v.get().strip() for k, v in pv.items()}
            bad = [x for x in M.check_paths(paths) if not x[2]]
            if bad and not messagebox.askyesno(APP, "These paths look wrong:\n%s\n\nSave anyway?" % "\n".join(
                    "%s: %s (%s)" % (x[0], x[1], x[3]) for x in bad), parent=w):
                return
            mm["tile_budget"], mm["live_cap"] = t, c
            if key:
                if dh.get():
                    mm["default_host"][key] = dh.get()
                else:
                    mm["default_host"].pop(key, None)
            try:
                f = M.save_mm_settings(mm, paths)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror(APP, "Could not save:\n%s" % e, parent=w)
                return
            global VENV_PY
            VENV_PY = bw_paths.python312()
            self.mm = M.mm_settings()
            if paths.get("blender") and os.path.isfile(paths["blender"]):
                os.environ["BLENDER"] = paths["blender"]
            w.destroy()
            self.recheck(now=True)
            self.set_status("Settings saved to %s (folder changes reach other open tools when they restart)." % f)

        def all_paths():
            try:
                bw_paths.paths_dialog(self.root, APP)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror(APP, str(e), parent=w)
                return
            fresh = bw_paths.load(refresh=True)
            for k in pv:
                pv[k].set(str(fresh.get(k, "") or ""))
        row = ttk.Frame(w)
        row.grid(row=r0 + 4, column=0, columnspan=4, sticky="ew", padx=8, pady=10)
        ttk.Button(row, text="All paths...", command=all_paths).pack(side="left")
        ttk.Button(row, text="OK", style="Accent.TButton", command=save).pack(side="right")
        ttk.Button(row, text="Cancel", command=w.destroy).pack(side="right", padx=6)
        w.columnconfigure(1, weight=1)
        apply_tips(w)


# ===================================================================================================== app
# ===================================================================================================== 12-01 final wire
HELP_TEXT_W3 = """
12-01 FINAL WIRE (More tab)
  New map (import wizard)...  guided import (tools\\map_import_wizard.py): source -> detect -> host -> import -> post
                              steps -> summary. The new project opens when the wizard closes (never overwrites).
  Auto doors + prices...      tools\\map_doors_auto.py: dry run summary first; OK writes a <map>_doors COPY and opens it.
  Co-op check                 tools\\map_coop_check.py: spawns, start area, reachable buyables, door prices -> Validate.
  Fix co-op spawns            proposes spread player spawns in the start area -> a <map>_coop COPY.
  History...                  tools\\project_history.py: every Map Maker save is snapshotted automatically (outside
                              data\\maps). List versions, what changed since, restore (asks; snapshots first).
  Edit lock                   the open project is locked for 'map_maker' (tools\\edit_lock.py); you are warned when
                              another tool / AI holds it. Released on close or when another project opens.
  Mood + zombies              mood preset (tools\\map_mood.py) and per-map zombie settings (tools\\map_zombie_settings.py):
                              validate, preview table, save to data\\map_moods.json / data\\map_zombie_settings.json.
                              Import packs carry them (proven settings only).
  Room kits                   tools\\room_kits.py: save the selected room(s) as a kit, preview, place a kit by clicking
                              the map -> a <map>_kit COPY (the open project is unchanged).
  Budget heat map             tools\\budget_heatmap.py: live entities per spot (green / yellow / red over the 740 work
                              cap); worst spots in the Log.
  Minimap preview             tools\\minimap_preview.py: what the F10 minimap v2 will show.
  Export to BO3 Radiant...    tools\\export_to_bo3.py: a .map + README under D:\\zm_bo7_staging\\bo3_export\\<key>.
  Export to BO3 prefab...     the same as a prefab: <key>\\map_source\\_prefabs\\blackwing\\<key>.map (File > Import Prefab).
  Target: BO7 / BO3           (top bar) BO3 = Build writes the BO3 prefab instead of the BO7 pack; BO7 is unchanged.
  Model Viewer                starts tools\\model_viewer.pyw.
"""

W3_TIPS = {
    "New map (import wizard)...": "Guided import of a new map (mesh or BO3 export); the new project opens afterwards.",
    "Auto doors + prices...": "Find doorways + set BO3-style prices: dry run summary, then a _doors COPY.",
    "Co-op check": "Is this map ready for 4 players? Results go into the Validate tab.",
    "Fix co-op spawns": "Propose spread player spawns in the start area -> a _coop COPY.",
    "History...": "Saved versions of this project (auto snapshot on every save): diff, restore.",
    "Show diff": "What changed between the chosen version and the project now.",
    "Restore this version...": "Write the chosen version back (asks; the current file is snapshotted first).",
    "Lock status": "Who holds edit locks (tools\\edit_lock.py).",
    "Validate settings": "Check the mood presets and zombie settings (ranges, Enemy Maker ids, theme rules).",
    "Preview table": "What the zombie settings do round by round on this map.",
    "Save mood for this map": "Store the chosen mood preset for this map key in data\\map_moods.json.",
    "Save zombie settings": "Store these zombie settings for this map key in data\\map_zombie_settings.json.",
    "Save selected as kit...": "Save the room id(s) in the box as a room kit (data\\room_kits).",
    "Place kit (click map)": "Then click the map: the chosen kit is pasted there into a _kit COPY.",
    "Kit preview": "Show the chosen kit's top-down picture.",
    "Budget heat map": "Live entity load per spot (green / yellow / red), picture + worst spots in the Log.",
    "Minimap preview": "What the F10 minimap will show for this project.",
    "Export to BO3 Radiant...": "Write a BO3 Radiant .map + README to staging for this project.",
    "Export to BO3 prefab...": "Write this project as a BO3 Radiant prefab (_prefabs/blackwing/<key>.map) to import into a map.",
    "Model Viewer": "Start the Model Viewer (bw_model folders, bundles, LODs, collision).",
    "Asset browser": "Asset Hub models for the current Target (BO3 / WaW / BO1) - insert one as a prop. BO7 cannot load new models.",
    "Open folder": "Open the output folder in Explorer.",
}


class W3Mixin:
    """12-01 final wire: import wizard, auto doors, co-op check, project history, edit lock, mood + zombie settings,
    room kits, budget heat map, minimap preview, BO3 Radiant export, Model Viewer. Calls the tool modules (tmod);
    project writes go to COPIES; the tools' own data stores are written only on an explicit Save button."""

    LOCK_OWNER = "map_maker"

    # ------------------------------------------------------------------ state + project change
    def init_w3(self):
        self.lock_path = None
        self.lock_job = None
        self.coop_rows = []
        self.heat_win = None

    def w2_project_changed(self):
        super().w2_project_changed()
        self.extra_checks.discard("coop")
        self.coop_rows = []
        self.take_lock()
        try:
            self.fill_w3()
        except Exception as e:  # noqa: BLE001
            self.logln("More tab not refreshed: %s" % e)

    # ------------------------------------------------------------------ edit lock
    def take_lock(self):
        self.drop_lock()
        if not self.path or not os.path.isfile(self.path):
            return
        try:
            EL = self.tmod("edit_lock")
            if EL.acquire(self.path, self.LOCK_OWNER, ttl=1800, note="Map Maker open project"):
                self.lock_path = self.path
                self.lock_job = self.root.after(600000, self.refresh_lock)
            else:
                info = EL.who_has(self.path) or {}
                messagebox.showwarning(APP, "%s is being edited by '%s' (since %s, lock until %s).\n\nYou can look, but "
                                            "save to a copy or wait - two editors on one file lose work." % (
                                                os.path.basename(self.path), info.get("owner", "?"),
                                                info.get("acquired", "?"), info.get("expires", "?")))
                self.logln("edit lock: %s held by %s" % (self.path, info.get("owner", "?")))
        except Exception as e:  # noqa: BLE001
            self.logln("edit lock not taken: %s" % e)
        self.lock_label()

    def refresh_lock(self):
        self.lock_job = None
        if self.lock_path:
            try:
                self.tmod("edit_lock").refresh(self.lock_path, self.LOCK_OWNER, ttl=1800)
            except Exception:  # noqa: BLE001
                pass
            self.lock_job = self.root.after(600000, self.refresh_lock)

    def drop_lock(self):
        if self.lock_job:
            try:
                self.root.after_cancel(self.lock_job)
            except tk.TclError:
                pass
            self.lock_job = None
        if self.lock_path:
            try:
                self.tmod("edit_lock").release(self.lock_path, self.LOCK_OWNER)
            except Exception:  # noqa: BLE001
                pass
            self.lock_path = None

    def lock_label(self):
        try:
            self.w3_lock.configure(text=("Edit lock: held by Map Maker (%s)" % os.path.basename(self.lock_path))
                                   if self.lock_path else "Edit lock: none (project not saved, or held by someone else)")
        except (AttributeError, tk.TclError):
            pass

    def lock_status(self):
        try:
            rows = self.tmod("edit_lock").status()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "edit_lock status failed:\n%s" % e)
            return
        messagebox.showinfo(APP, "\n".join("%s  %s%s  until %s" % (
            r.get("owner"), r.get("path"), "  (STALE)" if r.get("stale") else "", r.get("expires")) for r in rows)
            or "No edit locks.")

    # ------------------------------------------------------------------ history
    def history_snapshot(self, path, reason="Map Maker save"):
        """snapshot(project, reason, 'map_maker') in the background on every save"""
        def work():
            try:
                v = self.tmod("project_history").snapshot(path, reason, "map_maker")
                if v:
                    self.qlog("history: snapshot %s (%s)" % (v.get("id"), reason))
            except Exception as e:  # noqa: BLE001
                self.qlog("history snapshot failed: %s" % e)
        threading.Thread(target=work, daemon=True).start()

    def history_window(self):
        if not self.path or not os.path.isfile(self.path):
            messagebox.showinfo(APP, "Save the project first - history follows the saved file.")
            return
        PH = self.tmod("project_history")
        path = self.path
        w = tk.Toplevel(self.root)
        w.title("History - %s" % os.path.basename(path))
        w.configure(bg=BG)
        w.geometry("980x560")
        tv = ttk.Treeview(w, columns=("utc", "author", "reason", "counts"), show="tree headings", height=12)
        tv.heading("#0", text="version")
        tv.column("#0", width=200)
        for c, t, wd in (("utc", "saved (UTC)", 150), ("author", "by", 90), ("reason", "reason", 300),
                         ("counts", "rooms / walls / doors", 160)):
            tv.heading(c, text=t)
            tv.column(c, width=wd, stretch=(c == "reason"))
        tv.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        out = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 9), relief="flat", height=10, wrap="word")
        out.pack(fill="both", expand=False, padx=8, pady=4)

        def fill():
            tv.delete(*tv.get_children())
            for v in PH.list_versions(path):
                c = v.get("counts") or {}
                tv.insert("", "end", iid=v["id"], text=v["id"], values=(
                    v.get("utc") or v.get("stamp"), v.get("author"), v.get("reason"),
                    "%s / %s / %s" % (c.get("rooms"), c.get("walls"), c.get("doors"))))

        def chosen():
            s = tv.selection()
            if not s:
                messagebox.showinfo(APP, "Pick a version first.", parent=w)
            return s[0] if s else None

        def diff():
            vid = chosen()
            if not vid:
                return
            try:
                r = PH.diff_summary(path, vid)
            except Exception as e:  # noqa: BLE001
                r = {"summary": "diff failed: %s" % e}
            out.delete("1.0", "end")
            sm = r.get("summary", "")
            if isinstance(sm, dict):
                sm = "\n".join("  %-14s %s" % (k, ", ".join("%s %s" % kv for kv in v.items() if kv[1]) if isinstance(
                    v, dict) else v) for k, v in sm.items())
            out.insert("end", "%s -> now: %s change(s)%s\n%s\n%s\n" % (
                vid, r.get("total_changes", "?"), " (identical)" if r.get("identical") else "", r.get("header", ""), sm))

        def restore():
            vid = chosen()
            if not vid:
                return
            if self.dirty and not messagebox.askyesno(APP, "You have unsaved edits; restoring replaces the file and "
                                                           "drops them. Go on?", parent=w):
                return
            if not messagebox.askyesno(APP, "Restore version %s over\n%s?\n\nThe current file is snapshotted first, so "
                                            "this can be undone from History." % (vid, path), parent=w):
                return
            try:
                rep = PH.restore(path, vid, dry_run=False, author="map_maker")
            except Exception as e:  # noqa: BLE001
                messagebox.showerror(APP, "Restore failed:\n%s" % e, parent=w)
                return
            self.logln("history restore: %s" % json.dumps(rep, default=str)[:400])
            self.dirty = False
            self.open_path(path)
            fill()
        b = ttk.Frame(w)
        b.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(b, text="Show diff", command=diff).pack(side="left")
        ttk.Button(b, text="Restore this version...", command=restore).pack(side="left", padx=4)
        ttk.Button(b, text="Close", command=w.destroy).pack(side="right")
        fill()
        apply_tips(w)

    # ------------------------------------------------------------------ helpers
    def _copy_path(self, suffix):
        base = self.path or os.path.join(M.MAPS_DIR, self.proj["map"] + ".json")
        suffix = re.sub(r"[^A-Za-z0-9_.-]", "_", suffix)   # 12-01: per-object fix ids carry ':' (not legal in a name)
        return os.path.splitext(base)[0] + suffix + ".json"

    def _offer_open(self, path, text):
        if path and messagebox.askyesno(APP, "%s\n\nWritten to a COPY (the open project is unchanged):\n%s\n\nOpen the "
                                             "copy now?" % (text, path)) and self.confirm_discard():
            self.open_path(path)

    @staticmethod
    def _brief(d, keys):
        out = []
        for k in keys:
            v = d.get(k)
            if isinstance(v, (list, tuple, dict, set)):
                v = len(v)
            out.append("%s: %s" % (k.replace("_", " "), v))
        return "\n".join(out)

    # ------------------------------------------------------------------ import wizard
    def import_wizard(self):
        if not self.confirm_discard():
            return
        before = {f: os.path.getmtime(os.path.join(M.MAPS_DIR, f)) for f in os.listdir(M.MAPS_DIR)
                  if f.endswith(".json")}
        try:
            win = self.tmod("map_import_wizard").run_wizard(self.root)
        except Exception as e:  # noqa: BLE001
            self.logln(traceback.format_exc())
            messagebox.showerror(APP, "Import wizard failed:\n%s" % e)
            return

        def closed(e):
            if e.widget is not win:
                return
            new = [f for f in os.listdir(M.MAPS_DIR) if f.endswith(".json") and not f.endswith("_plan.json")
                   and not f.startswith("_") and f not in before]
            if not new:
                return
            newest = max(new, key=lambda f: os.path.getmtime(os.path.join(M.MAPS_DIR, f)))
            p = os.path.join(M.MAPS_DIR, newest)
            self.logln("import wizard made %s" % p)
            if messagebox.askyesno(APP, "The wizard made a new project:\n%s\n\nOpen it now?" % p):
                self.open_path(p)
        win.bind("<Destroy>", closed, add="+")

    # ------------------------------------------------------------------ doors + co-op
    def auto_doors(self):
        p = self._proj_file()
        if not p:
            return
        out = self._copy_path("_doors")
        MD = self.tmod("map_doors_auto")
        keys = ("doors_before", "doors_after", "added", "fixed", "repriced", "wide_gaps", "bypassed_before",
                "bypassed_after")

        def done(r):
            txt = self._brief(r, keys)
            ra, rb = r.get("reach_after"), r.get("reach_before")
            if isinstance(rb, dict) and isinstance(ra, dict):
                def nun(x):
                    u = x.get("unreachable", 0) or 0
                    return u if isinstance(u, (int, float)) else len(u)
                txt += "\nunreachable rooms: %s -> %s" % (nun(rb), nun(ra))
            self.set_status("Auto doors (dry run): %s" % txt.replace("\n", ", "))
            if not messagebox.askyesno(APP, "Auto doors + prices (DRY RUN):\n\n%s\n\nWrite these as a COPY\n%s ?" % (
                    txt, out)):
                return
            self.run_fn("Auto doors + prices (write copy)", lambda log: MD.propose(
                p, dry_run=False, out=out, log=log), lambda r2: self._offer_open(r2.get("written") or out,
                                                                               self._brief(r2, keys)))
        self.run_fn("Auto doors + prices (dry run)", lambda log: MD.propose(p, dry_run=True, log=log), done)

    def coop_check(self):
        p = self._proj_file()
        if not p:
            return

        def done(r):
            lv = {"error": "bad", "warn": "warn"}
            self.coop_rows = [{"level": lv.get(i.get("level"), "info"), "kind": "co-op",
                               "text": "%s (%s)" % (i.get("text"), i.get("code")), "layer": None, "id": None,
                               "fix": "coop" if i.get("level") in ("error", "warn") else None}
                              for i in r.get("issues", [])]
            self.extra_checks.add("coop")
            self.run_validate()
            self.nb.select(self.t_valid)
            self.set_status("Co-op check: %s - %s" % ("OK" if r.get("ok") else "problems", r.get("summary")))
        self.run_fn("Co-op check", lambda log: self.tmod("map_coop_check").check(p, log=log), done)

    def coop_fix(self):
        p = self._proj_file()
        if not p:
            return
        out = self._copy_path("_coop")
        MC = self.tmod("map_coop_check")
        keys = ("kept", "added", "short")

        def done(r):
            txt = self._brief(r, keys)
            if not messagebox.askyesno(APP, "Fix co-op spawns (DRY RUN):\n\n%s\n\nWrite these as a COPY\n%s ?" % (
                    txt, out)):
                return
            self.run_fn("Fix co-op spawns (write copy)", lambda log: MC.fix_spawns(p, out=out, dry_run=False, log=log),
                        lambda r2: self._offer_open(r2.get("written") or out, self._brief(r2, keys)))
        self.run_fn("Fix co-op spawns (dry run)", lambda log: MC.fix_spawns(p, dry_run=True, log=log), done)

    # ------------------------------------------------------------------ views
    def heat_map(self):
        p = self._proj_file()
        if not p:
            return
        import tempfile
        png = os.path.join(tempfile.gettempdir(), "bw_heat_%s.png" % self.proj["map"])
        BH = self.tmod("budget_heatmap")

        def work(log):
            r = BH.compute(p)
            BH.render_png(r, png)
            log("heat map %s: peak %d live (work cap %d, hard cap %d), stream radius %s, cells green %d / yellow %d / "
                "red %d" % (r["map"], r["peak"], r["limits"]["work_cap"], r["limits"]["hard_cap"], r["radius"],
                            r["counts"]["green"], r["counts"]["yellow"], r["counts"]["red"]))
            for wst in r["worst"][:8]:
                log("  %-12s %4d live  (%d tiles, %d rooms in range: %s)" % (
                    wst["room"], wst["live"], wst["tiles"], wst["rooms_in"], ", ".join(wst["top"])))
            for n in r.get("notes", []):
                log("  note: " + n)
            return r

        def done(r):
            self.set_status("Budget heat map: peak %d (work cap %d)" % (r["peak"], r["limits"]["work_cap"]))
            self.show_png(png, "Budget heat map - %s (peak %d)" % (r["map"], r["peak"]))
        self.run_fn("Budget heat map", work, done)

    def show_png(self, png, title):
        w = tk.Toplevel(self.root)
        w.title(title)
        w.configure(bg=BG)
        try:
            from PIL import Image, ImageTk
            im = Image.open(png)
            sw, sh = self.root.winfo_screenwidth() - 80, self.root.winfo_screenheight() - 140
            k = min(1.0, sw / float(im.width), sh / float(im.height))
            if k < 1.0:
                im = im.resize((int(im.width * k), int(im.height * k)))
            ph = ImageTk.PhotoImage(im)
        except Exception:  # noqa: BLE001
            ph = tk.PhotoImage(file=png)
        lab = tk.Label(w, image=ph, bg=BG)
        lab.image = ph
        lab.pack(padx=6, pady=6)
        b = ttk.Frame(w)
        b.pack(fill="x", padx=6, pady=(0, 6))
        ttk.Button(b, text="Open folder", command=lambda: os.startfile(os.path.dirname(png))).pack(side="left")
        ttk.Button(b, text="Close", command=w.destroy).pack(side="right")
        apply_tips(w)
        return w

    def minimap_prev(self):
        p = self._proj_file()
        if not p:
            return
        self.set_status("Minimap preview: drawing ...")
        self.root.update_idletasks()
        try:
            self.tmod("minimap_preview").open_preview(self.root, p)
            self.set_status("Minimap preview open.")
        except Exception as e:  # noqa: BLE001
            self.logln(traceback.format_exc())
            messagebox.showerror(APP, "Minimap preview failed:\n%s" % e)

    def export_bo3_prefab(self):
        self.export_bo3(kind="prefab")

    def generate_own_map_extras(self):
        """Build source-backed quest/portal candidate data from an own-map export."""
        default_root = r"E:\zm_bo7_custom_ff\_own"
        initial = default_root if os.path.isdir(default_root) else HERE
        map_dir = filedialog.askdirectory(parent=self.root, title="Select an own-map export (recipe.json + solid.json)",
                                          initialdir=initial, mustexist=True)
        if not map_dir:
            return
        if not all(os.path.isfile(os.path.join(map_dir, name)) for name in ("recipe.json", "solid.json")):
            messagebox.showerror(APP, "That folder must contain recipe.json and solid.json.\n\n"
                                      "Choose an exported Blackwing own-map folder.")
            return
        quest_dir = os.path.join(os.path.dirname(HERE), "data", "quests")
        quest_path = filedialog.askopenfilename(parent=self.root, title="Select the map's source quest JSON (optional)",
                                                initialdir=quest_dir if os.path.isdir(quest_dir) else HERE,
                                                filetypes=[("Quest JSON", "*.json"), ("All files", "*.*")])
        if not quest_path:
            if not messagebox.askyesno(APP, "No quest file selected. Generate portal/trial candidates only?\n\n"
                                            "No Easter egg step positions will be emitted."):
                return
        try:
            import own_map_extras_data as extras
            probe = extras._load_json(Path(map_dir) / "recipe.json", "recipe")
            map_name = str(probe.get("map") or os.path.basename(os.path.normpath(map_dir)))
            safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", map_name)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP, "Could not read own-map recipe:\n%s" % exc)
            return
        default_out = os.path.join(os.path.dirname(HERE), "data", "own_maps", safe_name + "_extras.json")
        os.makedirs(os.path.dirname(default_out), exist_ok=True)
        out_path = filedialog.asksaveasfilename(parent=self.root, title="Save offline own-map extras report",
                                                initialdir=os.path.dirname(default_out),
                                                initialfile=os.path.basename(default_out),
                                                defaultextension=".json",
                                                filetypes=[("JSON", "*.json")])
        if not out_path:
            return
        import own_map_extras_data as extras
        try:
            safe_output = extras.validate_output_path(Path(map_dir), Path(quest_path) if quest_path else None,
                                                      Path(out_path))
        except (OSError, ValueError) as exc:
            messagebox.showerror(APP, "Choose an output outside the source map and quest folders.\n%s" % exc)
            return
        map_path = Path(map_dir)
        quest = Path(quest_path) if quest_path else None
        output = safe_output

        def build(log):
            result = extras.build_from_dir(map_path, quest)
            backup = extras.write_result(result, output)
            log("Connectivity: %s (%s/%s reachable waypoints)" % (
                result["connectivity"]["status"], result["connectivity"]["reachable_count"],
                result["connectivity"]["node_count"]))
            matched = sum(row.get("status") == "matched_reachable_waypoint" for row in result["ee_steps"])
            log("Quest locations: %s/%s matched within 40 units" % (matched, len(result["ee_steps"])))
            for item in result["unresolved"]:
                log("UNRESOLVED: " + item)
            return {"result": result, "backup": str(backup) if backup else None, "output": str(output)}

        def done(report):
            result = report["result"]
            connectivity = result["connectivity"]
            matched = sum(row.get("status") == "matched_reachable_waypoint" for row in result["ee_steps"])
            msg = ("Wrote offline candidate data for %s.\n\nReachable waypoints: %s/%s\n"
                   "Quest steps matched: %s/%s\nPortal candidate: %s\nTrial candidates: %s\n"
                   "Relics: not emitted without map-specific source rows\n\n"
                   "This is offline preparation only; generated placements are not live-verified.\n\nOutput: %s") % (
                result["map"], connectivity["reachable_count"], connectivity["node_count"], matched,
                len(result["ee_steps"]), "yes" if result["portal"] else "no", len(result["trial_places"]),
                report["output"])
            self.set_status("Own-map extras saved for %s (offline candidates only)." % result["map"])
            messagebox.showinfo(APP, msg)

        self.run_fn("Generate own-map extras (offline)", build, done)

    def export_bo3(self, kind="map"):
        """kind map = a whole Radiant map; prefab = map_source/_prefabs/blackwing/<key>.map (12-01: the BO3 target)"""
        p = self.need_saved_path()
        if not p:
            return
        EB = self.tmod("export_to_bo3")
        key = re.sub(r"[^A-Za-z0-9_]", "_", os.path.splitext(os.path.basename(p))[0])
        out_dir = os.path.join(EB.OUT_ROOT, key)
        what = ("a BO3 Radiant PREFAB (import it into a map: File > Import Prefab)" if kind == "prefab"
                else "a whole BO3 Radiant .map")
        if not messagebox.askyesno(APP, "Export this project as %s?\n\nWrites only to\n%s\n(offline: "
                                        "no BO3 linker / Radiant is started)." % (what, out_dir)):
            return

        def done(code, lines):
            readme = os.path.join(out_dir, "README.md")
            if code != 0 or not os.path.isdir(out_dir):
                messagebox.showerror(APP, "Export to BO3 failed - see the Log tab.")
                return
            w = tk.Toplevel(self.root)
            w.title("Export to BO3 Radiant - %s" % key)
            w.configure(bg=BG)
            w.geometry("900x600")
            ttk.Label(w, style="Dim.TLabel", text="Output folder: %s" % out_dir).pack(anchor="w", padx=8, pady=6)
            tx = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 9), relief="flat", wrap="word")
            tx.pack(fill="both", expand=True, padx=8, pady=4)
            try:
                tx.insert("end", open(readme, encoding="utf-8", errors="replace").read())
            except OSError:
                tx.insert("end", "\n".join(lines))
            b = ttk.Frame(w)
            b.pack(fill="x", padx=8, pady=(0, 8))
            ttk.Button(b, text="Open folder", command=lambda: os.startfile(out_dir)).pack(side="left")
            ttk.Button(b, text="Close", command=w.destroy).pack(side="right")
            apply_tips(w)
        self.run_cmd(py_cmd() + [os.path.join(HERE, "export_to_bo3.py"), p, "--kind", kind], "Export to BO3 Radiant", done)

    def asset_browser(self):
        """12-01 Asset Hub browser (tools/asset_hub_browser.py): models for the current Target (BO3 / WaW / BO1; BO7 shows
        'not loadable in BO7 (Kronos)'); an inserted prop carries bo3_model / waw_model / bo1_model."""
        if not self.proj:
            messagebox.showinfo(APP, "Open a map project first.")
            return
        AHB = self.tmod("asset_hub_browser")

        def on_insert(prop):
            self.edit("asset hub prop %s" % (prop.get("id") or ""))
            self.proj.setdefault("props", []).append(prop)
            self.dirty = True
            self.redraw()
        tgt = self.target.get() if getattr(self, "target", None) is not None else "BO7"
        AHB.open_browser(self.root, project=self.proj, target=tgt, on_insert=on_insert)

    def export_oldcod(self, game):
        """12-01 Target WaW / BO1 (claude-old-cod-waw-bo1): tools/export_to_oldcod.py -> a World at War / Black Ops 1
        Radiant map under D:/zm_bo7_staging/<game>_export/maps/<key> (offline; UNVERIFIED: no WaW / BO1 Mod Tools here)"""
        p = self.need_saved_path()
        if not p:
            return
        OT = self.tmod("oldcod_target")
        key = re.sub(r"[^A-Za-z0-9_]", "_", os.path.splitext(os.path.basename(p))[0])
        out_dir = os.path.join(OT.out_root(game), "maps", key)
        label = OT.TARGET_NAMES[game]
        if not messagebox.askyesno(APP, "Export this project as a %s Radiant map?\n\nWrites only to\n%s\n(offline; %s)"
                                        % (label, out_dir, OT.verified_label(game))):
            return

        def done(code, lines):
            readme = os.path.join(out_dir, "README.md")
            if code != 0 or not os.path.isdir(out_dir):
                messagebox.showerror(APP, "Export to %s failed - see the Log tab." % label)
                return
            w = tk.Toplevel(self.root)
            w.title("Export to %s Radiant - %s" % (label, key))
            w.configure(bg=BG)
            w.geometry("900x600")
            ttk.Label(w, style="Dim.TLabel", text="Output folder: %s" % out_dir).pack(anchor="w", padx=8, pady=6)
            tx = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 9), relief="flat", wrap="word")
            tx.pack(fill="both", expand=True, padx=8, pady=4)
            try:
                tx.insert("end", open(readme, encoding="utf-8", errors="replace").read())
            except OSError:
                tx.insert("end", "\n".join(lines))
            b = ttk.Frame(w)
            b.pack(fill="x", padx=8, pady=(0, 8))
            ttk.Button(b, text="Open folder", command=lambda: os.startfile(out_dir)).pack(side="left")
            ttk.Button(b, text="Close", command=w.destroy).pack(side="right")
            apply_tips(w)
        self.run_cmd(py_cmd() + [os.path.join(HERE, "export_to_oldcod.py"), p, "--game", game], "Export to %s Radiant" % label, done)

    def export_iw_classic(self, game):
        """12-01 Target CoD4 / CoD2 (claude-cod-coverage): tools/iw_classic_gen.py map -> a MULTIPLAYER Radiant map
        (zombie spots -> mp spawns) under D:/zm_bo7_staging/<game>_export/map (offline; UNVERIFIED)"""
        p = self.need_saved_path()
        if not p:
            return
        IC = self.tmod("iw_classic_gen")
        out_dir = os.path.join(IC.out_root(game), "map")
        if not messagebox.askyesno(APP, "Export this project as a %s MULTIPLAYER Radiant map?\n(no zombies mode in %s: zombie "
                                        "spots become MP spawns)\n\nWrites only to\n%s\n(offline; %s)"
                                        % (IC.SHORT[game], IC.SHORT[game], out_dir, IC.verified_label(game))):
            return

        def done(code, lines):
            if code != 0 or not os.path.isdir(out_dir):
                messagebox.showerror(APP, "Export to %s failed - see the Log tab." % IC.SHORT[game])
                return
            if messagebox.askyesno(APP, "%s map written to\n%s\n\nREADME.txt says the Radiant steps. Open the folder?"
                                   % (IC.SHORT[game], out_dir)):
                os.startfile(out_dir)
        self.run_cmd(py_cmd() + [os.path.join(HERE, "iw_classic_gen.py"), "map", "--game", game, "--project", p],
                     "Export to %s Radiant" % IC.SHORT[game], done)

    def model_viewer(self):
        try:
            subprocess.Popen(py_cmd()[:1] + [os.path.join(HERE, "model_viewer.pyw")], cwd=HERE, creationflags=NOWIN)
            self.set_status("Model Viewer started.")
        except OSError as e:
            messagebox.showerror(APP, "Could not start the Model Viewer:\n%s" % e)

    # ------------------------------------------------------------------ mood + zombies
    ZS_FIELDS = (("max_alive", "Max alive (0 = leave)"), ("spawn_delay_pct", "Spawn delay % (hook, not emitted)"),
                 ("health_pct", "Health %"), ("health_per_round_pct", "Health + % per round"))

    def mood_key(self):
        return self.proj["map"] if self.proj else None

    def fill_w3(self):
        if not self.proj:
            return
        key = self.mood_key()
        try:
            MMo = self.tmod("map_mood")
            self.w3_mood_combo.configure(values=sorted(MMo.presets()))
            self.w3_mood.set(MMo.preset_for_map(key) or "")
        except Exception as e:  # noqa: BLE001
            self.w3_mood.set("")
            self.logln("mood presets not loaded: %s" % e)
        try:
            s = self.tmod("map_zombie_settings").settings_for(key) or {}
        except Exception as e:  # noqa: BLE001
            s = {}
            self.logln("zombie settings not loaded: %s" % e)
        d = {"max_alive": 0, "spawn_delay_pct": 100, "health_pct": 100, "health_per_round_pct": 0}
        for k, _t in self.ZS_FIELDS:
            self.w3_zs[k].set(str(s.get(k, d[k])))
        self.w3_zs["speed_floor"].set(", ".join("%s@%s" % (r.get("speed"), r.get("from"))
                                                for r in s.get("speed_floor") or []))
        sp = s.get("specials") or {}
        self.w3_zs["sp_pct"].set(str(sp.get("pct", 100)))
        self.w3_zs["sp_allow"].set(",".join(sp.get("allow") or []))
        self.w3_zs["sp_deny"].set(",".join(sp.get("deny") or []))
        self.w3_zs_lab.configure(text="Settings for %s%s" % (key, "" if s else " (none yet: defaults shown)"))
        self.fill_kits()

    def zs_from_form(self):
        def num(k, d):
            try:
                return int(float(self.w3_zs[k].get().strip()))
            except ValueError:
                return d
        e = {"max_alive": num("max_alive", 0), "spawn_delay_pct": num("spawn_delay_pct", 100),
             "health_pct": num("health_pct", 100), "health_per_round_pct": num("health_per_round_pct", 0)}
        floor = []
        for part in self.w3_zs["speed_floor"].get().split(","):
            if "@" in part:
                sp, fr = part.strip().split("@", 1)
                try:
                    floor.append({"speed": sp.strip(), "from": int(fr)})
                except ValueError:
                    pass
        e["speed_floor"] = floor
        e["specials"] = {"pct": num("sp_pct", 100),
                         "allow": [x.strip() for x in self.w3_zs["sp_allow"].get().split(",") if x.strip()],
                         "deny": [x.strip() for x in self.w3_zs["sp_deny"].get().split(",") if x.strip()]}
        return e

    def zs_data_with_form(self):
        ZS = self.tmod("map_zombie_settings")
        data = ZS.load()
        key = self.mood_key()
        old = (data.get("maps") or {}).get(key) or {}
        e = dict(old) if not old.get("same_as") else {}
        e.update(self.zs_from_form())
        e.setdefault("title", self.proj.get("title", key))
        data.setdefault("maps", {})[key] = e
        return ZS, data, key

    def w3_validate(self):
        if not self.proj:
            return
        rows = []
        try:
            ZS, data, key = self.zs_data_with_form()
            rows += [r for r in ZS.validate(data) if r[1] == "map " + key or r[0] == "error"]
        except Exception as e:  # noqa: BLE001
            rows.append(("error", "zombie settings", str(e)))
        try:
            MMo = self.tmod("map_mood")
            md = MMo.load()
            if self.w3_mood.get():
                md.setdefault("maps", {})[self.mood_key()] = self.w3_mood.get()
            rows += MMo.validate(md)
        except Exception as e:  # noqa: BLE001
            rows.append(("error", "mood", str(e)))
        self.logln("Mood + zombies validate (%s):" % self.mood_key())
        for lv, wh, tx in rows:
            self.logln("  %-5s %s: %s" % (lv.upper(), wh, tx))
        bad = sum(1 for r in rows if r[0] == "error")
        self.set_status("Mood + zombies: %d error(s), %d warning(s) - see Log" % (
            bad, sum(1 for r in rows if r[0] == "warn")))
        return bad == 0

    def w3_preview(self):
        if not self.proj:
            return
        try:
            ZS, data, key = self.zs_data_with_form()
            txt = ZS.preview_text(key, 30, 1, data)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Preview failed:\n%s" % e)
            return
        w = tk.Toplevel(self.root)
        w.title("Zombie settings preview - %s" % key)
        w.configure(bg=BG)
        w.geometry("1000x620")
        tx = tk.Text(w, bg=PANEL, fg=FG, font=("Consolas", 9), relief="flat", wrap="none")
        tx.pack(fill="both", expand=True, padx=8, pady=8)
        tx.insert("end", txt)
        ttk.Button(w, text="Close", command=w.destroy).pack(pady=(0, 8))
        apply_tips(w)

    def _store_json(self, path, data, what):
        import shutil
        import time
        try:
            bdir = os.path.join(os.path.dirname(path), "_backups")
            os.makedirs(bdir, exist_ok=True)
            if os.path.isfile(path):
                shutil.copy2(path, os.path.join(bdir, "%s.%s" % (os.path.basename(path), time.strftime("%m%d_%H%M%S"))))
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=1)
            os.replace(tmp, path)
            self.logln("%s saved: %s" % (what, path))
            return True
        except OSError as e:
            messagebox.showerror(APP, "Could not save %s:\n%s" % (what, e))
            return False

    def save_mood(self):
        if not self.proj or not self.w3_mood.get():
            return
        MMo = self.tmod("map_mood")
        md = MMo.load()
        md.setdefault("maps", {})[self.mood_key()] = self.w3_mood.get()
        bad = [r for r in MMo.validate(md) if r[0] == "error"]
        if bad:
            messagebox.showerror(APP, "Not saved - mood data has errors:\n" + "\n".join("%s: %s" % r[1:] for r in bad))
            return
        if self._store_json(MMo.DATA_JSON, md, "mood preset"):
            self.set_status("Mood %s saved for %s (next pack build uses it)" % (self.w3_mood.get(), self.mood_key()))

    def save_zs(self):
        if not self.proj:
            return
        ZS, data, key = self.zs_data_with_form()
        bad = [r for r in ZS.validate(data) if r[0] == "error"]
        if bad:
            messagebox.showerror(APP, "Not saved - zombie settings have errors:\n" + "\n".join(
                "%s: %s" % r[1:] for r in bad))
            return
        path = getattr(ZS, "DATA_JSON", None) or os.path.join(os.path.dirname(HERE), "data", "map_zombie_settings.json")
        if self._store_json(path, data, "zombie settings"):
            self.set_status("Zombie settings saved for %s (next pack build uses the proven ones)" % key)

    # ------------------------------------------------------------------ room kits
    def fill_kits(self):
        try:
            kits = self.tmod("room_kits").list_kits()
        except Exception as e:  # noqa: BLE001
            kits = []
            self.logln("room kits not listed: %s" % e)
        self.w3_kits = {k["name"]: k for k in kits}
        self.w3_kit_list.delete(0, "end")
        for k in kits:
            self.w3_kit_list.insert("end", "%s  (%s rooms%s)" % (k["name"], k.get("rooms"), (
                ", " + ",".join(k.get("tags") or [])) if k.get("tags") else ""))
        if self.sel and self.sel[0] == "rooms":
            self.w3_kit_rooms.set(self.sel[1])

    def kit_chosen(self):
        s = self.w3_kit_list.curselection()
        if not s:
            messagebox.showinfo(APP, "Pick a kit in the list first.")
            return None
        return self.w3_kit_list.get(s[0]).split("  (")[0]

    def kit_save(self):
        if not self.proj:
            messagebox.showinfo(APP, "Open a map project first.")
            return
        if self.sel and self.sel[0] == "rooms" and not self.w3_kit_rooms.get().strip():
            self.w3_kit_rooms.set(self.sel[1])
        ids = [x.strip() for x in self.w3_kit_rooms.get().split(",") if x.strip()]
        if not ids:
            messagebox.showinfo(APP, "Select a room on the map (or type room ids, comma separated) first.")
            return
        name = simpledialog.askstring(APP, "Kit name (a-z 0-9 _):", parent=self.root,
                                      initialvalue="%s_%s" % (self.proj["map"][:20], ids[0]))
        if not name:
            return
        proj = copy.deepcopy(self.proj)
        self.run_fn("Save room kit", lambda log: self.tmod("room_kits").save_kit(proj, ids, name),
                    lambda k: (self.fill_kits(), self.set_status("Kit %s saved (%d rooms)" % (name, len(ids)))))

    def kit_preview(self):
        n = self.kit_chosen()
        if not n:
            return
        k = self.w3_kits.get(n) or {}
        png = k.get("preview")
        try:
            if not png or not os.path.isfile(png):
                import tempfile
                png = self.tmod("room_kits").render_preview(n, os.path.join(tempfile.gettempdir(), "bw_kit_%s.png" % n))
            self.show_png(png, "Room kit - %s" % n)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Kit preview failed:\n%s" % e)

    def kit_place_start(self):
        if not self.proj:
            messagebox.showinfo(APP, "Open a map project first.")
            return
        n = self.kit_chosen()
        if n:
            self.set_click(("kit_place", n), "place room kit %s (yaw %s)" % (n, self.w3_kit_yaw.get()))

    def kit_place_at(self, name, x, y):
        rid, fz = self._floor(x, y)
        try:
            yaw = int(float(self.w3_kit_yaw.get() or 0))
        except ValueError:
            yaw = 0
        out = self._copy_path("_kit")
        proj = copy.deepcopy(self.proj)

        def done(r):
            draft, rep = r
            txt = self._brief(rep, ("rooms", "over_budget", "notes")) + "\ncap: %s" % rep.get("cap")
            self._offer_open(rep.get("out") or out, "Kit %s placed at %.0f, %.0f, %.0f (yaw %d):\n%s" % (
                name, x, y, fz, yaw, txt))
        self.run_fn("Place room kit %s" % name, lambda log: self.tmod("room_kits").place_kit(
            proj, name, at=(float(x), float(y), float(fz)), yaw=yaw, out=out), done)

    # ------------------------------------------------------------------ UI
    def build_more_tab(self, outer):
        cv = tk.Canvas(outer, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview)
        f = ttk.Frame(cv)
        f.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        win = cv.create_window((0, 0), window=f, anchor="nw")
        cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))
        cv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)

        def grid2(parent, items):
            for i, (t, fn) in enumerate(items):
                ttk.Button(parent, text=t, command=fn).grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
            parent.columnconfigure(0, weight=1)
            parent.columnconfigure(1, weight=1)
        a = ttk.LabelFrame(f, text="New map + project")
        a.pack(fill="x", padx=4, pady=(4, 6))
        ttk.Button(a, text="New map (import wizard)...", style="Go.TButton", command=self.import_wizard).grid(
            row=0, column=0, columnspan=2, sticky="ew", padx=2, pady=2)
        b2 = ttk.Frame(a)
        b2.grid(row=1, column=0, columnspan=2, sticky="ew")
        grid2(b2, (("History...", self.history_window), ("Lock status", self.lock_status)))
        a.columnconfigure(0, weight=1)
        self.w3_lock = ttk.Label(a, style="Dim.TLabel", wraplength=420, justify="left", text="Edit lock: none")
        self.w3_lock.grid(row=2, column=0, columnspan=2, sticky="w", padx=4, pady=(0, 4))
        d = ttk.LabelFrame(f, text="Doors + co-op (copies only)")
        d.pack(fill="x", padx=4, pady=(0, 6))
        grid2(d, (("Auto doors + prices...", self.auto_doors), ("Co-op check", self.coop_check),
                  ("Fix co-op spawns", self.coop_fix)))
        v = ttk.LabelFrame(f, text="Views + export")
        v.pack(fill="x", padx=4, pady=(0, 6))
        grid2(v, (("Budget heat map", self.heat_map), ("Minimap preview", self.minimap_prev),
                  ("Export to BO3 Radiant...", self.export_bo3), ("Export to BO3 prefab...", self.export_bo3_prefab),
                  ("Model Viewer", self.model_viewer), ("Asset browser", self.asset_browser)))
        ex = ttk.LabelFrame(f, text="Own-map extras (offline candidates)")
        ex.pack(fill="x", padx=4, pady=(0, 6))
        ttk.Button(ex, text="Generate quest / portal data...", command=self.generate_own_map_extras).pack(
            fill="x", padx=4, pady=3)
        ttk.Label(ex, style="Dim.TLabel", wraplength=420, justify="left", text=(
            "Matches source quest coordinates to connected solid-map waypoints (40-unit limit) and proposes "
            "portal/trial locations. Unmatched steps and missing source-backed relic data are reported; "
            "nothing here is live-verified.")).pack(anchor="w", padx=4, pady=(0, 4))
        m = ttk.LabelFrame(f, text="Mood + zombies (this map)")
        m.pack(fill="x", padx=4, pady=(0, 6))
        self.w3_zs_lab = ttk.Label(m, style="Dim.TLabel", text="Settings for -")
        self.w3_zs_lab.grid(row=0, column=0, columnspan=2, sticky="w", padx=4)
        ttk.Label(m, text="Mood preset").grid(row=1, column=0, sticky="w", padx=4)
        self.w3_mood = tk.StringVar()
        self.w3_mood_combo = ttk.Combobox(m, textvariable=self.w3_mood, state="readonly", width=26)
        self.w3_mood_combo.grid(row=1, column=1, sticky="ew", padx=4, pady=2)
        self.w3_zs = {}
        r = 2
        for k, t in self.ZS_FIELDS + (("speed_floor", "Speed floor (run@5, sprint@15)"), ("sp_pct", "Specials %"),
                                      ("sp_allow", "Specials allow (ids)"), ("sp_deny", "Specials deny (ids)")):
            ttk.Label(m, text=t).grid(row=r, column=0, sticky="w", padx=4)
            self.w3_zs[k] = tk.StringVar()
            ttk.Entry(m, textvariable=self.w3_zs[k], width=28).grid(row=r, column=1, sticky="ew", padx=4, pady=1)
            r += 1
        mb = ttk.Frame(m)
        mb.grid(row=r, column=0, columnspan=2, sticky="ew")
        grid2(mb, (("Validate settings", self.w3_validate), ("Preview table", self.w3_preview),
                   ("Save mood for this map", self.save_mood), ("Save zombie settings", self.save_zs)))
        m.columnconfigure(1, weight=1)
        ttk.Label(m, style="Dim.TLabel", wraplength=420, justify="left", text=(
            "Packs emit only PROVEN settings (max alive, health, speed floor); spawn delay (hook) and specials "
            "(proposed) are kept in the data but not emitted.")).grid(row=r + 1, column=0, columnspan=2, sticky="w",
                                                                      padx=4, pady=(0, 4))
        rh = ttk.LabelFrame(f, text="Remove / Hide host props (this map)")
        rh.pack(fill="x", padx=4, pady=(0, 6))
        ttk.Button(rh, text="Remove / Hide...", command=lambda: RemoveHidePanel.open(self)).grid(
            row=0, column=0, sticky="ew", padx=2, pady=2)
        ttk.Label(rh, style="Dim.TLabel", wraplength=420, justify="left", text=(
            "Hide the host map's loose props (near your rooms, all of them, or picked by hand). Houses / terrain are "
            "map geometry and stay.")).grid(row=1, column=0, sticky="w", padx=4, pady=(0, 4))
        rh.columnconfigure(0, weight=1)
        k = ttk.LabelFrame(f, text="Room kits")
        k.pack(fill="x", padx=4, pady=(0, 6))
        self.w3_kit_list = tk.Listbox(k, height=6, bg=PANEL, fg=FG, selectbackground=ACCENT, relief="flat",
                                      exportselection=False)
        self.w3_kit_list.grid(row=0, column=0, columnspan=2, sticky="ew", padx=4, pady=4)
        self.w3_kit_list.bind("<Double-Button-1>", lambda e: self.kit_preview())
        ttk.Label(k, text="Rooms to save").grid(row=1, column=0, sticky="w", padx=4)
        self.w3_kit_rooms = tk.StringVar()
        ttk.Entry(k, textvariable=self.w3_kit_rooms).grid(row=1, column=1, sticky="ew", padx=4, pady=1)
        ttk.Label(k, text="Place yaw").grid(row=2, column=0, sticky="w", padx=4)
        self.w3_kit_yaw = tk.StringVar(value="0")
        ttk.Combobox(k, textvariable=self.w3_kit_yaw, values=["0", "90", "180", "270"], width=6,
                     state="readonly").grid(row=2, column=1, sticky="w", padx=4, pady=1)
        kb = ttk.Frame(k)
        kb.grid(row=3, column=0, columnspan=2, sticky="ew")
        grid2(kb, (("Save selected as kit...", self.kit_save), ("Kit preview", self.kit_preview),
                   ("Place kit (click map)", self.kit_place_start)))
        k.columnconfigure(1, weight=1)
        self.w3_kits = {}
        self.fill_kits()


HELP_TEXT = HELP_TEXT + HELP_TEXT_W3
TIPS.update(W3_TIPS)


# ===================================================================================================== 12-01 drawing tools
HELP_TEXT_DRAW = """
12-01 DRAWING TOOLS (canvas first; every step is one undo)
  N  Room tool        drag a rectangle = a new room (auto id / name / zone, floor + ceiling from the level, 32 grid).
                      'Auto walls' builds the walls round it (import format), open where it touches another room.
                      While dragging: size, area, estimated tiles; outline yellow = near the per-room budget, red =
                      over it or overlapping a room (reason in the status bar).
  D  Door tool        click a shared room edge, or drag from one room across the edge into the other: a door
                      linked to BOTH rooms, price by depth from the start (map_doors_auto), the wall cut there, the
                      rest of that edge closed. Drag an existing door's slab to resize it. Shift+click = just cut an
                      opening (no door).
  T  Stairs / pad     click a room, then a room on another level: a pad (teleport link) between them.
  M  Measure          drag: length, dx, dy (stays until Esc).
  S  Select           click; Shift+click adds / removes; drag on empty map = box select; drag a selection moves
                      it (rooms carry their walls, doors, spawns, buyables, props, pad ends). Drag a selected
                      room's square handles to resize it; double-click a room label to rename it. Drag the white
                      START circle to move the match start (the BO3 anchor).
  Ctrl+D duplicate (one grid step over)  R / Ctrl+R rotate 90  H mirror left-right  V mirror top-bottom
  Ctrl+A select all (current level)  Delete deletes the selection (a room with its contents)
  P / Z  player / zombie spawn at the cursor, inside the room under it     B  buyable picker at the cursor
  G  grid snap on / off (grid 16 / 32 / 64 in the Tool box)    PageUp / PageDown  level picker (bottom right)
  New blank map...    an empty project on a host you choose, to draw from zero.
  Relic places        Add tool: 'relic portal' (easy green / medium orange / hard red) goes on the wall next to the click,
                      'relic trial place' = where the squad is moved for the trial. Click one to set its difficulty,
                      where it looks and 'Opens only after' (nothing / power / boss / quest).
"""
HELP_TEXT = HELP_TEXT + HELP_TEXT_DRAW + """
EASY PATH (12-01 h3)
  File > New map (Ctrl+N)  From template = a ready small / medium / large map to edit (Preview first), Blank = draw it,
                           Import = the import wizard. Help > Make your first map = a short guided tour.
  Step bar                 1 Layout, 2 Doors & Spawns, 3 Buyables, 4 Check, 5 Build, 6 Test: a tick = done, ! = needs
                           attention. Click a step to get its tool.
  Map settings             the BO7 map to build on (Rank hosts = best first; changing it re-runs auto anchor, Ctrl+Z).
  Test in BO7              builds if the game files are older than the map, dry run first, then asks before BO7 starts.
  Advanced menu            imports, Re-tile all, 3D, port / handoff exports, test switch, runs with another row.
"""
TIPS.update({
    "New blank map...": "Start an empty map (asks name + host) and draw it with the Room / Door tools.",
    "Auto walls": "Room tool: build the walls round a new room (open where it touches another room).",
    "Snap (G)": "Snap drawing and moving to the grid (G toggles).",
    "Dup": "Duplicate the selection one grid step over - Ctrl+D.",
    "Rot 90": "Rotate the selection 90 degrees about its centre - R / Ctrl+R.",
    "Mirror X": "Mirror the selection left-right - H.",
    "Mirror Y": "Mirror the selection top-bottom - V.",
})
DRAW_TOOL_TIPS = {
    "select": "Select / move (S): Shift+click multi-select, drag on empty map = box select, handles resize a room.",
    "wall": "Draw wall (W): drag a line.",
    "add": "Add (A): click to add the kind chosen below.",
    "delete": "Delete (X): click an object to delete it.",
    "room": "Room (N): drag a rectangle = new room; live size / tiles / budget colour.",
    "door": "Door (D): click a shared room edge or drag across it; drag a door to resize; Shift = opening only.",
    "stairs": "Stairs / pad (T): click a room, then a room on another level.",
    "measure": "Measure (M): drag to measure length, dx, dy.",
}


class RemoveHidePanel(tk.Toplevel):
    """12-01 claude-remove-hide: Remove / Hide host props for the open project (tools\\map_remove_hide.py). Writes
    project["remove_hide"] through app.edit() (one undo step); the next pack build (BO7: import pack GATE, start room
    bundle) or the BO3 / WaW / BO1 hide-script export uses it."""
    _inst = None
    STATE_COL = {"hide": BAD, "delete": "#c084fc", "keep": GOOD, "leave": DIM}

    @classmethod
    def open(cls, app):
        if not app.proj:
            messagebox.showinfo(APP, "Open a map project first.")
            return
        if cls._inst is not None and cls._inst.winfo_exists():
            cls._inst.lift()
            cls._inst.load()
            return
        cls._inst = cls(app)

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.RH = app.tmod("map_remove_hide")
        self.title("Remove / Hide - " + str(app.proj.get("title")))
        self.configure(bg=BG)
        self.geometry("1000x660")
        self.ents, self.dinfo, self.rows_by_iid, self.pv, self.picked = [], {}, {}, None, []
        top = ttk.Frame(self)
        top.pack(fill="x", padx=6, pady=4)
        self.mode = tk.StringVar(value="off")
        for i, m in enumerate(self.RH.MODES):
            ttk.Radiobutton(top, text="(%d) %s" % (i + 1, self.RH.MODE_TEXT[m]), value=m, variable=self.mode,
                            command=self.refresh).grid(row=i // 2, column=i % 2, sticky="w", padx=4)
        mf = ttk.Frame(self)
        mf.pack(fill="x", padx=6)
        ttk.Label(mf, text="Margin round my rooms").pack(side="left")
        self.margin = tk.DoubleVar(value=self.RH.DEFAULT_MARGIN)
        self.mlab = ttk.Label(mf, width=7)
        tk.Scale(mf, from_=0, to=self.RH.MARGIN_MAX, resolution=50, orient="horizontal", variable=self.margin,
                 showvalue=False, length=300, bg=BG, fg=FG, highlightthickness=0, troughcolor=PANEL,
                 command=lambda _v: self.refresh()).pack(side="left", padx=4)
        self.mlab.pack(side="left")
        self.ghost = tk.BooleanVar(value=False)
        ttk.Checkbutton(mf, text="Pass through (notsolid); off = hidden props still block", variable=self.ghost,
                        command=self.refresh).pack(side="left", padx=10)
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=6, pady=4)
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        sf = ttk.Frame(left)
        sf.pack(fill="x")
        ttk.Label(sf, text="Search model").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_a: self.fill_list())
        ttk.Entry(sf, textvariable=self.search, width=24).pack(side="left", padx=4)
        self.show_kept = tk.BooleanVar(value=False)
        ttk.Checkbutton(sf, text="show always-kept", variable=self.show_kept, command=self.fill_list).pack(side="left")
        cols = ("pick", "model", "where", "state", "why")
        self.tv = ttk.Treeview(left, columns=cols, show="headings", height=18)
        for c, w, t in (("pick", 44, "Pick"), ("model", 300, "Model"), ("where", 130, "x y z"),
                        ("state", 60, "Result"), ("why", 220, "Why kept")):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, stretch=c in ("model", "why"))
        self.tv.pack(fill="both", expand=True)
        self.tv.bind("<Button-1>", self.toggle_row)
        bf = ttk.Frame(left)
        bf.pack(fill="x", pady=2)
        for t, fn in (("Pick all shown", lambda: self.pick_shown(True)), ("Clear shown", lambda: self.pick_shown(False)),
                      ("Mark delete (proven only)", self.mark_delete), ("Reload dump", self.load)):
            ttk.Button(bf, text=t, command=fn).pack(side="left", padx=2)
        right = ttk.Frame(body)
        right.pack(side="left", fill="y", padx=(6, 0))
        self.cv = tk.Canvas(right, width=330, height=330, bg=CANVAS_BG, highlightthickness=0)
        self.cv.pack()
        ttk.Label(right, style="Dim.TLabel", text="Top view: red = hide, green = kept, grey = left alone,\n"
                                                  "blue = my rooms, yellow = near box").pack(anchor="w")
        self.count = ttk.Label(right, font=("Segoe UI", 11, "bold"), wraplength=330, justify="left")
        self.count.pack(anchor="w", pady=(6, 2))
        self.notes = ttk.Label(right, style="Dim.TLabel", wraplength=330, justify="left")
        self.notes.pack(anchor="w")
        foot = ttk.Frame(self)
        foot.pack(fill="x", padx=6, pady=6)
        ttk.Button(foot, text="Apply to project", style="Go.TButton", command=self.apply).pack(side="left", padx=2)
        ttk.Button(foot, text="Export hide script (BO3 / WaW / BO1)...", command=self.export_old).pack(side="left",
                                                                                                      padx=2)
        ttk.Button(foot, text="Close", command=self.destroy).pack(side="right", padx=2)
        self.live = ttk.Label(foot, style="Dim.TLabel")
        self.live.pack(side="left", padx=8)
        self.load()

    # ------------------------------------------------------------------ data
    def load(self):
        P = self.app.proj
        s = self.RH.settings(P)
        self.mode.set(s["mode"])
        self.margin.set(s["margin"])
        self.ghost.set(s["ghost"])
        self.picked = [dict(p) for p in s["picked"]]
        self.host = P.get("bo7map")
        self.ents, self.dinfo = self.RH.load_dump(self.host)
        try:
            st = self.RH.live_status()
        except Exception:  # noqa: BLE001
            st = None
        self.proven = self.RH.delete_proven(self.host)
        self.live.configure(text=("Last in game: " + st) if st else "No in-game status yet")
        self.refresh()

    def _pick_of(self, e):
        return next((p for p in self.picked if (not p.get("host") or p["host"] == self.host)
                     and self.RH._same_spot(e, p)), None)

    def refresh(self):
        self.mlab.configure(text="%d" % self.margin.get())
        self.pv = self.RH.preview(self.app.proj, self.ents, self.host, self.mode.get(), self.margin.get(), self.picked)
        self.count.configure(text=self.pv["text"][0].upper() + self.pv["text"][1:])
        self.notes.configure(text="\n".join(["- " + self.RH.budget_line(self.app.proj, self.pv)] +
                                            ["- " + n for n in self.pv["notes"]]))
        self.fill_list()
        self.plot()

    def fill_list(self):
        if self.pv is None:
            return
        q = self.search.get().lower().strip()
        self.tv.delete(*self.tv.get_children())
        self.rows_by_iid = {}
        for r in self.pv["rows"]:
            e = r["ent"]
            if r["state"] == "keep" and not self.show_kept.get():
                continue
            if q and q not in (e.get("model") or "").lower():
                continue
            p = self._pick_of(e) if r["state"] != "keep" else None
            mark = "-" if r["state"] == "keep" else ("[D]" if p and p.get("delete") else "[x]" if p else "[ ]")
            iid = self.tv.insert("", "end", values=(mark, e.get("model") or "(%s)" % (e.get("classname") or "?"),
                                                   " ".join("%d" % v for v in e["origin"]), r["state"], r["why"]))
            self.rows_by_iid[iid] = r

    def toggle_row(self, ev):
        iid = self.tv.identify_row(ev.y)
        if not iid or self.tv.identify_column(ev.x) != "#1":
            return
        r = self.rows_by_iid.get(iid)
        if not r or r["state"] == "keep":
            return
        p = self._pick_of(r["ent"])
        if p:
            self.picked.remove(p)
        else:
            self.picked.append({"host": self.host, "model": r["ent"]["model"], "origin": list(r["ent"]["origin"]),
                                "delete": False})
            self.mode.set("pick")
        self.refresh()

    def pick_shown(self, on):
        for r in list(self.rows_by_iid.values()):
            if r["state"] == "keep":
                continue
            p = self._pick_of(r["ent"])
            if on and not p:
                self.picked.append({"host": self.host, "model": r["ent"]["model"],
                                    "origin": list(r["ent"]["origin"]), "delete": False})
            elif not on and p:
                self.picked.remove(p)
        if on:
            self.mode.set("pick")
        self.refresh()

    def mark_delete(self):
        sel = [self.rows_by_iid[i] for i in self.tv.selection() if i in self.rows_by_iid]
        if not sel:
            messagebox.showinfo(APP, "Select picked rows first (click the row, not the Pick box).", parent=self)
            return
        bad = sorted(set(r["ent"]["model"] for r in sel if r["ent"]["model"] not in self.proven))
        if bad:
            messagebox.showwarning(APP, "Delete is only offered for props whose deletion is PROVEN harmless in our "
                                        "logs (data\\remove_hide\\delete_proven.json). Not proven:\n" +
                                   "\n".join(bad[:20]) + "\n\nThese stay HIDE (reversible).", parent=self)
        for r in sel:
            p = self._pick_of(r["ent"])
            if p and r["ent"]["model"] in self.proven:
                p["delete"] = not p.get("delete")
        self.refresh()

    def plot(self):
        cv = self.cv
        cv.delete("all")
        d = self.RH.plot_rows(self.app.proj, self.pv)
        box = d["box"] or []
        xs = [p[0] for p in d["points"]] + [x for r in d["rooms"] for x, _y in r] + [x for x, _y in box]
        ys = [p[1] for p in d["points"]] + [y for r in d["rooms"] for _x, y in r] + [y for _x, y in box]
        if not d["points"]:
            cv.create_text(165, 165, text="No host dump for %s yet" % self.host, fill=DIM)
            return
        x0, y0 = min(xs), min(ys)
        sc = 310.0 / max(max(xs) - x0, max(ys) - y0, 1.0)

        def P(x, y):
            return 10 + (x - x0) * sc, 320 - (y - y0) * sc
        for r in d["rooms"]:
            cv.create_polygon(*[c for pt in r for c in P(*pt)], outline=ACCENT, fill="")
        if box:
            cv.create_polygon(*[c for pt in box for c in P(*pt)], outline=WARN, fill="", dash=(3, 3))
        for x, y, st in d["points"]:
            px, py = P(x, y)
            col = self.STATE_COL.get(st, DIM)
            cv.create_oval(px - 2, py - 2, px + 2, py + 2, fill=col, outline=col)

    # ------------------------------------------------------------------ write
    def apply(self):
        self.app.edit("Remove / Hide: %s" % self.mode.get())
        s = self.RH.set_settings(self.app.proj, mode=self.mode.get(), margin=self.margin.get(), picked=self.picked,
                                 ghost=self.ghost.get())
        self.app.set_status("Remove / Hide = %s (%s). Save, then Build: the pack hides them at match start; dvar "
                            "bw_clear_host 0 shows them again." % (s["mode"], self.pv["text"] if self.pv else ""))
        try:
            self.app.redraw()
        except Exception:  # noqa: BLE001
            pass

    def export_old(self):
        tgt = simpledialog.askstring(APP, "Target game: bo3, waw or bo1", initialvalue="bo3", parent=self)
        if not tgt or tgt.strip().lower() not in self.RH.OLD_TARGETS:
            return
        proj = copy.deepcopy(self.app.proj)
        self.RH.set_settings(proj, mode=self.mode.get(), margin=self.margin.get(), picked=self.picked,
                             ghost=self.ghost.get())
        try:
            path, _t = self.RH.export_hide_script(proj, tgt.strip().lower())
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Export failed:\n%s" % e, parent=self)
            return
        messagebox.showinfo(APP, "Written (staging, UNVERIFIED in that game):\n%s\n\nOnly plain script_models can be "
                                 "hidden there too; brushes / static models / terrain are compiled into the map."
                            % path, parent=self)


class BuyKindPicker(tk.Toplevel):
    """B at the cursor: pick the buyable kind (map_buyables.KINDS)"""

    def __init__(self, app, on_pick):
        super().__init__(app.root)
        self.title("Buyable at the cursor")
        self.configure(bg=BG)
        self.transient(app.root)
        self.on_pick = on_pick
        MB = app.tmod("map_buyables")
        self.keys = list(MB.KINDS)
        self.lb = tk.Listbox(self, bg=PANEL, fg=FG, selectbackground="#0e7490", height=min(14, len(self.keys)),
                             font=("Segoe UI", 10), activestyle="none", exportselection=False)
        for k in self.keys:
            self.lb.insert("end", "%s  (%s)" % (MB.KINDS[k]["label"], k))
        self.lb.pack(fill="both", expand=True, padx=8, pady=8)
        self.lb.selection_set(0)
        self.lb.bind("<Double-Button-1>", lambda e: self.ok())
        self.lb.bind("<Return>", lambda e: self.ok())
        self.bind("<Escape>", lambda e: self.destroy())
        ttk.Button(self, text="OK", style="Accent.TButton", command=self.ok).pack(pady=(0, 8))
        self.lb.focus_set()

    def pick(self, key):
        self.destroy()
        self.on_pick(key)

    def ok(self):
        s = self.lb.curselection()
        if s:
            self.pick(self.keys[s[0]])


class DrawMixin:
    """12-01 drawing tools: Room / Door / Stairs / Measure tools, multi-select + transforms, snap + guides, level
    picker, live budget warnings, quick place (P / Z / B), room resize handles + rename, draggable start, New blank
    map. The geometry work is map_maker_core (add_room, add_edge_door, transform_items, ...); every edit is one undo."""

    def init_draw(self):
        self.msel = []                    # multi-selection (layer, id); self.sel stays the primary item
        self._hover = None
        self.measure = None               # (x0, y0, x1, y1) world
        self.pad_first = None             # stairs tool: (x, y, room, level)
        self._draw_est = None

    def build_draw_tools(self, lf):
        """the Tool box: tool radios (2 columns), add kind, snap, grid, auto walls, transform buttons"""
        self.tool = tk.StringVar(value="select")
        tg = ttk.Frame(lf)
        tg.pack(fill="x", padx=4)
        for i, (k, t) in enumerate((("select", "Select (S)"), ("room", "Room (N)"), ("wall", "Draw wall (W)"),
                                    ("door", "Door (D)"), ("add", "Add (A)"), ("stairs", "Stairs / pad (T)"),
                                    ("delete", "Delete (X)"), ("measure", "Measure (M)"))):
            rb = ttk.Radiobutton(tg, text=t, value=k, variable=self.tool, command=lambda: self.set_tool(self.tool.get()))
            rb.grid(row=i // 2, column=i % 2, sticky="w", padx=2)
            rb._bw_tip = Tip(rb, DRAW_TOOL_TIPS[k])
        self.add_kind = tk.StringVar(value=ADD_KINDS[0])
        ttk.Combobox(lf, textvariable=self.add_kind, values=ADD_KINDS, state="readonly", width=24).pack(padx=6, pady=4)
        self.snap = tk.IntVar(value=32)
        self.snap_on = tk.BooleanVar(value=True)
        self.auto_walls = tk.BooleanVar(value=True)
        sr = ttk.Frame(lf)
        sr.pack(fill="x", padx=6, pady=(0, 2))
        ttk.Checkbutton(sr, text="Snap (G)", variable=self.snap_on).pack(side="left")
        cb = ttk.Combobox(sr, textvariable=self.snap, values=[1, 4, 8, 16, 32, 64], width=4)
        cb.pack(side="left", padx=4)
        cb._bw_tip = Tip(cb, "Grid step for drawing, moving and nudging (16 / 32 / 64 for rooms).")
        ttk.Checkbutton(sr, text="Auto walls", variable=self.auto_walls).pack(side="left", padx=(4, 0))
        tb = ttk.Frame(lf)
        tb.pack(fill="x", padx=4, pady=(0, 4))
        for i, (t, fn) in enumerate((("Dup", self.sel_duplicate), ("Rot 90", lambda: self.sel_transform("rot90")),
                                     ("Mirror X", lambda: self.sel_transform("mirror_x")),
                                     ("Mirror Y", lambda: self.sel_transform("mirror_y")))):
            b = tk.Button(tb, text=t, command=fn, bg="#334155", fg=FG, relief="flat", font=("Segoe UI", 8),
                          activebackground="#475569", padx=2, pady=1)
            b.grid(row=0, column=i, sticky="ew", padx=1)
            tb.columnconfigure(i, weight=1)
        ttk.Button(lf, text="New map...", command=self.new_map_dialog).pack(fill="x", padx=6, pady=(0, 6))

    def build_level_picker(self):
        """level picker ON the canvas (bottom right): rooms of other levels dim, new rooms go on the chosen level"""
        fr = tk.Frame(self.cv, bg=PANEL, bd=0)
        tk.Label(fr, text="Level", bg=PANEL, fg=DIM, font=("Segoe UI", 9)).pack(side="left", padx=(6, 2))
        self.level_var = tk.StringVar(value="all")
        self.level_cb = ttk.Combobox(fr, textvariable=self.level_var, values=["all"], state="readonly", width=9)
        self.level_cb.pack(side="left", padx=(0, 4), pady=3)
        self.level_cb.bind("<<ComboboxSelected>>", lambda e: (self.cv.focus_set(), self.redraw()))
        self.level_cb._bw_tip = Tip(self.level_cb, "Level to draw on (PageUp / PageDown). Other levels show dim.")
        fr.place(in_=self.cv, relx=1.0, rely=1.0, x=-8, y=-8, anchor="se")

    def fill_levels(self):
        if not hasattr(self, "level_cb"):
            return
        vals = ["all"] + ["level %d" % lv for lv in (M.levels_of(self.proj) if self.proj else [0])]
        self.level_cb.configure(values=vals)
        if self.level_var.get() not in vals:
            self.level_var.set("all")

    def cur_level(self):
        v = self.level_var.get() if hasattr(self, "level_var") else "all"
        return int(v.split()[1]) if v.startswith("level ") else None

    def level_step(self, d):
        vals = list(self.level_cb.cget("values"))
        i = vals.index(self.level_var.get()) if self.level_var.get() in vals else 0
        self.level_var.set(vals[max(0, min(len(vals) - 1, i + d))])
        self.set_status("Level: %s" % self.level_var.get())
        self.redraw()

    def grid_step(self):
        if not self.snap_on.get():
            return 0
        try:
            return max(1, int(self.snap.get()))
        except (tk.TclError, ValueError):
            return 32

    def toggle_snap(self):
        self.snap_on.set(not self.snap_on.get())
        self.set_status("Grid snap %s (step %s)." % ("ON" if self.snap_on.get() else "OFF", self.snap.get()))

    # ------------------------------------------------------------------ selection helpers
    def selection(self):
        if self.msel:
            return list(self.msel)
        return [self.sel] if self.sel else []

    def set_selection(self, items):
        items = [tuple(i) for i in items if i]
        self.msel = items if len(items) > 1 else []
        self.sel = items[-1] if items else None
        self.show_props()
        self.redraw()

    def toggle_sel(self, h):
        cur = self.selection()
        if h in cur:
            cur.remove(h)
        else:
            cur.append(h)
        self.set_selection(cur)
        self.set_status("%d selected." % len(cur))

    def box_select(self, x0, y0, x1, y1):
        x0, y0, x1, y1 = M.norm_rect(x0, y0, x1, y1)
        P, lv, on = self.proj, self.cur_level(), {k: v.get() for k, v in self.lv.items()}
        out = []

        def lvl_ok(rid):
            r = M.room_by_id(P, rid) if rid else None
            return lv is None or r is None or int(r.get("level", 0) or 0) == lv
        if on.get("rooms"):
            for r in P["rooms"]:
                b = r["bounds"]
                if x0 <= b["x0"] and b["x1"] <= x1 and y0 <= b["y0"] and b["y1"] <= y1 and lvl_ok(r["id"]):
                    out.append(("rooms", r["id"]))
        inside_rooms = {oid for _l, oid in out}
        if on.get("walls"):
            for w in P["walls"]:
                if (w.get("purpose") != "door" and w.get("room") not in inside_rooms and lvl_ok(w.get("room"))
                        and x0 <= w["center"][0] <= x1 and y0 <= w["center"][1] <= y1):
                    out.append(("walls", w["id"]))
        if on.get("doors"):
            for d in P["doors"]:
                c = d["trigger"]["center"]
                if x0 <= c[0] <= x1 and y0 <= c[1] <= y1:
                    out.append(("doors", d["id"]))
        for lay in M.PT_LAYERS:
            if not on.get(lay):
                continue
            for o in P.get(lay, []):
                if (o.get("room") not in inside_rooms and lvl_ok(o.get("room"))
                        and x0 <= o["pos"][0] <= x1 and y0 <= o["pos"][1] <= y1):
                    out.append((lay, o["id"]))
        self.set_selection(out)
        self.set_status("Box select: %d item(s) (rooms carry their contents)." % len(out))

    def select_all(self):
        if not self.proj:
            return
        lv = self.cur_level()
        self.set_selection([("rooms", r["id"]) for r in self.proj["rooms"]
                            if lv is None or int(r.get("level", 0) or 0) == lv])
        self.set_status("Selected %d room(s) with their contents." % len(self.selection()))

    def sel_transform(self, op, dx=0.0, dy=0.0):
        items = self.selection()
        if not self.proj or not items:
            self.set_status("Select something first (click, Shift+click or drag a box).")
            return
        self.edit("%s %d item(s)%s" % (op, len(items), " by %g %g" % (dx, dy) if op == "move" else ""))
        M.transform_items(self.proj, items, op, dx, dy)
        self.show_props()
        self.recheck()
        self.redraw()

    def sel_duplicate(self):
        items = self.selection()
        if not self.proj or not items:
            self.set_status("Select something to duplicate first.")
            return
        st = self.grid_step() or 32
        bb = M.selection_bbox(self.proj, M.expand_selection(self.proj, items))
        dx = (bb[2] - bb[0] + st) if bb and any(l == "rooms" for l, _i in items) else st
        dx = M.snap_grid(dx, st) if st > 1 else dx
        self.edit("duplicate %d item(s)" % len(items))
        top = M.duplicate_items(self.proj, items, dx, 0.0)
        self.fill_levels()
        self.set_selection(top)
        self.recheck()
        self.set_status("Duplicated %d item(s) %d units to the right (Ctrl+Z undoes)." % (len(top), dx))

    def sel_delete_many(self):
        items = self.selection()
        if not items:
            return
        nroom = sum(1 for l, _i in items if l == "rooms")
        if nroom and not messagebox.askyesno(APP, "Delete %d item(s) incl. %d room(s) with their walls, spawns, "
                                                  "buyables and doors?\n(Ctrl+Z undoes)" % (len(items), nroom)):
            return
        self.edit("delete %d item(s)" % len(items))
        M.delete_items(self.proj, items)
        self.msel, self.sel = [], None
        self.fill_levels()
        self.show_props()
        self.recheck()
        self.set_status("Deleted %d item(s)." % len(items))

    # ------------------------------------------------------------------ tool presses
    def draw_press(self, e, wx, wy, t):
        st = self.grid_step()
        if t == "room":
            x, y = M.snap_grid(wx, st), M.snap_grid(wy, st)
            self.drag = ("room", x, y)
        elif t == "measure":
            self.measure = None
            self.drag = ("measure", M.snap_grid(wx, st), M.snap_grid(wy, st))
        elif t == "door":
            h = self.hit(e)
            if h and h[0] == "doors":
                d = self.find("doors", h[1])
                self.sel = h
                self.drag = ("door_resize", h[1], wx, wy, d)
            else:
                self.drag = ("door", wx, wy, bool(e.state & 0x0001), e.x, e.y)
        elif t == "stairs":
            self.stairs_click(wx, wy)

    def draw_motion(self, e):
        wx, wy = self.s2w(e.x, e.y)
        k = self.drag[0]
        self.cv.delete("tmp")
        st = self.grid_step()
        if k == "room":
            x1, y1 = self.snap_edge(M.snap_grid(wx, st), M.snap_grid(wy, st))
            self.room_preview(self.drag[1], self.drag[2], x1, y1)
        elif k == "measure":
            x0, y0 = self.drag[1], self.drag[2]
            self.draw_measure(x0, y0, M.snap_grid(wx, st), M.snap_grid(wy, st), "tmp")
        elif k == "door":
            x0, y0 = self.w2s(self.drag[1], self.drag[2])
            self.cv.create_line(x0, y0, e.x, e.y, fill="#facc15", width=2, dash=(4, 2), tags="tmp")
        elif k == "door_resize":
            d = self.drag[4]
            c = d["trigger"]["center"]
            sl = M.door_slabs(self.proj, d["id"])
            if d.get("edge"):
                along_y = d["edge"]["axis"] == 0
            elif sl:
                along_y = sl[0]["half"][1] > sl[0]["half"][0]
            else:
                along_y = d["trigger"]["half"][1] > d["trigger"]["half"][0]
            half = abs((wy - c[1]) if along_y else (wx - c[0]))
            half = max(24.0, M.snap_grid(half, st / 2.0) if st > 1 else half)
            self._door_w = 2 * half
            a = (c[0] - 8, c[1] - half, c[0] + 8, c[1] + half) if along_y else (c[0] - half, c[1] - 8, c[0] + half, c[1] + 8)
            self.cv.create_rectangle(*self.w2s(a[0], a[3]), *self.w2s(a[2], a[1]), outline="#facc15", width=2,
                                     tags="tmp")
            self.cv.create_text(e.x + 12, e.y, anchor="w", fill="#facc15", text="door width %d" % (2 * half),
                                tags="tmp")
        elif k == "box":
            self.cv.create_rectangle(*self.w2s(self.drag[1], self.drag[2]), e.x, e.y, outline=ACCENT, dash=(4, 3),
                                     tags="tmp")
        elif k == "handle":
            rect = self.handle_rect(self.drag[2], self.drag[3], M.snap_grid(wx, st), M.snap_grid(wy, st))
            self.room_preview(*rect, ignore=(self.drag[1],))
        elif k == "start":
            sx, sy = self.w2s(M.snap_grid(wx, st), M.snap_grid(wy, st))
            self.cv.create_oval(sx - 9, sy - 9, sx + 9, sy + 9, outline="#f8fafc", width=2, dash=(3, 2), tags="tmp")
        elif k == "gmove":
            dx, dy = wx - self.drag[1], wy - self.drag[2]
            if not (e.state & 0x0001) and st > 1:
                dx, dy = M.snap_grid(dx, st), M.snap_grid(dy, st)
            bb = self.drag[3]
            if bb:
                self.cv.create_rectangle(*self.w2s(bb[0] + dx, bb[3] + dy), *self.w2s(bb[2] + dx, bb[1] + dy),
                                         outline=ACCENT, width=2, dash=(6, 3), tags="tmp")
            self.cv.create_text(e.x + 12, e.y, anchor="w", fill=ACCENT, text="move %d, %d" % (dx, dy), tags="tmp")
            self.drag = self.drag[:4] + (dx, dy)

    def draw_release(self, e, d):
        wx, wy = self.s2w(e.x, e.y)
        self.cv.delete("tmp")
        st = self.grid_step()
        k = d[0]
        if k == "room":
            x1, y1 = self.snap_edge(M.snap_grid(wx, st), M.snap_grid(wy, st))
            self.make_room((d[1], d[2], x1, y1))
        elif k == "measure":
            self.measure = (d[1], d[2], M.snap_grid(wx, st), M.snap_grid(wy, st))
            self.redraw()
        elif k == "door":
            moved = abs(e.x - d[4]) + abs(e.y - d[5]) > 6
            self.door_at(d[1], d[2], wx, wy, moved, d[3])
        elif k == "door_resize":
            w = getattr(self, "_door_w", None)
            self._door_w = None
            if not w:
                return
            dd = self.find("doors", d[1])
            self.edit("resize door %s to %d" % (d[1], w))
            try:
                M.resize_door(self.proj, dd, w)
            except ValueError as ex:
                self.proj = self.undo.pop()
                self.set_status(str(ex))
                return
            self.show_props()
            self.recheck()
            self.set_status("Door %s is now %d wide." % (d[1], w))
        elif k == "box":
            if abs(e.x - d[3]) + abs(e.y - d[4]) < 6:
                self.set_selection([])
                return
            self.box_select(d[1], d[2], wx, wy)
        elif k == "handle":
            rect = self.handle_rect(d[2], d[3], M.snap_grid(wx, st), M.snap_grid(wy, st))
            self.edit("resize room %s" % d[1])
            try:
                _r, added = M.resize_room(self.proj, d[1], rect)
            except ValueError as ex:
                self.proj = self.undo.pop()
                self.set_status(str(ex))
                self.redraw()
                return
            self.show_props()
            self.recheck()
            self.set_status("Room %s resized to %d x %d%s." % (d[1], rect[2] - rect[0], rect[3] - rect[1],
                                                               ", walls rebuilt" if added else ""))
        elif k == "start":
            x, y = M.snap_grid(wx, st), M.snap_grid(wy, st)
            rid = M.room_at_level(self.proj, x, y, self.cur_level()) or M.room_at(self.proj["rooms"], x, y)
            if not rid:
                self.set_status("The start must be inside a room.")
                self.redraw()
                return
            fz = M.room_by_id(self.proj, rid)["bounds"].get("floor_z", 0.0)
            self.edit("move start to %d %d" % (x, y))
            self.proj["anchor_bo3"] = [x, y, fz]
            if isinstance(self.proj.get("import"), dict):
                self.proj["import"].pop("start_offset", None)   # the build recomputes it from the new anchor
                self.proj["import"]["start_set"] = True       # 12-01 h2: spawns never move a dragged START
            self.recheck()
            self.set_status("Match start moved to %d %d (room %s). It also lines up the BO7 background." % (x, y, rid))
        elif k == "gmove":
            dx, dy = d[4] if len(d) > 4 else 0, d[5] if len(d) > 5 else 0
            if abs(dx) < 0.01 and abs(dy) < 0.01:
                return
            self.sel_transform("move", dx, dy)

    # ------------------------------------------------------------------ rooms
    def snap_edge(self, x, y, px=8):
        """snap a dragged corner to another room's edge within 8 pixels (same level); remembers the guide lines"""
        tol = px / self.scale
        lv = self.cur_level()
        self._guides = []
        bx = by = None
        for r in self.proj["rooms"]:
            if lv is not None and int(r.get("level", 0) or 0) != lv:
                continue
            b = r["bounds"]
            for v in (b["x0"], b["x1"]):
                if abs(v - x) <= tol and (bx is None or abs(v - x) < abs(bx - x)):
                    bx = v
            for v in (b["y0"], b["y1"]):
                if abs(v - y) <= tol and (by is None or abs(v - y) < abs(by - y)):
                    by = v
        if bx is not None:
            x = bx
            self._guides.append(("x", bx))
        if by is not None:
            y = by
            self._guides.append(("y", by))
        return x, y

    def room_preview(self, x0, y0, x1, y1, ignore=()):
        """live room outline: size, area, estimated tiles; yellow near / red over the per-room budget or overlapping"""
        rect = M.norm_rect(x0, y0, x1, y1)
        lv = self.cur_level()
        if lv is None:
            r0 = M.room_at(self.proj["rooms"], (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2)
            lv = int(M.room_by_id(self.proj, r0).get("level", 0) or 0) if r0 else 0
        try:
            est = M.estimate_room(self.proj, rect, lv, auto_walls=self.auto_walls.get())
        except Exception as ex:  # noqa: BLE001
            est = {"w": rect[2] - rect[0], "h": rect[3] - rect[1], "area": 0, "tiles": 0, "overlap": [],
                   "err": str(ex)}
        est["overlap"] = [o for o in est["overlap"] if o not in ignore]
        cap = M.room_tile_cap(self.proj, self.res)
        tb = int(self.mm.get("tile_budget") or 0) if isinstance(getattr(self, "mm", None), dict) else 0
        why = []
        col = "#4ade80"
        if est["overlap"]:
            col = BAD
            why.append("overlaps room(s) %s" % ", ".join(est["overlap"][:4]))
        if est["tiles"] > cap:
            col = BAD
            why.append("%d tiles > per-room budget %d" % (est["tiles"], cap))
        elif est["tiles"] > 0.9 * cap or (tb and est["tiles"] > tb):
            col = WARN if col != BAD else col
            why.append("%d tiles, near the budget %d%s" % (est["tiles"], cap, (" / Settings tile budget %d" % tb) if tb else ""))
        if est["w"] < M.DRAW_MIN or est["h"] < M.DRAW_MIN:
            col = WARN if col != BAD else col
            why.append("too small (min %d)" % M.DRAW_MIN)
        self._draw_est = (col, why, est)
        sx0, sy0 = self.w2s(rect[0], rect[3])
        sx1, sy1 = self.w2s(rect[2], rect[1])
        self.cv.create_rectangle(sx0, sy0, sx1, sy1, outline=col, width=2, tags="tmp")
        for ax, v in getattr(self, "_guides", []):
            if ax == "x":
                gx = self.w2s(v, 0)[0]
                self.cv.create_line(gx, 0, gx, self.cv.winfo_height(), fill=ACCENT, dash=(2, 4), tags="tmp")
            else:
                gy = self.w2s(0, v)[1]
                self.cv.create_line(0, gy, self.cv.winfo_width(), gy, fill=ACCENT, dash=(2, 4), tags="tmp")
        txt = "%d x %d   area %d   ~%d tiles / %d" % (est["w"], est["h"], est["area"], est["tiles"], cap)
        self.cv.create_text(sx1 + 8, sy1 + 4, anchor="nw", fill=col, font=("Consolas", 9, "bold"), text=txt, tags="tmp")
        self.set_status("Room %s%s" % (txt, ("  |  " + "; ".join(why)) if why else "  |  fits the budget"))

    def make_room(self, rect):
        rect = M.norm_rect(*rect)
        lv = self.cur_level()
        if lv is None:
            r0 = M.room_at(self.proj["rooms"], (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2)
            lv = int(M.room_by_id(self.proj, r0).get("level", 0) or 0) if r0 else 0
        if rect[2] - rect[0] < M.DRAW_MIN or rect[3] - rect[1] < M.DRAW_MIN:
            self.set_status("Room too small (at least %d x %d) - nothing made." % (M.DRAW_MIN, M.DRAW_MIN))
            return
        fz = M.level_heights(self.proj, lv)[0]
        ov = M.rect_overlaps(self.proj, rect, lv, fz)
        if ov and not messagebox.askyesno(APP, "The new room overlaps room(s) %s on this level.\nMake it anyway?"
                                          % ", ".join(ov[:6])):
            return
        self.edit("draw room %dx%d" % (rect[2] - rect[0], rect[3] - rect[1]))
        room, added, cut = M.add_room(self.proj, rect, lv, auto_walls=self.auto_walls.get())
        self.fill_levels()
        self.set_selection([("rooms", room["id"])])
        self.recheck(now=True)
        n = (self.res or {}).get("room_tiles", {}).get(room["id"], 0)
        self.set_status("Room %s (%s, level %d): %d x %d, %d auto wall(s)%s, %d tiles of %d." % (
            room["id"], room["zone"], lv, rect[2] - rect[0], rect[3] - rect[1], len(added),
            (", %d wall(s) cut open" % cut) if cut else "", n, M.room_tile_cap(self.proj, self.res)))

    def rename_room(self, rid):
        r = self.find("rooms", rid)
        if r is None:
            return
        s = simpledialog.askstring(APP, "Room %s name:" % rid, initialvalue=r.get("name", ""), parent=self.root)
        if s is None or not s.strip() or s.strip() == r.get("name"):
            return
        self.edit("rename room %s" % rid)
        r["name"] = s.strip()
        self.show_props()
        self.redraw()

    def on_double(self, e):
        if not self.proj or self.tool.get() != "select":
            return
        h = self.hit(e)
        if h and h[0] == "rooms":
            self.drag = None
            self.rename_room(h[1])

    # room resize handles (one selected room)
    HANDLES = ((0, 0), (1, 0), (2, 0), (0, 1), (2, 1), (0, 2), (1, 2), (2, 2))

    def handle_rect(self, rid, code, x, y):
        b = self.find("rooms", rid)["bounds"]
        x0, y0, x1, y1 = b["x0"], b["y0"], b["x1"], b["y1"]
        hx, hy = code
        if hx == 0:
            x0 = x
        elif hx == 2:
            x1 = x
        if hy == 0:
            y0 = y
        elif hy == 2:
            y1 = y
        return M.norm_rect(x0, y0, x1, y1)

    def draw_handles(self, cv):
        if not self.sel or self.sel[0] != "rooms" or self.msel or self.tool.get() != "select":
            return
        r = self.find("rooms", self.sel[1])
        if r is None:
            return
        b = r["bounds"]
        xs = (b["x0"], (b["x0"] + b["x1"]) / 2, b["x1"])
        ys = (b["y0"], (b["y0"] + b["y1"]) / 2, b["y1"])
        for hx, hy in self.HANDLES:
            sx, sy = self.w2s(xs[hx], ys[hy])
            cv.create_rectangle(sx - 5, sy - 5, sx + 5, sy + 5, fill=ACCENT, outline="#0b0f14",
                                tags=("handle", "handle|%d%d" % (hx, hy)))

    def hit_handle(self, e):
        for it in self.cv.find_overlapping(e.x - 5, e.y - 5, e.x + 5, e.y + 5):
            for tg in self.cv.gettags(it):
                if tg.startswith("handle|"):
                    return (int(tg[7]), int(tg[8]))
        ax, ay = self.w2s(self.proj["anchor_bo3"][0], self.proj["anchor_bo3"][1])
        if (e.x - ax) ** 2 + (e.y - ay) ** 2 <= 81:
            return "start"
        return None

    # ------------------------------------------------------------------ doors, stairs, measure
    def door_at(self, x0, y0, x1, y1, dragged, opening_only):
        lv = self.cur_level()
        tol = max(48.0, 12.0 / self.scale)
        if dragged:     # across the gap: the shared edge of the room at the start and the room at the end
            ra = M.room_at_level(self.proj, x0, y0, lv) or M.room_at(self.proj["rooms"], x0, y0)
            rb = M.room_at_level(self.proj, x1, y1, lv) or M.room_at(self.proj["rooms"], x1, y1)
            e = None
            if ra and rb and ra != rb:
                e = M.shared_edge(self.find("rooms", ra)["bounds"], self.find("rooms", rb)["bounds"])
            if not e:
                self.set_status("Drag from one room across the shared edge into the touching room.")
                return
            ax, c, lo, hi = e
            # where the dragged line crosses the edge
            if ax == 0:
                f = (c - x0) / (x1 - x0) if x1 != x0 else 0.5
                px, py = c, y0 + f * (y1 - y0)
            else:
                f = (c - y0) / (y1 - y0) if y1 != y0 else 0.5
                px, py = x0 + f * (x1 - x0), c
        else:
            px, py = x0, y0
        st = self.grid_step()
        if opening_only:
            e = M.edge_at(self.proj, px, py, tol, lv)
            self.edit("cut opening")
            if e:
                t = M.snap_grid(e["t"], st)
                n = M.cut_opening(self.proj, e["axis"], e["coord"], t - M.DOOR_WIDTH / 2, t + M.DOOR_WIDTH / 2)
            else:      # any wall under the click
                w = next((w for w in self.proj["walls"] if w.get("purpose") != "door"
                          and M._wall_aabb(w)[0] - tol <= px <= M._wall_aabb(w)[2] + tol
                          and M._wall_aabb(w)[1] - tol <= py <= M._wall_aabb(w)[3] + tol), None)
                n = 0
                if w is not None:
                    along_x = w["half"][0] >= w["half"][1]
                    t = M.snap_grid(px if along_x else py, st)
                    n = M.cut_opening(self.proj, 1 if along_x else 0, w["center"][1] if along_x else w["center"][0],
                                      t - M.DOOR_WIDTH / 2, t + M.DOOR_WIDTH / 2, depth=max(w["half"]) + 8)
            if not n:
                self.proj = self.undo.pop()
                self.set_status("No wall to cut here.")
                return
            self.recheck()
            self.set_status("Opening cut (%d wall piece(s) changed)." % n)
            return
        self.edit("door tool at %d %d" % (px, py))
        try:
            d = M.add_edge_door(self.proj, M.snap_grid(px, st) if (st and not dragged) else px,
                                M.snap_grid(py, st) if (st and not dragged) else py, M.DOOR_WIDTH, tol, lv)
        except ValueError as ex:
            self.proj = self.undo.pop()
            self.set_status(str(ex))
            return
        self.set_selection([("doors", d["id"])])
        self.recheck()
        self.set_status("Door %s: %s <-> %s, price %d (%s). Drag its slab to resize." % (
            d["id"], d["opens"][0], d["opens"][1], d["price"], d.get("price_from", "")))

    def stairs_click(self, x, y):
        lv = self.cur_level()
        if self.pad_first is None:
            rid = M.room_at_level(self.proj, x, y, lv) or M.room_at(self.proj["rooms"], x, y)
            if not rid:
                self.set_status("Stairs / pad: click inside a room first.")
                return
            r = self.find("rooms", rid)
            self.pad_first = (x, y, rid, int(r.get("level", 0) or 0))
            self.set_status("Stairs / pad from %s (level %d): now click the room on the other level (Esc = cancel)."
                            % (rid, self.pad_first[3]))
            self.redraw()
            return
        ax, ay, ra, la = self.pad_first
        rb = M.room_at_level(self.proj, x, y, None, exclude_level=la) or M.room_at(self.proj["rooms"], x, y)
        if not rb or rb == ra:
            self.set_status("Click a room on another level (or Esc).")
            return
        lb = int(self.find("rooms", rb).get("level", 0) or 0)
        self.pad_first = None
        self.edit("stairs / pad %s -> %s" % (ra, rb))
        try:
            pd = M.add_pad(self.proj, (ax, ay), (x, y), la, lb)
        except ValueError as ex:
            self.proj = self.undo.pop()
            self.set_status(str(ex))
            return
        self.recheck()
        self.set_status("Pad %s links %s (level %d) and %s (level %d)%s." % (
            pd["id"], ra, la, rb, lb, "" if la != lb else " - same level: fine, but a door or open edge is usual"))

    def draw_measure(self, x0, y0, x1, y1, tag):
        a, b = self.w2s(x0, y0), self.w2s(x1, y1)
        self.cv.create_line(*a, *b, fill="#fde047", width=2, arrow="both", tags=tag)
        ln = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        self.cv.create_text(b[0] + 10, b[1], anchor="w", fill="#fde047", font=("Consolas", 9, "bold"), tags=tag,
                            text="%d units (dx %d, dy %d)" % (ln, x1 - x0, y1 - y0))
        if tag == "tmp":
            self.set_status("Measure: %d units, dx %d, dy %d" % (ln, x1 - x0, y1 - y0))

    # ------------------------------------------------------------------ quick place
    def hover_or_status(self):
        if not self.proj or self._hover is None:
            self.set_status("Move the mouse over the map first.")
            return None
        return self._hover

    def quick_spawn(self, kind):
        h = self.hover_or_status()
        if h is None:
            return
        self.edit("quick %s spawn" % kind)
        lay, o = M.add_spawn(self.proj, kind, h[0], h[1], self.cur_level(), self.grid_step())
        self.set_selection([(lay, o["id"])])
        self.recheck()
        self.set_status("%s spawn %s in room %s." % (kind.title(), o["id"], o["room"]))

    def quick_buy(self):
        h = self.hover_or_status()
        if h is None:
            return
        rid, x, y, _fz = M.place_spot(self.proj, h[0], h[1], self.cur_level(), grid=self.grid_step())
        self._kind_picker = BuyKindPicker(self, lambda k: self.buy_add_at(k, x, y))

    # ------------------------------------------------------------------ canvas extras (called from redraw)
    def draw_extras(self, cv):
        P = self.proj
        sc, vx, vy = self.scale, self.vx, self.vy
        # grid guides when zoomed in
        st = self.grid_step()
        if st and st * sc >= 10:
            W, H = cv.winfo_width(), cv.winfo_height()
            X0, Y0, X1, Y1 = self.view_box(0)
            if (X1 - X0) / st + (Y1 - Y0) / st < 300:
                gx = M.snap_grid(X0, st)
                while gx <= X1:
                    sx = (gx - vx) * sc
                    cv.create_line(sx, 0, sx, H, fill="#1a202b", tags="grid")
                    gx += st
                gy = M.snap_grid(Y0, st)
                while gy <= Y1:
                    sy = (vy - gy) * sc
                    cv.create_line(0, sy, W, sy, fill="#1a202b", tags="grid")
                    gy += st
                cv.tag_lower("grid")
        # rooms of other levels dim
        lv = self.cur_level()
        if lv is not None:
            for r in P["rooms"]:
                if int(r.get("level", 0) or 0) != lv:
                    b = r["bounds"]
                    cv.create_rectangle((b["x0"] - vx) * sc, (vy - b["y1"]) * sc, (b["x1"] - vx) * sc,
                                        (vy - b["y0"]) * sc, fill=CANVAS_BG, stipple="gray50", outline="")
        # multi-selection outlines
        for lay, oid in self.msel:
            o = self.find(lay, oid)
            if o is None:
                continue
            if lay == "rooms":
                b = o["bounds"]
                cv.create_rectangle(*self.w2s(b["x0"], b["y1"]), *self.w2s(b["x1"], b["y0"]), outline=ACCENT, width=2)
            elif lay == "walls":
                c, h = o["center"], o["half"]
                cv.create_polygon(self.poly(c[0], c[1], h[0], h[1], o.get("yaw", 0)), fill="", outline=ACCENT, width=2)
            else:
                c = o["trigger"]["center"] if lay == "doors" else o["pos"]
                sx, sy = self.w2s(c[0], c[1])
                cv.create_oval(sx - 11, sy - 11, sx + 11, sy + 11, outline=ACCENT, width=2)
        if self.measure:
            self.draw_measure(*self.measure, "measure")
        if self.pad_first:
            sx, sy = self.w2s(self.pad_first[0], self.pad_first[1])
            cv.create_oval(sx - 7, sy - 7, sx + 7, sy + 7, outline="#22d3ee", width=3)
        # the match start (BO3 anchor), draggable in the select tool
        ax, ay = self.w2s(P["anchor_bo3"][0], P["anchor_bo3"][1])
        if sc > 0.08:
            cv.create_text(ax + 10, ay - 10, anchor="sw", fill="#f8fafc", font=("Segoe UI", 8, "bold"), text="START")
        self.draw_handles(cv)

    # ------------------------------------------------------------------ new blank map
    def new_blank_map(self, title=None, host=None):
        if not self.confirm_discard():
            return
        name = title or simpledialog.askstring(APP, "Name of the new map:", parent=self.root)
        if not name or not name.strip():
            return
        hosts = [h for h, _t in M.HOSTS_W2]
        if host and host != "auto":      # 12-01 h3: from the New map dialog
            h = host
        elif title:
            h = M.default_host(map_key(name)) or "zm_sat_firefly"
        else:
            h = simpledialog.askstring(APP, "BO7 host map (%s):" % ", ".join("%s = %s" % ht for ht in M.HOSTS_W2),
                                       initialvalue=M.default_host(map_key(name)) or "zm_sat_firefly", parent=self.root)
        if not h:
            return
        h = h.strip()
        if h not in hosts:
            messagebox.showerror(APP, "Unknown host %s (pick one of %s)." % (h, ", ".join(hosts)))
            return
        proj = M.new_blank_project(name.strip(), h, key=map_key(name).replace("imp_", "drawn_", 1))
        dst = os.path.join(M.MAPS_DIR, proj["map"] + ".json")
        n = 2
        while os.path.exists(dst):
            proj["map"] = "%s_%d" % (proj["map"][:36], n)
            dst = os.path.join(M.MAPS_DIR, proj["map"] + ".json")
            n += 1
        self.set_project(proj, dst)
        self.dirty = True
        self.scale, self.vx, self.vy = 0.25, -1600.0, 1200.0
        self.set_tool("room")
        self.redraw()
        self.set_status("New blank map %s on %s: draw rooms with the Room tool (N), doors with D, then P for the "
                        "start spawn. Save (Ctrl+S) writes %s." % (proj["title"], proj["bo7_title"], dst))

    def new_standalone_map(self, title=None):
        """Start a self-contained Blackwing world. It has no host map and builds for the Godot runtime."""
        if not self.confirm_discard():
            return
        name = str(title or simpledialog.askstring(APP, "Name of the standalone map:", parent=self.root) or "").strip()
        if not name:
            return
        proj = M.new_standalone_project(name)
        dst = os.path.join(M.MAPS_DIR, proj["map"] + ".json")
        n = 2
        while os.path.exists(dst):
            proj["map"] = "%s_%d" % (proj["map"][:40], n)
            dst = os.path.join(M.MAPS_DIR, proj["map"] + ".json")
            n += 1
        self.set_project(proj, dst)
        self.dirty = True
        if getattr(self, "target", None) is not None:
            self.target.set("Standalone")
        self.scale, self.vx, self.vy = 0.25, -1600.0, 1200.0
        self.set_tool("select")
        self.redraw()
        self.set_status("New standalone map %s: no BO7 host is used. Edit the starter room and press Build Standalone to create a Godot project. Native BO7 world loading is still blocked/unverified." % name)


# ===================================================================================================== 12-01 h3 ease
# New map dialog (Blank / From template / Import), the step bar, the Advanced menu, the filtered Open dialog, the host
# picker, one Test in BO7 button and the first-map tutorial (docs\MAP_MAKER_FRICTION_1201.md #1, #5, #11, #12, #13).
STYLE_INFO = {"classic": "Classic - a start room and a ring of rooms behind doors (two ways round), Pack-a-Punch last",
              "linear": "Linear - one room after another, Pack-a-Punch at the far end",
              "hub": "Hub - a big middle room with branches going out",
              "multi_level": "Multi-level - 2 or 3 floors joined by stairs (teleport pads)",
              "kit_mix": "Kit mix - the classic ring with some rooms from your saved room kits"}
SIZE_INFO = {"small": "small (about 5 rooms)", "medium": "medium (7-8 rooms)", "large": "large (10-12 rooms)"}
# copies the helpers write next to a map (friction #5): hidden in Open unless 'show copies' is ticked
COPY_RE = re.compile(r"(_(rd|doors|coop|kit|spawns|split|levels|navfit|wallfix|st|buyables|links|fix_[a-z_]+)(_\d+)?)+$")
NOT_PROJECT_RE = re.compile(r"(_plan|_look_score|_markers|_zombiewp|_lookalike_plan|_lookalike_preview)$|^(host_|look_scores|"
                            r"startroom_report|_)")
STEPS = (("layout", "1 Layout"), ("doors", "2 Doors & Spawns"), ("buy", "3 Buyables"), ("check", "4 Check"),
         ("build", "5 Build"), ("test", "6 Test"))
TUTORIAL = [
    (None, "Make your first map",
     "This short tour makes a small starter map with you and walks through the six steps in the bar at the top.\n\n"
     "Click Next: the Map Maker makes a small 'classic' map (a template: rooms, doors, spawns and machines are already "
     "placed) and opens it. It is saved as a new file; nothing else is changed."),
    ("layout", "Step 1 - Layout",
     "The boxes are rooms. Drag a room to move it (everything inside moves with it); drag its corner squares to resize. "
     "Room tool (key N): drag on empty space to draw a new room.\n\nThe white START flag is where the players begin. "
     "The teal grid under the map is where zombies can walk on the BO7 map we build on (the 'navmesh' = the zombies' "
     "walking area). Rooms off the teal grid get no zombies."),
    ("doors", "Step 2 - Doors & Spawns",
     "Doors cost points and open the next room. Door tool (key D): drag from one room across the wall into the room "
     "next to it. The price is set by how deep the room is.\n\nKey P puts a player spawn at the mouse, key Z a zombie "
     "spawn. Every room should have zombie spawns, and co-op needs 4 player spawns."),
    ("buy", "Step 3 - Buyables",
     "Wall guns, the Mystery Box, perk machines and Pack-a-Punch. Key B places one at the mouse; the Buy tab lists "
     "them all. A map has room for 30 machines; perks without a machine are still sold in the Wunderfizz / perk shop."),
    ("check", "Step 4 - Check",
     "Check looks for every problem at once. Most rows have a [Fix] - click it and the map is fixed in place "
     "(Ctrl+Z undoes it).\n\nRoom colours: green fits, yellow nearly full, red too big. BO7 loads one room at a time, "
     "and each room may only have so many wall pieces (its 'tile budget'); Split makes a big room into two."),
    ("build", "Step 5 - Build",
     "Build makes the game files for this map in a staging folder and checks they compile. Your game is not changed."),
    ("test", "Step 6 - Test",
     "Test in BO7 first shows what it would do (a dry run: nothing is installed, the game is not started). Only after "
     "that it asks whether to start BO7 for the real test.\n\nThat is the whole loop: change the map, Check, Build, "
     "Test. Help > Make your first map shows this tour again."),
]


class EaseMixin:
    """12-01 h3: the easy path from zero - New map dialog, step bar, Advanced menu, filtered Open, host picker, one
    Test in BO7 button, first-map tutorial. The work stays in map_generate / map_maker_core / bo7_test_runner."""

    def init_ease(self):
        self.step_w = {}
        self.last_build = None            # (path, project signature, ok)
        self.last_test = None             # (path, project signature, real, verdict)
        self.tut = None
        self.tut_i = 0
        self.tut_focus = None
        self._nm_cache = {}               # template params -> generated project (the preview is what gets created)
        self._open_info = {}

    # ------------------------------------------------------------------ menus
    def advanced_menu(self, parent):
        am = tk.Menu(parent, tearoff=0)
        for t, fn in (("Open Harvest", self.open_harvest), ("Import map (mesh file)...", self.import_map),
                      ("Import from a game tool...", self.import_from_source),
                      ("Import wizard...", self.import_wizard)):
            am.add_command(label=t, command=fn)
        am.add_separator()
        for t, fn in (("Re-tile all", self.retile_all), ("Settings (paths, budget)...", self.settings_page),
                      ("3D view", self.view_3d), ("3D export", self.export_3d), ("Port preflight", self.show_full_map_preflight),
                      ("Preview shared BO3 -> host alignment", self.preview_host_alignment),
                      ("BO7 paths", self.show_port_pathways), ("Nav survey mod...", self.nav_survey_mod),
                      ("Pick imported map", self.pick_imported_map),
                      ("Copy → Build → Register BO3 project...", self.copy_bo3_project_to_client),
                      ("Build Kino hybrid selector package...", self.prepare_kino_hybrid_package),
                      ("BO3 Lighting Editor (offline package)...", self.open_lighting_editor),
                      ("Audit BO3 script calls (offline)...", self.audit_bo3_script_calls),
                      ("Audit gameplay modules (offline)...", self.audit_bo3_gameplay_modules)):
            am.add_command(label=t, command=fn)
        am.add_separator()
        for t, fn in (("Test switch ON / OFF (F7 Our Maps)...", self.toggle_test),
                      ("Test dry run with another Select Match row...", lambda: self.test_runner(real=False)),
                      ("Test REAL run with another row...", lambda: self.test_runner(real=True))):
            am.add_command(label=t, command=fn)
        am.add_separator()
        for t, fn in (("Save preflight report...", self.save_preflight_report),
                      ("Export portable handoff bundle...", self.export_handoff_bundle),
                      ("Export Validated Handoff...", self.export_validated_handoff),
                      ("Prepare Hina BO3 FastFile manifest...", self.prepare_hina_input_manifest),
                      ("Build BO3 -> MW2019 -> BO7 route handoff...", self.open_hina_route_converter),
                      ("Loader-ready handoff ZIP...", self.export_loader_handoff),
                      ("Inspect map package...", self.inspect_map_package),
                      ("Check 3D model bundle...", self.check_model_bundle),
                      ("Write BO7 mesh-stream prototype...", self.write_mesh_stream_prototype)):
            am.add_command(label=t, command=fn)
        return am

    def export_portable_project(self):
        if not self.proj:
            messagebox.showinfo(APP, "Open a map project first.")
            return
        default = str(self.proj.get("map") or "map") + ".bwproject"
        out = filedialog.asksaveasfilename(parent=self.root, title="Export portable Map Maker project",
                                           initialdir=M.MAPS_DIR,
                                           initialfile=default, defaultextension=".bwproject",
                                           filetypes=[("Blackwing project package", "*.bwproject")])
        if not out:
            return
        try:
            result = MPS.export_package(copy.deepcopy(self.proj), out)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP, "Project package was not written:\n%s" % exc)
            return
        stripped = result["manifest"].get("stripped_local_path_fields", [])
        note = "Only Map Maker project data is included; external models, textures and game files are not bundled."
        if stripped:
            note += "\n\nLocal-only path fields were removed: %s" % ", ".join(stripped[:8])
        messagebox.showinfo(APP, "Portable project saved:\n%s\n\nSHA-256: %s\n%s" %
                            (result["path"], result["sha256"], note))
        self.set_status("Portable project exported; offline package ready. External assets are not included.")

    @staticmethod
    def _new_received_project_path(project):
        key = str(project.get("map") or "shared_map")
        path = Path(M.MAPS_DIR) / (key + ".json")
        suffix = 2
        while path.exists():
            tail = "_%d" % suffix
            path = Path(M.MAPS_DIR) / (key[:48 - len(tail)] + tail + ".json")
            suffix += 1
        project["map"] = path.stem
        return path

    def _accept_project_package(self, source):
        try:
            package = MPS.inspect_package(source)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP, "That Map Maker project could not be accepted:\n%s" % exc)
            return
        if not self.confirm_discard():
            return
        manifest = package["manifest"]
        info = ("Map: %s\nSize: %.1f KB\nPackage contents: map project JSON only. External models/textures are not included.\n"
                "Native BO7 loading is not implied by importing this project." %
                (manifest["title"], package["size"] / 1024.0))
        stripped = manifest.get("stripped_local_path_fields", [])
        if stripped:
            info += "\nLocal-only references removed: %s" % ", ".join(stripped[:8])
        if not messagebox.askyesno(APP, "Import as a new Map Maker project?\n\n" + info):
            return
        project = copy.deepcopy(package["project"])
        path = self._new_received_project_path(project)
        try:
            saved = MPS.save_received(project, path)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP, "The project was not imported:\n%s" % exc)
            return
        self.open_path(saved["path"])
        self.set_status("Imported %s as a new local project. External assets may need to be relinked." % manifest["title"])

    def import_portable_project(self):
        source = filedialog.askopenfilename(parent=self.root, title="Open a portable Map Maker project",
                                            filetypes=[("Blackwing project package", "*.bwproject")])
        if source:
            self._accept_project_package(source)

    def share_project_lan(self):
        if not self.proj:
            messagebox.showinfo(APP, "Open a map project first.")
            return
        if self.dirty or not self.path or not os.path.isfile(self.path):
            if not messagebox.askyesno(APP, "Save this project before sharing its current version?"):
                return
            if not self.save():
                return
        current = getattr(self, "project_share_session", None)
        if current and current.running:
            messagebox.showinfo(APP, "A project share is already running. Close its share window to stop it first.")
            return
        disclosure = ("This temporarily sends the Map Maker project JSON over your private home network using plain HTTP (not encrypted). "
                      "Only use a trusted home network. Do not use public Wi-Fi, port-forward it, or share the code publicly.\n\n"
                      "It does not send external models, textures, credentials, or game files. The code expires within 30 minutes. Start sharing?")
        if not messagebox.askyesno(APP, disclosure, icon="warning"):
            return
        try:
            session = MPS.host_project(copy.deepcopy(self.proj))
            info = session.start()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP, "Could not start the private-LAN share:\n%s" % exc)
            return
        self.project_share_session = session
        win = tk.Toplevel(self.root)
        win.title("Map Maker home-network share")
        win.configure(bg=PANEL)
        win.transient(self.root)
        win.resizable(False, False)
        self.project_share_window = win
        ttk.Label(win, text="Share this project with another Blackwing PC on your home network", style="Head.TLabel").pack(
            anchor="w", padx=12, pady=(12, 6))
        ttk.Label(win, text="Address: http://%s" % info["address"], font=("Consolas", 12, "bold")).pack(anchor="w", padx=12, pady=4)
        ttk.Label(win, text="One-time code: %s" % info["access_code"], font=("Consolas", 16, "bold")).pack(anchor="w", padx=12, pady=4)
        ttk.Label(win, text="Expires in up to 30 minutes. HTTP is not encrypted.\nProject JSON only; external assets are not included.",
                  style="Dim.TLabel", justify="left").pack(anchor="w", padx=12, pady=4)

        def stop():
            session.stop()
            self.project_share_session = None
            try:
                win.destroy()
            except tk.TclError:
                pass
            self.set_status("Private-LAN project share stopped; its code is void.")

        ttk.Button(win, text="Stop sharing", command=stop).pack(anchor="e", padx=12, pady=12)
        win.protocol("WM_DELETE_WINDOW", stop)
        self.set_status("Private-LAN project share active for up to 30 minutes; no cloud sync or public Internet.")

    def check_friend_pack(self):
        """FRIEND-PACK-109 button (Claude 4): compare THIS PC's kronos\\mods with a <map>.friendpack.json from the host.
        Only reads (own_map_share.verify_friend_pack); nothing is installed, switched or sent anywhere."""
        p = filedialog.askopenfilename(parent=self.root, title="Friend pack from the host",
                                       filetypes=[("Friend pack", "*.friendpack.json"), ("JSON", "*.json")])
        if not p:
            return
        game = friend_pack_game_dir()
        if not game:
            game = filedialog.askdirectory(parent=self.root, title="Your cod25 folder (the one with kronos inside)")
            if not game:
                return
            if not os.path.isdir(os.path.join(game, "kronos")):
                messagebox.showerror(APP, "No kronos folder in %s.\nPick the cod25 folder that holds kronos." % game)
                return

        def shown(r):
            if not r:
                return
            for ln in r["lines"]:
                self.logln(ln)
            self.set_status("Friend pack: " + ("MATCH" if r["match"] else "DIFFERENT - see Log"))
            (messagebox.showinfo if r["match"] else messagebox.showwarning)(
                APP, "\n".join(r["lines"][:25]) + ("\n..." if len(r["lines"]) > 25 else ""))

        self.run_fn("Check friend pack (read-only)", lambda _log: friend_pack_check(p, game), shown)

    def receive_project_lan(self):
        if not self.confirm_discard():
            return
        address = simpledialog.askstring(APP, "Friend's private home-network address (for example 192.168.1.20:50123):",
                                         parent=self.root)
        if not address:
            return
        code = simpledialog.askstring(APP, "One-time access code:", parent=self.root)
        if not code:
            return

        def received(package):
            if not package:
                return
            info = package["manifest"]
            if not messagebox.askyesno(APP, "Receive %s as a new Map Maker project?\n\n"
                                           "Only project JSON is transferred. External assets are not included.\n"
                                           "The connection used unencrypted HTTP on your private home network." % info["title"],
                                       icon="warning"):
                return
            project = copy.deepcopy(package["project"])
            path = self._new_received_project_path(project)
            try:
                saved = MPS.save_received(project, path)
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror(APP, "The received project was not saved:\n%s" % exc)
                return
            self.open_path(saved["path"])
            self.set_status("Received %s from a private-LAN share; external assets may need relinking." % info["title"])

        self.run_fn("Receive Map Maker project over home network",
                    lambda _log: MPS.join_project(address, code), received)

    def build_menus(self):
        mb = tk.Menu(self.root)
        fm = tk.Menu(mb, tearoff=0)
        fm.add_command(label="New map...", accelerator="Ctrl+N", command=self.new_map_dialog)
        fm.add_command(label="Open...", accelerator="Ctrl+O", command=self.open_dialog)
        fm.add_command(label="Save", accelerator="Ctrl+S", command=self.save)
        fm.add_separator()
        fm.add_command(label="Export portable project package...", command=self.export_portable_project)
        fm.add_command(label="Import portable project package...", command=self.import_portable_project)
        share = tk.Menu(fm, tearoff=0)
        share.add_command(label="Share project on home network...", command=self.share_project_lan)
        share.add_command(label="Receive from home network...", command=self.receive_project_lan)
        fm.add_cascade(label="Cross-device transfer (private LAN)", menu=share)
        fm.add_command(label="Check friend pack (read-only)...", command=self.check_friend_pack)
        fm.add_separator()
        fm.add_command(label="Quit", command=self.quit)
        mb.add_cascade(label="File", menu=fm)
        em = tk.Menu(mb, tearoff=0)
        em.add_command(label="Undo", accelerator="Ctrl+Z", command=self.do_undo)
        em.add_command(label="Redo", accelerator="Ctrl+Y", command=self.do_redo)
        em.add_separator()
        em.add_command(label="Map settings (host, start spot)...", command=self.settings)
        mb.add_cascade(label="Edit", menu=em)
        mb.add_command(label="Look of this map...", command=self.map_look)
        mb.add_cascade(label="Advanced", menu=self.advanced_menu(mb))
        hm = tk.Menu(mb, tearoff=0)
        hm.add_command(label="Make your first map (tour)", command=lambda: self.tutorial(start=True))
        hm.add_command(label="Help and keys (F1)", command=self.help_window)
        mb.add_cascade(label="Help", menu=hm)
        self.root.config(menu=mb)
        self.menubar = mb
        self.root.bind("<Control-n>", lambda e: (self.new_map_dialog(), "break")[1])

    # ------------------------------------------------------------------ step bar
    def build_step_bar(self, parent):
        bar = tk.Frame(parent, bg=BG)
        bar.pack(fill="x", padx=8, pady=(0, 6))
        for i, (k, t) in enumerate(STEPS):
            f = tk.Frame(bar, bg=PANEL, highlightthickness=2, highlightbackground=PANEL, cursor="hand2")
            f.pack(side="left", fill="x", expand=True, padx=(0 if i == 0 else 4, 0))
            a = tk.Label(f, text=t, bg=PANEL, fg=FG, font=("Segoe UI", 10, "bold"), anchor="w", cursor="hand2")
            a.pack(fill="x", padx=8, pady=(4, 0))
            b = tk.Label(f, text="", bg=PANEL, fg=DIM, font=("Segoe UI", 9), anchor="w", cursor="hand2")
            b.pack(fill="x", padx=8, pady=(0, 4))
            for w in (f, a, b):
                w.bind("<Button-1>", lambda e, k=k: self.step_click(k))
            self.step_w[k] = (f, a, b)
            Tip(f, STEP_TIPS[k])
        self.update_steps()

    def proj_sig(self):
        import zlib
        try:
            return zlib.crc32(json.dumps(self.proj, sort_keys=True, default=str).encode("utf-8"))
        except Exception:  # noqa: BLE001
            return None

    def step_status(self):
        """-> {step: (state done|warn|todo, short text)}"""
        P = self.proj
        if P and M.is_standalone_project(P):
            rooms = P.get("rooms", [])
            s = {"layout": (("done", "%d rooms" % len(rooms)) if rooms else ("todo", "draw a room (N)")),
                 "doors": ("done", "%d doors, %d zombie spawns" % (len(P.get("doors", [])),
                                                                       len(P.get("zombie_spawns", [])))),
                 "buy": ("todo", "optional standalone gameplay placements")}
            nb = sum(1 for p in self.problems if p.get("level") == "bad")
            nw = sum(1 for p in self.problems if p.get("level") == "warn")
            s["check"] = (("warn", "%d error(s) - click to see" % nb) if nb else
                           ("done", "no errors" + (", %d warning(s)" % nw if nw else "")))
            lb = self.last_build
            if lb and lb[0] == self.path:
                s["build"] = (("done", "standalone built") if lb[2] and lb[1] == self.proj_sig()
                              else ("warn", "build failed" if not lb[2] else "map changed: rebuild"))
            else:
                s["build"] = ("todo", "build the Godot project")
            output = M.standalone_output_dir(P)
            s["test"] = (("done", "open standalone build") if os.path.isfile(os.path.join(output, "godot_project", "project.godot"))
                          else ("todo", "no BO7 host; build standalone"))
            return s
        if not P:
            return {"layout": ("todo", "File > New map"), "doors": ("todo", ""), "buy": ("todo", ""),
                    "check": ("todo", ""), "build": ("todo", ""), "test": ("todo", "")}
        s = {}
        rooms = [r for r in P.get("rooms", []) if not str(r["id"]).startswith("way_")]
        if not rooms:
            s["layout"] = ("todo", "draw rooms (N)")
        else:
            a3 = P.get("anchor_bo3") or [0, 0, 0]
            s["layout"] = (("done", "%d rooms" % len(rooms)) if M.room_at(P["rooms"], a3[0], a3[1])
                           else ("warn", "START flag outside the rooms"))
        miss = []
        bad_d = [d for d in P.get("doors", []) if len(set(d.get("opens") or [])) < 2]
        if bad_d:
            miss.append("%d door(s) need 2 rooms" % len(bad_d))
        if len(rooms) > 1 and not P.get("doors") and not P.get("pads"):
            miss.append("no doors")
        nps = len(P.get("player_spawns", []))
        if nps < 4:
            miss.append("%d of 4 player spawns" % nps)
        zr = {z.get("room") for z in P.get("zombie_spawns", [])}
        noz = [r for r in rooms if r["id"] not in zr]
        if noz:
            miss.append("%d room(s) without zombies" % len(noz))
        s["doors"] = (("warn", "; ".join(miss)) if miss and rooms else ("todo", "after the rooms") if not rooms else
                      ("done", "%d doors, %d zombie spawns" % (len(P.get("doors", [])), len(P.get("zombie_spawns", [])))))
        try:
            MB = self.tmod("map_buyables")
            have = {MB.KIND_OF.get(str(b.get("kind"))) for b in P.get("buys", [])}
        except Exception:  # noqa: BLE001
            have = set()
        need = [n for k, n in (("pap", "Pack-a-Punch"), ("box", "box"), ("wallbuy", "wall gun")) if k not in have]
        if not P.get("perks"):
            need.append("perks")
        s["buy"] = ("todo", "after the rooms") if not rooms else (("warn", "need " + ", ".join(need)) if need else
                                                                   ("done", "%d machines, %d wall guns" % (
                                                                       len(P.get("perks", [])) + sum(
                                                                           1 for b in P.get("buys", []) if
                                                                           b.get("kind") != "wall-buy"),
                                                                       sum(1 for b in P.get("buys", [])
                                                                           if b.get("kind") == "wall-buy"))))
        nb = sum(1 for p in self.problems if p.get("level") == "bad")
        nw = sum(1 for p in self.problems if p.get("level") == "warn")
        if not rooms:
            s["check"] = ("todo", "")
        elif nb:
            s["check"] = ("warn", "%d error(s) - click to see + Fix" % nb)
        else:
            s["check"] = ("done", "no errors" + (", %d warning(s)" % nw if nw else ""))
        sig = None
        lb = self.last_build
        if lb and lb[0] == self.path:
            sig = self.proj_sig()
            if not lb[2]:
                s["build"] = ("warn", "build failed - see Log")
            elif lb[1] == sig:
                s["build"] = ("done", "built (staging)")
            else:
                s["build"] = ("warn", "map changed: build again")
        else:
            s["build"] = ("todo", "not built yet")
        lt = self.last_test
        if lt and lt[0] == self.path:
            sig = sig if sig is not None else self.proj_sig()
            v = str(lt[3]).upper()
            ok = not any(x in v for x in ("FAIL", "BLOCK", "ERROR", "CRASH", "?"))
            s["test"] = (("done" if ok else "warn"), "%s: %s%s" % ("real run" if lt[2] else "dry run", lt[3],
                                                                 "" if lt[1] == sig else " (map changed)"))
        else:
            s["test"] = ("todo", "dry run first")
        return s

    def update_steps(self):
        if not self.step_w:
            return
        self.refresh_runtime_controls()
        try:
            st = self.step_status()
        except Exception as e:  # noqa: BLE001
            st = {k: ("warn", "status failed: %s" % e) for k, _t in STEPS}
        for k, _t in STEPS:
            f, a, b = self.step_w[k]
            state, txt = st.get(k, ("todo", ""))
            mark = {"done": "✓ ", "warn": "! ", "todo": ""}[state]
            col = {"done": GOOD, "warn": WARN, "todo": DIM}[state]
            b.configure(text=(mark + txt) if txt else " ", fg=col)
            ring = ACCENT if self.tut_focus == k else ({"done": "#1f5135", "warn": "#6b5212"}.get(state, PANEL))
            f.configure(highlightbackground=ring, highlightcolor=ring)
        self.steps_now = st

    def step_click(self, k):
        if k == "layout":
            if not self.proj:
                self.new_map_dialog()
                return
            self.set_tool("room")
            self.nb.select(self.t_props)
            self.set_status("Step 1 Layout: drag on empty space to draw a room (Room tool N), drag a room to move it, "
                            "drag its corners to resize. Drag the START flag to where players begin.")
        elif k == "doors":
            if not self.proj:
                return
            self.set_tool("door")
            self.set_status("Step 2 Doors & Spawns: drag from a room across the wall into the next room (Door tool D). "
                            "P = player spawn, Z = zombie spawn at the mouse. Check fixes missing ones.")
        elif k == "buy":
            if not self.proj:
                return
            self.nb.select(self.t_buys)
            self.set_status("Step 3 Buyables: B places a wall gun / box / perk / Pack-a-Punch at the mouse; Auto place "
                            "fills what is missing.")
        elif k == "check":
            if self.proj:
                self.check_all()
        elif k == "build":
            if self.proj:
                self.build_pack()
        elif k == "test":
            if self.proj:
                if M.is_standalone_project(self.proj):
                    self.open_standalone_build_folder()
                else:
                    self.test_in_bo7()
        self.update_steps()

    # ------------------------------------------------------------------ New map dialog
    def new_map_dialog(self, choice="template"):
        """File > New map: Blank / From template (map_generate, with a preview) / Import (the import wizard)"""
        if getattr(self, "nm_win", None) is not None:
            try:
                self.nm_win.lift()
                return self.nm_win
            except tk.TclError:
                self.nm_win = None
        w = tk.Toplevel(self.root)
        w.title("New map")
        w.configure(bg=BG)
        w.transient(self.root)
        w.geometry("900x800")
        w.minsize(900, 800)
        self.nm_win = w
        w.bind("<Destroy>", lambda e: setattr(self, "nm_win", None) if e.widget is w else None, add="+")
        left = ttk.Frame(w)
        left.pack(side="left", fill="y", padx=10, pady=10)
        right = ttk.Frame(w)
        right.pack(side="left", fill="both", expand=True, padx=(0, 10), pady=10)
        ttk.Label(left, text="New map", style="Head.TLabel").pack(anchor="w")
        mode = tk.StringVar(value=choice)
        self.nm_mode = mode
        for v, t, d in (("template", "From template", "A ready layout to edit: rooms, doors, spawns, Pack-a-Punch, "
                                                      "perks and wall guns are already placed. Best for a first map."),
                        ("blank", "Blank (BO7 host map)", "An empty hybrid map: you draw every room and door, then build it on a BO7 host map."),
                        ("standalone", "Standalone (new world, no BO7 host)", "Create a brand-new world with its own geometry and no BO7 map underneath. This currently runs in Blackwing's Godot Zombies runtime; it does not export a native BO7 world."),
                        ("import", "Import", "Bring in a BO3 map export or a 3D model file (the import wizard).")):
            ttk.Radiobutton(left, text=t, value=v, variable=mode, command=lambda: show()).pack(anchor="w", pady=(8, 0))
            ttk.Label(left, text=d, style="Dim.TLabel", wraplength=300, justify="left").pack(anchor="w", padx=(22, 0))
        ttk.Label(left, text="Map name").pack(anchor="w", pady=(14, 0))
        self.nm_title = tk.StringVar(value="My map")
        ttk.Entry(left, textvariable=self.nm_title, width=34).pack(anchor="w")
        tf = ttk.LabelFrame(left, text="Template")
        tf.pack(fill="x", pady=(12, 0))
        self.nm_style = tk.StringVar(value=STYLE_INFO["classic"])
        self.nm_size = tk.StringVar(value=SIZE_INFO["small"])
        self.nm_seed = tk.StringVar(value=str(random.randint(1, 99999)))
        hosts = ["auto (best fit)"] + ["%s (%s)" % (t, h) for h, t in M.HOSTS_W2]
        self.nm_host = tk.StringVar(value=hosts[0])
        for i, (lab, var, vals) in enumerate((("Style", self.nm_style, [STYLE_INFO[s] for s in STYLE_ORDER]),
                                              ("Size", self.nm_size, [SIZE_INFO[s] for s in ("small", "medium", "large")]),
                                              ("BO7 map to build on", self.nm_host, hosts))):
            ttk.Label(tf, text=lab).grid(row=i, column=0, sticky="w", padx=4, pady=2)
            cb = ttk.Combobox(tf, textvariable=var, values=vals, state="readonly", width=34)
            cb.grid(row=i, column=1, sticky="ew", padx=4, pady=2)
            cb.bind("<<ComboboxSelected>>", lambda e: self._nm_params_changed())
        ttk.Label(tf, text="Seed").grid(row=3, column=0, sticky="w", padx=4, pady=2)
        sr = ttk.Frame(tf)
        sr.grid(row=3, column=1, sticky="w", padx=4)
        ttk.Entry(sr, textvariable=self.nm_seed, width=10).pack(side="left")
        self.nm_seed.trace_add("write", lambda *_: self._nm_params_changed())
        ttk.Button(sr, text="New seed", command=lambda: (self.nm_seed.set(str(random.randint(1, 99999))),
                                                         self._nm_params_changed())).pack(side="left", padx=4)
        ttk.Label(tf, text="The seed picks the room sizes and order: the same seed makes the same map.",
                  style="Dim.TLabel", wraplength=300, justify="left").grid(row=4, column=0, columnspan=2, sticky="w",
                                                                          padx=4, pady=(0, 4))
        self.nm_tf = tf
        br = ttk.Frame(left)
        br.pack(fill="x", pady=(12, 0))
        self.nm_prev_b = ttk.Button(br, text="Preview", command=self.nm_preview)
        self.nm_prev_b.pack(side="left")
        ttk.Button(br, text="Create", style="Go.TButton", command=self.nm_create).pack(side="left", padx=6)
        ttk.Button(br, text="Cancel", command=w.destroy).pack(side="left")
        self.nm_img = tk.Label(right, bg=CANVAS_BG, text="Preview appears here.\n\nPick a style and size, then click "
                               "Preview (5 - 30 s).", fg=DIM, font=("Segoe UI", 10))
        self.nm_img.pack(fill="both", expand=True)
        self.nm_info = ttk.Label(right, style="Dim.TLabel", wraplength=480, justify="left", text="")
        self.nm_info.pack(fill="x", pady=(6, 0))

        def show():
            st = "normal" if mode.get() == "template" else "disabled"
            for c in tf.winfo_children() + [self.nm_prev_b]:
                try:
                    c.configure(state=("readonly" if (st == "normal" and isinstance(c, ttk.Combobox)) else st))
                except tk.TclError:
                    for cc in c.winfo_children():
                        try:
                            cc.configure(state=st)
                        except tk.TclError:
                            pass
            if mode.get() == "standalone":
                self.nm_img.configure(image="", text="Standalone world\n\nNo BO7 host map is used. The generated build is a self-contained Godot project.")
                self.nm_info.configure(text="Build Standalone creates a new map with no BO7 map underneath for Blackwing/Godot. Native BO7-from-zero export is still blocked: BO7 world/streaming, collision and AI-map writers plus an authorized zone-registration interface are not verified.")
            elif mode.get() != "template":
                self.nm_img.configure(image="", text="Preview appears here for template maps.")
                self.nm_info.configure(text="")
        show()
        apply_tips(w)
        return w

    def _nm_params(self):
        style = next((k for k, v in STYLE_INFO.items() if v == self.nm_style.get()), "classic")
        size = next((k for k, v in SIZE_INFO.items() if v == self.nm_size.get()), "small")
        h = self.nm_host.get()
        host = "auto" if h.startswith("auto") else h[h.rfind("(") + 1:-1]
        try:
            seed = int(self.nm_seed.get().strip())
        except ValueError:
            seed = random.randint(1, 99999)
            self.nm_seed.set(str(seed))
        return style, size, seed, host

    def _nm_params_changed(self):
        try:
            self.nm_img.configure(image="", text="Settings changed: click Preview to see the new map.")
            self.nm_info.configure(text="")
        except (AttributeError, tk.TclError):
            pass

    def generate_template(self, style, size, seed, host, title, log=None):
        """map_generate.generate with checks (headless) -> (project, preview png or None)"""
        G = self.tmod("map_generate")
        proj = G.generate(style, size, seed=seed, host=None if host == "auto" else host, name=title, title=title,
                          log=log or (lambda *a: None), checks=True)
        png = None
        try:
            import tempfile
            png = G.preview(proj, os.path.join(tempfile.gettempdir(), "bw_mapmaker_preview_%s_%s_%d.png" % (
                style, size, seed)))
        except Exception as e:  # noqa: BLE001
            if log:
                log("preview picture skipped: %s" % e)
        return proj, png

    def _template_summary(self, proj):
        g = proj.get("generate") or {}
        ck = g.get("checks") or {}
        hn = g.get("host_navmesh") or {}
        rooms = [r for r in proj["rooms"] if not r["id"].startswith("way_")]
        lines = ["%s: %d rooms, %d doors, %d perks, %d wall guns, Pack-a-Punch in %s." % (
            proj["title"], len(rooms), len(proj["doors"]), len(proj["perks"]),
            sum(1 for b in proj["buys"] if b.get("kind") == "wall-buy"),
            next((b.get("room") for b in proj["buys"] if b.get("kind") == "pap"), "-")),
            "Built on %s (%s); checks %s; zombie walking area: %s." % (
                proj.get("bo7_title") or proj["bo7map"], (g.get("host") or {}).get("how", "?"),
                "OK" if ck.get("ok") else "with notes (see Check)",
                "every key room on it" if hn.get("ok", True) else "%s off it" % ", ".join(
                    hn.get("critical", []) + hn.get("dead_rooms", [])))]
        if hn.get("pap_moved"):
            lines.append("Pack-a-Punch moved to %s: its room had no zombie walking area." % hn["pap_moved"]["to"])
        return "\n".join(lines)

    def _show_png(self, png):
        if not png or not os.path.isfile(png):
            self.nm_img.configure(image="", text="(no preview picture)")
            return
        try:
            from PIL import Image, ImageTk
            im = Image.open(png)
            im.thumbnail((560, 460))
            self._nm_photo = ImageTk.PhotoImage(im)
        except Exception:  # noqa: BLE001
            ph = tk.PhotoImage(file=png)
            k = max(1, int(max(ph.width() / 560.0, ph.height() / 460.0) + 0.999))
            self._nm_photo = ph.subsample(k, k)
        self.nm_img.configure(image=self._nm_photo, text="")

    def nm_preview(self, then=None):
        style, size, seed, host = self._nm_params()
        key = (style, size, seed, host)
        window = self.nm_win
        settings = (self.nm_style.get(), self.nm_size.get(), self.nm_seed.get(), self.nm_host.get())
        title = self.nm_title.get().strip() or "My map"
        if key in self._nm_cache:
            proj, png = self._nm_cache[key]
            proj["title"] = title
            self._show_png(png)
            self.nm_info.configure(text=self._template_summary(proj))
            if then:
                then(proj)
            return
        self.nm_img.configure(image="", text="Making the %s %s map (seed %d)..." % (size, style.replace("_", " "), seed))

        def done(r):
            proj, png = r
            self._nm_cache[key] = (proj, png)
            if getattr(self, "nm_win", None) is not window or not window.winfo_exists():
                return
            current = (self.nm_style.get(), self.nm_size.get(), self.nm_seed.get(), self.nm_host.get())
            if current != settings:
                return
            self._show_png(png)
            self.nm_info.configure(text=self._template_summary(proj))
            if then:
                then(proj)
        self.run_fn("New map from template (%s %s, seed %d)" % (style, size, seed),
                    lambda log: self.generate_template(style, size, seed, host, title, log), done)

    def nm_create(self):
        m = self.nm_mode.get()
        if m == "blank":
            title = self.nm_title.get().strip() or "My map"
            host = self._nm_params()[3]
            self.nm_win.destroy()
            self.new_blank_map(title=title, host=host)
            return
        if m == "standalone":
            title = self.nm_title.get().strip() or "My standalone Zombies map"
            self.nm_win.destroy()
            self.new_standalone_map(title=title)
            return
        if m == "import":
            self.nm_win.destroy()
            self.import_wizard()
            return
        if not self.confirm_discard():
            return
        self.nm_preview(then=self.create_from_template)

    def create_from_template(self, proj, title=None):
        """save the generated project as a new file (never overwrites) and open it ready to edit"""
        G = self.tmod("map_generate")
        proj = copy.deepcopy(proj)
        title = title or (self.nm_title.get().strip() if getattr(self, "nm_win", None) else "") or proj["title"]
        proj["title"] = title
        proj["builder"] = proj.get("builder") or "import_pack"     # map_generate leaves it open; we build imports
        proj["map"] = G.unique_key(map_key(title))
        path = M.save_project(proj, os.path.join(M.MAPS_DIR, proj["map"] + ".json"))
        if getattr(self, "nm_win", None) is not None:
            self.nm_win.destroy()
        self.open_path(path)
        self.nb.select(self.t_props)
        self.set_status("New map %s made from the %s template on %s and saved (%s). Next: change the layout, then "
                        "the steps above, left to right." % (title, proj["generate"]["style"],
                                                             proj.get("bo7_title") or proj["bo7map"], path))
        return path

    # ------------------------------------------------------------------ Open dialog (friction #5)
    def map_files(self, show_copies=False):
        """-> [{path, name, title, host, rooms, mtime, copy}] for data\\maps projects, newest first"""
        out = []
        try:
            names = os.listdir(M.MAPS_DIR)
        except OSError:
            return out
        for f in names:
            if not f.endswith(".json"):
                continue
            stem = f[:-5]
            if NOT_PROJECT_RE.search(stem):
                continue
            is_copy = bool(COPY_RE.search(stem))
            if is_copy and not show_copies:
                continue
            p = os.path.join(M.MAPS_DIR, f)
            try:
                stt = os.stat(p)
            except OSError:
                continue
            ck = (p, stt.st_mtime, stt.st_size)
            info = self._open_info.get(ck)
            if info is None:
                try:
                    with open(p, "rb") as fh:
                        b = fh.read()
                except OSError:
                    continue
                head = b[:4000].decode("utf-8", "replace")
                if '"blackwing_map_maker"' not in head:
                    self._open_info[ck] = {}
                    continue
                mt = re.search(r'"title":\s*"((?:[^"\\]|\\.)*)"', head)
                mh = re.search(r'"bo7map":\s*"([^"]*)"', head)
                info = {"title": json.loads('"%s"' % mt.group(1)) if mt else stem, "host": mh.group(1) if mh else "?",
                        "rooms": b.count(b'"ceiling_z"')}
                self._open_info[ck] = info
            if not info:
                continue
            out.append(dict(info, path=p, name=stem, mtime=stt.st_mtime, copy=is_copy))
        out.sort(key=lambda r: -r["mtime"])
        return out

    def open_dialog(self):
        if not self.confirm_discard():
            return
        w = tk.Toplevel(self.root)
        w.title("Open a map")
        w.configure(bg=BG)
        w.transient(self.root)
        w.geometry("860x520")
        self.open_win = w
        top = ttk.Frame(w)
        top.pack(fill="x", padx=8, pady=8)
        ttk.Label(top, text="Search").pack(side="left")
        q = tk.StringVar()
        e = ttk.Entry(top, textvariable=q, width=30)
        e.pack(side="left", padx=6)
        copies = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Show copies (_rd, _doors, _coop ...)", variable=copies,
                        command=lambda: fill()).pack(side="left", padx=8)
        ttk.Button(top, text="Browse...", command=lambda: browse()).pack(side="right")
        names = dict(M.HOSTS_W2)
        tv = ttk.Treeview(w, columns=("title", "host", "rooms", "when", "file"), show="headings", height=18)
        for c, t, wd in (("title", "Map", 300), ("host", "Built on", 150), ("rooms", "Rooms", 60),
                         ("when", "Changed", 120), ("file", "File", 200)):
            tv.heading(c, text=t)
            tv.column(c, width=wd, stretch=(c in ("title", "file")), anchor="w")
        tv.pack(fill="both", expand=True, padx=8)
        self.open_tv = tv
        info = ttk.Label(w, style="Dim.TLabel")
        info.pack(fill="x", padx=8, pady=4)
        br = ttk.Frame(w)
        br.pack(fill="x", padx=8, pady=(0, 8))
        rows = {}

        def fill():
            tv.delete(*tv.get_children())
            rows.clear()
            allr = self.map_files(copies.get())
            words = q.get().lower().split()
            import time as _t
            n = 0
            for r in allr:
                hay = ("%s %s %s" % (r["title"], r["name"], names.get(r["host"], r["host"]))).lower()
                if any(wd not in hay for wd in words):
                    continue
                iid = tv.insert("", "end", values=(r["title"] + ("  (copy)" if r["copy"] else ""),
                                                   names.get(r["host"], r["host"]), r["rooms"],
                                                   _t.strftime("%m-%d %H:%M", _t.localtime(r["mtime"])), r["name"]))
                rows[iid] = r["path"]
                n += 1
            ch = tv.get_children()
            if ch:
                tv.selection_set(ch[0])
                tv.focus(ch[0])
            info.configure(text="%d map(s), newest first%s. Double-click or Open." % (
                n, "" if copies.get() else "; helper copies hidden"))

        def go():
            s = tv.selection()
            if s and s[0] in rows:
                p = rows[s[0]]
                w.destroy()
                self.open_path(p)

        def browse():
            p = filedialog.askopenfilename(parent=w, initialdir=M.MAPS_DIR, filetypes=[("Map Maker project", "*.json")])
            if p:
                w.destroy()
                self.open_path(p)
        ttk.Button(br, text="Open", style="Accent.TButton", command=go).pack(side="right")
        ttk.Button(br, text="Cancel", command=w.destroy).pack(side="right", padx=6)
        ttk.Button(br, text="New map...", command=lambda: (w.destroy(), self.new_map_dialog())).pack(side="left")
        tv.bind("<Double-Button-1>", lambda ev: go())
        tv.bind("<Return>", lambda ev: go())
        q.trace_add("write", lambda *a: fill())
        fill()
        e.focus_set()
        w.open_fill, w.open_go, w.open_copies = fill, go, copies
        return w

    # ------------------------------------------------------------------ host picker (friction #11)
    def rank_hosts(self, proj, log=None):
        """host_wizard.recommend (solo) -> [(host, title, score 0..1, usable)] best first"""
        HW = self.tmod("host_wizard")
        recs = HW.recommend(copy.deepcopy(proj), modes=("solo",), log=log or (lambda *a: None))
        names = dict(M.HOSTS_W2)
        out, seen = [], set()
        for r in recs:
            if r.get("host") and r["host"] not in seen:
                seen.add(r["host"])
                out.append((r["host"], names.get(r["host"], r.get("title", r["host"])), float(r.get("score") or 0),
                            bool(r.get("usable"))))
        return out

    def change_host(self, h, why="host picker"):
        """move the map onto host h: map_import.set_host with the host's auto anchor (one undo step)"""
        MI = self.tmod("map_import")
        P = copy.deepcopy(self.proj)
        P["bo7map"] = h
        res = M.auto_anchor(P, flat_tol=MI.IMPORT_FLAT_TOL)
        if res is None:
            raise ValueError("no probe navmesh for %s yet" % h)
        with redirect_stdout(io.StringIO()):
            MI.set_host(P, h, res, log=lambda *a: None)
        P["bo7_title"] = dict(M.HOSTS_W2).get(h, h)
        self.edit("host -> %s (%s)" % (h, why))
        self.proj = P
        self._geo_cache = {}
        self.recheck(now=True)
        return res["best_yaw0"]["score"]["total"]

    # ------------------------------------------------------------------ one Test button (friction #12)
    def test_in_bo7(self):
        """save -> (build when the pack is older than the map) -> dry run with the host's Select Match row ->
        ask to start BO7 for the real run"""
        if not self.proj:
            messagebox.showinfo(APP, "Open or make a map first (File > New map).")
            return
        if M.is_standalone_project(self.proj):
            messagebox.showinfo(APP, "This project has no BO7 host map. Build and play it through the Blackwing standalone runtime. Native BO7 standalone world loading is not verified.")
            return
        if self.dirty or not self.path or not os.path.isfile(self.path):
            self.save()
        lb = self.last_build
        if not (lb and lb[0] == self.path and lb[2] and lb[1] == self.proj_sig()):
            if messagebox.askyesno(APP, "The game files are older than the map (or not built yet).\n\nBuild first, "
                                        "then do the test dry run?"):
                self.build_pack(confirm=False, after=lambda ok: ok and self.root.after(50, self._test_dry))
                return
        self._test_dry()

    def _test_dry(self):
        try:
            tr = self.tmod("bo7_test_runner")
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "bo7_test_runner could not be loaded:\n%s" % e)
            return
        path, host = self.path, self.proj.get("bo7map")
        row = tr.HOST_ROWS.get(host)
        sig = self.proj_sig()

        def work(log):
            plan = tr.make_plan(project=path, row=row)
            return tr.run(plan, dry_run=True, log=log)

        def done(res):
            v = (res or {}).get("verdict", "?")
            self.last_test = (path, sig, False, v)
            self.update_steps()
            self.set_status("Test in BO7 dry run: %s (Select Match row %s for %s)" % (v, row, host))
            if messagebox.askyesno(APP, "Dry run: %s\nSelect Match row %s (%s) - worked out from the host.\n\nNothing "
                                        "was changed yet. Start BO7 now for the REAL test run?\n(It backs up and "
                                        "installs the pack, starts the game, plays the match and restores afterwards; "
                                        "hold Esc for 2 s to stop.)" % (v, row, self.proj.get("bo7_title") or host),
                                   icon="warning"):
                self._test_real(path, row, sig)
        self.run_fn("Test in BO7 (dry run)", work, done)

    def _test_real(self, path, row, sig):
        tr = self.tmod("bo7_test_runner")

        def work(log):
            plan = tr.make_plan(project=path, row=row)
            return tr.run(plan, dry_run=False, log=log, launch_authorized=True)

        def done(res):
            v = (res or {}).get("verdict", "?")
            self.last_test = (path, sig, True, v)
            self.update_steps()
            messagebox.showinfo(APP, "Test in BO7 real run: %s\n\nSteps in the Log tab." % v)
        self.run_fn("Test in BO7 (REAL run)", work, done)

    # ------------------------------------------------------------------ first-map tutorial
    def tutorial(self, start=False):
        if self.tut is not None:
            try:
                self.tut.destroy()
            except tk.TclError:
                pass
        self.tut_i = 0
        w = tk.Toplevel(self.root)
        w.title("Make your first map")
        w.configure(bg=PANEL, highlightthickness=2, highlightbackground=ACCENT)
        w.transient(self.root)
        w.attributes("-topmost", True)
        w.resizable(False, False)
        self.tut = w
        self.tut_head = tk.Label(w, bg=PANEL, fg=ACCENT, font=("Segoe UI", 12, "bold"), anchor="w")
        self.tut_head.pack(fill="x", padx=12, pady=(10, 2))
        self.tut_body = tk.Label(w, bg=PANEL, fg=FG, font=("Segoe UI", 10), justify="left", wraplength=420, anchor="w")
        self.tut_body.pack(fill="x", padx=12)
        br = tk.Frame(w, bg=PANEL)
        br.pack(fill="x", padx=12, pady=10)
        self.tut_n = tk.Label(br, bg=PANEL, fg=DIM, font=("Segoe UI", 9))
        self.tut_n.pack(side="left")
        ttk.Button(br, text="Close", command=self.tutorial_close).pack(side="right")
        self.tut_next = ttk.Button(br, text="Next", style="Accent.TButton", command=self.tutorial_next)
        self.tut_next.pack(side="right", padx=6)
        ttk.Button(br, text="Back", command=lambda: self.tutorial_show(max(0, self.tut_i - 1))).pack(side="right")
        w.protocol("WM_DELETE_WINDOW", self.tutorial_close)
        M.save_prefs(tutorial_shown=True)
        self.tutorial_show(0)
        return w

    def tutorial_show(self, i):
        self.tut_i = i
        step, head, body = TUTORIAL[i]
        self.tut_head.configure(text=head)
        self.tut_body.configure(text=body)
        self.tut_n.configure(text="%d of %d" % (i + 1, len(TUTORIAL)))
        self.tut_next.configure(text="Finish" if i == len(TUTORIAL) - 1 else ("Make the map" if i == 0 else "Next"))
        self.tut_focus = step
        self.update_steps()
        # sit under the step bar, next to the highlighted step
        self.root.update_idletasks()
        try:
            if step and step in self.step_w:
                f = self.step_w[step][0]
                x = min(f.winfo_rootx(), self.root.winfo_rootx() + self.root.winfo_width() - 470)
                y = f.winfo_rooty() + f.winfo_height() + 6
            else:
                x = self.root.winfo_rootx() + self.root.winfo_width() // 2 - 230
                y = self.root.winfo_rooty() + 160
            self.tut.geometry("+%d+%d" % (max(0, x), max(0, y)))
        except tk.TclError:
            pass

    def tutorial_next(self):
        if self.tut_i == 0:
            if self.proj and (self.proj.get("generate") or {}).get("size") == "small" and \
                    self.path and "first_map" in os.path.basename(self.path):
                self.tutorial_show(1)
                return
            if not self.confirm_discard():
                return
            self.tut_body.configure(text="Making a small classic map (about 10 s)...")

            def made(proj):
                self.create_from_template(proj, title="My first map")
                self.tutorial_show(1)
            seed = random.randint(1, 99999)

            def work(log):
                return self.generate_template("classic", "small", seed, "auto", "My first map", log)
            self.run_fn("Tour: small classic map", work, lambda r: made(r[0]))
            return
        if self.tut_i >= len(TUTORIAL) - 1:
            M.save_prefs(tutorial_done=True)
            self.tutorial_close()
            return
        self.tutorial_show(self.tut_i + 1)

    def tutorial_close(self):
        self.tut_focus = None
        if self.tut is not None:
            try:
                self.tut.destroy()
            except tk.TclError:
                pass
        self.tut = None
        self.update_steps()


STYLE_ORDER = ("classic", "linear", "hub", "multi_level", "kit_mix")
TIPS.update({
    "New map...": "Start a new map: from a template (ready to edit), blank (draw it yourself) or import - Ctrl+N.",
    "Open...": "Open one of your maps (newest first; helper copies hidden) - Ctrl+O.",
    "Map settings": "The BO7 map this one is built on (host picker, ranked), the start spot and the budget numbers.",
    "Advanced": "Imports, Re-tile all, 3D, port and handoff exports, the test switch and test runs with another row.",
    "Help": "A short guided tour: make your first map step by step (Help menu: the full key list).",
    "Build": "Save, then make the game files in staging and check they compile (step 5). Your game is not changed.",
    "Target:": "BO7 = Build makes the BO7 pack (as always). BO3 = Build writes a BO3 Radiant prefab + README to staging. "
               "WaW / BO1 = Build writes a World at War / Black Ops 1 Radiant map + README to staging (UNVERIFIED).",
    "Test in BO7": "Step 6: builds if needed, then a dry run (nothing changes), then asks to start BO7 for the real run.",
    "Preview": "Make the template map and show it (5 - 30 s). Create uses exactly this map.",
    "Create": "Make the new map (saved as a new file, never over another) and open it ready to edit.",
    "New seed": "Another random seed: different room sizes and order with the same style.",
    "Browse...": "Pick any project file from disk.",
    "Rank hosts": "Score every BO7 host for this layout (host_wizard.recommend): best first.",
    "Stairs / pad from here (T)": "Stairs tool: click this room, then a room on another floor - one teleport pad links them.",
    "Delete pad": "Remove this stairs / teleport pad (Ctrl+Z undoes it).",
    "Tighten*": "Yellow rooms: drop visual-only props of the room, then split rooms that are still tight.",
    "Show copies*": "Also list the _rd / _doors / _coop / _spawns ... copies the helpers wrote.",
    "Next": "Next tip", "Back": "Previous tip", "Make the map": "Make a small classic starter map and open it.",
    "Finish": "End the tour (Help > Make your first map shows it again).",
})
STEP_TIPS = {"layout": "Rooms and the START flag. Click: Room tool (drag to draw, drag a room to move it).",
             "doors": "Doors between rooms, player and zombie spawns. Click: Door tool (drag across a wall).",
             "buy": "Wall guns, Mystery Box, perks, Pack-a-Punch. Click: the Buy tab.",
             "check": "Every check at once; rows with a [Fix] repair the map in place. Click: Check ALL.",
             "build": "Makes the game files in staging and checks they compile. Click: Build.",
             "test": "Dry run first (nothing changes), then it asks to start BO7. Click: Test in BO7."}


class App(EaseMixin, DrawMixin, W3Mixin, W2Mixin):
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.geometry("1500x900")
        root.configure(bg=BG)
        self.proj, self.path, self.dirty = None, None, False
        self.project_share_session = None
        self.project_share_window = None
        self.undo = []
        self.redo = []                    # 12-01 redo stack (cleared by every new edit)
        self.marks = []                   # 12-01 failing walls from BO7 tests: (wall id, label, bo7 [x, y] or None)
        self.problems = []                # 12-01 Validate tab rows
        self.problems_3d = []             # 12-01 3D health check: cached validate_3d rows (see refresh_3d_rows)
        self._3d_result = None            # 12-01 last validate_3d.check_3d() result (or None)
        self.problems_lw = []
        self._lw_results_path = None
        self._lw_result = None
        self.problems_sw = []             # 12-01 Validate rows: swap this prop (cached, refreshed by its button)
        self.clip = M.load_clipboard()    # 12-01 room clipboard (also in data\\maps\\_room_clipboard.json)
        self.paste_mode = False
        self.last_handoff = ""
        self._redraw_job = None
        self._geo_cache = {}
        self._rev = 0                     # r3: bumped by every check run (overlay caches key on it)
        self._edit_rev = 0                # 12-01 stale rows: bumped by every edit(); cached Validate rows stamp on it
        self.ready_win = None
        self.sel = None                   # (layer, id)
        self.scale, self.vx, self.vy = 0.12, -2600.0, 3200.0
        self.plan, self.catfull, self.res = None, None, None
        self.check_job = None
        self.drag = None
        self.q = queue.Queue()
        self.pump_after = None
        self.busy = False
        self.source_asset_index = {}
        self.source_asset_names = {}
        self.source_asset_root = ""
        self.port_bundle_path = ""
        self.init_w2()                    # 12-01 wave 2 state (live results, EE steps, settings)
        self.init_w3()                    # 12-01 final wire (edit lock, co-op rows, kits)
        self.init_draw()                  # 12-01 drawing tools (multi-select, measure, stairs, quick place)
        self.init_ease()                  # 12-01 h3 New map dialog, step bar, one Test button, tutorial
        self.style()
        self.build_ui()
        self.root.bind("<Destroy>", self._cancel_pump, add="+")
        self.pump()
        if not M.load_prefs().get("tutorial_shown"):  # 12-01 h3: first start -> point at the tour once
            self.root.after(1500, lambda: self.set_status("New here? Help > Make your first map walks you through a "
                                                          "small map in 7 short steps."))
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
        s.configure("TCheckbutton", background=BG, foreground=FG, indicatorbackground=PANEL, indicatorforeground=FG,
                    indicatorcolor=PANEL)            # 12-01 h3: no white blank boxes on the dark panel
        s.map("TCheckbutton", indicatorcolor=[("selected", "#0e7490")], background=[("active", BG)])
        s.configure("TRadiobutton", background=BG, foreground=FG, indicatorbackground=PANEL, indicatorcolor=PANEL)
        s.map("TRadiobutton", indicatorcolor=[("selected", "#0e7490")], background=[("active", BG)])
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background="#2a303b", foreground=DIM, padding=(5, 4))   # 12-01 h3: no cut-off
        s.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", FG)])
        s.configure("TLabelframe", background=BG, foreground=FG)
        s.configure("TLabelframe.Label", background=BG, foreground=ACCENT)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24)
        s.map("Treeview", background=[("selected", "#0e7490")])
        s.configure("Treeview.Heading", background="#2a303b", foreground=FG)
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)

    def build_ui(self):
        # 12-01 h3 (friction #13): few buttons on top - New / Open / Save / Undo / Redo / Map settings / Advanced /
        # Help, Build + Test on the right, then the step bar. Rarely used tools live in the Advanced menu.
        self.build_menus()
        top = ttk.Frame(self.root)
        top.pack(fill="x", padx=8, pady=6)
        ttk.Label(top, text="MAP MAKER", style="Head.TLabel").pack(side="left", padx=(0, 12))
        ttk.Button(top, text="New map...", style="Go.TButton", command=self.new_map_dialog).pack(side="left")
        ttk.Button(top, text="Open...", command=self.open_dialog).pack(side="left", padx=4)
        ttk.Button(top, text="Save", command=self.save).pack(side="left")
        ttk.Button(top, text="Undo", command=self.do_undo).pack(side="left", padx=(4, 0))
        ttk.Button(top, text="Redo", command=self.do_redo).pack(side="left", padx=4)
        ttk.Button(top, text="Map settings", command=self.settings).pack(side="left")
        adv = ttk.Menubutton(top, text="Advanced")
        adv["menu"] = self.advanced_menu(adv)
        adv.pack(side="left", padx=4)
        ttk.Button(top, text="Help", command=lambda: self.tutorial(start=True)).pack(side="left")
        # Local, read-only map checks. Keep the existing manual BO7 switch separate.
        from pathlib import Path
        local_tools = Path.home() / '.abacusai-bot' / 'session-home'
        if (local_tools / 'bo7-runner-integration' / 'run_barn_test.py').is_file():
            from map_tools_local import add_menu
            add_menu(self, top, ttk, bw_paths.kronos, local_tools)
        self.b_test = ttk.Label(top, text="BO7 switch: ?", style="Dim.TLabel")     # status only (Advanced toggles it)
        self.b_test.pack(side="right", padx=(6, 0))
        self.test_button = ttk.Button(top, text="Test in BO7", style="Accent.TButton", command=self.test_in_bo7)
        self.test_button.pack(side="right")
        self.build_button = ttk.Button(top, text="Build", style="Go.TButton", command=self.build_pack)
        self.build_button.pack(side="right", padx=4)
        # 12-01 claude-bo3-mapmaker: output game. BO7 = the pack build (unchanged); BO3 = Build writes a Radiant prefab
        # 12-01 claude-cod-coverage: choices + the Studio's preselected game come from data\game_targets.json
        _gt = self.tmod("game_targets")
        self.target = tk.StringVar(value=_gt.initial_target("map_maker"))
        ttk.Combobox(top, textvariable=self.target, values=tuple(_gt.labels_for("map_maker")) + ("Standalone",),
                     state="readonly", width=5).pack(side="right")
        ttk.Label(top, text="Target:", style="Dim.TLabel").pack(side="right", padx=(6, 2))
        self.build_step_bar(self.root)
        self.top_rows = (top,)
        self.status = ttk.Label(self.root, text="File > New map to start (or Help for a short tour).", style="Dim.TLabel")
        self.status.pack(side="bottom", fill="x", padx=8, pady=(0, 4))

        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True, padx=8)
        left = ttk.Frame(body, width=230)
        left.pack(side="left", fill="y")
        lf = ttk.LabelFrame(left, text="Tool")
        lf.pack(fill="x", pady=(0, 8))
        self.build_draw_tools(lf)         # 12-01 drawing tools: Room / Door / Stairs / Measure, snap, transforms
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

        right = ttk.Frame(body, width=470)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        self.nb = ttk.Notebook(right)
        self.nb.pack(fill="both", expand=True)
        self.t_props = ttk.Frame(self.nb)
        self.t_checks = ttk.Frame(self.nb)
        self.t_assets = ttk.Frame(self.nb)
        self.t_log = ttk.Frame(self.nb)
        self.nb.add(self.t_props, text="Item")
        self.nb.add(self.t_checks, text="Checks")
        self.t_valid = ttk.Frame(self.nb)
        self.nb.add(self.t_valid, text="Validate")
        self.t_tools = ttk.Frame(self.nb)          # 12-01 wave 2 tabs
        self.t_buys = ttk.Frame(self.nb)
        self.t_ee = ttk.Frame(self.nb)
        self.nb.add(self.t_tools, text="Tools")
        self.nb.add(self.t_buys, text="Buy")
        self.nb.add(self.t_ee, text="EE")
        self.t_more = ttk.Frame(self.nb)          # 12-01 final wire: wizard, doors, co-op, history, mood, kits, views
        self.nb.add(self.t_more, text="More")
        self.nb.add(self.t_assets, text="Assets")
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
        ttk.Button(r3, text="Make all maps ready (batch)...", command=self.batch_ready).grid(
            row=3, column=0, columnspan=2, sticky="ew", padx=2, pady=2)                                # 12-01 wave 2
        ttk.Button(r3, text="One-Click: put this map into BO7...", style="Go.TButton", command=self.one_click).grid(
            row=4, column=0, columnspan=2, sticky="ew", padx=2, pady=2)                                # 12-22
        r3.columnconfigure(0, weight=1)
        r3.columnconfigure(1, weight=1)
        rt = ttk.LabelFrame(self.t_checks, text="BO7 room tests (12-01)")
        rt.pack(fill="x", padx=4, pady=(0, 6))
        for i, (t, fn) in enumerate((("Prepare BO7 Test...", self.prepare_bo7_room_test),
                                     ("Prepare hybrid texture fixture...", self.prepare_hybrid_surface_fixture),
                                     ("Plan carrier coverage / doorway...", self.plan_hybrid_surface),
                                     ("Import test results...", self.import_bo7_room_test),
                                     ("Self-test fails (dbg)...", self.selftest_marks),
                                     ("Clear wall marks", self.clear_marks),
                                     ("Build Kino hybrid package...", self.prepare_kino_hybrid_package))):
            ttk.Button(rt, text=t, command=fn).grid(row=i // 2, column=i % 2, sticky="ew", padx=2, pady=2)
        rt.columnconfigure(0, weight=1)
        rt.columnconfigure(1, weight=1)
        ttk.Label(self.t_checks, style="Dim.TLabel", wraplength=420, justify="left", text=(
            "Export / handoff tools (preflight report, handoff bundles, Hina, loader ZIP, mesh-stream) are in the "
            "Advanced menu (12-01 h3).")).pack(fill="x", padx=6, pady=(0, 4))
        self.log = tk.Text(self.t_log, bg=PANEL, fg=FG, wrap="none", font=("Consolas", 9), relief="flat")
        self.log.pack(fill="both", expand=True, padx=4, pady=4)
        self.build_assets_tab()
        self.build_validate_tab()
        self.build_tools_tab(self.t_tools)
        self.build_buy_tab(self.t_buys)
        self.build_ee_tab(self.t_ee)
        self.build_more_tab(self.t_more)

        self.cv = tk.Canvas(body, bg=CANVAS_BG, highlightthickness=0)
        self.cv.pack(side="left", fill="both", expand=True, padx=6)
        self.cv.bind("<ButtonPress-1>", self.on_press)
        self.cv.bind("<B1-Motion>", self.on_motion)
        self.cv.bind("<ButtonRelease-1>", self.on_release)
        for b in ("2", "3"):
            self.cv.bind("<ButtonPress-%s>" % b, self.pan_start)
            self.cv.bind("<B%s-Motion>" % b, self.pan_move)
        self.cv.bind("<Double-Button-1>", self.on_double)        # 12-01 rename a room
        self.build_level_picker()                                 # 12-01 level picker on the canvas
        self.cv.bind("<MouseWheel>", self.on_wheel)
        self.cv.bind("<Motion>", self.on_hover)
        self.cv.bind("<Configure>", lambda e: self.redraw_soon())
        for b in ("2", "3"):
            self.cv.bind("<ButtonRelease-%s>" % b, lambda e: self.redraw_soon())
        self.root.bind("<Delete>", lambda e: None if self.typing(e) else self.delete_sel())
        self.bind_keys()
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.refresh_test_button()
        self.tips_missing = []
        apply_tips(self.root, self.tips_missing)    # 12-01 wave 2: a one-line tip on every button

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
            if not self.root.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            while True:
                fn, args = self.q.get_nowait()
                try:
                    fn(*args)
                except Exception as e:  # noqa: BLE001
                    self.logln("error: %s" % e)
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
    def tmod(name):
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
        self.run_fn("Wall Piece Check", lambda log: self.tmod("wall_piece_check").check(proj, log), done)

    def wall_check_before_build(self, proj):
        """non-blocking: the build goes on; warnings land in the Log and the Checks tab."""
        def work():
            try:
                r = self.tmod("wall_piece_check").check(proj, lambda *a: self.qlog("[wall check] " + " ".join(map(str, a))))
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
        self.run_fn("Look score", lambda log: self.tmod("lookalike").score(proj, log),
                    lambda r: self.set_status("Look score %s: %.1f / 100 (rooms lowest first in Log)" % (
                        r.get("map", "?"), float(r.get("score", 0) or 0))))

    def look_score_all(self):
        self.run_fn("Look score (all maps)", lambda log: self.tmod("lookalike").score_all(log=log),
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
        self.run_fn("3D side-by-side %s" % room, lambda log: self.tmod("lookalike").preview3d(proj, room, log), done)

    def nav_fit(self):
        proj = self.need_proj()
        if proj is None:
            return
        self.run_fn("Nav fit (dry run)", lambda log: self.tmod("nav_survey").fit(proj, log))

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
        self.run_fn("Auto zombie spawns", lambda log: self.tmod("spawn_placer").place(
            path, per_room=2, dry_run=False, log=log), done)

    def publish_scan(self):
        folder = filedialog.askdirectory(parent=self.root, title="Folder to scan before publishing")
        if not folder:
            return
        ps = self.tmod("publish_safety")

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
            tr = self.tmod("bo7_test_runner")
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
            return tr.run(plan, dry_run=not real, log=log, launch_authorized=real)

        def done(res):
            v = (res or {}).get("verdict", "?")
            self.set_status("Test in BO7 (%s): %s" % ("real" if real else "dry run", v))
            messagebox.showinfo(APP, "Test in BO7 %s: %s\n\nSteps and preflight in the Log tab.%s" % (
                "real run" if real else "DRY RUN", v,
                "" if real else "\nNothing was changed. Use 'Test in BO7: REAL run...' to start the game."))
        self.run_fn("Test in BO7 (%s)" % ("REAL run" if real else "dry run"), work, done)

    def pick_imported_map(self):
        try:
            self.tmod("map_pick").open_window(self.root)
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
        self.run_fn("Nav survey mod", lambda log: self.tmod("nav_survey").build_for_project(proj, log=log), done)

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
        self.msel, self.measure, self.pad_first = [], None, None      # 12-01 drawing tools
        self.fill_levels()
        if path and os.path.isfile(path):
            M.save_prefs(last=os.path.abspath(path))
        # A source-folder scan is map-specific; never carry it across projects into a handoff report.
        self.source_asset_index = {}
        self.source_asset_names = {}
        self.source_asset_root = ""
        self.port_bundle_path = ""
        self.root.title("%s - %s on %s" % (APP, proj["title"], proj.get("bo7_title", proj["bo7map"])))
        self.problems_all, self.problems_build, self.coop_rows, self._aa_key = [], [], [], None   # 12-01 h2
        if M.default_builder(proj) or proj.get("builder_defaulted"):          # 12-01 h2 (friction #10)
            self.root.after(300, lambda: self.set_status(
                "This project had no pack builder: it builds as an import pack now (map_import build_pack). Save "
                "keeps that."))
        imported = proj.get("builder") == "import_pack"
        standalone = M.is_standalone_project(proj)
        self.b_full_check.configure(state="disabled" if imported or standalone else "normal")
        self.full_check_note.configure(text=("Standalone project: BO3-source and BO7-host navmesh checks do not apply."
            if standalone else
            "Imported maps use the selected BO7 host map's navmesh. Use the regular Checks summary and in-game self-test; "
            "the exact BO3 navmesh check applies only to Harvest/BO3 projects."
            if imported else "This slower full check uses the exact BO3 navmesh for Harvest/BO3 projects."))
        self.fill_assets()
        self.show_props()
        self.refresh_test_button()
        self.w2_project_changed()         # 12-01 wave 2: live watcher off, EE steps of this map
        self.recheck(now=True)

    def save(self):
        if not self.proj:
            return False
        self.path = M.save_project(self.proj, self.path)
        M.save_prefs(last=os.path.abspath(self.path))
        self.dirty = False
        if self.lock_path != self.path:   # 12-01 final wire: first save of a new file / save elsewhere -> lock it
            self.take_lock()
        self.history_snapshot(self.path)  # 12-01 final wire: project_history snapshot on every save
        self.set_status("Saved %s" % self.path)
        return True

    def confirm_discard(self):
        if self.proj and self.ee_dirty:   # 12-01 wave 2: EE steps have their own file
            r = messagebox.askyesnocancel(APP, "Save the changed Easter egg steps first?")
            if r is None:
                return False
            if r and not self.ee_save():
                return False
            self.ee_dirty = False
        if self.proj and self.dirty:
            r = messagebox.askyesnocancel(APP, "Save your changes first?")
            if r is None:
                return False
            if r:
                self.save()
        return True

    def quit(self):
        if self.confirm_discard():
            self.live_stop()
            session = getattr(self, "project_share_session", None)
            if session:
                session.stop()
                self.project_share_session = None
            self.drop_lock()              # 12-01 final wire: release the edit lock
            self.root.destroy()

    def edit(self, note):
        """call BEFORE changing self.proj"""
        self._edit_rev += 1               # 12-01 stale rows: cached Validate rows are now older than the project
        self.problems_build = []          # 12-01 h2: the build preview rows are stale after any edit
        self.undo.append(copy.deepcopy(self.proj))
        del self.undo[:-60]
        self.redo = []
        self.dirty = True
        self.proj.setdefault("log", []).append("%s %s" % (M.now(), note))

    def _failed_res(self, err):
        """12-01 validate harden: run_checks failed. Keep the last good checks of THIS project (marked stale) or a
        'checks unavailable' res with free=None (canvas shows n/?, never every room red). Another project's
        checks are never reused (self.res is not reset when a different map is opened)."""
        if _VH is None:
            return {"lines": [("bad", "check failed: %s" % err)], "room_tiles": {}, "free": 0}
        same = getattr(self, "_res_key", None) == (self.path, (self.proj or {}).get("map"))
        return _VH.safe_res(self.res if same else None, err)

    def _stamp(self, rows):
        """stamp a cached Validate row set with the current edit revision (plain copies if validate_stale is missing)."""
        return VS.stamp_rows(rows, self._edit_rev) if VS is not None else list(rows or [])

    def _restore(self, proj, what):
        self.proj = proj
        self.dirty = True
        if self.sel and self.find(*self.sel) is None:
            self.sel = None
        self.msel = [s for s in self.msel if self.find(*s) is not None]
        self.fill_levels()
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
            self._res_key = (self.path, self.proj.get("map"))
        except Exception as e:  # noqa: BLE001
            self.res = self._failed_res(e)  # 12-01 validate harden: keep last good, never free=0
        if self.maybe_auto_anchor():      # 12-01 h2: blank map off the navmesh -> auto anchor (one undo step)
            try:
                self.res = M.run_checks(self.proj, self.plan, self.catfull)
                self._res_key = (self.path, self.proj.get("map"))
            except Exception as e:  # noqa: BLE001
                self.res = self._failed_res(e)  # 12-01 validate harden: keep last good, never free=0
        try:                              # 12-01 h2: one budget light per room (canvas, room panel, Validate)
            self.budget = M.room_budget(self.proj, self.res, self.mm)
        except Exception:  # noqa: BLE001
            self.budget = {}
        self.res["lines"] = M.sort_lines(self.res["lines"])
        self.checks.delete("1.0", "end")
        for lv, t in self.res["lines"]:
            self.checks.insert("end", {"ok": "OK  ", "warn": "!   ", "bad": "X   ", "info": "-   "}[lv] + t + "\n\n", lv)
        bad = sum(1 for lv, _t in self.res["lines"] if lv == "bad")
        warn = sum(1 for lv, _t in self.res["lines"] if lv == "warn")
        self.run_validate()
        self.fill_buys()
        self.set_status("%s | %d tiles | checks: %d problem(s), %d warning(s) | validate: %d%s" % (
            self.proj["title"], self.res.get("total_tiles", 0), bad, warn, len(self.problems),
            " | unsaved" if self.dirty else ""))
        self.update_steps()               # 12-01 h3 step bar
        self.redraw()

    def is_blank_map(self):
        P = self.proj or {}
        return bool((P.get("import") or {}).get("drawn")) or list(P.get("anchor_bo7") or [0, 0, 0]) == [0, 0, 0]

    def maybe_auto_anchor(self):
        """12-01 h2 (friction #2): on a new / blank map whose floor is under NAV_FIT_OK on the host navmesh, run
        auto_anchor by itself once per room layout, as one undo step with a clear status line"""
        P = self.proj
        if M.is_standalone_project(P):
            return False
        fs = (self.res or {}).get("fit")
        if not P or not fs or not P.get("rooms") or fs["total"] >= M.NAV_FIT_OK or not self.is_blank_map():
            return False
        key = (P.get("map"), tuple(sorted((r["id"], tuple(sorted(r["bounds"].items()))) for r in P["rooms"])),
               tuple(P.get("anchor_bo3") or ()))
        if key == getattr(self, "_aa_key", None):
            return False
        self._aa_key = key
        try:
            res = M.auto_anchor(P)
        except Exception as e:  # noqa: BLE001
            self.logln("auto anchor (automatic) failed: %s" % e)
            return False
        if not res or res["best_yaw0"]["score"]["total"] <= fs["total"] + 0.02:
            return False
        self.edit("auto anchor (automatic)")
        M.apply_auto_anchor(self.proj, res)
        msg = ("Only %.0f%% of the floor was on the %s navmesh, so Auto anchor moved the map to the best spot: now "
               "%.0f%% (BO7 %s). Ctrl+Z undoes it." % (100 * fs["total"], P.get("bo7_title") or P["bo7map"],
                                                       100 * res["best_yaw0"]["score"]["total"],
                                                       " ".join("%g" % v for v in self.proj["anchor_bo7"])))
        self.logln(msg)
        self._aa_msg = msg
        self.root.after(50, lambda: self.set_status(msg))
        return True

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

    def one_click(self):
        """12-22: the open map in Blackwing One-Click Map (tools/bw_one_click.pyw): ready copy, checks, Kronos package, install after a
        question, undo. That tool does the work; this button only saves the project and opens it there."""
        script = os.path.join(HERE, "bw_one_click.pyw")
        if not os.path.isfile(script):
            messagebox.showerror(APP, "Blackwing One-Click Map is missing:\n" + script)
            return
        if self.need_saved_path() is None:
            return
        want = os.path.join(M.MAPS_DIR, self.proj["map"] + ".json")
        if os.path.normcase(os.path.abspath(self.path)) != os.path.normcase(os.path.abspath(want)):
            messagebox.showinfo(APP, "One-Click Map reads the project from\n%s\n\nSave this project under that name first." % want)
            return
        try:
            subprocess.Popen(py_cmd() + [script, self.proj["map"]], cwd=HERE, creationflags=NOWIN, close_fds=True)
        except OSError as exc:
            messagebox.showerror(APP, "Could not open Blackwing One-Click Map.\n\n" + str(exc))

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

    def export_loader_handoff(self):
        """12-01 upgrade #4: one-click loader-ready handoff ZIP.

        3D export -> model convert -> bundle check -> a single private
        offline handoff ZIP (tools/loader_handoff.py). The ZIP is an
        offline intermediate for a future supported loader, NOT a BO7
        package or loadable mod: a failed bundle check means NO zip is
        written at all. Offline only; nothing is installed or loaded.
        """
        if not self.proj:
            return
        if not self.save():
            return
        script = os.path.join(HERE, "loader_handoff.py")
        if not os.path.isfile(script):
            messagebox.showerror(APP, "The loader handoff tool is missing:\n" + script)
            return
        default_name = "%s_loader_handoff.zip" % (self.proj.get("map") or "map")
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Save loader-ready handoff ZIP (offline intermediate, NOT a BO7 package)",
            initialfile=default_name, defaultextension=".zip",
            filetypes=[("Loader handoff ZIP", "*.zip"), ("All files", "*.*")])
        if not path:
            return
        if os.path.lexists(path):
            messagebox.showerror(APP, "Choose a new filename. The handoff tool never replaces existing files.")
            return

        def done(code, lines):
            text = "\n".join(lines) if lines else "(no output)"
            if code == 0:
                summary = next((ln for ln in reversed(lines)
                                if ln.startswith("loader_handoff: wrote ")), "")
                messagebox.showinfo(APP, "Loader-ready handoff ZIP saved:\n%s\n\n%s\n\nThis is a private offline intermediate, NOT a BO7 package or loadable mod. Kronos v1.42 cannot load new models." % (path, summary))
            elif code == 1:
                messagebox.showwarning(APP, "No handoff ZIP was created - the model bundle check failed.\n\n%s\n\nFix the bundle (3D export / Check 3D model bundle) and try again." % text[-2000:])
            else:
                messagebox.showerror(APP, "Could not build the loader handoff ZIP. See the Log tab.\n\n%s" % text[-2000:])
            self.nb.select(self.t_checks)

        self.run_cmd(py_cmd() + [script, "build", self.path, "--out", path],
                     "Loader-ready handoff ZIP", done)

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

    # ------------------------------------------------------------------ 12-01 3D health check (tools\\validate_3d.py)
    def refresh_3d_rows(self):
        """Run the 3D-export health check on demand and put its per-room
        rows into the Validate tab (cached in self.problems_3d). Offline
        only; a missing bw_models folder is a warn row, not an error."""
        if not self.proj:
            return
        if not self.save():
            return
        try:
            import validate_3d as V3
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Could not load validate_3d: %s" % e)
            return
        try:
            import visual_bundle as VB
            source = VB.source_mesh(self.proj, project_path=self.path)
            bundle_dir = VB.default_out(self.proj, source)
        except Exception as e:  # noqa: BLE001
            self.problems_3d = self._stamp([{"level": "warn", "kind": "3d bundle",
                                            "text": "Could not locate visual bundle output: %s" % e,
                                            "layer": None, "id": None}])
            self._3d_result = None
            self.run_validate()
            return
        bw_models_dir = os.path.join(bundle_dir, "bw_models")
        manifest_path = os.path.join(bundle_dir, "manifest.json")
        result = V3.check_3d(self.proj, bw_models_dir=bw_models_dir,
                             manifest_path=manifest_path if os.path.isfile(manifest_path) else None,
                             project_path=self.path, bundle_dir=bundle_dir)
        self._3d_result = result
        self.problems_3d = self._stamp(result["rows"])
        self.run_validate()
        self.set_status("3D bundle: %s" % result["summary"])

    def open_3d_in_viewer(self):
        """Open the selected 3D row's room (or the selected room) in the
        Model Viewer. Uses the REPO Model Viewer (tools\\model_viewer.pyw,
        commit 700d62e) when that is the file in tools/; validate_3d falls
        back to a local model_viewer.pyw if present. Which Viewer is
        canonical is still the owner's decision -- see validate_3d README."""
        room = None
        s = self.vt.selection()
        if s:
            p = self.problems[int(s[0])]
            if str(p.get("kind", "")).startswith("3d") and p.get("layer") == "rooms":
                room = p.get("id")
        if room is None:
            room = self.sel[1] if getattr(self, "sel", None) and self.sel[0] == "rooms" else None
        if room is None:
            messagebox.showinfo(APP, "Select a 3D row in Validate (or a room) first, then Open 3D in Viewer.")
            return
        try:
            import validate_3d as V3
            import visual_bundle as VB
            source = VB.source_mesh(self.proj, project_path=self.path)
            bundle_dir = VB.default_out(self.proj, source)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP, "Could not locate the 3D bundle: %s" % e)
            return
        ok, info = V3.open_in_viewer(os.path.join(bundle_dir, "bw_models"), room)
        if ok:
            self.set_status("Model Viewer started for room %s." % room)
        else:
            messagebox.showerror(APP, "Could not start the Model Viewer:\n%s" % info)

    # --------------------------------------------------- look-alike score + live wall results
    def refresh_look_walls_rows(self):
        if not self.proj:
            return
        try:
            rows = M.validate_lookalike_walls_rows(self.proj, project_path=self.path,
                                                   results_path=self._lw_results_path)
        except Exception as e:
            rows = [{"level": "warn", "kind": "live wall",
                     "text": "Look-alike / live-wall check failed: %s" % e, "layer": None, "id": None}]
        self.problems_lw = self._stamp(rows)
        self.run_validate()

    def load_live_results(self):
        if not self.proj:
            return
        p = filedialog.askopenfilename(parent=self.root, title="Live results: results.json from the in-game self-test",
                                       filetypes=[("JSON", "*.json"), ("All files", "*.*")])
        if not p:
            return
        self._lw_results_path = p
        self.refresh_look_walls_rows()
        self.set_status("Live results loaded: %s" % os.path.basename(p))

    def check_look_score_tab(self):
        proj = self.need_proj()
        if proj is None:
            return
        self.run_fn("Look score", lambda log: self.tmod("lookalike").score(proj, log),
                    lambda r: (self.set_status("Look score %s: %.1f / 100" % (
                        r.get("map", "?"), float(r.get("score", 0) or 0))),
                        self.refresh_look_walls_rows()))


    # --------------------------------------------------- 12-01 swap this prop (tools/swap_this_prop.py, Muse)
    def refresh_swap_rows(self):
        """Re-read the cached look score + swap cache into Validate (cached rows)."""
        if not self.proj:
            return
        try:
            rows = M.validate_swap_rows(self.proj, project_path=self.path)
        except Exception as e:  # noqa: BLE001
            rows = [{"level": "warn", "kind": "swap prop",
                     "text": "Swap-this-prop check failed: %s" % e, "layer": None, "id": None}]
        self.problems_sw = self._stamp(rows)
        self.run_validate()

    def compute_swap_rows_tab(self):
        """Fresh swap scoring (one lookalike.plan() + score1() over the BO7 pool; writes <map>_swap_props.json)."""
        proj = self.need_proj()
        if proj is None:
            return
        self.run_fn("Swap this prop", lambda log: self.tmod("swap_this_prop").compute_swaps(
            proj, project_path=self.path, log=log),
            lambda r: (self.set_status("Swap this prop: %s" % (str((r or {}).get("summary", ""))[:160])),
                       self.refresh_swap_rows()))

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

    def _fit_when_laid_out(self, e):
        if self._fit_later and e.width > 2:
            self._fit_later = False
            self.cv.after_idle(self.fit_view)

    def fit_view(self):
        if not self.proj:
            return
        if self.cv.winfo_width() < 2 and not getattr(self, "_fit_later", False):     # 12-22: the window has no size yet, the map came out tiny in a corner
            self._fit_later = True
            self.cv.bind("<Configure>", self._fit_when_laid_out, add="+")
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
        self._hover = (x, y)              # 12-01 quick place (P / Z / B) at the cursor
        rid = M.room_at(self.proj["rooms"], x, y)
        x7, y7, _z = M.to_bo7(self.proj, x, y)
        self.cv.delete("hud")
        self.cv.create_text(8, 8, anchor="nw", fill=DIM, font=("Consolas", 9), tags="hud",
                            text="BO3 %d %d  |  BO7 %d %d  |  %s%s" % (
                                x, y, x7, y7, rid or "outside rooms",
                                "  |  PASTE: click the spot for the room centre (Esc = cancel)" if self.paste_mode else
                                ("  |  CLICK the spot (Esc = cancel)" if self.click_mode else "")))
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
                bl = (getattr(self, "budget", None) or {}).get(r["id"])     # 12-01 h2: the one budget rule
                if bl:
                    col = {"red": BAD, "yellow": WARN}.get(bl["light"], "#64748b")
                    lim = bl["limit"]
                elif free is None:  # 12-01 validate harden: checks unavailable - unknown, never red
                    col = "#64748b"
                    lim = "?"
                else:
                    col = BAD if n > free else (WARN if n > 0.9 * free else "#64748b")
                    lim = free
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
                                   text="%s  %d/%s%s" % (r["name"] if self.scale > 0.15 else r["id"], n, lim, extra),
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
                marks.append(("buys", b) + self.buy_icon(b["kind"]))     # 12-01 wave 2: map_buyables.icons()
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
        if on.get("relic_spots"):         # 12-03: a ring in its colour + an arrow where it looks; the trial place = T
            for p in _RS.spots(P):
                if not vis_pt(p["pos"][0], p["pos"][1]):
                    continue
                sx, sy = self.w2s(p["pos"][0], p["pos"][1])
                s = sel == ("relic_spots", p["id"])
                tag, col = ("o", "relic_spots|" + p["id"]), _RS.colour(p)
                a = math.radians(float(p.get("yaw", 0) or 0))
                ex, ey = self.w2s(p["pos"][0] + 48 * math.cos(a), p["pos"][1] + 48 * math.sin(a))
                dl = math.hypot(ex - sx, ey - sy) or 1.0
                k = max(18.0, dl) / dl
                cv.create_line(sx, sy, sx + (ex - sx) * k, sy + (ey - sy) * k, fill=col, width=2, arrow="last", tags=tag)
                cv.create_oval(sx - 9, sy - 9, sx + 9, sy + 9, fill="#0b0f14", outline=ACCENT if s else col, width=4,
                               tags=tag)
                cv.create_text(sx, sy, text="T" if p.get("kind") == "arena" else "R", fill=col,
                               font=("Segoe UI", 8, "bold"), tags=tag)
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
        lines += self.draw_w2(cv, P, on, vis_pt)     # 12-01 wave 2: live results + EE steps
        self.draw_extras(cv)                         # 12-01 drawing tools: grid, levels, multi-select, handles, start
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
        if hasattr(self, "snap_on") and not self.snap_on.get():   # 12-01 G = snap off
            return v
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
        if self.click_mode:               # 12-01 wave 2: buyable / EE step placing
            self.handle_click(wx, wy)
            return
        if t in ("room", "door", "measure", "stairs"):     # 12-01 drawing tools
            self.draw_press(e, wx, wy, t)
            return
        if t == "wall":
            self.drag = ("wall", wx, wy)
            return
        if t == "add":
            self.add_at(wx, wy)
            return
        if t == "select":                 # 12-01: resize handles of the selected room, the START flag
            hd = self.hit_handle(e)
            if hd == "start":
                self.drag = ("start",)
                return
            if hd:
                self.drag = ("handle", self.sel[1], hd)
                return
        h = self.hit(e)
        if t == "delete":
            if h:
                self.sel = h
                self.msel = []
                self.delete_sel()
            return
        if e.state & 0x0001:              # 12-01 Shift+click: add to / remove from the selection
            if h:
                self.toggle_sel(h)
            return
        if not h:                         # 12-01 drag on empty map = box select
            self.drag = ("box", wx, wy, e.x, e.y)
            return
        cur = self.selection()
        if h in cur and (len(cur) > 1 or h[0] == "rooms"):
            exp = M.expand_selection(self.proj, cur)
            self.drag = ("gmove", wx, wy, M.selection_bbox(self.proj, exp), 0.0, 0.0)
            return
        self.msel = []
        self.sel = h
        self.show_props()
        self.redraw()
        if h[0] == "rooms":               # 12-01: rooms move too (with their contents)
            exp = M.expand_selection(self.proj, [h])
            self.drag = ("gmove", wx, wy, M.selection_bbox(self.proj, exp), 0.0, 0.0)
        else:
            self.drag = ("move", wx, wy, e.x, e.y, 0.0, 0.0)

    def on_motion(self, e):
        if not self.drag:
            return
        wx, wy = self.s2w(e.x, e.y)
        if self.drag[0] in ("room", "measure", "door", "door_resize", "box", "handle", "start", "gmove"):
            self.draw_motion(e)
            return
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
        if d[0] in ("room", "measure", "door", "door_resize", "box", "handle", "start", "gmove"):
            self.draw_release(e, d)       # 12-01 drawing tools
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
        elif k in BUY_ADD:              # 12-01 h2: one path - map_buyables.add_item (perk name = shop name)
            self.buy_add_at(BUY_ADD[k], x, y)
        elif k == "zombie spawn":
            place("zombie_spawns", {"id": M.new_id(P, "zs"), "pos": [x, y, fz], "room": rid, "kind": "riser_location"},
                  "add zombie spawn")
        elif k == "player spawn":
            place("player_spawns", {"id": M.new_id(P, "ps"), "pos": [x, y, fz + 28], "yaw": 90.0, "room": rid},
                  "add player spawn")
        elif k in _RS.ADD_KINDS:        # 12-03: portals go on the wall next to the click
            kind, band = _RS.ADD_KINDS[k]
            self.edit("add " + k)
            o = _RS.add(P, kind, x, y, band, self.cur_level(), self.grid_step())
            self.sel = ("relic_spots", o["id"])
            self.show_props()
            self.recheck()
        elif k == "prop":
            o = {"id": M.new_id(P, "prop"), "bo3_model": "", "bo7_model": "", "pos": [x, y, fz], "yaw": 0.0,
                 "scale": 1.0, "room": rid}
            Picker(self, "model", "Pick a BO7 model for the prop",
                   lambda n: (o.update(bo7_model=n), place("props", o, "add prop %s" % n)))

    def delete_sel(self):
        if self.msel or (self.sel and self.sel[0] == "rooms"):    # 12-01: many items / a room with its contents
            self.sel_delete_many()
            return
        if not self.sel:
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
        # 12-01 drawing tools
        for key, tool in (("n", "room"), ("d", "door"), ("t", "stairs"), ("m", "measure")):
            k("<KeyPress-%s>" % key, lambda t=tool: self.set_tool(t), plain=True)
        k("<KeyPress-p>", lambda: self.quick_spawn("player"), plain=True)
        k("<KeyPress-z>", lambda: self.quick_spawn("zombie"), plain=True)
        k("<KeyPress-b>", self.quick_buy, plain=True)
        k("<KeyPress-g>", self.toggle_snap, plain=True)
        k("<KeyPress-r>", lambda: self.sel_transform("rot90"), plain=True)
        k("<Control-r>", lambda: self.sel_transform("rot90"), plain=True)
        k("<KeyPress-h>", lambda: self.sel_transform("mirror_x"), plain=True)
        k("<KeyPress-v>", lambda: self.sel_transform("mirror_y"), plain=True)
        k("<Control-d>", self.sel_duplicate, plain=True)
        k("<Control-a>", self.select_all, plain=True)
        k("<Prior>", lambda: self.level_step(-1), plain=True)
        k("<Next>", lambda: self.level_step(1), plain=True)
        k("<Escape>", self.escape, plain=True)
        for key, (dx, dy) in (("Left", (-1, 0)), ("Right", (1, 0)), ("Up", (0, 1)), ("Down", (0, -1))):
            k("<%s>" % key, lambda d=(dx, dy): self.nudge(d[0], d[1], False), plain=True)
            k("<Shift-%s>" % key, lambda d=(dx, dy): self.nudge(d[0], d[1], True), plain=True)

    def set_tool(self, t):
        self.tool.set(t)
        self.pad_first = None
        self.set_status("Tool: %s - %s" % (t, DRAW_TOOL_TIPS.get(t, "")))
        if self.proj:
            self.redraw()

    def escape(self):
        if self.pad_first or self.measure:          # 12-01 drawing tools
            self.pad_first, self.measure = None, None
            self.cv.delete("tmp")
            self.redraw()
            self.set_status("Cancelled.")
            return
        if self.msel:
            self.set_selection([])
            return
        if self.click_mode:
            self.click_mode = None
            self.set_status("Map click cancelled.")
            return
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
        if self.proj and (self.msel or (self.sel and self.sel[0] == "rooms")):   # 12-01 many / a room + contents
            st = 1 if fine else (self.grid_step() or 1)
            self.sel_transform("move", dx * st, dy * st)
            return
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
        """F1: keys + the 'how to make a map ready' guide (12-01 wave 2 help window)"""
        self.help_window()

    # ------------------------------------------------------------------ 12-01 validate tab
    def build_validate_tab(self):
        f = self.t_valid
        row = ttk.Frame(f)
        row.pack(fill="x", padx=4, pady=4)
        # 12-01 h2 (friction #8): one button runs every check; Fix runs the matching helper in place (Undo)
        ttk.Button(row, text="Check ALL", style="Accent.TButton", command=self.check_all).pack(side="left")
        ttk.Button(row, text="Fix selected", command=self.fix_selected).pack(side="left", padx=4)
        self.fix_copy = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Fix = save as copy", variable=self.fix_copy).pack(side="left", padx=4)
        ttk.Label(row, text="Show").pack(side="left", padx=(8, 0))
        self.v_filter = tk.StringVar(value="all")
        self.v_combo = ttk.Combobox(row, textvariable=self.v_filter, state="readonly", width=14, values=["all"])
        self.v_combo.pack(side="left", padx=4)
        self.v_combo.bind("<<ComboboxSelected>>", lambda e: self.fill_problems())
        ttk.Button(row, text="Re-check", command=lambda: self.recheck(now=True)).pack(side="right")
        row2 = ttk.Frame(f)
        row2.pack(fill="x", padx=4)
        ttk.Button(row2, text="Fix links...", command=self.fix_links).pack(side="left")   # 12-01 r3
        ttk.Button(row2, text="Check 3D", command=self.refresh_3d_rows).pack(side="left", padx=4)  # 12-01 3D health check
        ttk.Button(row2, text="Open 3D in Viewer", command=self.open_3d_in_viewer).pack(side="left", padx=4)
        ttk.Button(row2, text="Check look score", command=self.check_look_score_tab).pack(side="left", padx=4)
        ttk.Button(row2, text="Load live results...", command=self.load_live_results).pack(side="left", padx=4)
        ttk.Button(row2, text="Look + live walls", command=self.refresh_look_walls_rows).pack(side="left", padx=4)
        ttk.Button(row2, text="Swap this prop", command=self.compute_swap_rows_tab).pack(side="left", padx=4)
        self.v_sum = ttk.Label(f, style="Dim.TLabel", wraplength=400, justify="left")
        self.v_sum.pack(fill="x", padx=6)
        self.vt = ttk.Treeview(f, columns=("lv", "kind", "text", "fix"), show="headings", height=22)
        for c, t, w in (("lv", "", 40), ("kind", "kind", 84), ("text", "problem (click = select)", 280),
                        ("fix", "Fix (click)", 110)):
            self.vt.heading(c, text=t)
            self.vt.column(c, width=w, stretch=(c == "text"))
        for lv, col in (("bad", BAD), ("warn", WARN), ("info", DIM), ("ok", GOOD)):
            self.vt.tag_configure(lv, foreground=col)
        self.vt.tag_configure("stale", foreground=DIM)  # 12-01 stale rows: grey/dim; text already carries the re-run note
        self.vt.pack(fill="both", expand=True, padx=4, pady=4)
        self.vt.bind("<<TreeviewSelect>>", lambda e: self.on_problem())
        self.vt.bind("<ButtonRelease-1>", self.on_problem_click)
        ttk.Label(f, style="Dim.TLabel", wraplength=400, justify="left", text=(
            "Problems first (X bad, ! warning), then notes and OK lines. Check ALL adds buyables, co-op spawns, wall "
            "pieces, look score and what the build would change on its own. A row with a Fix: click [Fix ...] (or "
            "select it + Fix selected) - the fix changes this map as ONE undo step (Ctrl+Z); tick 'save as copy' to "
            "write a copy instead. 3D rows come from Check 3D; look + live wall rows are cached until refreshed. "
            "Cached rows go grey with a re-run note after any edit until you refresh them.")).pack(
            fill="x", padx=6, pady=(0, 6))

    def run_validate(self):
        if not self.proj:
            self.problems = []
        else:
            try:
                self.problems = M.validate(self.proj, self.res or {}, self.mm)
            except Exception as e:  # noqa: BLE001
                self.problems = [{"level": "bad", "kind": "error", "text": "validation failed: %s" % e,
                                  "layer": None, "id": None}]
            for name, fn in (("buyables", lambda: M.buy_problems(self.proj, self.tmod("map_buyables").validate(self.proj))
                              if "buyables" in self.extra_checks else []),
                             ("EE steps", lambda: M.ee_problems(self.tmod("map_ee_steps").validate(
                                 self.proj, self.ee_steps)) if "ee" in self.extra_checks else []),
                             ("co-op", lambda: list(self.coop_rows) if "coop" in self.extra_checks else [])):
                try:                      # 12-01 wave 2 extra rows
                    self.problems += fn()
                except Exception as e:  # noqa: BLE001
                    self.problems.append({"level": "warn", "kind": "error", "text": "%s check failed: %s" % (name, e),
                                          "layer": None, "id": None})
        # 12-01 3D health check: cached rows only. The check itself reads the
        # lod bins and is too slow to run on every edit; refresh_3d_rows()
        # (button "Check 3D", or the end of a 3D export) fills this cache.
        # 12-01 stale rows (Muse, merged by Claude): cached sets are MARKED stale after an edit, not dropped - a
        # stale 3D row is still useful, just not current. Each set is stamped with the edit revision it was
        # computed at (_stamp); without validate_stale.py the old behaviour applies (rows shown unmarked).
        cached = [
            ("3D health", "Check 3D", getattr(self, "problems_3d", [])),
            ("look + live walls", "Look + live walls", getattr(self, "problems_lw", [])),
            ("swap this prop", "Swap this prop", getattr(self, "problems_sw", [])),   # 12-01 cached swap rows
            ("wall pieces + look score", "Check ALL", getattr(self, "problems_all", [])),  # 12-01 h2: Check ALL
            ("build preview", "Check ALL", getattr(self, "problems_build", [])),   # 12-01 h2: what the build changes
        ]
        if VS is None:
            for _name, _rerun, _rows in cached:
                self.problems += list(_rows)
        else:
            self.problems += VS.stale_summary(cached, self._edit_rev)
            for _name, rerun, _rows in cached:
                self.problems += VS.mark_stale(_rows, VS.computed_rev(_rows), self._edit_rev, rerun=rerun)
        self.problems.sort(key=lambda p: M.LEVEL_ORDER.get(p.get("level"), 4))   # problems above OK lines
        kinds = sorted({p["kind"] for p in self.problems})
        self.v_combo.configure(values=["all", "bad only", "fixable"] + kinds)
        if self.v_filter.get() not in ["all", "bad only", "fixable"] + kinds:
            self.v_filter.set("all")
        self.fill_problems()

    def fill_problems(self):
        self.vt.delete(*self.vt.get_children())
        flt = self.v_filter.get()
        shown = 0
        for i, p in enumerate(self.problems):
            if flt == "bad only" and p["level"] != "bad":
                continue
            if flt == "fixable" and not p.get("fix"):
                continue
            if flt not in ("all", "bad only", "fixable") and p["kind"] != flt:
                continue
            shown += 1
            if shown > 1500:
                break
            self.vt.insert("", "end", iid=str(i), values=(
                {"bad": "X", "warn": "!", "info": "-", "ok": "OK"}.get(p["level"], ""), p["kind"], p["text"],
                ("[Fix: %s]" % M.fix_label(p["fix"])) if p.get("fix") else ""),
                tags=(p["level"],) + (("stale",) if p.get("stale") else ()))
        nb = sum(1 for p in self.problems if p["level"] == "bad")
        nw = sum(1 for p in self.problems if p["level"] == "warn")
        nf = sum(1 for p in self.problems if p.get("fix") and p["level"] in ("bad", "warn"))
        self.v_sum.configure(text="%d bad, %d warning(s), %d with a Fix%s" % (
            nb, nw, nf, "" if shown <= 1500 else " (first 1500 shown; filter by kind)"))
        try:
            self.nb.tab(self.t_valid, text="Validate %d" % (nb + nw))
        except tk.TclError:
            pass

    def on_problem(self):
        s = self.vt.selection()
        if not s:
            return
        p = self.problems[int(s[0])]
        if p.get("layer") and p.get("id") is not None:
            self.focus_obj(p["layer"], p["id"])

    # ------------------------------------------------------------------ 12-01 h2: Check ALL + Fix
    def on_problem_click(self, e):
        if self.vt.identify_region(e.x, e.y) != "cell" or self.vt.identify_column(e.x) != "#4":
            return
        iid = self.vt.identify_row(e.y)
        if iid:
            self.do_fix(self.problems[int(iid)])

    def fix_selected(self):
        s = self.vt.selection()
        if not s:
            messagebox.showinfo(APP, "Select a row with a Fix first.")
            return
        p = self.problems[int(s[0])]
        if not p.get("fix"):
            messagebox.showinfo(APP, "This row has no automatic fix.")
            return
        self.do_fix(p)

    def do_fix(self, p, ask_copy=None):
        """run the row's helper (M.apply_fix) on a copy; swap it in as ONE undo step, or save it as a copy"""
        if not self.proj or not p.get("fix"):
            return None
        fix = p["fix"]
        as_copy = self.fix_copy.get() if ask_copy is None else ask_copy
        self.root.configure(cursor="watch")
        self.root.update_idletasks()
        try:
            P, note = M.apply_fix(self.proj, fix, log=self.logln)
        except (Exception, SystemExit) as e:  # noqa: BLE001
            self.logln(traceback.format_exc().rstrip())
            messagebox.showerror(APP, "Fix '%s' did not work:\n%s" % (M.fix_label(fix), e))
            return None
        finally:
            self.root.configure(cursor="")
        P.setdefault("log", []).append("%s fix %s: %s" % (M.now(), fix, note))
        if as_copy:
            dst = M.save_project(P, self._copy_path("_fix_" + fix))
            self.set_status("Fix %s written to a copy: %s" % (M.fix_label(fix), dst))
            self._offer_open(dst, note)
            return note
        self.edit("fix %s" % fix)
        self.proj = P
        self.problems_build = []          # the build preview is stale after a fix
        if self.sel and self.find(*self.sel) is None:
            self.sel = None
        self.msel = [x for x in self.msel if self.find(*x) is not None]
        self.fill_levels()
        self.show_props()
        self.recheck(now=True)
        self.set_status("Fixed (%s): %s - Ctrl+Z undoes it." % (M.fix_label(fix), note))
        self.logln("fix %s: %s" % (fix, note))
        return note

    def check_all(self):
        """every check at once: core validate (budget, navmesh, start, doors, routes) + buyables + co-op + EE + wall
        pieces + look score + what the build will change (friction #8)"""
        proj = self.need_proj()
        if proj is None:
            return
        P = copy.deepcopy(proj)
        self.extra_checks.update({"buyables", "coop"})
        if getattr(self, "ee_steps", None):           # a map with no EE steps yet is not a problem row
            self.extra_checks.add("ee")

        def work(log):
            out = {"coop": [], "all": [], "build": []}
            lv = {"error": "bad", "warn": "warn"}
            try:
                r = self.tmod("map_coop_check").check(P, log=log)
                out["coop"] = [{"level": lv.get(i.get("level"), "info"), "kind": "co-op",
                                "text": "%s (%s)" % (i.get("text"), i.get("code")), "layer": None, "id": None,
                                "fix": "coop" if i.get("level") in ("error", "warn") else None}
                               for i in r.get("issues", [])]
                if r.get("ok"):
                    out["coop"].append({"level": "ok", "kind": "co-op", "text": "co-op ready: %s" % r.get("summary"),
                                        "layer": None, "id": None})
            except (Exception, SystemExit) as e:  # noqa: BLE001
                out["coop"] = [{"level": "warn", "kind": "co-op", "text": "co-op check failed: %s" % e, "layer": None,
                                "id": None}]
            try:
                r = self.tmod("wall_piece_check").check(P, log)
                for w in r.get("warnings", []):
                    out["all"].append({"level": "warn", "kind": "wall pieces", "text": str(w), "layer": None, "id": None})
                if r.get("ok"):
                    out["all"].append({"level": "ok", "kind": "wall pieces", "text": "wall pieces: every class proven "
                                       "on %s" % P["bo7map"], "layer": None, "id": None})
            except (Exception, SystemExit) as e:  # noqa: BLE001
                out["all"].append({"level": "info", "kind": "wall pieces", "text": "wall piece check skipped: %s" % e,
                                   "layer": None, "id": None})
            try:
                r = self.tmod("lookalike").score(P, log, write=False)
                sc = float(r.get("score", 0) or 0)
                out["all"].append({"level": "ok" if sc >= 60 else ("warn" if sc >= 30 else "bad"), "kind": "look",
                                   "text": "look score %.1f / 100" % sc, "layer": None, "id": None})
                for rr in (r.get("rooms") or [])[:5]:
                    if float(rr.get("score", 100) or 0) < 40:
                        out["all"].append({"level": "info", "kind": "look", "layer": "rooms", "id": rr.get("room"),
                                           "text": "room %s look %.0f: %s" % (rr.get("room"), float(rr.get("score", 0)),
                                                                             rr.get("reason", ""))})
            except (Exception, SystemExit) as e:  # noqa: BLE001
                out["all"].append({"level": "info", "kind": "look", "text": "look score skipped: %s" % e, "layer": None,
                                   "id": None})
            try:
                out["build"] = M.build_preview(P)
            except Exception as e:  # noqa: BLE001
                out["build"] = [{"level": "info", "kind": "build", "text": "build preview failed: %s" % e,
                                 "layer": None, "id": None}]
            return out

        def done(r):
            self.coop_rows = r["coop"]
            self.problems_all = self._stamp(r["all"])
            self.problems_build = self._stamp(r["build"])
            self.recheck(now=True)
            self.v_filter.set("all")
            self.fill_problems()
            self.nb.select(self.t_valid)
            nb = sum(1 for p in self.problems if p["level"] == "bad")
            nw = sum(1 for p in self.problems if p["level"] == "warn")
            self.set_status("Check ALL: %d bad, %d warning(s), %d fixable - Validate tab." % (
                nb, nw, sum(1 for p in self.problems if p.get("fix") and p["level"] in ("bad", "warn"))))
        self.run_fn("Check ALL", work, done)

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

    def prepare_hybrid_surface_fixture(self):
        """Stage a bounded camo-on-stock-weapon visual fixture; never installs or claims BO3 geometry."""
        source = filedialog.askopenfilename(parent=self.root, title="Choose one original BO3 surface texture",
                                            initialdir=r"D:\zm_bo7_map_export\mustafar\models\textures",
                                            filetypes=(("Image files", "*.png *.tga *.tif *.tiff *.jpg *.jpeg *.bmp"),
                                                       ("All files", "*.*")))
        if not source:
            return
        suggestion = HS.suggest_camo(source)
        camo = simpledialog.askstring(APP, "Verified test camo name:",
                                      initialvalue=suggestion.get("camo") or "sat_camo_base_05_zm",
                                      parent=self.root)
        if camo is None:
            return
        carrier_help = "\n".join(
            "%s — %s%s" % (r["id"], r["label"], "" if r["buildable"] else " [planning-only / not buildable]")
            for r in HS.carrier_options())
        carrier_id = simpledialog.askstring(
            APP,
            "Enter an exact carrier profile ID.\nOnly ak27_baseline is live-verified; candidates create experimental packages.\n\n" + carrier_help,
            initialvalue=HS.DEFAULT_VERIFIED_CARRIER, parent=self.root)
        if carrier_id is None:
            return
        allow_experimental = carrier_id.strip().lower() not in ("ak27", "ak27_baseline", "sat_ar_kite_mp")
        texture_alignment = simpledialog.askstring(
            APP, "Texture image fit mode (this does not establish original BO3 UV alignment): crop, stretch, contain",
            initialvalue="crop", parent=self.root)
        if texture_alignment is None:
            return
        try:
            resolved = HS.resolve_carrier(carrier_id, allow_experimental=allow_experimental)
        except ValueError as exc:
            messagebox.showerror(APP, str(exc), parent=self.root)
            return
        surface_materials = None
        if messagebox.askyesno(APP, "Assign a separate original texture and camo profile to the floor?\n\n"
                               "Multiple wall/floor camo application is packaged but still requires live verification.",
                               parent=self.root):
            floor_source = filedialog.askopenfilename(
                parent=self.root, title="Choose original BO3 floor texture",
                initialdir=os.path.dirname(source),
                filetypes=(("Image files", "*.png *.tga *.tif *.tiff *.jpg *.jpeg *.bmp"), ("All files", "*.*")))
            if not floor_source:
                return
            floor_camo = simpledialog.askstring(
                APP, "Camo name used for this floor assignment (runtime use is experimental):",
                initialvalue="bw_floor_surface", parent=self.root)
            if not floor_camo:
                return
            surface_materials = {"floor": {"texture_path": floor_source, "camo_name": floor_camo}}
        slot_assignments = {}
        if messagebox.askyesno(APP, "Assign different images to individual camo base-color slots 0–6?\n\nDistinct slot rendering has not been verified. Slots you skip inherit the main texture.", parent=self.root):
            for slot in range(1, 7):
                if not messagebox.askyesno(APP, "Choose a separate image for base-color slot %d?" % slot, parent=self.root):
                    continue
                extra = filedialog.askopenfilename(parent=self.root, title="Choose image for camo slot %d" % slot,
                                                   filetypes=(("Image files", "*.png *.tga *.tif *.tiff *.jpg *.jpeg *.bmp"),
                                                              ("All files", "*.*")))
                if extra:
                    slot_assignments[slot] = extra
        parent = filedialog.askdirectory(parent=self.root, title="Choose a parent folder for the staged test package")
        if not parent:
            return
        map_key = str((self.proj or {}).get("map") or "mustafar").lower()
        safe_key = re.sub(r"[^a-z0-9_-]+", "_", map_key).strip("_") or "mustafar"
        output = os.path.join(parent, "Blackwing_HybridSurface_" + safe_key)
        try:
            report = HS.prepare_package(source, output, pack_name="bw_" + safe_key + "_hybrid",
                                       camo_name=camo, carrier_count=24, glow_pct=5,
                                       carrier_id=resolved["profile_id"], allow_experimental=allow_experimental,
                                       surface_slots=slot_assignments, surface_materials=surface_materials,
                                       texture_alignment=texture_alignment.strip().lower())
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror(APP, "Could not prepare the hybrid test package:\n%s" % exc, parent=self.root)
            return
        self.logln("hybrid texture fixture prepared: %s" % output)
        self.logln("source: %s (live Mustafar match=%s); carrier: %s (%s); 24 pieces maximum" % (
            os.path.basename(source), report["source"]["live_fixture_match"], resolved["display_name"],
            "live verified" if resolved["live_verified"] else "experimental"))
        self.logln("carrier dimensions: %s (%s); texture/UV alignment remains separately labeled in the package report" % (
            resolved["estimated_face_in"], resolved["dimension_status"]))
        self.logln("host collision/nav are experimental room workarounds; zombie movement/combat is still unverified")
        messagebox.showinfo(APP, "Package prepared at:\n%s\n\nCarrier: %s (%s).\nAll size and coverage values remain estimates. "
                            "This is stock BO7 geometry with an original texture; it is not original BO3 geometry or a normal world-material replacement. "
                            "It has not been installed or tested in-game." % (
                                output, resolved["display_name"], "live verified" if resolved["live_verified"] else "experimental"), parent=self.root)

    def prepare_kino_hybrid_package(self):
        """Build Antigravity's Kino hybrid package and stage selector metadata only."""
        parent = filedialog.askdirectory(parent=self.root, title="Choose a parent folder for the Kino hybrid package")
        if not parent:
            return
        base = os.path.join(parent, "Blackwing_Kino_Hybrid")
        output, suffix = base, 2
        while os.path.exists(output):
            output = "%s_%d" % (base, suffix)
            suffix += 1
        try:
            report = HS.prepare_kino_hybrid_package(output)
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror(APP, "Could not build the Kino hybrid package:\n%s" % exc, parent=self.root)
            return
        self.logln("Kino hybrid package staged: %s" % report["package_zip"])
        self.logln("Kino selector metadata is deduplicated in the Earth catalog; host=%s; native=%s; Play=%s" % (
            report["selector_entry"].get("hybrid_host_map"), report["native_bo7_certified"], report["play_enabled"]))
        messagebox.showinfo(APP, "Kino hybrid package prepared:\n%s\n\nThe detailed blueprint uses stock Ashes-hosted carriers. "
                            "The selector entry is staged, but in-game menu visibility, collision, navigation, GSC and Play are unverified. "
                            "Native BO7 certification remains disabled. No files were installed and BO7 was not launched." %
                            report["package_zip"], parent=self.root)

    def plan_hybrid_surface(self):
        """Use the integrated Antigravity packing planner; no runtime or dimensions are presumed."""
        choices = "auto (live-verified profiles only)\n" + "\n".join(
            "%s — %s%s" % (r["id"], r["label"], "" if r["buildable"] else " [planning-only / not buildable]")
            for r in HS.carrier_options())
        carrier_id = simpledialog.askstring(APP, "Carrier profile ID or auto:\n\n" + choices,
                                            initialvalue="auto", parent=self.root)
        if carrier_id is None:
            return
        experimental = carrier_id.strip().lower() != "auto" and carrier_id.strip().lower() not in (
            "ak27", "ak27_baseline", "sat_ar_kite_mp")
        parent = filedialog.askdirectory(parent=self.root, title="Choose a folder for a coverage report and preview")
        if not parent:
            return
        out = os.path.join(parent, "Blackwing_Carrier_Plan")
        if os.path.exists(out):
            messagebox.showerror(APP, "That report folder already exists; choose another folder to preserve it.", parent=self.root)
            return
        doorway = messagebox.askyesno(APP, "Plan a wall with a centered doorway cutout?", parent=self.root)
        try:
            if doorway:
                values = []
                for title, initial in (("Wall width (inches)", 200), ("Wall height (inches)", 96),
                                       ("Door opening width (inches)", 80), ("Door opening height (inches)", 80)):
                    value = simpledialog.askfloat(APP, title, initialvalue=initial, minvalue=1, parent=self.root)
                    if value is None:
                        return
                    values.append(value)
                plan = HS.plan_doorway(*values, carrier_id, allow_experimental=experimental)
            else:
                values = []
                for title, initial in (("Wall width (inches)", 100), ("Wall height (inches)", 65),
                                       ("Floor width (inches)", 100), ("Floor depth (inches)", 45)):
                    value = simpledialog.askfloat(APP, title, initialvalue=initial, minvalue=1, parent=self.root)
                    if value is None:
                        return
                    values.append(value)
                surfaces = [{"name": "wall", "width_in": values[0], "height_in": values[1]},
                            {"name": "floor", "width_in": values[2], "height_in": values[3]}]
                plan = HS.plan_surface_coverage(surfaces, carrier_id, include_experimental=experimental)
        except (TypeError, ValueError) as exc:
            messagebox.showerror(APP, str(exc), parent=self.root)
            return
        os.makedirs(out)
        if doorway:
            preview = HS.render_doorway_preview(plan, os.path.join(out, "doorway_coverage_preview.png"))
        else:
            preview = os.path.join(out, "surface_coverage_preview.png")
            pack = plan.get("plan")
            if not pack or not pack.get("surfaces"):
                messagebox.showinfo(APP, "No eligible carrier profile has measurable catalog dimensions.", parent=self.root)
                return
            HS.PACK.render_coverage_preview(pack, preview)
        plan["preview_file"] = os.path.basename(preview)
        plan["runtime_verified"] = False
        with open(os.path.join(out, "coverage_plan.json"), "w", encoding="utf-8") as fh:
            json.dump(plan, fh, indent=2)
        self.logln("carrier coverage preview: %s" % preview)
        self.logln("packing status: %s; count=%s / cap=%s; measurements are estimates" % (
            plan.get("status"), plan.get("estimated_minimum_objects", plan.get("estimated_count")), plan.get("safety_cap")))
        if not plan.get("fits_safety_cap", plan.get("status") == "estimated_fit"):
            messagebox.showwarning(APP, "The requested surface exceeds the 32-carrier safety cap for eligible profiles. "
                                "The preview is only an estimate; reduce the surface or wait for a live-verified carrier.", parent=self.root)
        else:
            messagebox.showinfo(APP, "Estimated carrier plan and preview saved to:\n%s\n\nNo runtime compatibility or physical dimensions were marked verified." % out,
                                parent=self.root)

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
            bl = (getattr(self, "budget", None) or {}).get(oid)          # 12-01 h2: budget traffic light + Split
            if bl:
                lr = ttk.Frame(f)
                lr.pack(fill="x", padx=8, pady=(0, 4))
                tk.Label(lr, text="  ", bg={"red": BAD, "yellow": WARN}.get(bl["light"], GOOD)).pack(side="left")
                ttk.Label(lr, text=" Budget %s: %s" % ({"red": "RED - too big", "yellow": "YELLOW - tight"}.get(
                    bl["light"], "GREEN - fits"), bl["why"]), wraplength=300, justify="left").pack(side="left")
                if bl["light"] == "red" and self.proj.get("builder") != "harvest_pack":
                    ttk.Button(f, text="Split (rooms over the budget)", style="Accent.TButton",
                               command=lambda: self.do_fix({"fix": "split"})).pack(anchor="w", padx=8, pady=(0, 4))
                elif bl["light"] == "yellow" and self.proj.get("builder") != "harvest_pack":   # 12-01 h3
                    ttk.Button(f, text="Tighten (drop props / split tight rooms)",
                               command=lambda: self.do_fix({"fix": "tighten"})).pack(anchor="w", padx=8, pady=(0, 4))
            # 12-01 h3 (friction #14): name, floor (level) and floor height are editable here; Apply moves the room's
            # walls and contents with a new height; stairs / pads of the room listed with Delete
            row("Name", "name", o.get("name", ""))
            row("Floor (level 0, 1, 2...)", "level", int(o.get("level", 0) or 0))
            row("Floor height z", "floor_z", o["bounds"].get("floor_z", 0.0))
            for lab, val in (("Zone", o["zone"]), ("Tiles", "%s of %s (room budget)" % (
                    n, bl["limit"] if bl else ((self.res or {}).get("free")
                        if (self.res or {}).get("free") is not None else "?"))),
                             ("Host navmesh", "%s on, %s off, %s not surveyed" % (nav.get("nav", "?"), nav.get("none", "?"),
                                                                                  nav.get("unknown", "?"))),
                             ("Size", "%s x %s at z %s" % (o["bounds"]["x1"] - o["bounds"]["x0"],
                                                           o["bounds"]["y1"] - o["bounds"]["y0"], o["bounds"]["floor_z"]))):
                row(lab, lab, val, ro=True)
            g.columnconfigure(1, weight=1)
            br = ttk.Frame(f)
            br.pack(fill="x", padx=8, pady=6)
            ttk.Button(br, text="Apply", style="Accent.TButton", command=self.apply_props).pack(side="left")
            ttk.Button(br, text="Stairs / pad from here (T)", command=lambda: self.set_tool("stairs")).pack(side="left", padx=6)
            ttk.Button(br, text="Delete", command=self.delete_sel).pack(side="left")
            pads = M.pads_of_room(self.proj, oid)
            if pads:
                pf = ttk.LabelFrame(f, text="Stairs / teleport pads of this room")
                pf.pack(fill="x", padx=8, pady=(0, 4))
                for pd in pads:
                    pr = ttk.Frame(pf)
                    pr.pack(fill="x", padx=4, pady=1)
                    ttk.Label(pr, text="%s: floor %s -> floor %s%s" % (pd["id"], pd.get("level_a", "?"), pd.get("level_b", "?"),
                                                                     (" (%s)" % pd["why"]) if pd.get("why") else "")).pack(side="left")
                    ttk.Button(pr, text="Delete pad", command=lambda i=pd["id"]: self.delete_pad(i)).pack(side="right")
            ttk.Label(f, style="Dim.TLabel", wraplength=390, justify="left", text=(
                "Rooms stream one at a time in BO7: each must fit the free entities alone. Drag the room to move it "
                "with its contents, drag the square handles to resize it, double-click its label to rename it, "
                "Delete removes it with its contents. Floor = which storey (the Level picker shows one at a time); a new "
                "floor height moves the room's walls, spawns and machines with it.")).pack(anchor="w", padx=8, pady=6)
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
            try:
                kinds = [v["kind"] for v in self.tmod("map_buyables").KINDS.values() if v["kind"]]
            except Exception:  # noqa: BLE001
                kinds = list(M.BUY_KINDS)
            ttk.Label(f, style="Dim.TLabel", wraplength=390, text="Kinds: " + ", ".join(kinds)).pack(anchor="w", padx=8)
        elif layer == "perks":
            row("Perk", "perk", o["perk"], ("perk", "Pick a perk"))
            row("Name (shop name; empty = from the perk)", "name", o.get("name", ""))
            row("x", "x", o["pos"][0])
            row("y", "y", o["pos"][1])
        elif layer in ("zombie_spawns", "player_spawns"):
            row("x", "x", o["pos"][0])
            row("y", "y", o["pos"][1])
            row("z", "z", o["pos"][2])
        elif layer == "relic_spots":
            portal = o.get("kind") != "arena"
            if portal:
                for lab, key, val, vals in (
                        ("Difficulty", "band", _RS.BAND_CHOICES[max(1, min(3, _RS.band_of(o))) - 1], _RS.BAND_CHOICES),
                        ("Opens only after", "after", o.get("after") or "nothing", _RS.AFTER_CHOICES)):
                    r = len(self.fields)
                    ttk.Label(g, text=lab).grid(row=r, column=0, sticky="w", pady=2)
                    v = tk.StringVar(value=val)
                    ttk.Combobox(g, textvariable=v, values=vals, state="readonly").grid(row=r, column=1, sticky="we", padx=4)
                    self.fields[key] = v
            row("x", "x", o["pos"][0])
            row("y", "y", o["pos"][1])
            row("Floor z", "z", o["pos"][2])
            row("Looks along (yaw)", "yaw", o.get("yaw", 0))
            row("Room", "room", o.get("room", ""), ro=True)
            ttk.Label(f, style="Dim.TLabel", wraplength=390, justify="left", text=(
                "A relic portal of this difficulty opens here when the relic's steps are done. Put it on a wall: the arrow "
                "must look into the room. Opens only after: power = the power is on, boss = the Easter egg boss is "
                "killed, quest = the Easter egg is finished. A thing this match does not have never blocks the portal."
                if portal else
                "The squad is moved here for the relic trial and back to the portal after it. Put it 450 or more away "
                "from the portals, in a room about 600 or more wide. The room may be closed. No trial place = the trial "
                "is at the portal.")).pack(anchor="w", padx=8, pady=4)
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

    def delete_pad(self, pid):
        """12-01 h3: remove one stairs / teleport pad (one undo step)"""
        if not self.proj:
            return
        self.edit("delete pad %s" % pid)
        self.proj["pads"] = [p for p in self.proj.get("pads", []) if p.get("id") != pid]
        self.show_props()
        self.recheck()
        self.set_status("Pad %s deleted. Ctrl+Z undoes it." % pid)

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
            if layer == "rooms":             # 12-01 h3 (friction #14)
                ch = M.set_room_floor(self.proj, oid, level=int(float(F["level"])), floor_z=float(F["floor_z"]),
                                      name=F["name"])
                if not ch:
                    self.undo.pop()
                    return
                self.fill_levels()
                self.set_status("Room %s: %s. Ctrl+Z undoes it." % (oid, ", ".join(ch)))
            elif layer == "walls":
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
                MB = self.tmod("map_buyables")      # 12-01 h2: every map_buyables kind (PaP, crafting table too)
                key = MB.KIND_OF.get(F["kind"].lower())
                if key is None:
                    raise ValueError("kind must be one of: " + ", ".join(
                        v["kind"] for v in MB.KINDS.values() if v["kind"]))
                o.update(kind=MB.KINDS[key]["kind"], what=F["what"], price=int(float(F["price"])))
                M.move_obj(self.proj, layer, o, float(F["x"]) - o["pos"][0], float(F["y"]) - o["pos"][1])
            elif layer == "perks":
                MB = self.tmod("map_buyables")      # 12-01 h2: a new perk id brings its shop name
                name = F["name"]
                if F["perk"] != o.get("perk") and name == o.get("name", ""):
                    name = MB.perk_display_name(F["perk"])
                o.update(perk=F["perk"], name=name or MB.perk_display_name(F["perk"]))
                M.move_obj(self.proj, layer, o, float(F["x"]) - o["pos"][0], float(F["y"]) - o["pos"][1])
            elif layer in ("zombie_spawns", "player_spawns"):
                o["pos"][2] = float(F["z"])
                M.move_obj(self.proj, layer, o, float(F["x"]) - o["pos"][0], float(F["y"]) - o["pos"][1])
            elif layer == "relic_spots":
                if "band" in F:
                    o.update(band=_RS.parse_band(F["band"]), after=_RS.parse_after(F["after"]))
                o["yaw"] = float(F["yaw"]) % 360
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
        # 12-01 h3 (friction #11): host picker - the BO7 map this one is built on, ranked by host_wizard.recommend
        names = dict(M.HOSTS_W2)
        hf = ttk.LabelFrame(w, text="BO7 map to build on (host)")
        hf.grid(row=len(rows) + 2, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 6))
        host_lab = lambda h, sc=None: "%s (%s)%s" % (names.get(h, h), h, (" - fit %.0f%%" % (100 * sc)) if sc is not None else "")
        hvals = ["auto (best fit)"] + [host_lab(h) for h, _t in M.HOSTS_W2]
        host_v = tk.StringVar(value=host_lab(P["bo7map"]))
        host_cb = ttk.Combobox(hf, textvariable=host_v, values=hvals, state="readonly", width=46)
        host_cb.pack(side="left", padx=4, pady=4)
        ranked = []

        def rank():
            def work(log):
                return self.rank_hosts(P, log)

            def got(r):
                ranked[:] = r
                if not w.winfo_exists():
                    return
                vals = ["auto (best fit: %s)" % names.get(r[0][0], r[0][0]) if r else "auto (best fit)"]
                vals += [host_lab(h, sc) + ("" if us else " (does not fit)") for h, _t, sc, us in r]
                vals += [host_lab(h) for h, _t in M.HOSTS_W2 if h not in {x[0] for x in r}]
                host_cb.configure(values=vals)
                cur = next((v for v in vals[1:] if "(%s)" % P["bo7map"] in v), None)
                if cur:
                    host_v.set(cur)
                self.set_status("Hosts ranked: %s" % ", ".join("%s %.0f%%" % (names.get(h, h), 100 * sc)
                                                               for h, _t, sc, _u in r[:5]))
                self.nb.select(self.t_props)
            self.run_fn("Rank hosts (host_wizard.recommend)", work, got)
        ttk.Button(hf, text="Rank hosts", command=rank).pack(side="left", padx=4)
        ttk.Label(hf, text="Changing the host moves the map onto that BO7 map's zombie walking area (auto anchor). "
                           "Ctrl+Z undoes it.", style="Dim.TLabel", wraplength=470, justify="left").pack(
            side="bottom", fill="x", padx=4, pady=(0, 4))

        def host_choice():
            v = host_v.get()
            if v.startswith("auto"):
                if not ranked:
                    try:
                        ranked[:] = self.rank_hosts(P)
                    except Exception as e:  # noqa: BLE001
                        messagebox.showerror(APP, "Ranking the hosts failed:\n%s" % e, parent=w)
                        return None
                ok_h = [h for h, _t, _s, us in ranked if us] or [h for h, _t, _s, _u in ranked]
                return ok_h[0] if ok_h else None
            return v[v.find("(") + 1:v.find(")")]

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
            h = host_choice()
            if h and h != P["bo7map"]:
                if P.get("builder") == "harvest_pack":
                    messagebox.showinfo(APP, "The Harvest pack stays on its host; host changes work on imported, "
                                             "drawn and template maps.", parent=w)
                else:
                    try:
                        fit = self.change_host(h, "Map settings")
                    except Exception as e:  # noqa: BLE001
                        messagebox.showerror(APP, "Host not changed: %s" % e, parent=w)
                        return
                    w.destroy()
                    self.set_status("Host is now %s: %.0f%% of the floor on its zombie walking area (auto anchor). "
                                    "Ctrl+Z undoes it." % (names.get(h, h), 100 * fit))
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
        self.settings_win = w
        w.host_v, w.host_cb, w.ok, w.rank = host_v, host_cb, ok, rank

    # ------------------------------------------------------------------ build / test
    def build_pack(self, confirm=True, after=None):
        if not self.proj:
            return
        if M.is_standalone_project(self.proj):
            if not self.save():
                return
            bpath, bsig = self.path, self.proj_sig()

            def standalone_done(code, lines):
                self.last_build = (bpath, bsig, code == 0)
                self.update_steps()
                self.refresh_test_button()
                out = M.standalone_output_dir(self.proj)
                msg = ("Standalone Godot project built with no BO7 host map. Open the output folder to run it in Godot 4:\n%s"
                       % os.path.join(out, "godot_project", "project.godot") if code == 0 else
                       "Standalone build failed. See the Log tab for the compiler report.")
                self.set_status(msg.replace("\n", " "))
                if confirm:
                    messagebox.showinfo(APP, msg)
                if after:
                    after(code == 0)

            self.run_cmd(py_cmd() + [os.path.join(HERE, "map_maker_core.py"), "build", self.path,
                                     "--target", "standalone"], "Build Standalone", standalone_done)
            return
        if getattr(self, "target", None) is not None and self.target.get() == "Standalone":
            messagebox.showerror(APP, "Create a Standalone project from File > New map first. Existing hybrid projects cannot be relabeled as no-host standalone maps.")
            return
        if after is None and getattr(self, "target", None) is not None and self.target.get() == "BO3":   # 12-01: BO3 output
            self.save()
            self.export_bo3(kind="prefab")
            return
        if after is None and getattr(self, "target", None) is not None and self.target.get() in ("WaW", "BO1"):  # 12-01 old CoD
            self.save()
            self.export_oldcod(self.target.get().lower())
            return
        if after is None and getattr(self, "target", None) is not None and self.target.get() in ("CoD4", "CoD2"):  # 12-01 MP
            self.save()
            self.export_iw_classic(self.target.get().lower())
            return
        if self.proj.get("builder") not in ("harvest_pack", "import_pack"):
            if not M.default_builder(self.proj):              # 12-01 h2 (friction #10): one-click fix
                if confirm and not messagebox.askyesno(APP, "This project has no pack builder. Build it as an import "
                                                            "pack (map_import build_pack)?"):
                    return
                self.edit("builder import_pack")
                self.proj["builder"] = "import_pack"
            self.dirty = True
        bad = [t for lv, t in (self.res or {}).get("lines", []) if lv == "bad"]
        if confirm and bad and not messagebox.askyesno(
                APP, "The checks found problems:\n\n- %s\n\nBuild anyway?" % "\n- ".join(bad[:6])):
            return
        # 12-01 h2 (friction #9): say what the build will change on its own BEFORE building
        try:
            pre = [p for p in M.build_preview(self.proj, slow=False) if p["level"] != "ok"]
        except Exception as e:  # noqa: BLE001
            pre = [{"level": "info", "kind": "build", "text": "build preview failed: %s" % e, "layer": None, "id": None}]
        self.problems_build = self._stamp(pre)
        self.run_validate()
        if confirm and pre and not messagebox.askyesno(APP, "The build changes these things on its own (your project "
                                                            "file keeps your version):\n\n- %s\n\nRows with a Fix in "
                                                            "the Validate tab do it in the map now instead. Build "
                                                            "anyway?" % "\n- ".join(p["text"] for p in pre[:10])):
            self.nb.select(self.t_valid)
            return
        self.save()
        self.wall_check_before_build(copy.deepcopy(self.proj))   # 12-01: warning only, never stops the build
        bpath, bsig = self.path, self.proj_sig()

        def done(code, lines):
            self.last_build = (bpath, bsig, code == 0)           # 12-01 h3 step bar: built for this version?
            self.update_steps()
            self.refresh_test_button()
            ch = M.build_changes(lines)
            self.build_changed = ch
            if ch:                         # 12-01 h2: what the build really did on its own (from its log)
                self.problems_build = self._stamp([{"level": "info", "kind": "build", "text": "build changed: " + t,
                                                   "layer": None, "id": None} for t in ch])
                self.run_validate()
            msg = ("Pack built and checked (compile, GetZero 0). Next: Test in BO7." if code == 0
                   else "Build FAILED - see the Log tab.")
            if ch:
                msg += "\n\nBuild changed these things:\n- " + "\n- ".join(ch[:12])
            if confirm:
                messagebox.showinfo(APP, msg)
            else:
                self.set_status(msg.replace("\n", " "))
            if after:
                after(code == 0)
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

    def open_lighting_editor(self):
        """Open the source-preserving BO3 lighting preview/editor for an intermediate map package."""
        package = filedialog.askopenfilename(parent=self.root, title="Choose a Blackwing BO3 intermediate map package",
            filetypes=[("Blackwing intermediate map", "*.bwmap.zip *.zip"), ("All files", "*.*")])
        if not package:
            return
        try:
            import map_lighting_editor
            map_lighting_editor.open_editor(self.root, package)
            self.set_status("Opened offline BO3 lighting preview. Original source values are read-only; overrides save to a sidecar.")
        except Exception as exc:
            messagebox.showerror(APP, "Could not open the lighting editor:\n%s" % exc, parent=self.root)

    def audit_bo3_script_calls(self):
        """Run the shared evidence-gated BO3 GSC call scanner; this does not translate or compile scripts."""
        source = filedialog.askopenfilename(parent=self.root, title="Choose a BO3 GSC source file",
                                            filetypes=[("GSC scripts", "*.gsc *.csc"), ("All files", "*.*")])
        if not source:
            return
        basename = os.path.splitext(os.path.basename(source))[0]
        output = filedialog.asksaveasfilename(parent=self.root, title="Save offline call-audit report",
                                              defaultextension=".json", initialfile=basename + "_call_audit.json",
                                              filetypes=[("JSON report", "*.json")])
        if not output:
            return
        if os.path.normcase(os.path.abspath(source)) == os.path.normcase(os.path.abspath(output)):
            messagebox.showerror(APP, "Choose a separate report path; the source script will not be overwritten.",
                                 parent=self.root)
            return
        try:
            from bo7_native import script_compat_layer as compat
            with open(source, "r", encoding="utf-8-sig", errors="replace") as stream:
                report = compat.analyze_external_calls(stream.read())
            report.update({"mode": "offline_external_call_audit_only", "source_file": os.path.basename(source),
                           "translation_applied": False, "bo7_runtime_verified": False})
            temp = output + ".tmp"
            try:
                with open(temp, "w", encoding="utf-8", newline="\n") as stream:
                    json.dump(report, stream, indent=2, ensure_ascii=False)
                    stream.write("\n")
                os.replace(temp, output)
            finally:
                if os.path.exists(temp):
                    os.remove(temp)
            count = len(report.get("calls", []))
            unverified = report.get("unverified_call_count", count)
            self.set_status("Offline script audit saved; %d external calls, %d without verified equivalents." %
                            (count, unverified))
            messagebox.showinfo(APP, "Offline call-audit report saved:\n%s\n\nExternal calls: %d\n"
                                     "Calls without verified equivalents: %d\n\nNo translation or in-game test was performed."
                                % (output, count, unverified), parent=self.root)
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror(APP, "Could not create the call-audit report:\n%s" % exc, parent=self.root)

    def audit_bo3_gameplay_modules(self):
        """Inventory reusable trap/round/boss/song/EE sources without claiming runtime translation."""
        source = filedialog.askopenfilename(parent=self.root, title="Choose a BO3 map GSC entrypoint",
                                            filetypes=[("GSC scripts", "*.gsc *.csc"), ("All files", "*.*")])
        if not source:
            return
        basename = os.path.splitext(os.path.basename(source))[0]
        output = filedialog.asksaveasfilename(parent=self.root, title="Save offline gameplay-module audit",
                                              defaultextension=".json", initialfile=basename + "_gameplay_audit.json",
                                              filetypes=[("JSON report", "*.json")])
        if not output:
            return
        if os.path.normcase(os.path.abspath(source)) == os.path.normcase(os.path.abspath(output)):
            messagebox.showerror(APP, "Choose a separate report path; the source script will not be overwritten.",
                                 parent=self.root)
            return
        try:
            from pathlib import Path
            from bo7_native.gameplay_function_audit import audit_single_source
            source_path = Path(source)
            report = audit_single_source(source_path, [source_path.parent])
            report.update({
                "mode": "offline_gameplay_module_inventory",
                "source_read_only": True,
                "bo7_runtime_verified": False,
            })
            temp = output + ".tmp"
            try:
                with open(temp, "w", encoding="utf-8", newline="\n") as stream:
                    json.dump(report, stream, indent=2, ensure_ascii=False)
                    stream.write("\n")
                os.replace(temp, output)
            finally:
                if os.path.exists(temp):
                    os.remove(temp)
            counts = report.get("status_counts", {})
            modules = report.get("reusable_gameplay_modules", [])
            missing_modules = sum(row.get("status") == "not_possible" for row in modules)
            self.set_status("Offline gameplay audit saved; %d functions, %d missing mappings." %
                            (report.get("function_count", 0), counts.get("missing", 0)))
            messagebox.showinfo(APP, "Offline gameplay-module audit saved:\n%s\n\nFunctions: %d\n"
                                     "Translated with evidence: %d\nMissing mappings: %d\n"
                                     "Category modules unavailable: %d\n\n"
                                     "Save the report in your Drive-synced folder to share it. This does not run or certify BO7."
                                % (output, report.get("function_count", 0), counts.get("translated", 0),
                                   counts.get("missing", 0), missing_modules), parent=self.root)
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror(APP, "Could not create the gameplay-module report:\n%s" % exc, parent=self.root)

    def copy_bo3_project_to_client(self):
        """Run the shared source-preserving import, batch compiler, and catalog registration flow."""
        source = filedialog.askdirectory(parent=self.root, title="Choose the editable BO3 project folder")
        if not source:
            return
        env_workspace = os.environ.get("BLACKWING_CLIENT_WORKSPACE", "").strip()
        default_workspace = env_workspace or os.path.normpath(os.path.join(HERE, "..", "..", "blackwing_client", "workspace"))
        if os.path.isdir(default_workspace) or not env_workspace:
            workspace = default_workspace
        else:
            workspace = ""
        if not workspace or not messagebox.askyesno(APP,
                "Copy the full BO3 project into this Blackwing Client workspace?\n\n%s\n\n"
                "Original BO3 files are read-only. Conversion is offline; Play stays unavailable until a native loader is verified."
                % default_workspace, parent=self.root):
            workspace = filedialog.askdirectory(parent=self.root, title="Choose the Blackwing Client workspace")
        if not workspace:
            return
        mods_root = os.path.join(os.environ.get("BLACKWING_KRONOS_ROOT", r"C:\BO7 Kronos\cod25\kronos"), "mods")
        if not os.path.isdir(mods_root):
            mods_root = r"C:\BO7 Kronos\cod25\kronos\mods"

        def work(log):
            from bo7_native.full_pipeline import run_project_pipeline
            project_name = os.path.basename(os.path.normpath(source)) or "Imported BO3 project"
            return run_project_pipeline(
                project_name, source, workspace, src_game="bo3", dst_game="bo7",
                mods_root=mods_root,
                progress=lambda i, n, name: log(f"[{i}/{n}] {name}"),
            )

        def done(result):
            copy_report = result.get("copy_paste_report", {})
            registration = result.get("selector_registration") or copy_report.get("selector_registration", {})
            prepared = int(result.get("prepared_offline", 0))
            failed = int(result.get("failed", 0))
            cancelled = bool(result.get("cancelled", False))
            report_path = result.get("report_path", "")
            state_path = result.get("client_state_path") or copy_report.get("client_state_path", "")
            details = (
                f"Prepared offline packages: {prepared}\nFailed maps: {failed}\n"
                f"Selector entry: {registration.get('name', 'BO3 project')}\n"
                f"Menu styles: {', '.join(registration.get('menu_styles', [])) or 'not specified'}\n"
                f"Artwork: {registration.get('artwork_source', 'not found')}\n"
                f"Client catalog: {state_path or 'not reported'}\n"
                f"Build report: {report_path or 'not reported'}\n\n"
                "Original BO3 files remain read-only. This prepares Blackwing packages and desktop catalog metadata; "
                "it does not install a game mod or prove BO7 runtime loading. Original Map Mode stays disabled, and "
                "BO7 was not launched."
            )
            if failed or cancelled:
                messagebox.showwarning(APP, "Import/build finished with issues.\n\n" + details, parent=self.root)
            else:
                messagebox.showinfo(APP, "Import, offline build, and catalog registration complete.\n\n" + details,
                                    parent=self.root)

        self.run_fn("Copy → Paste → Build → Register (offline)", work, done)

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
            # 12-01 3D health check: a good export is the baseline for the
            # stale check, and its per-room verdicts go straight into the
            # Validate tab. Guarded: an integration problem must never
            # break the export itself.
            if manifest_path and self.proj is export_project:
                try:
                    import validate_3d as _V3
                    _bw = os.path.join(os.path.dirname(manifest_path), "bw_models")
                    _V3.record_baseline(project_path, manifest_path, _bw)
                    _res = _V3.check_3d(self.proj, bw_models_dir=_bw, manifest_path=manifest_path,
                                        project_path=project_path, bundle_dir=os.path.dirname(manifest_path))
                    self._3d_result = _res
                    self.problems_3d = self._stamp(_res["rows"])
                    self.run_validate()
                except Exception:  # noqa: BLE001
                    pass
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
        ways = ("Keep hives, drill and Cryptid places as data", "Normal Zombies, without them")
        v.update(zm=tk.BooleanVar(value=False), way=tk.StringVar(value=ways[0]), list=tk.StringVar())
        zm = ttk.Frame(w)
        zm.grid(row=7, column=0, columnspan=4, sticky="w", padx=8, pady=3)
        ttk.Checkbutton(zm, text="Turn a Multiplayer / Extinction map into a Zombies map", variable=v["zm"]).grid(row=0, column=0, sticky="w")
        ttk.Label(zm, text="Ghosts Extinction maps:").grid(row=0, column=1, sticky="e", padx=(14, 4))
        ttk.Combobox(zm, textvariable=v["way"], values=ways, state="readonly", width=42).grid(row=0, column=2, sticky="w")
        ttk.Label(zm, text="Entity list, if it is not beside the export").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Entry(zm, textvariable=v["list"], width=54).grid(row=1, column=1, columnspan=2, sticky="w", padx=(14, 4))
        ttk.Button(zm, text="File...", command=lambda: v["list"].set(filedialog.askopenfilename(parent=w, filetypes=[
            ("Entity lists", "*.txt *.map_ents"), ("All files", "*.*")]) or v["list"].get())).grid(row=1, column=3)
        ttk.Label(w, style="Dim.TLabel", wraplength=700, justify="left", text=(
            "Only reads files a tool already wrote: no game is started or read here. Closed formats (FBX, USD, ...) go "
            "through Blender in the background. Then the normal Import dialog opens with units, up axis and markers "
            "filled in. A folder with Husky / Greyhound exports of Ghosts can be picked as a whole: with the Zombies "
            "box ticked every map in it is made.")).grid(row=8, column=0, columnspan=4, sticky="w", padx=8, pady=4)

        def go():
            p = v["path"].get().strip()
            if not p or not os.path.exists(p):
                messagebox.showinfo(APP, "Pick the exported file or folder first.", parent=w)
                return
            name = map_key(os.path.splitext(os.path.basename(p.rstrip("\\/")))[0])[4:] or "map"
            way = "preserve" if v["way"].get() == ways[0] else "zombies"
            if v["zm"].get() and os.path.isdir(p) and S.ghosts_folder(p)["maps"]:
                out = os.path.join(bw_paths.map_export(), "_sources", "ghosts")
                w.destroy()

                def made(code, _lines):
                    try:
                        with open(os.path.join(out, "ghosts_import.json"), encoding="utf-8") as fh:
                            rep = json.load(fh)
                    except (OSError, ValueError):
                        rep = {}
                    rows = ["%s: %s%s" % (m, q["result"], " (%s)" % (q.get("why") or ", ".join(q.get("failed") or [])) if q["result"] != "PASS" else "")
                            for m, q in sorted(rep.get("zombies", {}).items())]
                    if code not in (0, 3) or not rows:
                        messagebox.showerror(APP, "No Ghosts map could be made - see the Log tab.")
                        return
                    messagebox.showinfo(APP, "Ghosts maps, tested offline only:\n\n%s\n\nFolder: %s" % ("\n".join(rows), out))
                self.run_cmd(py_cmd_numpy() + [os.path.join(HERE, "import_sources.py"), "ghosts", p, "--out", out, "--extinction", way], "Ghosts maps to Zombies", made)
                return
            if v["zm"].get():
                name = os.path.splitext(os.path.basename(S.detect(p).get("main") or p))[0].lower()
            out = os.path.join(bw_paths.map_export(), "_sources", name)
            cmd = (py_cmd_numpy() if v["zm"].get() else py_cmd()) + [os.path.join(HERE, "import_sources.py"), "convert", p, "--source", key(), "--name", name,
                              "--out", out, "--units", v["units"].get()]
            if v["models"].get().strip():
                cmd += ["--models", v["models"].get().strip()]
            if v["sky"].get():
                cmd.append("--keep-sky")
            if not v["ents"].get():
                cmd.append("--no-markers")
            if not v["crop"].get():
                cmd.append("--no-crop")
            if v["zm"].get():
                cmd += ["--mode", "zm", "--extinction", way]
            if v["list"].get().strip():
                cmd += ["--entities", v["list"].get().strip()]
            w.destroy()

            def converted(code, lines):
                res = dict(ln.split("=", 1) for ln in lines if ln.startswith("RESULT_") and "=" in ln)
                if code != 0 or not res.get("RESULT_OBJ"):
                    messagebox.showerror(APP, "Reading the export failed - see the Log tab.\n\n%s" % next(
                        (ln for ln in reversed(lines) if ln.startswith("ERROR")), ""))
                    return
                if res.get("RESULT_TOUR") and res["RESULT_TOUR"] != "PASS":
                    if not messagebox.askyesno(APP, "The Zombies version did not pass its offline walk test. Import it anyway?\n\nReport: %s" % res.get("RESULT_REPORT", "")):
                        return
                self.import_map(res["RESULT_OBJ"], {"title": res.get("RESULT_NAME", name).replace("_", " "), "units": res.get("RESULT_UNITS", "in"),
                                                    "up": res.get("RESULT_UP", "z"), "markers": res.get("RESULT_MARKERS", ""),
                                                    "ground": res.get("RESULT_GROUND", "auto")})
            self.run_cmd(cmd, "Read game-tool export", converted)
        ttk.Button(w, text="Read source, then Import...", style="Go.TButton", command=go).grid(
            row=9, column=3, sticky="e", padx=8, pady=8)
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
        if self.proj and M.is_standalone_project(self.proj):
            self.b_test.configure(text="No BO7 host — standalone")
            return
        st = self.test_state_text()
        self.b_test.configure(text="BO7 switch: %s" % ("ON" if st == "ON" else "OFF"))

    def refresh_runtime_controls(self):
        standalone = bool(self.proj and M.is_standalone_project(self.proj))
        if hasattr(self, "build_button"):
            self.build_button.configure(text="Build Standalone" if standalone else "Build")
        if hasattr(self, "test_button"):
            self.test_button.configure(text="Open Standalone Build" if standalone else "Test in BO7",
                                       command=self.open_standalone_build_folder if standalone else self.test_in_bo7)
        if hasattr(self, "target"):
            if standalone and self.target.get() != "Standalone":
                self.target.set("Standalone")
            elif not standalone and self.target.get() == "Standalone":
                try:
                    self.target.set(self.tmod("game_targets").initial_target("map_maker"))
                except Exception:  # noqa: BLE001
                    self.target.set("BO7")

    def open_standalone_build_folder(self):
        if not self.proj or not M.is_standalone_project(self.proj):
            return
        project_file = os.path.join(M.standalone_output_dir(self.proj), "godot_project", "project.godot")
        if not os.path.isfile(project_file):
            messagebox.showinfo(APP, "Build this standalone project first. Build Standalone creates a Godot project with no BO7 host map.")
            return
        os.startfile(os.path.dirname(project_file))

    def toggle_test(self):
        if not self.proj:
            return
        if M.is_standalone_project(self.proj):
            messagebox.showinfo(APP, "Standalone maps do not use the BO7 host-map switch.")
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
    from shared_asset_review import attach
    attach(root, skeleton=False)
    root.mainloop()


if __name__ == "__main__":
    main()
