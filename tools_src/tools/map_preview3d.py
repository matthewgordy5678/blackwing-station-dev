r"""map_preview3d.py - QUICK 3D view of a Map Maker project (no Blender, pure Tk canvas).

Shows room floors (flat quads at floor_z), wall boxes (center / half / yaw from the project 'walls'), doors (yellow
trigger boxes), zombie spawns (red points), player spawns (green), wall-buys (cyan) / perks (magenta) points, props
(brown boxes) and, on demand, the LOOK-ALIKE plan pieces (violet, computed by lookalike.plan() in a background thread,
nothing is built or written).

Controls: left drag = orbit, right / middle drag or shift + left drag = pan, wheel = zoom, F = frame the view,
R = reset. Room / level pickers cull everything else; "+near" keeps rooms touching the picked room.

Speed (Mustafar: 1681 walls): painter's algorithm with back-face, near-plane, screen and tiny-face culling, a face cap
(5000 still, 1800 while dragging = LOD), numpy when installed (pure Python fallback otherwise).

Module:  open_preview(parent, project_path, room=None) -> tk.Toplevel
         build_scene(proj, rooms=None, layers=None, plan=None) -> Scene
CLI:     py -3.12 map_preview3d.py <project.json> [--room ID] [--shot out.png --secs 5]
"""
import argparse
import colorsys
import json
import math
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

try:
    import numpy as np
except ImportError:          # pure Python fallback (slower, smaller face cap)
    np = None

HERE = os.path.dirname(os.path.abspath(__file__))

LAYERS = ("floors", "walls", "doors", "spawns", "machines", "props", "plan")
LAYER_DEFAULT = {"floors": True, "walls": True, "doors": True, "spawns": True, "machines": True, "props": True,
                 "plan": False}
COL = {"wall": (150, 160, 178), "wall_drawn": (230, 150, 70), "door": (240, 210, 60), "prop": (170, 120, 80),
       "zs": (235, 70, 60), "ps": (80, 225, 110), "buy": (80, 210, 230), "perk": (225, 90, 220),
       "plan_wall": (150, 110, 230), "plan_prop": (200, 140, 255), "plan_floor": (110, 90, 170),
       "plan_landmark": (255, 120, 200), "plan_pillar": (170, 130, 250)}
LIGHT = (0.35, 0.25, 0.9)
FACE_CAP = 5000 if np is not None else 2500
FACE_CAP_DRAG = 1800 if np is not None else 900
TILE = 256.0
BG = "#1a1c20"


def _hex(c, k=1.0):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(v * k))) for v in c)


def _norm(v):
    m = math.sqrt(sum(a * a for a in v)) or 1.0
    return tuple(a / m for a in v)


_L = _norm(LIGHT)


def _shade(n):
    d = n[0] * _L[0] + n[1] * _L[1] + n[2] * _L[2]
    return 0.45 + 0.55 * max(0.0, d) if d >= 0 else 0.45 + 0.15 * d


def _level_col(lvl):
    h = (lvl * 0.13) % 1.0
    r, g, b = colorsys.hsv_to_rgb(h, 0.35, 0.42)
    return (r * 255, g * 255, b * 255)


class Scene:
    """faces: list of (4 xyz verts, normal or None (double sided), fill hex, outline hex, stipple, tag)
    points: list of (xyz, fill hex, radius, tag)"""

    def __init__(self):
        self.faces, self.points = [], []
        self.bbox = None

    def add_face(self, verts, normal, fill, outline="", stipple="", tag=""):
        self.faces.append((verts, normal, fill, outline, stipple, tag))
        self._grow(verts)

    def add_point(self, p, fill, r=4, tag=""):
        self.points.append((tuple(p), fill, r, tag))
        self._grow([p])

    def _grow(self, ps):
        for p in ps:
            if self.bbox is None:
                self.bbox = [list(p), list(p)]
            else:
                for i in range(3):
                    self.bbox[0][i] = min(self.bbox[0][i], p[i])
                    self.bbox[1][i] = max(self.bbox[1][i], p[i])

    def add_box(self, c, h, yaw, col, tag="", bottom=False, outline=True, stipple=""):
        cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))

        def P(lx, ly, lz):
            x, y = lx * h[0], ly * h[1]
            return (c[0] + x * cy - y * sy, c[1] + x * sy + y * cy, c[2] + lz * h[2])

        def N(nx, ny, nz):
            return (nx * cy - ny * sy, nx * sy + ny * cy, nz)
        quads = [((1, 0, 0), [(1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1)]),
                 ((-1, 0, 0), [(-1, 1, -1), (-1, -1, -1), (-1, -1, 1), (-1, 1, 1)]),
                 ((0, 1, 0), [(1, 1, -1), (-1, 1, -1), (-1, 1, 1), (1, 1, 1)]),
                 ((0, -1, 0), [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)]),
                 ((0, 0, 1), [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)])]
        if bottom:
            quads.append(((0, 0, -1), [(-1, 1, -1), (1, 1, -1), (1, -1, -1), (-1, -1, -1)]))
        for n, vs in quads:
            nn = N(*n)
            k = _shade(nn)
            self.add_face([P(*v) for v in vs], nn, _hex(col, k), _hex(col, k * 0.7) if outline else "", stipple, tag)

    def add_floor(self, b, z, col, tag=""):
        x0, y0, x1, y1 = b
        nx = max(1, min(8, int(math.ceil((x1 - x0) / TILE))))
        ny = max(1, min(8, int(math.ceil((y1 - y0) / TILE))))
        f = _hex(col)
        for i in range(nx):
            for j in range(ny):
                a0, a1 = x0 + (x1 - x0) * i / nx, x0 + (x1 - x0) * (i + 1) / nx
                b0, b1 = y0 + (y1 - y0) * j / ny, y0 + (y1 - y0) * (j + 1) / ny
                self.add_face([(a0, b0, z), (a1, b0, z), (a1, b1, z), (a0, b1, z)], None, f, "", "", tag)


def _rooms_near(proj, rid, pad=64.0):
    rooms = {r["id"]: r for r in proj.get("rooms", [])}
    if rid not in rooms:
        return set()
    b = rooms[rid]["bounds"]
    out = {rid}
    for r in proj["rooms"]:
        c = r["bounds"]
        if (c["x0"] <= b["x1"] + pad and c["x1"] >= b["x0"] - pad and c["y0"] <= b["y1"] + pad and c["y1"] >= b["y0"] - pad
                and abs(c.get("floor_z", 0) - b.get("floor_z", 0)) < 400):
            out.add(r["id"])
    return out


def _door_rooms(proj, d):
    rs = set(d.get("opens") or [])
    zones = {d.get("zone_a"), d.get("zone_b")}
    for r in proj.get("rooms", []):
        if r.get("zone") in zones:
            rs.add(r["id"])
    return rs


def build_scene(proj, rooms=None, layers=None, plan=None):
    """rooms: set of room ids to keep (None = all). layers: dict layer -> bool. plan: lookalike.plan() result or None"""
    L = dict(LAYER_DEFAULT)
    L.update(layers or {})
    keep = (lambda rid: True) if rooms is None else (lambda rid: rid in rooms)
    sc = Scene()
    if L["floors"]:
        for r in proj.get("rooms", []):
            if not keep(r["id"]):
                continue
            b = r["bounds"]
            sc.add_floor((b["x0"], b["y0"], b["x1"], b["y1"]), b.get("floor_z", 0.0), _level_col(r.get("level", 0)),
                         "floor:" + r["id"])
    if L["walls"]:
        for w in proj.get("walls", []):
            if not keep(w.get("room")):
                continue
            col = COL["wall_drawn"] if w.get("kind") == "drawn" or w.get("purpose") == "door" else COL["wall"]
            sc.add_box(w["center"], w["half"], float(w.get("yaw", 0) or 0), col, "wall:" + w.get("id", ""))
    if L["doors"]:
        for d in proj.get("doors", []):
            t = d.get("trigger") or {}
            if "center" not in t or (rooms is not None and not (_door_rooms(proj, d) & rooms)):
                continue
            sc.add_box(t["center"], t.get("half", [32, 32, 48]), 0.0, COL["door"], "door:" + d.get("id", ""),
                       stipple="gray50")
    if L["props"]:
        for p in proj.get("props", []):
            if not keep(p.get("room")):
                continue
            s = p.get("src_size") or [48, 48, 48]
            k = float(p.get("scale", 1.0) or 1.0) if p.get("src_size") else 1.0
            h = [max(4.0, s[0] * k / 2), max(4.0, s[1] * k / 2), max(4.0, s[2] * k / 2)]
            pos = p["pos"]
            sc.add_box([pos[0], pos[1], pos[2] + h[2]], h, float(p.get("yaw", 0) or 0), COL["prop"],
                       "prop:" + p.get("id", ""))
    if L["spawns"]:
        for s in proj.get("zombie_spawns", []):
            if keep(s.get("room")):
                sc.add_point(s["pos"], _hex(COL["zs"]), 4, "zs:" + s.get("id", ""))
        for s in proj.get("player_spawns", []):
            if keep(s.get("room")):
                sc.add_point(s["pos"], _hex(COL["ps"]), 6, "ps:" + s.get("id", ""))
    if L["machines"]:
        for key, ck in (("buys", "buy"), ("perks", "perk")):
            for m in proj.get(key, []):
                if keep(m.get("room")) and m.get("pos"):
                    sc.add_point(m["pos"], _hex(COL[ck]), 5, ck + ":" + m.get("id", ""))
    if L["plan"] and plan:
        for q in plan.get("panels", []):
            if not keep(q.get("room")):
                continue
            pos, yaw, w, kind = q["pos"], float(q.get("yaw", 0) or 0), float(q.get("w", 32) or 32), q.get("kind")
            if kind == "wall":
                h = (4.0, w / 2, 64.0) if q.get("long_y", True) else (w / 2, 4.0, 64.0)
                sc.add_box([pos[0], pos[1], pos[2] + 64], h, yaw, COL["plan_wall"], "plan:wall")
            elif kind == "floor":
                tx, ty = (q.get("tile") or [w, w])[:2]
                cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
                vs = []
                for lx, ly in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    x, y = lx * tx / 2, ly * ty / 2
                    vs.append((pos[0] + x * cy - y * sy, pos[1] + x * sy + y * cy, pos[2] + 1))
                sc.add_face(vs, None, _hex(COL["plan_floor"]), "", "gray50", "plan:floor")
            elif kind == "pillar" and q.get("box"):
                b = q["box"]
                sc.add_box([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2, pos[2] + 64], [(b[2] - b[0]) / 2, (b[3] - b[1]) / 2, 64],
                           0.0, COL["plan_pillar"], "plan:pillar")
            else:
                h = w / 2
                sc.add_box([pos[0], pos[1], pos[2] + h * 0.6], [h, h, h * 0.6], yaw,
                           COL["plan_landmark" if kind == "landmark" else "plan_prop"], "plan:" + str(kind))
    return sc


class Camera:
    def __init__(self):
        self.target = [0.0, 0.0, 0.0]
        self.yaw, self.pitch, self.dist, self.fov = -60.0, 45.0, 3000.0, 60.0

    def frame(self, bbox):
        if not bbox:
            return
        lo, hi = bbox
        self.target = [(lo[i] + hi[i]) / 2 for i in range(3)]
        span = max(hi[0] - lo[0], hi[1] - lo[1], (hi[2] - lo[2]) * 2, 256.0)
        self.dist = span * 0.95

    def basis(self):
        cp, sp = math.cos(math.radians(self.pitch)), math.sin(math.radians(self.pitch))
        cy, sy = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        eye = (self.target[0] + self.dist * cp * cy, self.target[1] + self.dist * cp * sy, self.target[2] + self.dist * sp)
        f = _norm((self.target[0] - eye[0], self.target[1] - eye[1], self.target[2] - eye[2]))
        r = _norm((f[1], -f[0], 0.0))                   # f x up(0,0,1)
        u = (r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0])
        return eye, r, u, f


class _Packed:
    """numpy-packed scene for fast projection"""

    def __init__(self, sc):
        self.sc = sc
        n = len(sc.faces)
        if np is not None and n:
            self.V = np.array([f[0] for f in sc.faces], dtype=np.float64).reshape(n, 4, 3)
            self.N = np.array([f[1] if f[1] is not None else (0.0, 0.0, 0.0) for f in sc.faces], dtype=np.float64)
            self.two = np.array([f[1] is None for f in sc.faces])
        if np is not None and sc.points:
            self.P = np.array([p[0] for p in sc.points], dtype=np.float64)


def project(packed, cam, W, H, cap, min_px=1.5):
    """-> list of draw items sorted far to near: ('f', coords, fill, outline, stipple) / ('p', x, y, r, fill)"""
    sc = packed.sc
    eye, r, u, f = cam.basis()
    foc = (W / 2) / math.tan(math.radians(cam.fov / 2))
    near = 4.0
    items = []          # (depth, area, item)
    if np is not None:
        R = np.array([r, u, f])
        E = np.array(eye)
        if sc.faces:
            C = (packed.V - E) @ R.T                     # (n,4,3) camera space
            z = C[:, :, 2]
            ok = (z > near).all(axis=1)
            cen = packed.V.mean(axis=1)
            facing = ((packed.N * (cen - E)).sum(axis=1) < 0) | packed.two
            ok &= facing
            zs = np.where(z > near, z, near)
            sx = W / 2 + foc * C[:, :, 0] / zs
            sy = H / 2 - foc * C[:, :, 1] / zs
            ok &= ~((sx < 0).all(1) | (sx > W).all(1) | (sy < 0).all(1) | (sy > H).all(1))
            area = (sx.max(1) - sx.min(1)) * (sy.max(1) - sy.min(1))
            ok &= area >= min_px
            idx = np.nonzero(ok)[0]
            if len(idx) > cap:
                idx = idx[np.argsort(-area[idx])[:cap]]
            depth = z.mean(axis=1)
            # floors sit slightly behind what stands on them
            depth = depth + packed.two * 0.01 * depth + packed.two * 2.0
            for i in idx.tolist():
                fc = sc.faces[i]
                xy = np.empty(8)
                xy[0::2], xy[1::2] = sx[i], sy[i]
                items.append((float(depth[i]), ("f", xy.tolist(), fc[2], fc[3], fc[4])))
        if sc.points:
            Cp = (packed.P - E) @ R.T
            zp = Cp[:, 2]
            for i in np.nonzero(zp > near)[0].tolist():
                x = W / 2 + foc * Cp[i, 0] / zp[i]
                y = H / 2 - foc * Cp[i, 1] / zp[i]
                if 0 <= x <= W and 0 <= y <= H:
                    p = sc.points[i]
                    rad = max(2.0, min(9.0, p[2] * 1500.0 / zp[i]))
                    items.append((float(zp[i]) - 1.0, ("p", x, y, rad, p[1])))
    else:
        cand = []
        for fc in sc.faces:
            vs, n = fc[0], fc[1]
            cx = sum(v[0] for v in vs) / 4; cy = sum(v[1] for v in vs) / 4; cz = sum(v[2] for v in vs) / 4
            if n is not None and n[0] * (cx - eye[0]) + n[1] * (cy - eye[1]) + n[2] * (cz - eye[2]) >= 0:
                continue
            pts, zsum, bad = [], 0.0, False
            for v in vs:
                d = (v[0] - eye[0], v[1] - eye[1], v[2] - eye[2])
                zz = d[0] * f[0] + d[1] * f[1] + d[2] * f[2]
                if zz <= near:
                    bad = True
                    break
                pts.append(W / 2 + foc * (d[0] * r[0] + d[1] * r[1] + d[2] * r[2]) / zz)
                pts.append(H / 2 - foc * (d[0] * u[0] + d[1] * u[1] + d[2] * u[2]) / zz)
                zsum += zz
            if bad:
                continue
            xs, ys = pts[0::2], pts[1::2]
            if max(xs) < 0 or min(xs) > W or max(ys) < 0 or min(ys) > H:
                continue
            area = (max(xs) - min(xs)) * (max(ys) - min(ys))
            if area < min_px:
                continue
            dep = zsum / 4 + (2.0 + 0.01 * zsum / 4 if n is None else 0.0)
            cand.append((area, dep, ("f", pts, fc[2], fc[3], fc[4])))
        if len(cand) > cap:
            cand.sort(key=lambda c: -c[0])
            cand = cand[:cap]
        items = [(c[1], c[2]) for c in cand]
        for p in sc.points:
            d = (p[0][0] - eye[0], p[0][1] - eye[1], p[0][2] - eye[2])
            zz = d[0] * f[0] + d[1] * f[1] + d[2] * f[2]
            if zz > near:
                x = W / 2 + foc * (d[0] * r[0] + d[1] * r[1] + d[2] * r[2]) / zz
                y = H / 2 - foc * (d[0] * u[0] + d[1] * u[1] + d[2] * u[2]) / zz
                if 0 <= x <= W and 0 <= y <= H:
                    items.append((zz - 1.0, ("p", x, y, max(2.0, min(9.0, p[2] * 1500.0 / zz)), p[1])))
    items.sort(key=lambda t: -t[0])
    return [it for _, it in items]


class Preview3D:
    def __init__(self, parent, project_path, room=None):
        self.path = project_path
        with open(project_path, encoding="utf-8") as fh:
            self.proj = json.load(fh)
        self.plan = None
        self.plan_state = "off"
        self.top = tk.Toplevel(parent)
        self.top.title("3D preview - %s" % self.proj.get("map", os.path.basename(project_path)))
        self.top.geometry("1150x760")
        self.top.configure(bg=BG)
        bar = tk.Frame(self.top, bg="#2a2d33")
        bar.pack(side="top", fill="x")
        rooms = self.proj.get("rooms", [])
        self.room_names = ["(all rooms)"] + ["%s  %s" % (r["id"], r.get("name", "")) for r in rooms]
        self.room_ids = [None] + [r["id"] for r in rooms]
        tk.Label(bar, text="Room", bg="#2a2d33", fg="#ddd").pack(side="left", padx=(6, 2))
        self.room_var = tk.StringVar(value=self.room_names[0])
        cb = ttk.Combobox(bar, textvariable=self.room_var, values=self.room_names, width=26, state="readonly")
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self.rebuild(frame=True))
        self.near_var = tk.BooleanVar(value=True)
        tk.Checkbutton(bar, text="+near", variable=self.near_var, command=lambda: self.rebuild(frame=False),
                       bg="#2a2d33", fg="#ddd", selectcolor="#444", activebackground="#2a2d33").pack(side="left")
        levels = sorted({r.get("level", 0) for r in rooms})
        self.level_names = ["(all levels)"] + ["level %s" % lv for lv in levels]
        self.level_vals = [None] + levels
        tk.Label(bar, text="Level", bg="#2a2d33", fg="#ddd").pack(side="left", padx=(8, 2))
        self.level_var = tk.StringVar(value=self.level_names[0])
        lb = ttk.Combobox(bar, textvariable=self.level_var, values=self.level_names, width=11, state="readonly")
        lb.pack(side="left")
        lb.bind("<<ComboboxSelected>>", lambda e: self.rebuild(frame=True))
        self.layer_vars = {}
        for name in LAYERS:
            v = tk.BooleanVar(value=LAYER_DEFAULT[name])
            self.layer_vars[name] = v
            tk.Checkbutton(bar, text="look-alike plan" if name == "plan" else name, variable=v,
                           command=lambda n=name: self.on_layer(n), bg="#2a2d33", fg="#ddd", selectcolor="#444",
                           activebackground="#2a2d33").pack(side="left")
        self.status = tk.Label(self.top, text="", bg=BG, fg="#9aa", anchor="w")
        self.status.pack(side="bottom", fill="x")
        self.cv = tk.Canvas(self.top, bg=BG, highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.cam = Camera()
        self.dragging = False
        self._pending = None
        self._settle = None
        self._last = None
        self.cv.bind("<ButtonPress-1>", self.on_press)
        self.cv.bind("<B1-Motion>", self.on_orbit)
        for b in ("2", "3"):
            self.cv.bind("<ButtonPress-%s>" % b, self.on_press)
            self.cv.bind("<B%s-Motion>" % b, self.on_pan)
        self.cv.bind("<Shift-B1-Motion>", self.on_pan)
        for b in ("1", "2", "3"):
            self.cv.bind("<ButtonRelease-%s>" % b, self.on_release)
        self.cv.bind("<MouseWheel>", self.on_wheel)
        self.cv.bind("<Button-4>", lambda e: self.zoom(0.85))
        self.cv.bind("<Button-5>", lambda e: self.zoom(1 / 0.85))
        self.cv.bind("<Configure>", lambda e: self.redraw())
        self.top.bind("<Key-f>", lambda e: self.frame())
        self.top.bind("<Key-r>", lambda e: self.reset())
        if room and room in self.room_ids:
            self.room_var.set(self.room_names[self.room_ids.index(room)])
        self.rebuild(frame=True)

    # ------------------------------------------------------------------ scene
    def selected_rooms(self):
        rid = self.room_ids[self.room_names.index(self.room_var.get())] if self.room_var.get() in self.room_names else None
        lvl = self.level_vals[self.level_names.index(self.level_var.get())] if self.level_var.get() in self.level_names else None
        keep = None
        if rid:
            keep = _rooms_near(self.proj, rid) if self.near_var.get() else {rid}
        if lvl is not None:
            lv = {r["id"] for r in self.proj.get("rooms", []) if r.get("level", 0) == lvl}
            keep = lv if keep is None else keep & lv | ({rid} if rid else set())
        return keep, rid

    def rebuild(self, frame=False):
        keep, rid = self.selected_rooms()
        layers = {k: v.get() for k, v in self.layer_vars.items()}
        t = time.time()
        self.scene = build_scene(self.proj, keep, layers, self.plan if self.plan_state == "ready" else None)
        self.packed = _Packed(self.scene)
        self.build_ms = (time.time() - t) * 1000
        if frame:
            if rid:
                b = next(r["bounds"] for r in self.proj["rooms"] if r["id"] == rid)
                self.cam.frame([[b["x0"], b["y0"], b.get("floor_z", 0)], [b["x1"], b["y1"], b.get("ceiling_z", 256)]])
                self.cam.dist *= 1.6
            else:
                self.cam.frame(self.scene.bbox)
        self.redraw()

    def on_layer(self, name):
        if name == "plan" and self.layer_vars["plan"].get() and self.plan_state == "off":
            self.plan_state = "computing"
            threading.Thread(target=self._compute_plan, daemon=True).start()
        self.rebuild()

    def _compute_plan(self):
        try:
            sys.path.insert(0, HERE)
            import copy
            import lookalike  # read-only use: plan() builds nothing and writes nothing
            proj = copy.deepcopy(self.proj)
            host = proj.get("bo7map")
            quiet = []
            pl = lookalike.plan(proj, host, None, 60, quiet.append, lookalike.budget_for(proj, host))
            self.plan, self.plan_state = pl, "ready"
        except Exception as e:  # noqa: BLE001 - shown in the status line
            self.plan_err = "%s: %s" % (type(e).__name__, e)
            self.plan_state = "failed"
        try:
            self.top.after(0, self.rebuild)
        except (tk.TclError, RuntimeError):
            pass

    # ------------------------------------------------------------------ drawing
    def redraw(self, fast=False):
        self._pending = None
        W, H = max(50, self.cv.winfo_width()), max(50, self.cv.winfo_height())
        t = time.time()
        items = project(self.packed, self.cam, W, H, FACE_CAP_DRAG if fast else FACE_CAP, 3.0 if fast else 1.0)
        cv = self.cv
        cv.delete("all")
        nf = 0
        for it in items:
            if it[0] == "f":
                cv.create_polygon(it[1], fill=it[2], outline=it[3], stipple=it[4])
                nf += 1
            else:
                _, x, y, rad, col = it
                cv.create_oval(x - rad, y - rad, x + rad, y + rad, fill=col, outline="#000")
        ms = (time.time() - t) * 1000
        ps = {"off": "", "computing": "  |  look-alike plan: computing...", "ready": "  |  look-alike plan: %d pieces"
              % len((self.plan or {}).get("panels", [])), "failed": "  |  look-alike plan FAILED: %s"
              % getattr(self, "plan_err", "")}[self.plan_state]
        self.status.config(text="%s   faces %d/%d drawn, points %d  |  %.0f ms%s%s   (drag orbit, right-drag pan, wheel zoom, F frame, R reset)"
                           % (self.proj.get("map", ""), nf, len(self.scene.faces), len(self.scene.points), ms,
                              "  LOD" if fast else "", ps))

    def schedule(self, fast):
        if self._pending is None:
            self._pending = self.cv.after(16, lambda: self.redraw(fast))
        if self._settle is not None:
            self.cv.after_cancel(self._settle)
        self._settle = self.cv.after(180, self._settled)

    def _settled(self):
        self._settle = None
        if not self.dragging:
            self.redraw(False)

    # ------------------------------------------------------------------ input
    def on_press(self, e):
        self._last = (e.x, e.y)
        self.dragging = True
        self.cv.focus_set()

    def on_release(self, e):
        self.dragging = False
        self.schedule(False)

    def on_orbit(self, e):
        if e.state & 0x0001:            # shift
            return self.on_pan(e)
        if self._last is None:
            self._last = (e.x, e.y)
        dx, dy = e.x - self._last[0], e.y - self._last[1]
        self._last = (e.x, e.y)
        self.cam.yaw -= dx * 0.4
        self.cam.pitch = max(-89.0, min(89.0, self.cam.pitch + dy * 0.4))
        self.schedule(True)

    def on_pan(self, e):
        if self._last is None:
            self._last = (e.x, e.y)
        dx, dy = e.x - self._last[0], e.y - self._last[1]
        self._last = (e.x, e.y)
        _, r, u, _ = self.cam.basis()
        W = max(50, self.cv.winfo_width())
        k = self.cam.dist * 2 * math.tan(math.radians(self.cam.fov / 2)) / W
        for i in range(3):
            self.cam.target[i] += (-dx * r[i] + dy * u[i]) * k
        self.schedule(True)

    def on_wheel(self, e):
        self.zoom(0.85 if e.delta > 0 else 1 / 0.85)

    def zoom(self, k):
        self.cam.dist = max(32.0, min(400000.0, self.cam.dist * k))
        self.schedule(True)

    def frame(self):
        self.cam.frame(self.scene.bbox)
        self.redraw()

    def reset(self):
        self.cam = Camera()
        self.frame()


def open_preview(parent, project_path, room=None):
    """Open the quick 3D view of a project (Map Maker JSON) as a Toplevel of parent. -> the Toplevel"""
    return Preview3D(parent, project_path, room).top


def main(argv=None):
    ap = argparse.ArgumentParser(description="Quick 3D view of a Map Maker project (Tk canvas, no Blender)")
    ap.add_argument("project")
    ap.add_argument("--room")
    ap.add_argument("--plan", action="store_true", help="also show the look-alike plan (computed, nothing built)")
    ap.add_argument("--shot", help="save a screenshot of the window (PIL ImageGrab) then close")
    ap.add_argument("--secs", type=float, default=5.0)
    a = ap.parse_args(argv)
    root = tk.Tk()
    root.withdraw()
    pv = Preview3D(root, a.project, a.room)
    pv.top.protocol("WM_DELETE_WINDOW", root.destroy)
    if a.plan:
        pv.layer_vars["plan"].set(True)
        pv.on_layer("plan")
    if a.shot:
        pv.top.geometry("1150x760+40+40")
        pv.top.attributes("-topmost", True)

        def shoot():
            pv.redraw()
            pv.top.update()
            from PIL import ImageGrab
            x, y = pv.top.winfo_rootx(), pv.top.winfo_rooty()
            w, h = pv.top.winfo_width(), pv.top.winfo_height()
            ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).save(a.shot)
            print("shot %s  %s" % (a.shot, pv.status.cget("text")))
            root.destroy()
        root.after(int(a.secs * 1000), shoot)
    root.mainloop()


if __name__ == "__main__":
    main()
