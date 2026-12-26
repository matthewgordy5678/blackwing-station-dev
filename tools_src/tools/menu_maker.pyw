"""Blackwing Menu Maker - design the in-game mod menu without code (12-01).
Double-click the desktop shortcut "Blackwing Menu Maker" (or: py -3.12 menu_maker.pyw).

Left: the tabs (order, name, hidden). Middle: the rows of the picked tab with their audit status (WORKS / BROKEN /
NEEDS MOD / UNKNOWN / INFO, from D:\\zm_bo7_staging\\menu_cleanup\\AUDIT.md); move them up / down or to another tab,
rename, change the one-line description, hide; add custom rows (a dvar to cycle or a command). Right: a mock of the
menu as it will look (F7 for BO7) with the colour theme.
Target BO7: Save & Build stages blackwing_menu_layout_post.lua + the patched blackwing_menu_post.lua in
D:\\zm_bo7_staging\\menu_maker (install = BO7 closed: py -3.12 tools\\menu_maker_core.py install).
Target BO3: LUI Lua + GSC in D:\\zm_bo7_staging\\bo3_export\\menu. Target WaW / BO1: menudef .menu files + GSC in
D:\\zm_bo7_staging\\waw_export\\menu and bo1_export\\menu (UNVERIFIED). All work is in menu_maker_core.py.
Needs Python 3.12 with lupa; started with another Python it starts itself again with py -3.12."""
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
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import lupa  # noqa: F401
except ImportError:
    if not os.environ.get("BW_MENUMAKER_RELAUNCH"):
        os.environ["BW_MENUMAKER_RELAUNCH"] = "1"
        subprocess.Popen(["pyw", "-3.12", os.path.abspath(__file__)], creationflags=0x08000000 if os.name == "nt" else 0)
        sys.exit(0)
    import tkinter as _tk
    from tkinter import messagebox as _mb
    _r = _tk.Tk()
    _r.withdraw()
    _mb.showerror("Blackwing Menu Maker", "This needs Python 3.12 with lupa (py -3.12 -m pip install lupa).")
    sys.exit(1)

import tkinter as tk  # noqa: E402
from tkinter import colorchooser, messagebox, simpledialog, ttk  # noqa: E402

if HERE not in sys.path:
    sys.path.insert(0, HERE)
import menu_maker_core as C  # noqa: E402
import bw_put_in_game  # noqa: E402

APP = "Blackwing Menu Maker"
BG = "#1b1f27"
PANEL = "#242a35"
FG = "#e8edf5"
DIM = "#9aa5b8"
ACCENT = "#38bdf8"
STATUS_COL = {"works": "#4ade80", "broken": "#f87171", "needs_mod": "#fb923c", "unknown": "#fbbf24",
              "info": "#9aa5b8", "custom": "#38bdf8"}
KINDS = ("toggle", "cycle", "pick", "button", "info")


class App:
    def __init__(self, root):
        self.root = root
        root.title(APP)
        root.geometry("1560x900")
        root.minsize(1200, 700)
        root.configure(bg=BG)
        self.q = queue.Queue()
        self.busy = False
        self.dirty = False
        self._mute = False
        self.style()
        try:
            self.src = C.read_menu_source()
        except OSError as e:
            self.src = None
            messagebox.showwarning(APP, "Could not read the BO7 menu file:\n%s\n\nBO7 rows cannot be checked." % e)
        self.audit = C.parse_audit()
        saved = os.path.isfile(C.LAYOUT_JSON)
        self.layout = C.load_layout(src=self.src) if (saved or self.src) else C.normalize({"tabs": []})
        self.tab_i = 0
        self.row_i = None
        self.build_ui()
        self.fill_tabs()
        self.show_tab(0)
        self.log("Layout: %s" % (C.LAYOUT_JSON if saved else "the built-in F7 menu (nothing saved yet)"))
        self.log("Audit: %s (%d rows)" % (C.AUDIT_MD, len(self.audit)) if self.audit else "Audit file not found: statuses show UNKNOWN")
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(150, self.pump)

    # ------------------------------------------------------------------ look
    def style(self):
        s = ttk.Style(self.root)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10), bordercolor="#3a4252")
        s.configure("TFrame", background=BG)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Dim.TLabel", foreground=DIM)
        s.configure("H.TLabel", font=("Segoe UI Semibold", 11))
        s.configure("TButton", background=PANEL, foreground=FG, padding=(8, 3))
        s.map("TButton", background=[("active", "#323a49")])
        s.configure("Go.TButton", background="#0e7490", foreground="white")
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=24)
        s.configure("Treeview.Heading", background="#2d3442", foreground=FG)
        s.map("Treeview", background=[("selected", "#0e7490")])
        s.configure("TLabelframe", background=BG, foreground=FG)
        s.configure("TLabelframe.Label", background=BG, foreground=DIM)

    def build_ui(self):
        bar = ttk.Frame(self.root)
        bar.pack(fill="x", padx=10, pady=(8, 4))
        ttk.Label(bar, text="Target:").pack(side="left")
        try:                    # 12-01 claude-cod-coverage: the Studio's game tab preselects the Target
            import game_targets as _GT
            _t0 = _GT.initial_target("menu_maker")
        except Exception:  # noqa: BLE001
            _t0 = "BO7"
        self.target = tk.StringVar(value=_t0 if _t0 in C.TARGETS else "BO7")
        cb = ttk.Combobox(bar, textvariable=self.target, values=C.TARGETS, state="readonly", width=5)
        cb.pack(side="left", padx=(4, 12))
        cb.bind("<<ComboboxSelected>>", lambda e: (self.render(), self.log("Target %s: %s" % (self.target.get(), self.target_note()))))
        ttk.Button(bar, text="World Selector", command=lambda: __import__("world_selector").open_selector(self.root)).pack(side="left", padx=2)
        ttk.Button(bar, text="1. Check", command=self.on_check).pack(side="left", padx=2)
        ttk.Button(bar, text="2. Save & Build", style="Go.TButton", command=self.on_build).pack(side="left", padx=2)
        ttk.Button(bar, text="3. Put it in the game", command=self.put_in_game).pack(side="left", padx=2)
        ttk.Button(bar, text="Save layout", command=self.on_save).pack(side="left", padx=(12, 2))
        ttk.Button(bar, text="Check game folders", command=lambda: __import__("kronos_folder_check").open_check(self.root, "images")).pack(side="left", padx=2)
        ttk.Button(bar, text="Reset to built-in menu", command=self.on_reset).pack(side="left", padx=2)
        self.show_hidden = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Preview hidden rows too (bw_menu_show_all 1)", variable=self.show_hidden,
                        command=self.render).pack(side="left", padx=12)
        self.dirty_lbl = ttk.Label(bar, text="", style="Dim.TLabel")
        self.dirty_lbl.pack(side="right")

        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True, padx=10)
        # ---- tabs
        left = ttk.Frame(body, width=230)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="TABS", style="H.TLabel").pack(anchor="w")
        self.tab_list = tk.Listbox(left, bg=PANEL, fg=FG, selectbackground="#0e7490", highlightthickness=0, bd=0,
                                   font=("Segoe UI", 11), height=12, exportselection=False, activestyle="none")
        self.tab_list.pack(fill="x", pady=4)
        self.tab_list.bind("<<ListboxSelect>>", self.on_tab_pick)
        r1 = ttk.Frame(left)
        r1.pack(fill="x")
        ttk.Button(r1, text="Up", width=6, command=lambda: self.move_tab(-1)).pack(side="left")
        ttk.Button(r1, text="Down", width=6, command=lambda: self.move_tab(1)).pack(side="left", padx=2)
        ttk.Button(r1, text="+ Tab", width=6, command=self.add_tab).pack(side="left")
        ttk.Button(r1, text="Remove", width=7, command=self.remove_tab).pack(side="left", padx=2)
        ttk.Label(left, text="Tab name").pack(anchor="w", pady=(10, 0))
        self.tab_title = tk.StringVar()
        self.tab_title.trace_add("write", lambda *a: self.edit_tab())
        ttk.Entry(left, textvariable=self.tab_title).pack(fill="x")
        self.tab_hidden = tk.BooleanVar()
        ttk.Checkbutton(left, text="Hide this tab", variable=self.tab_hidden, command=self.edit_tab).pack(anchor="w", pady=4)
        self.tab_info = ttk.Label(left, text="", style="Dim.TLabel", wraplength=220, justify="left")
        self.tab_info.pack(anchor="w", pady=4)
        legend = ttk.Frame(left)
        legend.pack(anchor="w", pady=(16, 0))
        ttk.Label(legend, text="Row status (from the audit)", style="Dim.TLabel").pack(anchor="w")
        for code in C.STATUS_CODES:
            tk.Label(legend, text="  " + C.STATUS_WORDS[code], bg=BG, fg=STATUS_COL[code],
                     font=("Segoe UI Semibold", 9)).pack(anchor="w")

        # ---- rows
        mid = ttk.Frame(body)
        mid.pack(side="left", fill="both", expand=True, padx=10)
        self.rows_title = ttk.Label(mid, text="ROWS", style="H.TLabel")
        self.rows_title.pack(anchor="w")
        cols = ("label", "status", "shown", "kind")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="browse", height=16)
        for c, w, t in (("label", 230, "Row"), ("status", 100, "Status"), ("shown", 90, "Shown"), ("kind", 70, "Kind")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w", stretch=(c == "label"))
        for code, col in STATUS_COL.items():
            self.tree.tag_configure(code, foreground=col)
        self.tree.tag_configure("hidden", foreground="#5b6577")
        self.tree.pack(fill="both", expand=True, pady=4)
        self.tree.bind("<<TreeviewSelect>>", self.on_row_pick)
        r2 = ttk.Frame(mid)
        r2.pack(fill="x")
        ttk.Button(r2, text="Up", width=5, command=lambda: self.move_row(-1)).pack(side="left")
        ttk.Button(r2, text="Down", width=6, command=lambda: self.move_row(1)).pack(side="left", padx=2)
        ttk.Label(r2, text="  Move to tab").pack(side="left")
        self.move_to = tk.StringVar()
        self.move_cb = ttk.Combobox(r2, textvariable=self.move_to, state="readonly", width=16)
        self.move_cb.pack(side="left", padx=4)
        ttk.Button(r2, text="Move", command=self.move_row_tab).pack(side="left")
        ttk.Button(r2, text="+ Custom row", command=self.add_row).pack(side="left", padx=(16, 2))
        ttk.Button(r2, text="Remove custom row", command=self.remove_row).pack(side="left")

        ed = ttk.LabelFrame(mid, text=" Row ")
        ed.pack(fill="x", pady=6)
        ed.columnconfigure(1, weight=1)
        self.f = {}
        for i, (k, t) in enumerate((("label", "Label"), ("desc", "Description (one line)"))):
            ttk.Label(ed, text=t).grid(row=i, column=0, sticky="w", padx=6, pady=2)
            v = tk.StringVar()
            v.trace_add("write", lambda *a: self.edit_row())
            ttk.Entry(ed, textvariable=v).grid(row=i, column=1, columnspan=3, sticky="ew", padx=6, pady=2)
            self.f[k] = v
        self.f_hidden = tk.BooleanVar()
        ttk.Checkbutton(ed, text="Hidden (bw_menu_show_all 1 still shows it in BO7)", variable=self.f_hidden,
                        command=self.edit_row).grid(row=2, column=1, sticky="w", padx=6)
        ttk.Label(ed, text="Kind").grid(row=3, column=0, sticky="w", padx=6)
        self.f_kind = tk.StringVar()
        self.kind_cb = ttk.Combobox(ed, textvariable=self.f_kind, values=KINDS, state="readonly", width=10)
        self.kind_cb.grid(row=3, column=1, sticky="w", padx=6, pady=2)
        self.kind_cb.bind("<<ComboboxSelected>>", lambda e: self.edit_row())
        act = ttk.LabelFrame(ed, text=" What it does (custom rows; BO3 / WaW / BO1 use it for every row) ")
        act.grid(row=4, column=0, columnspan=4, sticky="ew", padx=6, pady=4)
        act.columnconfigure(1, weight=1)
        act.columnconfigure(3, weight=1)
        self.ex = {}
        for i, (k, t) in enumerate((("dvar", "Dvar to cycle"), ("cmd", "or Command"), ("values", "Values (comma)"),
                                    ("labels", "Labels (comma)"), ("info", "or Show dvar (info)"))):
            ttk.Label(act, text=t).grid(row=i // 2, column=(i % 2) * 2, sticky="w", padx=6, pady=2)
            v = tk.StringVar()
            v.trace_add("write", lambda *a: self.edit_row())
            e = ttk.Entry(act, textvariable=v)
            e.grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="ew", padx=6, pady=2)
            self.ex[k] = (v, e)
        self.status_lbl = tk.Label(ed, text="", bg=BG, fg=DIM, wraplength=620, justify="left", font=("Segoe UI", 9))
        self.status_lbl.grid(row=5, column=0, columnspan=4, sticky="w", padx=6, pady=(2, 6))

        # ---- preview + theme
        right = ttk.Frame(body)
        right.pack(side="left", fill="y")
        self.prev_title = ttk.Label(right, text="PREVIEW", style="H.TLabel")
        self.prev_title.pack(anchor="w")
        self.canvas = tk.Canvas(right, width=600, height=440, bg="#000000", highlightthickness=0)
        self.canvas.pack(pady=4)
        self.canvas.bind("<Button-1>", self.on_canvas_click)
        th = ttk.LabelFrame(right, text=" Colours (BO7 F7 + WaW / BO1 menus) ")
        th.pack(fill="x", pady=4)
        self.swatches = {}
        for i, k in enumerate(C.THEME_DEFAULT):
            b = tk.Button(th, text=C.THEME_NAMES[k], relief="flat", font=("Segoe UI", 8), width=24,
                          command=lambda key=k: self.pick_colour(key))
            b.grid(row=i // 2, column=i % 2, padx=4, pady=2, sticky="ew")
            self.swatches[k] = b
        # 12-01 BO7 LOOK: whole-theme presets (colours + style: BO7 underline tabs / Classic filled tabs)
        pr = ttk.Frame(th)
        pr.grid(row=(len(C.THEME_DEFAULT) + 1) // 2, column=0, columnspan=2, sticky="ew", padx=4, pady=4)
        ttk.Label(pr, text="Preset:").pack(side="left")
        for name in C.THEME_PRESETS:
            ttk.Button(pr, text=name, command=lambda n=name: self.apply_preset(n)).pack(side="left", padx=3)
        self.preset_lbl = ttk.Label(pr, text="")
        self.preset_lbl.pack(side="left", padx=6)

        logf = ttk.Frame(self.root)
        logf.pack(fill="x", padx=10, pady=(0, 8))
        self.logbox = tk.Text(logf, height=8, bg="#11151c", fg=FG, bd=0, font=("Consolas", 9), wrap="word")
        self.logbox.pack(fill="x")
        for tag, col in (("OK", "#4ade80"), ("ERR", "#f87171"), ("WARN", "#fbbf24"), ("NOTE", ACCENT)):
            self.logbox.tag_configure(tag, foreground=col)

    # ------------------------------------------------------------------ helpers
    def log(self, msg, tag=None):
        self.logbox.insert("end", msg + "\n", tag or ())
        self.logbox.see("end")

    def mark(self, dirty=True):
        self.dirty = dirty
        self.dirty_lbl.configure(text="unsaved changes" if dirty else "")

    def target_note(self):
        return {"BO7": "F7 menu (Kronos): every row, the character grid and the perk shop; colours apply.",
                "BO3": "Esc-menu rows (host), first row cycles tabs; rows that need Phantom Menu and the grids are left out.",
                "WaW": "menudef menus, one per tab (16 rows); UNVERIFIED (game not installed).",
                "BO1": "menudef menus, one per tab (16 rows); UNVERIFIED (game not installed).",
                "BO2": "GSC HUD menu for Plutonium T6 (script-only); UNVERIFIED.",
                "MW2": "GSC HUD menu for IW4x (MP); UNVERIFIED.", "MW3": "GSC HUD menu for Plutonium IW5 (MP); UNVERIFIED.",
                "CoD4": "MP script menus (menudef, ui_mp); UNVERIFIED (game not installed).",
                "CoD2": "MP script menus (menudef, ui_mp); UNVERIFIED (game not installed)."}.get(self.target.get(), "")

    def tab(self):
        tabs = self.layout["tabs"]
        return tabs[self.tab_i] if 0 <= self.tab_i < len(tabs) else None

    def row(self):
        t = self.tab()
        if t is None or self.row_i is None or not (0 <= self.row_i < len(t["rows"])):
            return None
        return t["rows"][self.row_i]

    # ------------------------------------------------------------------ tabs
    def fill_tabs(self):
        self.tab_list.delete(0, "end")
        for t in self.layout["tabs"]:
            extra = " (hidden)" if t["hidden"] else ""
            extra += {"hero": "  [grid]", "perks": "  [shop]"}.get(t["special"], "")
            self.tab_list.insert("end", t["title"] + extra)
        if self.layout["tabs"]:
            self.tab_list.selection_clear(0, "end")
            self.tab_list.selection_set(min(self.tab_i, len(self.layout["tabs"]) - 1))
        self.move_cb.configure(values=[t["title"] for t in self.layout["tabs"]])

    def on_tab_pick(self, _e=None):
        sel = self.tab_list.curselection()
        if sel:
            self.show_tab(sel[0])

    def show_tab(self, i):
        self.tab_i = i
        t = self.tab()
        self._mute = True
        self.tab_title.set(t["title"] if t else "")
        self.tab_hidden.set(bool(t and t["hidden"]))
        self._mute = False
        if t:
            info = {"hero": "Character grid: its rows are the heroes (BO7 only; title / order / hidden can change).",
                    "perks": "Perk shop: one row per perk, built in game (BO7 only; title / order / hidden can change)."}
            self.tab_info.configure(text=info.get(t["special"], "id: %s" % t["id"]))
        self.row_i = None
        self.fill_rows()
        self.render()

    def edit_tab(self):
        if self._mute or not self.tab():
            return
        t = self.tab()
        t["title"] = self.tab_title.get().upper()[:24] or t["id"].upper()
        t["hidden"] = bool(self.tab_hidden.get())
        i = self.tab_i
        self.tab_list.delete(i)
        self.tab_list.insert(i, t["title"] + (" (hidden)" if t["hidden"] else "") +
                             {"hero": "  [grid]", "perks": "  [shop]"}.get(t["special"], ""))
        self.tab_list.selection_set(i)
        self.move_cb.configure(values=[x["title"] for x in self.layout["tabs"]])
        self.mark()
        self.render()

    def move_tab(self, d):
        tabs = self.layout["tabs"]
        j = self.tab_i + d
        if 0 <= j < len(tabs):
            tabs[self.tab_i], tabs[j] = tabs[j], tabs[self.tab_i]
            self.tab_i = j
            self.fill_tabs()
            self.mark()
            self.render()

    def add_tab(self):
        name = simpledialog.askstring(APP, "Name of the new tab:", parent=self.root)
        if not name:
            return
        ids = {t["id"] for t in self.layout["tabs"]}
        base = C._slug(name)[:16] or "tab"
        tid, n = base, 2
        while tid in ids:
            tid, n = "%s%d" % (base, n), n + 1
        self.layout["tabs"].append({"id": tid, "title": name.upper()[:24], "hidden": False, "special": "", "rows": []})
        self.tab_i = len(self.layout["tabs"]) - 1
        self.fill_tabs()
        self.show_tab(self.tab_i)
        self.mark()
        self.log("New tab %s: move rows here or add custom rows. BO7 shows 6 tabs at most." % name.upper())

    def remove_tab(self):
        t = self.tab()
        if not t:
            return
        builtin = {x["id"] for x in C.default_layout(self.src)["tabs"]} if self.src else set()
        if t["id"] in builtin:
            messagebox.showinfo(APP, "Built-in tabs cannot be removed: tick 'Hide this tab' instead.")
            return
        if t["rows"] and any(not r["custom"] for r in t["rows"]):
            messagebox.showinfo(APP, "Move the built-in rows of this tab to another tab first.")
            return
        del self.layout["tabs"][self.tab_i]
        self.tab_i = max(0, self.tab_i - 1)
        self.fill_tabs()
        self.show_tab(self.tab_i)
        self.mark()

    # ------------------------------------------------------------------ rows
    def fill_rows(self):
        self.tree.delete(*self.tree.get_children())
        t = self.tab()
        if not t:
            return
        self.rows_title.configure(text="ROWS of %s (%d)" % (t["title"], len(t["rows"])))
        for i, r in enumerate(t["rows"]):
            code, _txt = C.row_status(r, self.audit)
            if r["hidden"]:
                shown = "hidden"
            elif r.get("needs") == "phantom":
                shown = "w/ Phantom"
            else:
                shown = "yes"
            self.tree.insert("", "end", iid=str(i), values=(r["label"], C.STATUS_WORDS[code], shown, r["kind"]),
                             tags=("hidden",) if r["hidden"] else (code,))
        if self.row_i is not None and self.row_i < len(t["rows"]):
            self.tree.selection_set(str(self.row_i))
            self.tree.see(str(self.row_i))
        else:
            self.load_row_editor()

    def on_row_pick(self, _e=None):
        sel = self.tree.selection()
        self.row_i = int(sel[0]) if sel else None
        self.load_row_editor()
        self.render()

    def load_row_editor(self):
        r = self.row()
        self._mute = True
        self.f["label"].set(r["label"] if r else "")
        self.f["desc"].set(r["desc"] if r else "")
        self.f_hidden.set(bool(r and r["hidden"]))
        self.f_kind.set(r["kind"] if r else "")
        ex = (r or {}).get("export") or {}
        for k, (v, e) in self.ex.items():
            val = ex.get(k, "")
            v.set(", ".join(val) if isinstance(val, list) else str(val or ""))
        self._mute = False
        custom = bool(r and r["custom"])
        self.kind_cb.configure(state="readonly" if custom else "disabled")
        if r:
            code, txt = C.row_status(r, self.audit)
            self.status_lbl.configure(text="%s  -  %s\nkey: %s%s" % (C.STATUS_WORDS[code], txt, r["key"],
                                      "" if custom else "   (built-in BO7 row: its action stays the F7 one; the fields "
                                      "below are what BO3 / WaW / BO1 do)"), fg=STATUS_COL[code])
        else:
            self.status_lbl.configure(text="", fg=DIM)

    def edit_row(self):
        if self._mute:
            return
        r = self.row()
        if not r:
            return
        r["label"] = self.f["label"].get()
        r["desc"] = self.f["desc"].get()
        r["hidden"] = bool(self.f_hidden.get())
        if r["custom"] and self.f_kind.get():
            r["kind"] = self.f_kind.get()
        ex = {}
        for k, (v, _e) in self.ex.items():
            s = v.get().strip()
            if not s:
                continue
            ex[k] = [x.strip() for x in s.split(",") if x.strip()] if k in ("values", "labels") else s
        r["export"] = ex
        code, _txt = C.row_status(r, self.audit)
        shown = "hidden" if r["hidden"] else ("w/ Phantom" if r.get("needs") == "phantom" else "yes")
        self.tree.item(str(self.row_i), values=(r["label"], C.STATUS_WORDS[code], shown, r["kind"]),
                       tags=("hidden",) if r["hidden"] else (code,))
        self.mark()
        self.render()

    def move_row(self, d):
        t, i = self.tab(), self.row_i
        if not t or i is None:
            return
        j = i + d
        if 0 <= j < len(t["rows"]):
            t["rows"][i], t["rows"][j] = t["rows"][j], t["rows"][i]
            self.row_i = j
            self.fill_rows()
            self.mark()
            self.render()

    def move_row_tab(self):
        t, r = self.tab(), self.row()
        if not r:
            return
        name = self.move_to.get()
        dest = next((x for x in self.layout["tabs"] if x["title"] == name), None)
        if not dest or dest is t:
            return
        if dest["special"]:
            messagebox.showinfo(APP, "The %s tab only shows its own grid; pick another tab." % dest["title"])
            return
        dest["rows"].append(t["rows"].pop(self.row_i))
        self.row_i = None
        self.fill_rows()
        self.mark()
        self.render()
        self.log("Moved '%s' to %s" % (r["label"], dest["title"]))

    def add_row(self):
        t = self.tab()
        if not t:
            return
        if t["special"]:
            messagebox.showinfo(APP, "The %s tab only shows its own grid; add custom rows to another tab." % t["title"])
            return
        used = {r["key"] for x in self.layout["tabs"] for r in x["rows"]}
        n = 1
        while "LAYOUT/custom%d" % n in used:
            n += 1
        t["rows"].append({"key": "LAYOUT/custom%d" % n, "label": "New Row %d" % n, "desc": "What this row does.",
                          "kind": "toggle", "hidden": False, "needs": "", "custom": True,
                          "export": {"dvar": "bw_custom%d" % n, "values": ["0", "1"], "labels": ["OFF", "ON"]}})
        self.row_i = len(t["rows"]) - 1
        self.fill_rows()
        self.mark()
        self.render()
        self.log("Custom row added: set its dvar (cycled by Enter / Left / Right) or a command (BO7 sends bw_cmd <name>).")

    def remove_row(self):
        t, r = self.tab(), self.row()
        if not r:
            return
        if not r["custom"]:
            messagebox.showinfo(APP, "Built-in rows cannot be removed: tick Hidden instead.")
            return
        del t["rows"][self.row_i]
        self.row_i = None
        self.fill_rows()
        self.mark()
        self.render()

    # ------------------------------------------------------------------ theme
    def pick_colour(self, key):
        cur = self.layout["theme"][key]
        got = colorchooser.askcolor(color=cur, title=C.THEME_NAMES[key], parent=self.root)
        if got and got[1]:
            self.layout["theme"][key] = got[1].lower()
            self.mark()
            self.render()

    def reset_colours(self):
        self.apply_preset(C.THEME_PRESET_DEFAULT)

    def apply_preset(self, name):
        C.apply_theme_preset(self.layout, name)
        self.log("theme preset: %s (style %s) - Build + Install to see it in game" % (name, self.layout["style"]), "NOTE")
        self.mark()
        self.render()

    # ------------------------------------------------------------------ preview
    def visible_rows(self, t):
        rows = []
        tgt = self.target.get()
        for i, r in enumerate(t["rows"]):
            if r["hidden"] and not self.show_hidden.get():
                continue
            if r.get("needs") == "phantom" and tgt != "BO7":
                continue
            if r.get("needs") == "phantom" and not self.show_hidden.get():
                continue
            rows.append((i, r))
        return rows

    def render(self):
        cv = self.canvas
        cv.delete("all")
        th = self.layout["theme"]
        for k, b in self.swatches.items():
            col = th[k]
            lum = int(col[1:3], 16) * 0.3 + int(col[3:5], 16) * 0.59 + int(col[5:7], 16) * 0.11
            b.configure(bg=col, fg="#000000" if lum > 140 else "#ffffff", activebackground=col)
        tgt = self.target.get()
        self.prev_title.configure(text="PREVIEW (%s)" % tgt)
        W, H = 600, 440
        tabs = [t for t in self.layout["tabs"] if not t["hidden"]]
        if tgt != "BO7":
            tabs = [t for t in tabs if not t["special"]]
        classic = self.layout.get("style") == "classic"
        if hasattr(self, "preset_lbl"):
            self.preset_lbl.configure(text="now: %s" % (self.layout.get("theme_preset") or "custom"))
        cv.create_rectangle(0, 0, W, H, fill=th["bg"], outline="")
        cv.create_rectangle(10, 9, 13, 27, fill=th["accent"], outline="")
        cv.create_text(18, 17, text="BLACKWING STATION" if tgt == "BO7" else "BLACKWING MENU (%s)" % tgt,
                       fill=th["title"], anchor="w", font=("Segoe UI Semibold", 12))
        cv.create_text(W - 10, 17, text="ESC  CLOSE", fill=th["text"], anchor="e", font=("Segoe UI", 8))
        cv.create_rectangle(0, 36, W, 68, fill=th["tabIdle"], outline="")
        cv.create_line(0, 68, W, 68, fill=th["line"])
        self._tab_hits = []
        cur = self.tab()
        if tabs:
            tw = (W - 16) / max(len(tabs), 1)
            for i, t in enumerate(tabs):
                x0 = 8 + i * tw
                act = t is cur
                if classic:
                    cv.create_rectangle(x0, 40, x0 + tw - 4, 64, fill=th["accent"] if act else th["tabIdle"], outline="")
                elif act:
                    cv.create_rectangle(x0 + 6, 64, x0 + tw - 10, 67, fill=th["accent"], outline="")
                tcol = th["tabText"] if (act and classic) else (("#ffffff" if C.hex_ok(th["tabText"]) and
                       sum(int(th["tabText"][i:i + 2], 16) for i in (1, 3, 5)) < 200 else th["tabText"]) if act else th["tabTextIdle"])
                cv.create_text(x0 + (tw - 4) / 2, 52, text=t["title"][:16], fill=tcol, font=("Segoe UI Semibold", 8))
                self._tab_hits.append((x0, x0 + tw - 4, t))
        if len(tabs) > 6 and tgt == "BO7":
            cv.create_text(W / 2, 74, text="more than 6 tabs: they will not fit the F7 strip", fill="#f87171",
                           font=("Segoe UI", 8))
        y0 = 80
        split = 380
        cv.create_rectangle(split + 6, y0, W - 8, H - 40, fill=th["panel"], outline="")
        cv.create_rectangle(split + 6, y0, W - 8, y0 + 2, fill=th["accent"], outline="")
        t = cur
        if t is None or (t["hidden"]) or (tgt != "BO7" and t["special"]):
            cv.create_text((8 + split) / 2, 200, text="(tab hidden / not in %s)" % tgt, fill=DIM)
        elif t["special"] == "hero":
            for i in range(24):
                cx, cy = 16 + (i % 8) * 44, y0 + 10 + (i // 8) * 58
                cv.create_rectangle(cx, cy, cx + 38, cy + 50, fill="#101c30", outline=th["accent"] if i == 0 else "#eaf0f8")
            cv.create_text((8 + split) / 2, H - 60, text="character grid (era list + hero portraits)", fill=DIM)
        elif t["special"] == "perks":
            for i, name in enumerate(("Random Perk", "Show: All 215 Perks", "Get All BO7 Perks", "Perk Prices",
                                      "Buy All Perks", "Remove All Blackwing Perks", "Juggernog", "Speed Cola", "...")):
                self._row(cv, i, name, "Lv.1" if i > 5 else "", i == 0, th, split, y0, "works")
        else:
            rows = self.visible_rows(t)
            sel_desc = ""
            n_fit = 10
            for k, (i, r) in enumerate(rows[:n_fit]):
                code, _txt = C.row_status(r, self.audit)
                active = (i == self.row_i)
                if active:
                    sel_desc = r["desc"]
                v = C.preview_value(r)
                if r["kind"] in ("cycle", "pick") and v:
                    v = "< %s >" % v
                self._row(cv, k, r["label"] + ("  (hidden)" if r["hidden"] else ""), v, active, th, split, y0, code)
            if len(rows) > n_fit:
                cv.create_text(16, y0 + 8 + n_fit * 30, anchor="w", fill=DIM, font=("Segoe UI", 8),
                               text="... %d more rows (scroll)" % (len(rows) - n_fit))
            r = self.row()
            title = (r["label"].upper() if r else (t["title"]))
            cv.create_text(split + 16, y0 + 14, text=t["title"], fill=th["accent"], anchor="w", font=("Segoe UI", 7))
            cv.create_text(split + 16, y0 + 32, text=title[:22], fill=th["title"], anchor="w",
                           font=("Segoe UI Semibold", 12))
            cv.create_text(split + 16, y0 + 56, text=sel_desc or (r["desc"] if r else ""), fill=th["text"], anchor="nw",
                           width=W - split - 32, font=("Segoe UI", 9))
            cv.create_text(split + 16, H - 52, anchor="w", fill=DIM, font=("Segoe UI", 8),
                           text="%s   (%d rows)" % (t["title"], len(rows)))
        # footer: help line + the two feedback bar colours
        cv.create_rectangle(0, H - 34, W, H, fill=th["tabIdle"], outline="")
        half = W / 2
        cv.create_rectangle(0, H - 34, half - 2, H, fill=th["toastOk"], outline="")
        cv.create_rectangle(half + 2, H - 34, W, H, fill=th["toastBad"], outline="")
        cv.create_text(half / 2, H - 17, text="Done: God Mode ON", fill="#ffffff", font=("Segoe UI Semibold", 9))
        cv.create_text(half + half / 2, H - 17, text="Load into a Zombies match first", fill="#ffffff",
                       font=("Segoe UI Semibold", 9))

    def _row(self, cv, k, label, val, active, th, split, y0, code):
        y = y0 + 8 + k * 30
        vx = split - 130     # value pill, as in the real F7 list (12-01 BO7 look: whole row highlighted)
        cv.create_rectangle(10, y - 2, split - 2, y + 24, fill=th["accent"] if active else th["rowIdle"], outline="")
        if val:
            cv.create_rectangle(vx, y + 2, split - 8, y + 20, fill="#000000" if active else th["line"], outline="",
                                stipple="gray50" if active else "")
        if active:
            cv.create_rectangle(10, y - 2, 13, y + 24, fill="#ffffff", outline="")
        cv.create_oval(20, y + 8, 28, y + 16, fill=STATUS_COL.get(code, DIM), outline="")
        cv.create_text(36, y + 11, text=label[:34], fill="#ffffff" if active else th["text"], anchor="w",
                       font=("Segoe UI", 9))
        if val:
            plain = val.strip("<> ")
            col = "#ffffff" if active else (th["valOn"] if plain in ("ON", "FREE", "RUN") or plain.startswith("Lv.")
                                             else th["valOff"] if plain == "OFF" else th["valOther"])
            cv.create_text((vx + split - 2) / 2, y + 11, text=val[:20], fill=col, font=("Segoe UI Semibold", 9))

    def on_canvas_click(self, e):
        if 40 <= e.y <= 64:
            for x0, x1, t in getattr(self, "_tab_hits", []):
                if x0 <= e.x <= x1:
                    i = self.layout["tabs"].index(t)
                    self.tab_list.selection_clear(0, "end")
                    self.tab_list.selection_set(i)
                    self.show_tab(i)
                    return
        t = self.tab()
        if t and not t["special"] and 80 <= e.y and e.x < 380:
            k = int((e.y - 88) // 30)
            rows = self.visible_rows(t)
            if 0 <= k < min(len(rows), 10):
                self.tree.selection_set(str(rows[k][0]))
                self.tree.see(str(rows[k][0]))

    # ------------------------------------------------------------------ actions
    def on_check(self):
        e, w, n = C.check_layout(self.layout, src=self.src, audit=self.audit)
        self.log("---- Check (%s) ----" % self.target.get(), "NOTE")
        for x in e:
            self.log("ERROR  " + x, "ERR")
        for x in w:
            self.log("WARN   " + x, "WARN")
        for x in n:
            self.log("NOTE   " + x)
        self.log("check: %d errors, %d warnings. %s" % (len(e), len(w), self.target_note()), "ERR" if e else "OK")
        return not e

    def on_save(self):
        p = C.save_layout(self.layout)
        self.layout = C.load_layout(p)
        self.mark(False)
        self.log("Layout saved: " + p, "OK")

    def on_reset(self):
        if not self.src:
            return
        if not messagebox.askyesno(APP, "Start again from the built-in F7 menu? (your saved layout file stays until you Save)"):
            return
        self.layout = C.default_layout(self.src)
        self.tab_i, self.row_i = 0, None
        self.fill_tabs()
        self.show_tab(0)
        self.mark()
        self.log("Layout reset to the built-in F7 menu (not saved yet).")

    def put_in_game(self):
        """build the menu out of this layout and copy it into the mod"""
        if self.busy:
            return
        if not self.on_check():
            messagebox.showerror(APP, "Fix the errors in the log first.")
            return
        layout = copy.deepcopy(self.layout)

        def work(log):
            C.save_layout(layout)
            r = C.build(layout, "BO7", log=log)
            if not r["ok"]:
                return False, "The menu could not be built: " + "; ".join(r["problems"][:4])
            r = C.install_bo7(log=log)
            return r["ok"], r.get("problem") or "The menu is in the game."
        bw_put_in_game.press(self.root, "this menu", work, self.log, lambda ok: ok and self.mark(False))

    def on_build(self):
        if self.busy:
            return
        if not self.on_check():
            messagebox.showerror(APP, "Fix the errors in the log first.")
            return
        tgt = self.target.get()
        layout = copy.deepcopy(self.layout)
        self.busy = True
        self.log("---- Save & Build (%s) ----" % tgt, "NOTE")

        def work():
            try:
                p = C.save_layout(layout)
                self.q.put(("log", "layout saved: " + p, None))
                self.q.put(("saved", None, None))
                res = C.build(layout, tgt, log=lambda m: self.q.put(("log", m, None)))
                for x in res["notes"]:
                    self.q.put(("log", "  " + x, None))
                for x in res["problems"]:
                    self.q.put(("log", "  PROBLEM " + x, "ERR"))
                for f in res["files"]:
                    self.q.put(("log", "  wrote " + f, None))
                if res["ok"]:
                    msg = {"BO7": "BO7 staged (nothing in the game changed). Close BO7 and press "
                                  "3. Put it in the game."}.get(tgt, "%s files written (offline export)." % tgt)
                    self.q.put(("log", msg, "OK"))
                else:
                    self.q.put(("log", "BUILD FAILED - nothing staged", "ERR"))
            except Exception:  # noqa: BLE001
                self.q.put(("log", traceback.format_exc(), "ERR"))
            self.q.put(("done", None, None))

        threading.Thread(target=work, daemon=True).start()

    def pump(self):
        try:
            while True:
                kind, msg, tag = self.q.get_nowait()
                if kind == "log":
                    self.log(msg, tag)
                elif kind == "saved":
                    self.mark(False)
                elif kind == "done":
                    self.busy = False
        except queue.Empty:
            pass
        self.root.after(150, self.pump)

    def on_close(self):
        if self.dirty and not messagebox.askyesno(APP, "You have changes that are not saved. Close anyway?"):
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        root.iconbitmap(os.path.join(HERE, "menu_maker.ico"))
    except tk.TclError:
        pass
    App(root)
    from shared_asset_review import attach
    attach(root, skeleton=False)
    root.mainloop()


if __name__ == "__main__":
    main()
