r"""studio_2d3d.pyw - BLACKWING 2D/3D STUDIO (12-01): map designer + asset part for WaW (T4), BO1 (T5), BO3 and BO7.

Tabs
  Map Designer  2D top-down editor (grid + snap, rooms, walls, doors with price + zone, player spawns, zombie risers,
                Mystery Box, perks, wall-buys, PaP, armor, Wunderfizz, trap placeholders, layers, measure in CoD units)
                next to a live 3D view (orbit / pan / zoom). Same project file as the Map Maker (data\maps\<key>.json);
                Export = the Map Maker's exporters for the Target (BO3 / WaW / BO1); BO7 = look-alike plan preview.
  Assets 2D     icons / HUD pictures / faces / textures / loading screens / lobby cards: draw (our own symbols) or
                import, paint, resize to the target's limits, checks, write to the asset library (BO3 / WaW / BO1) or
                stage for a BO7 mod's images folder (install only when BO7 is closed, with a backup).
  Assets 3D     library models: view, tri / bone / texture limits per target, simplify (Blender decimate when
                installed) + re-export through the Asset Hub. BO7: the BO7 model browser (BO7's own models).
All logic lives in studio_2d3d_core.py (which calls map_maker_core / map_buyables / map_preview3d / asset_hub_core /
model_viewer_core); this file is only the window.

Mouse (2D): left = the tool; right / middle drag = pan; wheel = zoom; Del = delete selection; Ctrl+Z = undo.
Mouse (3D): left drag = orbit; right drag = pan; wheel = zoom; F = frame.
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
import math
import os
import sys
import threading
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import studio_2d3d_core as S  # noqa: E402

TITLE = "Blackwing 2D/3D Studio"
BG, PANEL, FG, DIM = "#16181d", "#22252c", "#e8ebf0", "#9aa3b5"
COL2D = {"room": "#2c3a4f", "room_out": "#5b7aa8", "wall": "#8c96a8", "door": "#f0d23c", "ps": "#50e16e",
         "zs": "#eb463c", "buy": "#50d2e6", "perk": "#e15adc", "pap": "#ffb020", "trap": "#ff8c1a", "prop": "#aa7850",
         "sel": "#ffffff", "grid": "#23272f", "grid_major": "#2e333d", "measure": "#7cf0ff"}
LEVEL_COL = "#9aa3b5"


def _rgbhex(c):
    return "#%02x%02x%02x" % tuple(int(v) for v in c[:3])


# ===================================================================================================== Map designer
class MapDesigner:
    def __init__(self, app, parent):
        self.app = app
        self.proj = S.new_map("Untitled studio map", app.target.get())
        self.path = None
        self.undo, self.redo_stack = [], []
        self.sel = None              # (layer, obj)
        self.scale, self.ox, self.oy = 0.35, 0.0, 0.0
        self.drag = None
        self.measure_line = None
        self.dirty = False
        self.plan = None
        f = ttk.Frame(parent)
        parent.add(f, text="Map Designer")
        self._toolbar(f)
        body = ttk.PanedWindow(f, orient="horizontal")
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        right = ttk.Frame(body)
        body.add(left, weight=3)
        body.add(right, weight=2)
        self.cv = tk.Canvas(left, bg=BG, highlightthickness=0, cursor="crosshair")
        self.cv.pack(fill="both", expand=True)
        self.v3 = View3D(right, self)
        bot = ttk.Frame(f)
        bot.pack(fill="x")
        self.status = ttk.Label(bot, text="", anchor="w")
        self.status.pack(fill="x")
        self.checks = tk.Listbox(bot, height=5, bg=PANEL, fg=FG, activestyle="none")
        self.checks.pack(fill="x")
        cv = self.cv
        cv.bind("<ButtonPress-1>", self.on_press)
        cv.bind("<B1-Motion>", self.on_drag)
        cv.bind("<ButtonRelease-1>", self.on_release)
        for b in ("2", "3"):
            cv.bind("<ButtonPress-%s>" % b, self.pan_start)
            cv.bind("<B%s-Motion>" % b, self.pan_move)
        cv.bind("<MouseWheel>", self.on_wheel)
        cv.bind("<Motion>", self.on_motion)
        cv.bind("<Configure>", lambda e: self.redraw())
        app.root.bind("<Delete>", self.on_delete)
        app.root.bind("<Control-z>", lambda e: self.do_undo())
        app.root.bind("<Control-y>", lambda e: self.do_redo())
        app.root.bind("<Control-s>", lambda e: self.save())
        self.after_edit(rebuild3d=True, frame=True)
        self.dirty = False

    # ------------------------------------------------------------------ toolbar / side panel
    def _toolbar(self, f):
        bar = ttk.Frame(f, padding=(4, 4))
        bar.pack(fill="x")
        for txt, cmd in (("New", self.new), ("Open...", self.open), ("Save", self.save), ("Save as...", self.save_as),
                         ("Undo", self.do_undo), ("Redo", self.do_redo)):
            ttk.Button(bar, text=txt, command=cmd).pack(side="left", padx=1)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Label(bar, text="Export kind").pack(side="left")
        self.kind = tk.StringVar(value="map")
        ttk.Combobox(bar, textvariable=self.kind, values=("map", "prefab"), width=7, state="readonly").pack(side="left")
        ttk.Button(bar, text="Export for Target", command=self.export).pack(side="left", padx=2)
        ttk.Button(bar, text="Open in Map Maker", command=self.open_map_maker).pack(side="left", padx=2)
        ttk.Button(bar, text="BO7 look-alike plan", command=self.lookalike).pack(side="left", padx=2)
        side = ttk.Frame(f, padding=(4, 0))
        side.pack(side="left", fill="y")
        self.tool = tk.StringVar(value="room")
        lf = ttk.LabelFrame(side, text="Tool", padding=3)
        lf.pack(fill="x")
        for t in S.TOOLS:
            ttk.Radiobutton(lf, text=S.TOOL_LABEL[t], value=t, variable=self.tool).pack(anchor="w")
        g = ttk.LabelFrame(side, text="Grid / level", padding=3)
        g.pack(fill="x", pady=3)
        self.grid = tk.StringVar(value="32")
        self.snap_on = tk.BooleanVar(value=True)
        self.level = tk.StringVar(value="0")
        row = ttk.Frame(g)
        row.pack(fill="x")
        ttk.Label(row, text="grid").pack(side="left")
        ttk.Combobox(row, textvariable=self.grid, values=("8", "16", "32", "64", "128", "256"), width=5).pack(side="left")
        ttk.Checkbutton(row, text="snap", variable=self.snap_on).pack(side="left")
        row = ttk.Frame(g)
        row.pack(fill="x")
        ttk.Label(row, text="level").pack(side="left")
        ttk.Spinbox(row, from_=-3, to=9, textvariable=self.level, width=4, command=self.redraw).pack(side="left")
        p = ttk.LabelFrame(side, text="New door / buy", padding=3)
        p.pack(fill="x", pady=3)
        self.price = tk.StringVar(value="")
        self.zone = tk.StringVar(value="")
        self.width = tk.StringVar(value="128")
        self.perk = tk.StringVar(value="juggernog")
        self.what = tk.StringVar(value="")
        for lab, var in (("price (blank=auto)", self.price), ("door zone", self.zone), ("door width", self.width),
                         ("perk id", self.perk), ("wall-buy gun", self.what)):
            r = ttk.Frame(p)
            r.pack(fill="x")
            ttk.Label(r, text=lab, width=16).pack(side="left")
            ttk.Entry(r, textvariable=var, width=12).pack(side="left")
        ttk.Button(p, text="Apply to selected door", command=self.apply_door).pack(fill="x", pady=(3, 0))
        lay = ttk.LabelFrame(side, text="Layers", padding=3)
        lay.pack(fill="x", pady=3)
        self.layers = {}
        for k in S.LAYERS:
            v = tk.BooleanVar(value=True)
            self.layers[k] = v
            ttk.Checkbutton(lay, text=k, variable=v, command=lambda: self.after_edit(rebuild3d=True)).pack(anchor="w")

    def grid_val(self):
        try:
            return float(self.grid.get()) if self.snap_on.get() else 0.0
        except ValueError:
            return 32.0

    def level_val(self):
        try:
            return int(self.level.get())
        except ValueError:
            return 0

    # ------------------------------------------------------------------ coordinates
    def w2s(self, x, y):
        W, H = self.cv.winfo_width(), self.cv.winfo_height()
        return W / 2 + (x - self.ox) * self.scale, H / 2 - (y - self.oy) * self.scale

    def s2w(self, sx, sy):
        W, H = self.cv.winfo_width(), self.cv.winfo_height()
        return self.ox + (sx - W / 2) / self.scale, self.oy - (sy - H / 2) / self.scale

    def frame(self):
        rs = self.proj.get("rooms", [])
        if not rs:
            self.ox, self.oy = 0.0, 0.0
            return
        x0 = min(r["bounds"]["x0"] for r in rs)
        x1 = max(r["bounds"]["x1"] for r in rs)
        y0 = min(r["bounds"]["y0"] for r in rs)
        y1 = max(r["bounds"]["y1"] for r in rs)
        self.ox, self.oy = (x0 + x1) / 2, (y0 + y1) / 2
        W, H = max(200, self.cv.winfo_width()), max(200, self.cv.winfo_height())
        self.scale = 0.85 * min(W / max(64, x1 - x0), H / max(64, y1 - y0))

    # ------------------------------------------------------------------ drawing
    def redraw(self):
        cv = self.cv
        cv.delete("all")
        W, H = cv.winfo_width(), cv.winfo_height()
        L = {k: v.get() for k, v in self.layers.items()}
        lvl = self.level_val()
        if L.get("grid"):
            g = float(self.grid.get() or 32) if (self.grid.get() or "").replace(".", "").isdigit() else 32.0
            while g * self.scale < 8:
                g *= 2
            x0, y1 = self.s2w(0, 0)
            x1, y0 = self.s2w(W, H)
            gx = math.floor(x0 / g) * g
            while gx <= x1:
                sx, _ = self.w2s(gx, 0)
                cv.create_line(sx, 0, sx, H, fill=COL2D["grid_major"] if abs(gx % (g * 8)) < 1e-6 else COL2D["grid"])
                gx += g
            gy = math.floor(y0 / g) * g
            while gy <= y1:
                _, sy = self.w2s(0, gy)
                cv.create_line(0, sy, W, sy, fill=COL2D["grid_major"] if abs(gy % (g * 8)) < 1e-6 else COL2D["grid"])
                gy += g
        sel = self.sel[1] if self.sel else None
        if L.get("rooms"):
            for r in self.proj.get("rooms", []):
                b = r["bounds"]
                other = int(r.get("level", 0) or 0) != lvl
                a = self.w2s(b["x0"], b["y1"])
                c = self.w2s(b["x1"], b["y0"])
                cv.create_rectangle(*a, *c, fill="" if other else COL2D["room"],
                                    outline=COL2D["sel"] if r is sel else (LEVEL_COL if other else COL2D["room_out"]),
                                    dash=(3, 3) if other else None, width=2 if r is sel else 1)
                cv.create_text(a[0] + 4, a[1] + 4, anchor="nw", fill=DIM, text="%s %s" % (r.get("name", r["id"]),
                                                                                         r.get("zone", "")))
        if L.get("walls"):
            for w in self.proj.get("walls", []):
                c, h = w["center"], w["half"]
                a = self.w2s(c[0] - h[0], c[1] + h[1])
                b = self.w2s(c[0] + h[0], c[1] - h[1])
                col = COL2D["door"] if w.get("purpose") == "door" else COL2D["wall"]
                cv.create_rectangle(*a, *b, fill=col, outline=COL2D["sel"] if w is sel else "", stipple="" if
                                    w.get("purpose") != "door" else "gray50")
        if L.get("doors"):
            for d in self.proj.get("doors", []):
                c, h = d["trigger"]["center"], d["trigger"]["half"]
                a = self.w2s(c[0] - h[0], c[1] + h[1])
                b = self.w2s(c[0] + h[0], c[1] - h[1])
                cv.create_rectangle(*a, *b, outline=COL2D["sel"] if d is sel else COL2D["door"], width=2)
                sx, sy = self.w2s(c[0], c[1])
                cv.create_text(sx, sy, fill=COL2D["door"], text="$%s %s" % (d.get("price"), d.get("zone_b") or ""))

        def pt(o, col, r=6, label="", shape="oval"):
            sx, sy = self.w2s(o["pos"][0], o["pos"][1])
            fn = cv.create_oval if shape == "oval" else cv.create_rectangle
            fn(sx - r, sy - r, sx + r, sy + r, fill=col, outline=COL2D["sel"] if o is sel else "#000",
               width=2 if o is sel else 1)
            if label:
                cv.create_text(sx + r + 2, sy, anchor="w", fill=col, text=label, font=("Segoe UI", 8))
        if L.get("spawns"):
            for o in self.proj.get("player_spawns", []):
                pt(o, COL2D["ps"], 6, "P")
            for o in self.proj.get("zombie_spawns", []):
                pt(o, COL2D["zs"], 5, "Z")
        if L.get("buyables"):
            for o in self.proj.get("buys", []):
                k = o.get("kind", "")
                pt(o, COL2D["pap"] if k == "pap" else COL2D["buy"], 7,
                   {"mystery box": "BOX", "pap": "PaP", "wall-buy": "$" + str(o.get("what") or "gun"),
                    "armor wall": "ARMOR", "wunderfizz": "FIZZ"}.get(k, k), "rect")
            for o in self.proj.get("perks", []):
                pt(o, COL2D["perk"], 7, o.get("name") or o.get("perk", "perk"), "rect")
        if L.get("traps"):
            for o in self.proj.get("traps", []):
                pt(o, COL2D["trap"], 7, "TRAP", "rect")
        if L.get("props"):
            for o in self.proj.get("props", []):
                if o.get("pos"):
                    pt(o, COL2D["prop"], 4)
        if self.measure_line:
            (ax, ay), (bx, by) = self.measure_line
            sa, sb = self.w2s(ax, ay), self.w2s(bx, by)
            cv.create_line(*sa, *sb, fill=COL2D["measure"], width=2, arrow="both")
            cv.create_text((sa[0] + sb[0]) / 2, (sa[1] + sb[1]) / 2 - 10, fill=COL2D["measure"],
                           text=S.measure((ax, ay), (bx, by))["text"])
        if self.drag and self.drag.get("rect"):
            (ax, ay), (bx, by) = self.drag["start"], self.drag["cur"]
            sa, sb = self.w2s(ax, ay), self.w2s(bx, by)
            if self.drag["tool"] == "room":
                cv.create_rectangle(*sa, *sb, outline=COL2D["room_out"], dash=(4, 2), width=2)
                cv.create_text(sb[0] + 6, sb[1], anchor="w", fill=FG,
                               text="%d x %d" % (abs(bx - ax), abs(by - ay)))
            else:
                cv.create_line(*sa, *sb, fill=COL2D["wall"], width=3)
        # scale bar
        cv.create_text(8, H - 8, anchor="sw", fill=DIM, text="%s  |  1 grid = %s units  |  zoom %.2f" % (
            self.proj.get("title"), self.grid.get(), self.scale))

    # ------------------------------------------------------------------ mouse
    def _w(self, e):
        x, y = self.s2w(e.x, e.y)
        g = self.grid_val()
        return (S.snap(x, g), S.snap(y, g)) if g else (x, y)

    def on_motion(self, e):
        x, y = self.s2w(e.x, e.y)
        self.status.config(text="x %d  y %d   tool: %s   %s" % (x, y, S.TOOL_LABEL[self.tool.get()],
                                                                 self.sel_text()))

    def sel_text(self):
        if not self.sel:
            return ""
        lay, o = self.sel
        if lay == "doors":
            return "selected door %s  price %s  zone %s  opens %s" % (o["id"], o.get("price"), o.get("zone_b"),
                                                                     "+".join(o.get("opens", [])))
        return "selected %s %s" % (lay, o.get("id"))

    def on_press(self, e):
        t = self.tool.get()
        w = self._w(e)
        raw = self.s2w(e.x, e.y)
        if t in ("room", "wall", "measure"):
            self.drag = {"tool": t, "start": w, "cur": w, "rect": t != "measure"}
            if t == "measure":
                self.measure_line = (w, w)
            return
        if t == "select":
            self.sel = S.pick(self.proj, raw[0], raw[1], tol=10 / self.scale)
            if self.sel:
                self.push_undo()
                self.drag = {"tool": "move", "last": w, "moved": False}
            self.redraw()
            self.on_motion(e)
            return
        self.edit(t, raw, None)

    def on_drag(self, e):
        if not self.drag:
            return
        w = self._w(e)
        if self.drag["tool"] == "move" and self.sel:
            dx, dy = w[0] - self.drag["last"][0], w[1] - self.drag["last"][1]
            if dx or dy:
                S.move(self.proj, self.sel[0], self.sel[1], dx, dy)
                self.drag["last"] = w
                self.drag["moved"] = True
                self.redraw()
            return
        self.drag["cur"] = w
        if self.drag["tool"] == "measure":
            self.measure_line = (self.drag["start"], w)
            self.status.config(text=S.measure(*self.measure_line)["text"])
        self.redraw()

    def on_release(self, e):
        d, self.drag = self.drag, None
        if not d:
            return
        if d["tool"] == "move":
            if d.get("moved"):
                self.after_edit(rebuild3d=True)
            else:
                self.undo.pop()
            return
        if d["tool"] == "measure":
            return
        if d["start"] == d["cur"]:
            self.redraw()
            return
        self.edit(d["tool"], d["start"], d["cur"])

    def edit(self, tool, a, b):
        before = copy.deepcopy(self.proj)
        kw = {"perk": self.perk.get().strip() or None, "what": self.what.get().strip() or None,
              "zone": self.zone.get().strip() or None}
        if self.price.get().strip():
            try:
                kw["price"] = int(self.price.get())
            except ValueError:
                pass
        try:
            kw["width"] = float(self.width.get())
        except ValueError:
            pass
        try:
            layer, rec, msg = S.apply_tool(self.proj, tool, a, b, grid=self.grid_val(), level=self.level_val(),
                                           tol=10 / self.scale, **kw)
        except Exception as ex:  # noqa: BLE001
            self.proj = before
            self.status.config(text="%s: %s" % (S.TOOL_LABEL[tool], ex))
            self.redraw()
            return
        self.undo.append(before)
        self.redo_stack.clear()
        self.sel = (layer, rec) if isinstance(rec, dict) and layer else None
        self.status.config(text=msg)
        self.after_edit(rebuild3d=True)

    def pan_start(self, e):
        self._pan = (e.x, e.y, self.ox, self.oy)

    def pan_move(self, e):
        x, y, ox, oy = self._pan
        self.ox = ox - (e.x - x) / self.scale
        self.oy = oy + (e.y - y) / self.scale
        self.redraw()

    def on_wheel(self, e):
        before = self.s2w(e.x, e.y)
        self.scale *= 1.15 if e.delta > 0 else 1 / 1.15
        self.scale = max(0.01, min(20.0, self.scale))
        after = self.s2w(e.x, e.y)
        self.ox += before[0] - after[0]
        self.oy += before[1] - after[1]
        self.redraw()

    def on_delete(self, _e=None):
        if self.app.nb.index("current") != 0 or not self.sel or isinstance(
                self.app.root.focus_get(), (tk.Entry, ttk.Entry, ttk.Combobox, ttk.Spinbox)):
            return
        self.push_undo()
        try:
            S.delete(self.proj, *self.sel)
        except Exception as ex:  # noqa: BLE001
            self.undo.pop()
            self.status.config(text="delete: %s" % ex)
            return
        self.sel = None
        self.after_edit(rebuild3d=True)

    def apply_door(self):
        if not self.sel or self.sel[0] != "doors":
            messagebox.showinfo(TITLE, "Select a door first (Select tool).")
            return
        self.push_undo()
        try:
            S.set_door(self.proj, self.sel[1], price=int(self.price.get()) if self.price.get().strip() else None,
                       zone=self.zone.get().strip() if self.zone.get().strip() else None,
                       width=float(self.width.get()) if self.width.get().strip() else None)
        except Exception as ex:  # noqa: BLE001
            self.undo.pop()
            messagebox.showerror(TITLE, str(ex))
            return
        self.after_edit(rebuild3d=True)

    # ------------------------------------------------------------------ undo / state
    def push_undo(self):
        self.undo.append(copy.deepcopy(self.proj))
        self.undo[:] = self.undo[-60:]
        self.redo_stack.clear()

    def do_undo(self):
        if self.undo:
            self.redo_stack.append(self.proj)
            self.proj = self.undo.pop()
            self.sel = None
            self.after_edit(rebuild3d=True)

    def do_redo(self):
        if self.redo_stack:
            self.undo.append(self.proj)
            self.proj = self.redo_stack.pop()
            self.sel = None
            self.after_edit(rebuild3d=True)

    def after_edit(self, rebuild3d=False, frame=False):
        self.dirty = True
        if frame:
            self.frame()
        self.redraw()
        self.checks.delete(0, "end")
        for lv, tx in S.map_checks(self.proj, self.app.target.get()):
            self.checks.insert("end", "%-5s %s" % (lv.upper(), tx))
            self.checks.itemconfig("end", fg={"bad": "#ff6b6b", "warn": "#ffc04d", "ok": "#6be38a"}.get(lv, DIM))
        if rebuild3d:
            self.v3.rebuild(frame=frame)

    def target_changed(self):
        self.proj.setdefault("studio", {})["target"] = self.app.target.get()
        self.after_edit()

    # ------------------------------------------------------------------ files
    def new(self):
        title = simpledialog.askstring(TITLE, "Map title", initialvalue="My zombies map", parent=self.app.root)
        if not title:
            return
        self.proj = S.new_map(title, self.app.target.get())
        self.path, self.undo, self.sel, self.plan = None, [], None, None
        self.after_edit(rebuild3d=True, frame=True)

    def open(self):
        p = filedialog.askopenfilename(title="Open a Map Maker project", initialdir=S._mm().MAPS_DIR,
                                       filetypes=[("Map project", "*.json")])
        if p:
            self.open_path(p)

    def open_path(self, p):
        try:
            self.proj = S.load_map(p)
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror(TITLE, str(ex))
            return
        self.path, self.undo, self.sel, self.plan = p, [], None, None
        t = S.target_of(self.proj)
        if t in S.TARGETS:
            self.app.target.set(t)
        self.after_edit(rebuild3d=True, frame=True)
        self.dirty = False                                 # only opened, not changed

    def save(self):
        try:
            self.proj.setdefault("studio", {})["target"] = self.app.target.get()
            self.path = S.save_map(self.proj, self.path)
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror(TITLE, str(ex))
            return None
        self.dirty = False
        self.status.config(text="saved %s (opens in the Map Maker too)" % self.path)
        return self.path

    def save_as(self):
        p = filedialog.asksaveasfilename(title="Save map project", initialdir=S._mm().MAPS_DIR,
                                         initialfile=self.proj["map"] + ".json", defaultextension=".json",
                                         filetypes=[("Map project", "*.json")])
        if p:
            self.path = p
            self.proj["map"] = os.path.splitext(os.path.basename(p))[0]
            self.save()

    def export(self):
        p = self.save()
        if not p:
            return
        t = self.app.target.get()
        self.status.config(text="exporting for %s ..." % t.upper())

        def work():
            try:
                res = S.export_map(p, t, self.kind.get())
                txt = "\n".join(str({k: r.get(k) for k in ("ok", "game", "map", "out_dir", "problems", "note", "pieces")
                                     if k in r}) for r in res)
            except Exception as ex:  # noqa: BLE001
                txt = "export failed: %s" % ex
            self.app.root.after(0, lambda: messagebox.showinfo(TITLE, txt[:3000]))
            self.app.root.after(0, lambda: self.status.config(text="export done (%s)" % t.upper()))
        threading.Thread(target=work, daemon=True).start()

    def open_map_maker(self):
        p = self.save()
        if not p:
            return
        import subprocess
        if getattr(sys, "frozen", False):
            mm = os.path.join(os.path.dirname(sys.executable), "Blackwing Map Maker.exe")
            if os.path.isfile(mm):
                subprocess.Popen([mm, p], cwd=os.path.dirname(mm))
                return
        exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        subprocess.Popen([exe if os.path.isfile(exe) else sys.executable, os.path.join(HERE, "map_maker.pyw"), p],
                         cwd=HERE)

    def lookalike(self):
        self.status.config(text="computing the BO7 look-alike plan ...")

        def work():
            r = S.lookalike_summary(copy.deepcopy(self.proj))
            self.plan = r.get("plan")
            self.app.root.after(0, lambda: (self.status.config(text=r["note"]), self.v3.rebuild()))
        threading.Thread(target=work, daemon=True).start()


# ===================================================================================================== 3D view
class View3D:
    """live 3D of the designer's project: map_preview3d's scene + projector on an embedded canvas"""

    def __init__(self, parent, md):
        import map_preview3d as P3
        self.P3, self.md = P3, md
        self.cam = P3.Camera()
        self.packed = None
        self.scene = None
        self.cv = tk.Canvas(parent, bg="#1b1d22", highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.info = ttk.Label(parent, text="3D: drag orbit, right-drag pan, wheel zoom, F frame", anchor="w")
        self.info.pack(fill="x")
        self.cv.bind("<ButtonPress-1>", self.press)
        self.cv.bind("<B1-Motion>", self.orbit)
        self.cv.bind("<ButtonPress-3>", self.press)
        self.cv.bind("<B3-Motion>", self.pan)
        self.cv.bind("<ButtonRelease-1>", lambda e: self.draw())
        self.cv.bind("<MouseWheel>", self.wheel)
        self.cv.bind("<Configure>", lambda e: self.draw())
        self.cv.bind("<Key-f>", lambda e: self.frame())
        self.cv.bind("<Enter>", lambda e: self.cv.focus_set())
        self._last = None
        self._job = None

    def rebuild(self, frame=False):
        L = {k: v.get() for k, v in self.md.layers.items()}
        lay = {"floors": L.get("rooms", True), "walls": L.get("walls", True), "doors": L.get("doors", True),
               "spawns": L.get("spawns", True), "machines": L.get("buyables", True), "props": L.get("props", True),
               "traps": L.get("traps", True)}
        self.scene = S.scene3d(self.md.proj, lay, self.md.plan)
        self.packed = self.P3._Packed(self.scene)
        if frame or self.scene.bbox and not getattr(self, "_framed", False):
            self.frame()
            self._framed = True
        self.draw()

    def frame(self):
        if self.scene is not None and self.scene.bbox:
            self.cam.frame(self.scene.bbox)
        self.draw()

    def draw(self, fast=False):
        self._job = None
        cv = self.cv
        cv.delete("all")
        if self.packed is None:
            return
        W, H = max(50, cv.winfo_width()), max(50, cv.winfo_height())
        items = self.P3.project(self.packed, self.cam, W, H, 1500 if fast else 5000, 3.0 if fast else 1.0)
        for it in items:
            if it[0] == "f":
                cv.create_polygon(it[1], fill=it[2], outline=it[3], stipple=it[4])
            else:
                _, x, y, r, col = it
                cv.create_oval(x - r, y - r, x + r, y + r, fill=col, outline="#000")
        self.info.config(text="3D (Tk canvas): %d faces, %d points  |  drag orbit, right-drag pan, wheel zoom, F frame"
                         % (len(self.scene.faces), len(self.scene.points)))

    def _sched(self):
        if self._job is None:
            self._job = self.cv.after(16, lambda: self.draw(True))

    def press(self, e):
        self._last = (e.x, e.y)

    def orbit(self, e):
        if self._last:
            self.cam.yaw -= (e.x - self._last[0]) * 0.4
            self.cam.pitch = max(5.0, min(89.0, self.cam.pitch + (e.y - self._last[1]) * 0.3))
        self._last = (e.x, e.y)
        self._sched()

    def pan(self, e):
        if self._last:
            _eye, r, u, _f = self.cam.basis()
            k = self.cam.dist / 800.0
            dx, dy = (e.x - self._last[0]) * k, (e.y - self._last[1]) * k
            for i in range(3):
                self.cam.target[i] += -r[i] * dx + u[i] * dy
        self._last = (e.x, e.y)
        self._sched()

    def wheel(self, e):
        self.cam.dist *= 0.87 if e.delta > 0 else 1 / 0.87
        self.draw()


# ===================================================================================================== Assets 2D
class Assets2D:
    def __init__(self, app, parent):
        from PIL import Image
        self.Image = Image
        self.app = app
        self.im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        self.src = None
        self.tkimg = None
        self.staged = None
        self.pen = (255, 255, 255, 255)
        f = ttk.Frame(parent, padding=4)
        parent.add(f, text="Assets 2D")
        side = ttk.Frame(f)
        side.pack(side="left", fill="y")
        self.preset = tk.StringVar()
        self.name = tk.StringVar(value="my_icon")
        self.mod = tk.StringVar(value="")
        self.fit = tk.StringVar(value="fit")
        self.symbol = tk.StringVar(value="bolt")
        self.style = tk.StringVar(value="emblem")
        self.colour = (70, 150, 255)
        self.pen_size = tk.StringVar(value="6")
        box = ttk.LabelFrame(side, text="Picture", padding=3)
        box.pack(fill="x")
        for lab, var, vals in (("kind", self.preset, None), ("name", self.name, None),
                               ("BO7 mod folder", self.mod, None), ("resize", self.fit, ("fit", "fill", "stretch"))):
            r = ttk.Frame(box)
            r.pack(fill="x")
            ttk.Label(r, text=lab, width=14).pack(side="left")
            if var is self.preset:
                self.preset_cb = ttk.Combobox(r, textvariable=var, width=18, state="readonly")
                self.preset_cb.pack(side="left")
                self.preset_cb.bind("<<ComboboxSelected>>", lambda e: self.preset_changed())
            elif vals:
                ttk.Combobox(r, textvariable=var, values=vals, width=18, state="readonly").pack(side="left")
            else:
                ttk.Entry(r, textvariable=var, width=20).pack(side="left")
        ttk.Button(box, text="Import image...", command=self.import_image).pack(fill="x", pady=1)
        ttk.Button(box, text="New blank (preset size)", command=self.blank).pack(fill="x", pady=1)
        ttk.Button(box, text="Resize to target", command=self.resize).pack(fill="x", pady=1)
        d = ttk.LabelFrame(side, text="Draw (our own symbols)", padding=3)
        d.pack(fill="x", pady=4)
        ttk.Combobox(d, textvariable=self.symbol, values=S.symbol_names(), width=20).pack(fill="x")
        ttk.Combobox(d, textvariable=self.style, values=("emblem", "badge"), width=10, state="readonly").pack(fill="x")
        ttk.Button(d, text="Colour...", command=self.pick_colour).pack(fill="x", pady=1)
        ttk.Button(d, text="Draw symbol icon", command=self.draw_symbol).pack(fill="x", pady=1)
        r = ttk.Frame(d)
        r.pack(fill="x", pady=(4, 0))
        ttk.Label(r, text="pen").pack(side="left")
        ttk.Entry(r, textvariable=self.pen_size, width=4).pack(side="left")
        ttk.Button(r, text="pen colour", command=self.pick_pen).pack(side="left")
        ttk.Label(d, text="paint: left drag on the picture", foreground=DIM).pack(anchor="w")
        o = ttk.LabelFrame(side, text="Write", padding=3)
        o.pack(fill="x", pady=4)
        ttk.Button(o, text="Save PNG as...", command=self.save_png).pack(fill="x", pady=1)
        self.lib_btn = ttk.Button(o, text="Write to asset library", command=self.to_library)
        self.lib_btn.pack(fill="x", pady=1)
        self.stage_btn = ttk.Button(o, text="BO7: stage for the mod", command=self.stage)
        self.stage_btn.pack(fill="x", pady=1)
        self.inst_btn = ttk.Button(o, text="BO7: write into mod (BO7 closed, backup)", command=self.install)
        self.inst_btn.pack(fill="x", pady=1)
        mid = ttk.Frame(f)
        mid.pack(side="left", fill="both", expand=True, padx=6)
        self.cv = tk.Canvas(mid, bg="#2a2d35", highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<B1-Motion>", self.paint)
        self.cv.bind("<ButtonPress-1>", self.paint_start)
        self.cv.bind("<Configure>", lambda e: self.show())
        self.info = tk.Text(f, width=52, bg=PANEL, fg=FG, wrap="word")
        self.info.pack(side="left", fill="y")
        self.target_changed()

    def target_changed(self):
        t = self.app.target.get()
        ps = S.presets(t)
        self.preset_cb["values"] = ps
        if self.preset.get() not in ps:
            self.preset.set(ps[0])
        bo7 = t == "bo7"
        for b in (self.stage_btn, self.inst_btn):
            b.state(["!disabled"] if bo7 else ["disabled"])
        self.lib_btn.state(["disabled"] if bo7 else ["!disabled"])
        self.preset_changed()

    def preset_changed(self):
        if self.app.target.get() == "bo7":
            m = S.IMAGE_PRESETS["bo7"][self.preset.get()].get("mod", "")
            if not self.mod.get() or self.mod.get().startswith("<") or m and not m.startswith("<"):
                self.mod.set(m)
        self.report()

    def size(self):
        return S.target_size(self.app.target.get(), self.preset.get(), *(self.src or self.im).size)

    def import_image(self):
        p = filedialog.askopenfilename(title="Image", filetypes=[("Images", "*.png *.jpg *.jpeg *.tga *.bmp *.dds *.tif")])
        if not p:
            return
        try:
            self.src = self.Image.open(p).convert("RGBA")
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror(TITLE, str(ex))
            return
        self.name.set(S.safe_image_name(os.path.splitext(os.path.basename(p))[0]))
        self.resize()

    def blank(self):
        self.src = None
        self.im = self.Image.new("RGBA", S.target_size(self.app.target.get(), self.preset.get(), 256, 256), (0, 0, 0, 0))
        self.show()

    def resize(self):
        base = self.src or self.im
        self.im = S.fit_image(base, S.target_size(self.app.target.get(), self.preset.get(), *base.size), self.fit.get())
        self.show()

    def pick_colour(self):
        c = colorchooser.askcolor(color=_rgbhex(self.colour), parent=self.app.root)
        if c and c[0]:
            self.colour = tuple(int(v) for v in c[0])

    def pick_pen(self):
        c = colorchooser.askcolor(color=_rgbhex(self.pen), parent=self.app.root)
        if c and c[0]:
            self.pen = tuple(int(v) for v in c[0]) + (255,)

    def draw_symbol(self):
        try:
            sz = S.target_size(self.app.target.get(), self.preset.get(), 256, 256)
            art = S.draw_badge(self.symbol.get(), self.colour, max(sz), self.style.get())
            self.src = art
            self.im = S.fit_image(art, sz, "fit")
            if not self.name.get() or self.name.get() == "my_icon":
                self.name.set(self.symbol.get())
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror(TITLE, str(ex))
            return
        self.show()

    # paint ------------------------------------------------------------
    def _img_xy(self, e):
        k, x0, y0 = self._view
        return (e.x - x0) / k, (e.y - y0) / k

    def paint_start(self, e):
        self._lastp = self._img_xy(e) if hasattr(self, "_view") else None
        self.src = None

    def paint(self, e):
        if not hasattr(self, "_view"):
            return
        from PIL import ImageDraw
        p = self._img_xy(e)
        try:
            w = max(1, int(float(self.pen_size.get())))
        except ValueError:
            w = 4
        ImageDraw.Draw(self.im).line([self._lastp or p, p], fill=self.pen, width=w, joint="curve")
        self._lastp = p
        self.show(report=False)

    def show(self, report=True):
        from PIL import ImageTk
        W, H = max(64, self.cv.winfo_width()), max(64, self.cv.winfo_height())
        k = min((W - 20) / self.im.width, (H - 20) / self.im.height, 8.0)
        disp = self.im.resize((max(1, int(self.im.width * k)), max(1, int(self.im.height * k))),
                              self.Image.NEAREST if k > 2 else self.Image.LANCZOS)
        chk = self.Image.new("RGBA", disp.size, (60, 60, 66, 255))
        chk.alpha_composite(disp)
        self.tkimg = ImageTk.PhotoImage(chk)
        x0, y0 = (W - disp.width) // 2, (H - disp.height) // 2
        self._view = (k, x0, y0)
        self.cv.delete("all")
        self.cv.create_image(x0, y0, anchor="nw", image=self.tkimg)
        self.cv.create_text(6, 6, anchor="nw", fill=DIM, text="%dx%d  (shown x%.2f)" % (self.im.width, self.im.height, k))
        if report:
            self.report()

    def report(self):
        t = self.app.target.get()
        self.info.delete("1.0", "end")
        self.info.insert("end", "Target %s, kind %s\n\n" % (S.TARGET_LABEL[t], self.preset.get()))
        for lv, tx in S.image_problems(t, self.im, self.preset.get()):
            self.info.insert("end", "%s  %s\n" % (lv.upper(), tx))
        if t == "bo7":
            mod = self.mod.get().strip()
            nm = S.bo7_image_name(self.preset.get(), self.name.get())
            self.info.insert("end", "\nBO7 image name: %s.png\n" % nm)
            if mod and not mod.startswith("<"):
                self.info.insert("end", S.bo7_image_budget(mod, nm)["text"] + "\n")
            else:
                self.info.insert("end", "set the map mod folder (e.g. mustafar_survival)\n")
            self.info.insert("end", "\nStage = D:\\zm_bo7_staging\\studio_2d3d\\bo7_images\\<mod>\\images (main Claude "
                                    "installs). Write into mod = only when BO7 is closed; the old file is backed up.\n")
        else:
            self.info.insert("end", "\nWrite to asset library = asset_hub_core.import_asset (target %s): pow2 + %s, "
                                    "manifest, licence 'own'.\n" % (t.upper(), ".tga" if t in ("waw", "bo1") else ".png"))

    # write ------------------------------------------------------------
    def save_png(self):
        p = filedialog.asksaveasfilename(defaultextension=".png", initialfile=S.safe_image_name(self.name.get()) + ".png")
        if p:
            self.im.save(p)

    def to_library(self):
        try:
            res = S.write_image_to_library(self.im, self.name.get(), self.app.target.get(), log=lambda *_a: None)
            messagebox.showinfo(TITLE, "written: %s" % res["dir"])
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror(TITLE, str(ex))

    def _mod_name(self):
        mod = self.mod.get().strip()
        if not mod or mod.startswith("<"):
            raise ValueError("set the BO7 mod folder name (e.g. blackwing_menu, mustafar_survival)")
        return mod, S.bo7_image_name(self.preset.get(), self.name.get())

    def stage(self):
        try:
            mod, nm = self._mod_name()
            self.staged = (S.stage_bo7_image(self.im, mod, nm), mod, nm)
            messagebox.showinfo(TITLE, "staged %s\n%s" % (self.staged[0], S.bo7_image_budget(mod, nm)["text"]))
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror(TITLE, str(ex))

    def install(self):
        try:
            mod, nm = self._mod_name()
            b = S.bo7_image_budget(mod, nm)
            if not messagebox.askyesno(TITLE, "Write %s.png into kronos\\mods\\%s\\images?\n%s\n\nOnly when BO7 is "
                                              "closed; an existing file is backed up first." % (nm, mod, b["text"])):
                return
            p = S.stage_bo7_image(self.im, mod, nm)
            r = S.install_bo7_image(p, mod, nm)
            messagebox.showinfo(TITLE, "installed %s\nbackup: %s" % (r["installed"], r["backup"] or "(new file)"))
        except Exception as ex:  # noqa: BLE001
            messagebox.showerror(TITLE, str(ex))


# ===================================================================================================== Assets 3D
class Assets3D:
    def __init__(self, app, parent):
        import model_viewer_core as MVC
        self.MVC, self.app = MVC, app
        self.rows, self.model, self.scene, self.entry = [], None, None, None
        self.cam = MVC.Camera()
        self.tkimg = None
        f = ttk.Frame(parent, padding=4)
        parent.add(f, text="Assets 3D")
        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        bar = ttk.Frame(left)
        bar.pack(fill="x")
        self.q = tk.StringVar()
        ttk.Entry(bar, textvariable=self.q, width=22).pack(side="left")
        ttk.Button(bar, text="Search", command=self.refresh).pack(side="left")
        self.lb = tk.Listbox(left, width=44, bg=PANEL, fg=FG)
        self.lb.pack(fill="y", expand=True)
        self.lb.bind("<<ListboxSelect>>", self.select)
        ttk.Button(left, text="Import a new model (Asset Hub)...", command=S.open_asset_hub).pack(fill="x", pady=1)
        self.hub_btn = ttk.Button(left, text="Open BO7 model browser (Asset Hub)", command=S.open_asset_hub)
        self.hub_btn.pack(fill="x", pady=1)
        mid = ttk.Frame(f)
        mid.pack(side="left", fill="both", expand=True, padx=6)
        self.cv = tk.Canvas(mid, bg="#202228", highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<ButtonPress-1>", self.press)
        self.cv.bind("<B1-Motion>", self.orbit)
        self.cv.bind("<ButtonRelease-1>", lambda e: self.draw())
        self.cv.bind("<MouseWheel>", self.wheel)
        self.cv.bind("<Configure>", lambda e: self.draw())
        right = ttk.Frame(f)
        right.pack(side="left", fill="y")
        self.info = tk.Text(right, width=52, height=24, bg=PANEL, fg=FG, wrap="word")
        self.info.pack(fill="y", expand=True)
        s = ttk.LabelFrame(right, text="Simplify + re-export for the Target", padding=3)
        s.pack(fill="x")
        self.ratio = tk.StringVar(value="auto")
        self.use_bl = tk.BooleanVar(value=True)
        r = ttk.Frame(s)
        r.pack(fill="x")
        ttk.Label(r, text="ratio (auto / 0-1)").pack(side="left")
        ttk.Entry(r, textvariable=self.ratio, width=8).pack(side="left")
        ttk.Checkbutton(s, text="Blender decimate (if installed)", variable=self.use_bl).pack(anchor="w")
        self.simp_btn = ttk.Button(s, text="Simplify + re-export", command=self.simplify)
        self.simp_btn.pack(fill="x")
        self._last = None
        self.target_changed()

    def target_changed(self):
        self.refresh()

    def refresh(self):
        t = self.app.target.get()
        self.lb.delete(0, "end")
        self.info.delete("1.0", "end")
        if t == "bo7":
            self.simp_btn.state(["disabled"])
            rows, msg = S.bo7_models(self.q.get(), limit=300)
            self.rows = [("bo7", r) for r in rows]
            for _k, r in self.rows:
                self.lb.insert("end", r["name"])
            self.info.insert("end", "BO7 (Kronos) cannot load new models. Pick BO7's OWN models for look-alikes "
                                    "(asset_hub_bo7). Use them in a look-alike profile from the Asset Hub's BO7 models "
                                    "tab.\n\n%s\n" % msg)
            return
        self.simp_btn.state(["!disabled"])
        try:
            ms = S.library_models(text=self.q.get())
        except Exception as ex:  # noqa: BLE001
            ms = []
            self.info.insert("end", "library: %s\n" % ex)
        self.rows = [("hub", m) for m in ms]
        for _k, m in self.rows:
            st = (m.get("targets") or {}).get(t, {}).get("status", "-")
            self.lb.insert("end", "%s  [%s, %s: %s]" % (m["name"], m["licence"]["id"], t, st))
        lim = S.model_limits(t)
        self.info.insert("end", "%d library models (%s)\n\n%s limits: LOD0 %d tris%s, %s bones, %d px textures%s\n" % (
            len(ms), S._hub_lib(), t.upper(), lim["tris"],
            (" (comfortable %d)" % lim["tris_comfortable"]) if lim.get("tris_comfortable") else "",
            lim["bones"], lim["max_tex"], (", %d materials" % lim["materials"]) if lim.get("materials") else ""))
        if not ms:
            self.info.insert("end", "\nNo models yet: Import a new model (Asset Hub) first.\n")

    def select(self, _e=None):
        i = self.lb.curselection()
        if not i:
            return
        kind, row = self.rows[i[0]]
        self.info.delete("1.0", "end")
        if kind == "bo7":
            import asset_hub_bo7 as B7
            self.info.insert("end", B7.describe(row) + "\n")
            p = B7.thumbnail(row["name"], 320)
            self.model = None
            self.cv.delete("all")
            if p:
                from PIL import Image, ImageTk
                self.tkimg = ImageTk.PhotoImage(Image.open(p))
                self.cv.create_image(10, 10, anchor="nw", image=self.tkimg)
            return
        self.entry = row["_dir"]
        try:
            self.model = S.load_entry_model(self.entry)
        except Exception as ex:  # noqa: BLE001
            self.model = None
            self.info.insert("end", "cannot load: %s\n" % ex)
        if self.model is not None:
            self.scene = self.MVC.Scene(self.model)
            self.cam = self.MVC.Camera()
            self.cam.frame(self.model.bounds())
        st = S.model_stats(self.model, row, self.entry)
        chk = S.check_model_limits(st, self.app.target.get())
        self.info.insert("end", "%s\n%s\nlicence %s%s\n\n" % (row["name"], self.entry, row["licence"]["id"],
                                                             "  LOCAL ONLY" if row.get("local_only") else ""))
        self.info.insert("end", "tris %d  verts %d  materials %d  bones %d  max texture %d\n\n" % (
            st["tris"], st["verts"], st["materials"], st["bones"], st["max_tex"]))
        for lv, tx in chk["rows"]:
            self.info.insert("end", "%s  %s\n" % (lv.upper(), tx))
        self.info.insert("end", "\n%s - suggested ratio %.3f\n" % ("FITS" if chk["ok"] else "NEEDS WORK", chk["ratio"]))
        self.draw()

    def draw(self):
        if self.model is None or self.scene is None:
            return
        from PIL import ImageTk
        W, H = max(64, self.cv.winfo_width()), max(64, self.cv.winfo_height())
        img, n = self.MVC.render(self.scene, self.cam, W, H, cap=12000)
        self.tkimg = ImageTk.PhotoImage(img)
        self.cv.delete("all")
        self.cv.create_image(0, 0, anchor="nw", image=self.tkimg)
        self.cv.create_text(6, H - 6, anchor="sw", fill=DIM, text="%d triangles drawn (software renderer)" % n)

    def press(self, e):
        self._last = (e.x, e.y)

    def orbit(self, e):
        if self._last and self.model is not None:
            self.cam.yaw -= (e.x - self._last[0]) * 0.5
            self.cam.pitch = max(-89.0, min(89.0, self.cam.pitch + (e.y - self._last[1]) * 0.4))
            self._last = (e.x, e.y)
            if not getattr(self, "_job", None):
                self._job = self.cv.after(30, self._fast)

    def _fast(self):
        self._job = None
        self.draw()

    def wheel(self, e):
        self.cam.dist *= 0.87 if e.delta > 0 else 1 / 0.87
        self.draw()

    def simplify(self):
        if not self.entry:
            messagebox.showinfo(TITLE, "Pick a library model first.")
            return
        t = self.app.target.get()
        ratio = None if self.ratio.get().strip().lower() in ("", "auto") else float(self.ratio.get())
        self.info.insert("end", "\nsimplifying for %s ...\n" % t.upper())
        entry, use_bl = self.entry, self.use_bl.get()

        def work():
            try:
                res = S.simplify_and_export(entry, t, ratio, use_bl, log=lambda *_a: None)
                txt = "written %s (%s, ratio %.3f)" % (res["dir"], res["method"], res["ratio"])
            except Exception as ex:  # noqa: BLE001
                txt = "simplify failed: %s" % ex
            self.app.root.after(0, lambda: (self.info.insert("end", txt + "\n"), self.refresh()))
        threading.Thread(target=work, daemon=True).start()


# ===================================================================================================== app
class App:
    def __init__(self, root):
        self.root = root
        root.title(TITLE)
        root.geometry("1500x900")
        try:
            root.iconbitmap(os.path.join(HERE, "studio_2d3d.ico"))
        except tk.TclError:
            pass
        st = ttk.Style(root)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        top = ttk.Frame(root, padding=(6, 4))
        top.pack(fill="x")
        ttk.Label(top, text="Target", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.target = tk.StringVar(value="bo3")
        cb = ttk.Combobox(top, textvariable=self.target, values=S.TARGETS, width=6, state="readonly")
        cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.target_changed())
        self.tlabel = ttk.Label(top, text="")
        self.tlabel.pack(side="left", padx=8)
        b = S.backend_3d()
        ttk.Label(top, text="3D: %s" % b["used"], foreground="#667").pack(side="right")
        self.nb = ttk.Notebook(root)
        self.nb.pack(fill="both", expand=True)
        self.md = MapDesigner(self, self.nb)
        self.a2 = Assets2D(self, self.nb)
        self.a3 = Assets3D(self, self.nb)
        self.target_changed()
        self.md.dirty = False
        root.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        if self.md.dirty:
            a = messagebox.askyesnocancel(TITLE, "Your map has changes that are not saved. Save them?", parent=self.root)
            if a is None or a and not self.md.save():
                return
        self.root.destroy()

    def target_changed(self):
        t = self.target.get()
        self.tlabel.config(text=S.TARGET_LABEL[t] + ("  - map export UNVERIFIED (no WaW / BO1 Mod Tools here)"
                                                     if t in ("waw", "bo1") else
                                                     "  - look-alike path, no new models" if t == "bo7" else ""))
        for part in (getattr(self, "md", None), getattr(self, "a2", None), getattr(self, "a3", None)):
            if part:
                part.target_changed()


def main():
    try:
        import bw_paths
        bw_paths.boot(TITLE)
    except Exception:  # noqa: BLE001
        pass
    root = tk.Tk()
    app = App(root)
    if len(sys.argv) > 1 and sys.argv[1].lower().endswith(".json") and os.path.isfile(sys.argv[1]):
        app.md.open_path(sys.argv[1])
    root.mainloop()


if __name__ == "__main__":
    main()
