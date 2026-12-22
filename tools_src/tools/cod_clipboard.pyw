"""cod_clipboard.pyw - Blackwing Unified Cross-Game Copy & Paste GUI (all 9 CoD targets).

Copy maps, characters, weapons, models, textures, and maker assets from any supported CoD game
and paste them into any other supported CoD game with automatic compatibility checks and
dependency conversion. Never launches BO7 or any game.
Pages (12-22): Copy over (all of it in one press) | Clipboard (what you copied; check, paste, put into a game) |
All of BO3 (gun packs and whole maps, many at once) | My games (which of the 9 are on this PC).
"""
from __future__ import annotations
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py)
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
    import bw_ui
    if not bw_ui.install():                         # --classic / BW_UI=0: this window only exists in the new look
        __import__("os").environ.pop("BW_UI", None)
        bw_ui.install()

import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import bw_port_ui as P  # noqa: E402
from bw_port_ui import Page, field, words  # noqa: E402
import bw_ui as U  # noqa: E402
import cod_clipboard as CC  # noqa: E402
import cod_targets as CT  # noqa: E402

TITLE = "Blackwing Copy & Paste"
BULK_OUT = r"E:\zm_bo7_custom_ff"
SOURCES = list(CT.SUPPORTED_CODS) + ["own", "blender", "bo4", "cw", "vg", "mw2019", "mw2022", "mw2023", "bo6"]
TARGETS = list(CT.SUPPORTED_CODS) + ["godot4"]
FULL = {"bo3": "Black Ops III", "waw": "World at War", "bo1": "Black Ops", "cod4": "Call of Duty 4", "cod2": "Call of Duty 2",
        "bo2": "Black Ops II", "iw4x": "Modern Warfare 2 (2009)", "iw5": "Modern Warfare 3 (2011)", "bo7": "Black Ops 7",
        "bo4": "Black Ops 4", "cw": "Black Ops Cold War", "vg": "Vanguard", "mw2019": "Modern Warfare (2019)",
        "mw2022": "Modern Warfare II (2022)", "mw2023": "Modern Warfare III (2023)", "bo6": "Black Ops 6", "own": "My own files",
        "blender": "Blender", "godot4": "Our own game (Godot 4)"}
SHORT = {"bo3": "BO3", "waw": "WaW", "bo1": "BO1", "cod4": "CoD4", "cod2": "CoD2", "bo2": "BO2", "iw4x": "MW2", "iw5": "MW3", "bo7": "BO7",
         "bo4": "BO4", "cw": "Cold War", "vg": "Vanguard", "mw2019": "MW 2019", "mw2022": "MW II", "mw2023": "MW III", "bo6": "BO6",
         "own": "My own files", "blender": "Blender", "godot4": "Our own game"}
KIND = {k: k.replace("_", " ").capitalize() for k in CC.SUPPORTED_KINDS} | {
    "auto": "Look at the file", "ee": "Easter egg", "hud": "HUD", "fx_lighting": "FX and lighting", "door_debris": "Door or debris"}
BY_NAME = ("map", "character", "weapon", "model")


def selection_defaults(path: str, current_kind: str, current_name: str) -> tuple[str, str]:
    """Infer the map workflow and title when the user selects one Radiant map file."""
    chosen = Path(path)
    if chosen.suffix.casefold() != ".map":
        return current_kind, current_name
    name = current_name.strip()
    if not name or name.casefold() in {"blackwing_asset", "imported_map"}:
        name = chosen.stem
    return "map", name


class ClipboardApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(TITLE)
        self.geometry("1240x860")
        self.minsize(900, 600)
        self.L = U.look_of(self)
        self._events: queue.Queue[tuple] = queue.Queue()
        self._cancel_event: threading.Event | None = None
        self._close_when_done = False
        self._last_out = ""
        self.kind_var = tk.StringVar(value="character")
        self.src_var = tk.StringVar(value="bo3")
        self.dst_var = tk.StringVar(value="godot4")
        self.name_var = tk.StringVar(value="blackwing_asset")
        self.path_var = tk.StringVar()
        self.out_var = tk.StringVar()
        self._build_ui()
        self._refresh_compatibility()
        self.after(100, self._drain_events)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------ layout
    def _build_ui(self) -> None:
        self.kind_show, self.src_show, self.dst_show = (
            self._linked(self.kind_var, KIND), self._linked(self.src_var, FULL), self._linked(self.dst_var, FULL))
        self.pages: list[Page] = []
        self.shell = U.Shell(self, "Copy & Paste", [("copy", "Copy over", self._copy_page), ("clip", "Clipboard", self._clip_page),
                                                    ("bulk", "All of BO3", self._bulk_page), ("games", "My games", self._games_page)])
        for variable in (self.kind_var, self.src_var, self.dst_var, self.path_var, self.name_var):
            variable.trace_add("write", lambda *_args: self._refresh_compatibility())
        self.shell.on_show = lambda key: self._refresh_clipboard() if key == "clip" else None

    @staticmethod
    def _linked(var: tk.StringVar, names: dict) -> tk.StringVar:
        """a second variable with the words for people; both follow each other"""
        show, codes = tk.StringVar(value=names[var.get()]), {v: k for k, v in names.items()}

        def follow(a, b, table):
            new = table.get(a.get(), a.get())
            if new != b.get():
                b.set(new)
        var.trace_add("write", lambda *_a: follow(var, show, names))
        show.trace_add("write", lambda *_a: follow(show, var, codes))
        return show

    def _out_slot(self, parent, label, hint):
        return P.Slot(parent, label, self.out_var, hint, ("folder",), save="")

    def _copy_page(self, parent):
        self.p = p = Page(parent, "Copy & Paste", "Take a map, a gun, a character or a maker item from one Call of Duty and build it for another.")
        self.pages.append(p)
        self.steps = P.Steps(p.f, [("games", "1  Pick the games"), ("what", "2  Pick what to copy"), ("go", "3  Copy it over")])
        self.steps.pack(fill="x", pady=(0, 8))
        P.Route(p.f, [FULL[k] for k in SOURCES], self.src_show, [FULL[k] for k in TARGETS], self.dst_show, {FULL[k]: SHORT[k] for k in FULL}).pack(fill="x")
        row = tk.Frame(p.f, bg=U.BG)
        row.pack(fill="x", pady=(8, 10))
        self.light = tk.Label(row, bg=U.BG)
        self.light.pack(side="left", anchor="n", padx=(4, 8), pady=5)
        self.fit_head = tk.Label(row, bg=U.BG, fg=U.FG, font=self.L.font(11, semi=True))
        self.fit_head.pack(anchor="w")
        self.fit_note = words(row)
        self.fit_note.pack(fill="x")

        box = U.Panel(p.f, "What to copy")
        box.pack(fill="x", pady=(0, 8))
        f = tk.Frame(box.inside, bg=U.CARD)
        f.pack(fill="x")
        field(f, "Kind", lambda q: ttk.Combobox(q, textvariable=self.kind_show, values=[KIND[k] for k in CC.SUPPORTED_KINDS], width=12, state="readonly"), 0)

        def name(q):
            r = tk.Frame(q, bg=U.CARD)
            self.find_button = U.Button(r, text="Find in BO3", kind="neutral", command=self._find_bo3)
            self.find_button.pack(side="right", padx=(8, 0))
            e = ttk.Entry(r, textvariable=self.name_var)
            e.pack(side="left", fill="x", expand=True)
            return r
        field(f, "Name", name, 1, 0, 2)
        self.source = P.Slot(box.inside, "File or folder", self.path_var, "The original map, model or texture", (), bg=U.CARD)
        for text, command in (("File ...", self._browse), ("Map folder ...", self._browse_map_project), ("Asset folder ...", self._browse_asset_folder)):
            U.Button(self.source.row, text=text, kind="neutral", command=command).pack(side="left", padx=(6, 0))
        self.source.pack(fill="x")
        words(box.inside, "BO3 to BO7 also works without a file: type a BO3 name, or a part of it and press Find in BO3. For example zm_zod, "
                          "c_zom_der_zombie_body1 or wpn_t7_zmb_hd_thundergun_world.").pack(fill="x", pady=(8, 0))
        self._out_slot(p.f, "Package goes to", "The usual folder: %s" % CC.DEFAULT_PASTE_ROOT).pack(fill="x", pady=(0, 10))
        self.log = p.out = P.Out(p.f, "Report", "What was copied, converted and left out will stand here.", height=9)
        p.out.pack(fill="both", expand=True)
        self.quick_button = p.hero("Copy it over", "", self._quick_transfer, ("Cancel", "neutral", self._cancel_transfer),
                                   ("Open the folder", "soft", self._open_out), ("Only copy", "soft", self._do_copy))
        p.cancel = p.side[0]
        p.cancel.configure(state="disabled")
        p.busy += [p.side[2], self.find_button]
        return p

    def _clip_page(self, parent):
        self.c = p = Page(parent, "Clipboard", "Everything you copied, newest first. Pick a line and paste it into a game as often as you like.")
        self.pages.append(p)
        top = tk.Frame(p.f, bg=U.BG)
        top.pack(fill="x", pady=(0, 8))
        tk.Label(top, text="Paste into", bg=U.BG, fg=U.GOLD_SOFT, font=self.L.font(10)).pack(side="left", padx=(2, 8))
        ttk.Combobox(top, textvariable=self.dst_show, values=[FULL[k] for k in TARGETS], width=26, state="readonly").pack(side="left")
        U.Button(top, text="Clear the list", kind="danger", command=self._do_clear).pack(side="right")
        check = U.Button(top, text="Check if it fits", kind="soft", command=lambda: self._do_paste(check_only=True))
        check.pack(side="left", padx=(10, 0))
        box = tk.Frame(p.f, bg=U.FIELD, highlightthickness=1, highlightbackground=U.FIELD_LINE)
        box.pack(fill="both", expand=True, pady=(0, 10))
        self.tree = ttk.Treeview(box, columns=("name", "kind", "from", "copied", "id"), show="headings", height=6, selectmode="browse")
        for col, text, w in (("name", "Name", 260), ("kind", "Kind", 120), ("from", "From", 170), ("copied", "Copied", 150), ("id", "Number", 90)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=w, minwidth=80, anchor="w", stretch=col == "name")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.none = tk.Label(self.tree, text="Nothing copied yet. Use \"Only copy\" on the first page.", bg=U.FIELD, fg=U.DIM, font=self.L.font(10))
        self._out_slot(p.f, "Package goes to", "The usual folder: %s" % CC.DEFAULT_PASTE_ROOT).pack(fill="x", pady=(0, 10))
        p.out = P.Out(p.f, "Report", "The check and the result of a paste will stand here.", height=7)
        p.out.pack(fill="both", expand=True)
        p.hero("Paste and convert", "Builds an offline package. No line picked = the newest copy", lambda: self._do_paste(),
               ("Paste into the game folder", "danger", lambda: self._do_paste(install_live=True)), ("Cancel", "neutral", self._cancel_transfer),
               ("Open the folder", "soft", self._open_out))
        p.cancel = p.side[1]
        p.cancel.configure(state="disabled")
        p.busy += [check, p.side[0]]
        self._refresh_clipboard()
        return p

    def _bulk_page(self, parent):
        """12-04: many at once. Gun packs (bo3_weapon_pack.py) and whole maps (bo3_all_maps.py); what is finished is skipped, so it can be stopped any time"""
        import bo3_all_maps as A
        import bo3_weapon_pack as W
        self.b = p = Page(parent, "All of BO3", "Gun packs and whole maps out of your own Black Ops III, many at once. Built only, not installed.")
        self.pages.append(p)
        self.bulk_rows = [("guns", k, "Guns: " + k, "%d guns" % len(v)) for k, v in W.PACKS.items()] + [
            ("map", k, v, "Map " + k) for k, v in A.NAMES.items()]
        box = tk.Frame(p.f, bg=U.FIELD, highlightthickness=1, highlightbackground=U.FIELD_LINE)
        box.pack(fill="both", expand=True, pady=(0, 6))
        self.bulk = ttk.Treeview(box, columns=("name", "note"), show="headings", height=8, selectmode="extended")
        for col, text, w in (("name", "Pick with Ctrl or Shift", 330), ("note", "What it is", 200)):
            self.bulk.heading(col, text=text, anchor="w")
            self.bulk.column(col, width=w, anchor="w")
        for i, (_w, _k, shown, note) in enumerate(self.bulk_rows):
            self.bulk.insert("", "end", iid=str(i), values=(shown, note))
        sb = ttk.Scrollbar(box, orient="vertical", command=self.bulk.yview)
        self.bulk.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.bulk.pack(side="left", fill="both", expand=True)
        self.bulk.bind("<<TreeviewSelect>>", lambda _e: self._bulk_count())
        words(p.f, "Guns: original models with magazines and one script for all. Maps: the original look in pieces, hours of work and some GB for each. "
                   "These maps have no solid walls: for that use Map Maker, Look of this map. You can stop at any time, finished parts are kept.").pack(
            fill="x", pady=(0, 8))
        self._out_slot(p.f, "Packages go to", "The usual folder: " + BULK_OUT).pack(fill="x", pady=(0, 10))
        p.out = P.Out(p.f, "Report", "Every finished part will stand here.", height=6)
        p.out.pack(fill="both", expand=True)
        self.bulk_go = p.hero("Build the picked ones", "", lambda: self._bulk_start([self.bulk_rows[int(i)] for i in self.bulk.selection()]),
                              ("Cancel", "neutral", self._cancel_transfer), ("Open the folder", "soft", lambda: self._open_out(BULK_OUT)))
        p.cancel = p.side[0]
        p.cancel.configure(state="disabled")
        self._bulk_count()
        return p

    def _bulk_count(self) -> None:
        n = len(self.bulk.selection())
        self.bulk_go.set(sub="%d picked" % n if n else "Pick at least one line")

    def _games_page(self, parent):
        p = Page(parent, "My games", "The nine games this tool can build for, and which of them it found on this PC.")
        top = tk.Frame(p.f, bg=U.BG)
        top.pack(fill="x", pady=(0, 8))
        U.Button(top, text="Look again", kind="soft", command=self._refresh_games).pack(side="right")
        self.games_lbl = words(top, fg=U.FG, size=10)
        self.games_lbl.pack(side="left", fill="x", expand=True)
        self.games = tk.Frame(p.f, bg=U.BG)
        self.games.pack(fill="both", expand=True)
        self._refresh_games()
        return p

    def _refresh_games(self) -> None:
        infos = CT.detect_all_cods()
        self.games_lbl.configure(text="%d of %d found. The others still get packages, only \"Paste into the game folder\" needs the game." % (
            sum(bool(i.detected) for i in infos), len(infos)))
        for w in self.games.winfo_children():
            w.destroy()
        for c in (0, 1):
            self.games.grid_columnconfigure(c, weight=1, uniform="g")
        for n, i in enumerate(infos):
            c = tk.Canvas(self.games, height=74, width=10, bg=U.BG, highlightthickness=0, bd=0)
            c.grid(row=n // 2, column=n % 2, sticky="we", padx=(8 * (n % 2), 0), pady=(0, 8))
            c.bind("<Configure>", lambda e, i=i: self._draw_game(e.widget, i))

    def _draw_game(self, c, i) -> None:
        w, f, s = c.winfo_width(), self.L.font(11, semi=True), self.L.font(9)
        c.delete("all")
        c.create_image(0, 0, anchor="nw", image=self.L.box(w, 74, 14, U.CARD, U.CARD_LINE))
        c.create_image(24, 37, image=self.L.ball(11, U.GOOD if i.detected else U.FAINT))
        c.create_text(44, 18, anchor="w", text=U.fit(FULL.get(i.id, i.id), f, w - 60), fill="#ffffff", font=f)
        c.create_text(44, 38, anchor="w", text=U.fit(i.install_path or "Not found on this PC", s, w - 60), fill=U.FG if i.detected else U.DIM, font=s)
        c.create_text(44, 56, anchor="w", text=U.fit(i.mode, s, w - 60), fill=U.DIM, font=s)

    # ------------------------------------------------------------------ small helpers
    def _append_log(self, text: str, kind=None, page=None) -> None:
        (page or self.p).out.say(text, kind)

    def _busy(self) -> bool:
        return any(getattr(p, "_bw_job", False) for p in self.pages)

    def _start(self, page, what: str, work, done) -> bool:
        """one job at a time in the whole window; Cancel and the progress blade belong to it"""
        if self._busy():
            page.verdict.show("warn", "Please wait", "The last job is still running.")
            return False
        self._cancel_event = threading.Event()

        def after():
            page.cancel.configure(state="disabled")
            self._refresh_compatibility()
            self._refresh_clipboard()
            if self._close_when_done:
                self.after(50, self.destroy)
        page.job(what, work, done, after)
        page.cancel.configure(state="normal")
        self._running = page
        return True

    def _progress(self, done: int, total: int, label: str) -> None:
        self._events.put(("progress", done, total, str(label)))

    def _drain_events(self) -> None:
        try:
            while True:
                _tag, done, total, label = self._events.get_nowait()
                if self._busy():
                    self.shell.console.progress(min(done, max(1, total)) / max(1, total))
                    self.shell.console.say(f"{done} of {total}: {label}", "info")
        except queue.Empty:
            pass
        self.after(100, self._drain_events)

    def _open_out(self, other: str = "") -> None:
        d = next((x for x in (self._last_out, self.out_var.get().strip(), other or str(CC.DEFAULT_PASTE_ROOT)) if x and os.path.isdir(x)), "")
        if d:
            subprocess.Popen(["explorer", os.path.normpath(d)])
        else:
            {"clip": getattr(self, "c", None), "bulk": getattr(self, "b", None)}.get(self.shell.key, self.p).verdict.show(
                "warn", "Nothing built yet", "The folder of the packages does not exist.")

    def _tell(self, page, result: dict) -> None:
        """the result: the few lines that matter, then every detail"""
        out, details = page.out, result.get("details") or {}
        out.say("")
        for name, value in (("Output", result.get("out")), ("Status", result.get("conversion_status") or details.get("delivery")),
                            ("Problem", result.get("error")), ("Limits", details.get("limits") if isinstance(details.get("limits"), str) else None)):
            if value:
                out.say("%s: %s" % (name, value), "bad" if name == "Problem" else "head" if name == "Output" else "")
        for w in (result.get("compat") or {}).get("warnings") or []:
            out.say("Note: %s" % w, "warn")
        out.say("\nAll details:\n" + json.dumps(result, indent=2, default=str), "dim")
        self._last_out = str(result.get("out") or self._last_out)
        page.newest()

    # ------------------------------------------------------------------ choosing
    def _browse(self) -> None:
        p = filedialog.askopenfilename(title="Pick Asset / Map / Texture / Model File")
        if p:
            kind, name = selection_defaults(p, self.kind_var.get(), self.name_var.get())
            self.kind_var.set(kind)
            self.name_var.set(name)
            self.path_var.set(p)

    def _browse_map_project(self) -> None:
        p = filedialog.askdirectory(title="Choose a map project folder containing Radiant .map files")
        if p:
            self.kind_var.set("map")
            self.path_var.set(p)

    def _browse_asset_folder(self) -> None:
        p = filedialog.askdirectory(title="Choose an exported model or asset folder")
        if p:
            self.path_var.set(p)

    def _by_name(self) -> bool:
        """BO3 -> BO7 without a file: the tool gets the original out of the owner's BO3"""
        return (not self.path_var.get().strip() and self.src_var.get() == "bo3" and self.dst_var.get() == "bo7"
                and self.kind_var.get() in BY_NAME)

    def _missing(self) -> str:
        """why it cannot start yet, or nothing"""
        kind, path = self.kind_var.get(), self.path_var.get().strip()
        if not self.name_var.get().strip():
            return "Type a name for it."
        if kind in ("auto", "map", "model", "character", "weapon", "texture") and not path and not self._by_name():
            return "Pick the original file or folder."
        if path and not Path(path).exists():
            return "The picked file or folder is not there any more."
        return ""

    def _refresh_compatibility(self) -> None:
        if not hasattr(self, "quick_button") or self._busy():
            return
        missing = self._missing()
        self.steps.done("games")
        self.steps.done("what", not missing)
        self.steps.at("what" if missing else "go")
        self.quick_button.set(sub=missing or "Copies, converts and builds an offline package. Nothing goes into the game")
        kind, head, note = self._fit()
        self.light.configure(image=self.L.ball(11, P.COL[kind]))
        self.fit_head.configure(text=head)
        self.fit_note.configure(text=note)

    def _fit(self) -> tuple[str, str, str]:
        """does this kind go from this game to that one: (light, headline, words)"""
        kind, source, target = self.kind_var.get(), self.src_var.get(), self.dst_var.get().lower()
        way = "%s to %s: " % (SHORT.get(source, source), SHORT.get(target, target))
        if kind == "auto":
            source_path = self.path_var.get().strip()
            if not source_path:
                return "run", way + "pick a file first", "The tool looks at the file and finds out what it is. Works for maps, models and textures. For a map folder pick the kind Map."
            from bw_compat import detect_asset
            detected = detect_asset(source_path)
            resolved_kind = CC.AUTO_KIND_MAP.get(detected.get("kind"))
            if not resolved_kind:
                return "bad", way + "not possible yet", f"This is {detected.get('kind')} ({detected.get('format') or 'unknown format'}) and there is no direct way to copy it."
            kind = resolved_kind
        if target in ("godot4", "godot", "standalone"):
            if kind == "map":
                return "good", way + "works for one .map file", "Makes an editable project of its own. This does not load the map in BO7."
            return "bad", way + "maps only", "Our own game takes maps here. Use the tool made for this kind instead."
        try:
            report = CT.check_compatibility(kind, source, target)
        except (KeyError, ValueError) as exc:
            return "bad", way + "not possible", f"Unsupported selection: {exc}"
        warnings = report.get("warnings") or []
        verdict = report.get("verdict", "unverified")
        if target == "bo7" and kind == "map":
            note = ("Original BO3 look in pieces, no walls or floor to stand on yet." if source == "bo3" else
                    "Offline package only, whether BO7 can load the original world is not verified.")
        elif target == "bo7" and kind == "model":
            note = ("Original BO3 look as a BO7 zone. Needs Stock Mod Zones." if source == "bo3" else
                    "The original model is kept as it is. BO7 loading it is not verified.")
        elif warnings:
            note = warnings[0]
        else:
            note = "The files can be made. Whether the game loads them is not tested."
        light = "bad" if verdict == "unsupported" else "warn" if verdict != "supported" else "good"
        return light, way + {"supported": "works", "unsupported": "not possible"}.get(verdict, "works in part"), note

    # ------------------------------------------------------------------ Find in BO3
    def _find_bo3(self) -> None:
        kind, text = self.kind_var.get(), self.name_var.get().strip()
        if kind not in BY_NAME or len(text) < 3:
            self.p.verdict.show("warn", "Not yet", "Pick map, character, weapon or model as the kind and type at least 3 letters of the name.")
            return

        def work(_say):
            import bo3_fetch
            s = bo3_fetch.Source()
            try:
                return s.find(kind, text)
            finally:
                s.close()
        if self._start(self.p, "Looking in Black Ops III", work, self._show_found):
            self.p.verdict.show("run", "Looking in Black Ops III ...", "The first time can take some minutes.")
            self.p.cancel.configure(state="disabled")              # this one cannot be stopped half way

    def _show_found(self, names: list) -> None:
        if not names:
            self.p.verdict.show("warn", "Nothing with that name", "Try a shorter part of it.")
            return
        self.p.verdict.show("good", "%d names found in Black Ops III" % len(names), "")
        picked: list[str] = []

        def build(f) -> None:
            f = tk.Frame(f, bg=U.CARD)
            f.pack(fill="both", expand=True, pady=(10, 0))
            box = tk.Listbox(f, width=62, height=min(18, len(names)), bg=U.FIELD, fg=U.FG)
            sb = ttk.Scrollbar(f, orient="vertical", command=box.yview)
            box.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            box.pack(side="left", fill="both", expand=True)
            for n in names:
                box.insert("end", n)
            box.bind("<<ListboxSelect>>", lambda _e: picked.__setitem__(slice(None), [box.get(i) for i in box.curselection()]))
            box.bind("<Double-Button-1>", lambda _e: f.winfo_toplevel().event_generate("<Return>"))
            box.selection_set(0)
            picked.append(names[0])
            self.found_box = box
        if U.dialog(self, "Found in Black Ops III", "Which one?", (("ok", "Use this one", "primary"), ("no", "Cancel", "neutral")), cancel="no", build=build) == "ok" and picked:
            self.name_var.set(picked[0])
            self.path_var.set("")

    # ------------------------------------------------------------------ copy, paste
    def _do_copy(self) -> None:
        try:
            it = CC.copy_asset(self.kind_var.get(), self.src_var.get(), self.name_var.get(), path=self.path_var.get() or None,
                               meta={"fetch": True} if self._by_name() else None)
        except Exception as e:  # noqa: BLE001
            self.p.verdict.show("bad", "It was not copied", str(e))
            return
        self._append_log(f"COPIED [{it['id']}] {it['kind']} '{it['name']}' from {it['from'].upper()}", "good")
        self.p.verdict.show("good", "%s is on the clipboard" % it["name"], "Paste it from the Clipboard page, into any game.")
        self._refresh_clipboard()

    def _quick_transfer(self) -> None:
        missing = self._missing()
        if missing:
            self.p.verdict.show("warn", "Not yet", missing)
            return
        a = (self.kind_var.get().strip().lower(), self.src_var.get().strip(), self.dst_var.get().strip(), self.name_var.get().strip())
        path, meta, out = self.path_var.get().strip() or None, {"fetch": True} if self._by_name() else None, self.out_var.get().strip() or None

        def work(say):
            say("Started: %s (%s to %s)" % (a[3], SHORT.get(a[1], a[1]), SHORT.get(a[2], a[2])), "head")
            return CC.copy_and_paste_asset(*a, path=path, meta=meta, out_dir=out, progress=self._progress, cancel=self._cancel_event.is_set,
                                           log=lambda *m: say(" ".join(str(x) for x in m)))
        self._start(self.p, "Copying " + a[3], work, lambda r: self._finished(self.p, r))

    def _finished(self, page, result: dict) -> None:
        self._tell(page, result)
        if result.get("ok"):
            page.verdict.show("good", "The package is ready", "Only prepared on this PC. Whether the game can load it is not tested.")
        else:
            page.verdict.show("bad", "It did not get finished", result.get("error") or "The report says more.")
            self.shell.console.say("Not finished", "bad")

    def _refresh_clipboard(self) -> None:
        if not hasattr(self, "none"):
            return
        keep = self._selected_id()
        self.tree.delete(*self.tree.get_children())
        items = CC.list_clipboard().get("items") or []
        for it in items:
            self.tree.insert("", "end", iid=it["id"], values=(it["name"], KIND.get(it["kind"], it["kind"]), FULL.get(it["from"], it["from"].upper()),
                                                              it.get("copied_at", "").replace("T", "  "), it["id"]))
        if keep and self.tree.exists(keep):
            self.tree.selection_set(keep)
        if items:
            self.none.place_forget()
        else:
            self.none.place(relx=.5, rely=.55, anchor="center")

    def _selected_id(self) -> str | None:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def _do_paste(self, check_only: bool = False, install_live: bool = False) -> None:
        if not (CC.list_clipboard().get("items") or []):
            self.c.verdict.show("warn", "Not yet", "Nothing is copied. Use \"Only copy\" on the first page.")
            return
        dst, clip, out = self.dst_var.get(), self._selected_id(), self.out_var.get().strip() or None
        shown = FULL.get(dst, dst)
        if install_live and not messagebox.askyesno(TITLE, "Copy the converted files straight into the folder of %s?\nThey are not tested in the game. "
                                                    "Close the game first." % shown):
            return

        def work(say):
            # into the game goes all that lies in the package folder: that has to be the item's own one, never a folder the user picked
            return CC.paste_asset(dst, clip_id=clip, out_dir=None if check_only or install_live else out, check_only=check_only, install_live=install_live,
                                  log=lambda *m: say(" ".join(str(x) for x in m)), progress=self._progress, cancel=self._cancel_event.is_set)

        def done(r: dict) -> None:
            if r.get("ok") and check_only:
                self._tell(self.c, r)
                part = (r.get("compat") or {}).get("verdict", "supported") != "supported"
                self.c.verdict.show("warn" if part else "good", "%s: it fits%s" % (shown, " in part" if part else ""),
                                    "Checked by rules only. Nothing was written and nothing was tested in the game.")
                return
            self._finished(self.c, r)
            if r.get("ok") and install_live:
                inst = r.get("live_install") or {}
                if inst.get("installed"):
                    self.c.verdict.show("good", "Pasted into " + shown, (inst.get("note") or "") + " Not tested in the game.")
                else:
                    self.c.verdict.show("warn", "The package is ready, but it is NOT in the game", inst.get("note") or
                                        "This tool only builds this kind of package. Its folder is behind \"Open the folder\".")
                    self.shell.console.say("Not put into the game", "warn")
        self._start(self.c, "Checking" if check_only else "Pasting into " + shown, work, done)

    def _do_clear(self) -> None:
        if self._busy() or not messagebox.askyesno(TITLE, "Empty the clipboard list? The files and finished packages stay."):
            return
        CC.clear_clipboard()
        self._refresh_clipboard()
        self.c.verdict.show("good", "The list is empty", "Files and finished packages are still there.")

    def _cancel_transfer(self) -> None:
        if self._cancel_event and self._busy():
            self._cancel_event.set()
            self._running.verdict.show("warn", "Stopping ...", "The part that is being made is finished first.")

    # ------------------------------------------------------------------ All of BO3
    def _bulk_start(self, picked: list) -> None:
        if not picked:
            self.b.verdict.show("warn", "Not yet", "Pick at least one line of the list.")
            return
        out = self.out_var.get().strip() or BULK_OUT

        def work(tell):
            import bo3_all_maps as A
            import bo3_weapon_pack as W
            stop = self._cancel_event
            say = lambda *a: tell(" ".join(str(x) for x in a))  # noqa: E731
            bad, done, A.say = [], [], say
            for i, (what, key, shown, _note) in enumerate(picked):
                if stop.is_set():
                    break
                self._progress(i, len(picked), shown)
                try:
                    if what == "guns":
                        done.append(W.build(key, out, log=say))
                    elif A.export([key], out, 60):
                        bad.append(shown)
                    else:
                        while not stop.is_set() and A.build([key], out, 1, 60):      # one piece at a time, so Cancel works
                            pass
                        done.append(shown)
                except Exception as exc:  # noqa: BLE001
                    say(shown, "FAILED:", exc)
                    bad.append(shown)
            if any(x[0] == "guns" for x in picked) and done:
                say("script for all guns: %s (%d guns)" % W.script(out))
            return {"ok": not bad, "out": out, "error": "Did not work: " + ", ".join(bad) if bad else "",
                    "conversion_status": "stopped" if stop.is_set() else "built, not installed", "built": [str(x) for x in done]}

        def done(r: dict) -> None:
            self._finished(self.b, r)
            if r["ok"]:
                stopped = r["conversion_status"] == "stopped"
                self.b.verdict.show("warn" if stopped else "good", "Stopped" if stopped else "All %d are built" % len(picked),
                                    "Finished parts are kept, the next start goes on from there." if stopped else "Not installed and not tested in the game.")
        self._start(self.b, "Building %d from BO3" % len(picked), work, done)

    def _on_close(self) -> None:
        if self._busy():
            if messagebox.askyesno(TITLE, "Something is still running. Stop it and close the tool?"):
                self._close_when_done = True
                self._cancel_transfer()
            return
        self.destroy()


if __name__ == "__main__":
    ClipboardApp().mainloop()
