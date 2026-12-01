r"""map_live_results.py - LIVE RESULTS + AUTO-FIX WALLS for the Blackwing Map Maker (12-01).

Part 1  LiveWatcher(project_path, on_event)  tails cod25\poi_reg.log and kronos\geo_port_dbg\<key>.json while a test
        match runs and turns what the import pack's self-test / loader writes into structured events (dicts) that
        carry PROJECT coordinates ("pos") next to the BO7 world ones ("pos_bo7"), so the Map Maker can draw them.
Part 2  fix_walls(project_path, results, out=None, dry_run=True)  turns failed wall boxes into per-wall actions and
        (unless dry_run) writes a COPY of the project, <name>_wallfix.json. The original is never touched.

GUI use (map_maker.pyw wires this in later):
    import map_live_results as LR
    w = LR.LiveWatcher(project_path, on_event=None)   # None -> events go to w.queue (poll it from Tk's after())
    w.start(from_start=False)        # False: only what BO7 writes from now on; True: replay the log + dbg from start
    ... ev = w.queue.get_nowait() ...  # or on_event(ev) - called on the WATCHER thread, marshal to Tk yourself
    w.stop()
    res = w.results()                # latest self-test picture: summary, tiles, badspots, jumps, doorway, ...
    plan = LR.fix_walls(project_path, res, dry_run=True)    # preview; dry_run=False writes <name>_wallfix.json
    LR.collect_results(project_path) # one-shot offline read of the log + dbg json (no thread)

Event dict: {"type", "source": "log"|"dbg", "raw", "t", ...}. Types:
    log_start(pid) log_reset(why) match_start match_end crash(code, where, addr)
    selftest_progress(text)  selftest_summary(walls_blocked, walls_tested, door, pad, nav_rooms, nav_total,
        fail_boxes{id: n}, jump{held, tried, over[]}, doorway{result, boxes[], text}, source_switched)
    wall_tile(box, wall, cls, yaw, result BLOCKS|FAILS|MISS, push_solid, push_open, pos, pos_bo7, src, jump{...})
    badspot(box, wall, pos, pos_bo7)   jump(box, wall, result Pass|Fail, peak, pos)   doorway(result, boxes, text)
    unstuck(n, text)  zspawn(n, text)  dbg(gate, text)  status(dvar, value)
CLI:  py -3.12 -I map_live_results.py replay <project.json> [--log L] [--dbg D]
      py -3.12 -I map_live_results.py fix <project.json> [--write] [--out PATH]
OFFLINE: reads files only; never launches BO7, never writes into kronos.
"""
import argparse
import copy
import json
import math
import os
import queue
import re
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.dirname(HERE)
try:
    sys.path.insert(0, HERE) if HERE not in sys.path else None
    import bw_paths  # noqa: E402
    COD25 = bw_paths.cod25()
    KRONOS = bw_paths.kronos()
except Exception:  # pragma: no cover - paths module missing
    COD25 = r"C:\BO7 Kronos\cod25"
    KRONOS = os.path.join(COD25, "kronos")
LOG_FILE = os.path.join(COD25, "poi_reg.log")
DBG_DIR = os.path.join(KRONOS, "geo_port_dbg")
WALL_SOURCES = os.path.join(PROTO, "data", "wall_sources")

# ============================================================================================================ parsing
RE_PID = re.compile(r"^---- pid (\d+)")
RE_STATUS = re.compile(r"blackwing status: (\S+) = (.*)$")
RE_CRASH = re.compile(r"CRASH code (\w+)(?: at (\S+))?(?: \(([^)]+)\))?(?: addr (\w+))?")
RE_SUM = re.compile(r"walls (\d+)/(\d+) blocked(.*?), door (.+?), pad (.+?), nav rooms (\d+)/(\d+)")
RE_FAILS = re.compile(r"; walls \d+/\d+ blocked \(fail:([^)]*)\)")
RE_JUMPSUM = re.compile(r"; jump (\d+)/(\d+) held(?: \(over:([^)]*)\))?")
RE_DOORWAY = re.compile(r"; doorway (.*)$")
RE_TILE = re.compile(r"\[(?:(\S+) )?((?:m:\S+)|\d+x\d+x\d+) yaw (-?\d+) mid-ground (-?\d+) push (-?\d+)/(-?\d+)\]")
RE_TILE_AT = re.compile(r"tile at (-?\d+) (-?\d+) (-?\d+)")
RE_SRC = re.compile(r"\{src (-?\d+) (-?\d+)(?: clone #(\d+))?")
RE_RES = re.compile(r"=(BLOCKS|FAILS|MISS)")
RE_JUMP = re.compile(r"\(jump (Pass|Fail)[^)]*?peak (-?\d+) vs top")
RE_RESOLID = re.compile(r"\(solid\(\) again: (-?\d+)\)")
RE_BAD = re.compile(r"(?:(\S+) @ )?(-?\d+) (-?\d+);")
RE_COUNT = re.compile(r"^(unstuck|zspawn) (\d+)\b")
RE_GEO = re.compile(r"^geo (\S+) (\S+): (.*)$")


def parse_summary(text):
    """'walls B/N blocked, door .., pad .., nav rooms R/T[; walls B/N blocked (fail: e0_b37 x3); jump 2/3 held
    (over: e0_b4); doorway Pass (..)]' -> dict or None"""
    m = RE_SUM.search(text or "")
    if not m:
        return None
    out = {"walls_blocked": int(m.group(1)), "walls_tested": int(m.group(2)), "door": m.group(4).strip(),
           "pad": m.group(5).strip(), "nav_rooms": int(m.group(6)), "nav_total": int(m.group(7)),
           "source_switched": "source brush switched" in m.group(3), "fail_boxes": {}, "jump": None, "doorway": None}
    rest = text[m.end():]
    f = RE_FAILS.search(rest)
    if f:
        for part in f.group(1).split(","):
            pm = re.match(r"\s*(\S+) x(\d+)", part)
            if pm:
                out["fail_boxes"][pm.group(1)] = int(pm.group(2))
    j = RE_JUMPSUM.search(rest)
    if j:
        out["jump"] = {"held": int(j.group(1)), "tried": int(j.group(2)), "over": (j.group(3) or "").split()}
    d = RE_DOORWAY.search(rest)
    if d:
        out["doorway"] = parse_doorway(d.group(1))
    return out


def parse_doorway(text):
    text = (text or "").strip()
    res = text.split(" ", 1)[0] if text else "none"
    boxes = []
    m = re.search(r"closed by our walls:([^;]*);", text)
    if m:
        boxes = m.group(1).split()
    return {"result": res, "boxes": boxes, "text": text}


def parse_tiles(text):
    """selftest_walls text -> [{box, cls, yaw, mid, push_solid, push_open, at, src, result, jump, resolid}]"""
    heads = list(RE_TILE.finditer(text or ""))
    out = []
    for i, h in enumerate(heads):
        seg = text[h.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        box = h.group(1)
        t = {"box": box if box and box != "?" else None, "cls": h.group(2), "yaw": int(h.group(3)),
             "mid": int(h.group(4)), "push_solid": int(h.group(5)), "push_open": int(h.group(6)),
             "at": None, "src": None, "result": None, "jump": None, "resolid": None}
        a = RE_TILE_AT.search(seg)
        if a:
            t["at"] = [int(a.group(1)), int(a.group(2)), int(a.group(3))]
        s = RE_SRC.search(seg)
        if s:
            t["src"] = {"x": int(s.group(1)), "y": int(s.group(2)), "clone": int(s.group(3)) if s.group(3) else None}
        r = RE_RES.search(seg)
        if r:
            t["result"] = r.group(1)
        jm = RE_JUMP.search(seg)
        if jm:
            t["jump"] = {"result": jm.group(1), "peak": int(jm.group(2))}
        rs = RE_RESOLID.search(seg)
        if rs:
            t["resolid"] = int(rs.group(1))
        out.append(t)
    return out


def parse_badspots(text):
    """'tiles that let the player through at: e0_b37 @ x y; ...' (or old 'x y;') -> [{box, x, y}]"""
    body = (text or "").split(":", 1)[1] if ":" in (text or "") else (text or "")
    return [{"box": m.group(1), "x": int(m.group(2)), "y": int(m.group(3))} for m in RE_BAD.finditer(body)]


# ========================================================================================================= transform
class Frame:
    """BO7 world <-> project (BO3 frame). Matches the loader's gp_<key>_world():
    world = anchor_bo7 + rot(yaw) * (p.xy - anchor_bo3.xy), z = anchor_bo7.z + (p.z - anchor_bo3.z)"""

    def __init__(self, proj):
        self.a3 = [float(v) for v in (proj.get("anchor_bo3") or [0, 0, 0])][:3]
        self.a7 = [float(v) for v in (proj.get("anchor_bo7") or [0, 0, 0])][:3]
        self.yaw = float(proj.get("yaw", 0) or 0)

    def set_anchor(self, a7):
        self.a7 = [float(v) for v in a7][:3]

    def to_project(self, x, y, z=None):
        r = math.radians(self.yaw)
        c, s = math.cos(r), math.sin(r)
        dx, dy = x - self.a7[0], y - self.a7[1]
        px, py = self.a3[0] + dx * c + dy * s, self.a3[1] - dx * s + dy * c
        pz = None if z is None else self.a3[2] + (z - self.a7[2])
        return [round(px, 1), round(py, 1), None if pz is None else round(pz, 1)]

    def to_bo7(self, px, py, pz=None):
        r = math.radians(self.yaw)
        c, s = math.cos(r), math.sin(r)
        dx, dy = px - self.a3[0], py - self.a3[1]
        z = None if pz is None else self.a7[2] + (pz - self.a3[2])
        return [round(self.a7[0] + dx * c - dy * s, 1), round(self.a7[1] + dx * s + dy * c, 1), z]


def wall_at(proj, px, py, margin=48.0):
    """the project wall whose (yawed) box contains project point px, py (+ margin) -> wall dict or None"""
    best, bd = None, None
    for w in proj.get("walls", []):
        cx, cy = w["center"][0], w["center"][1]
        hx, hy = w["half"][0], w["half"][1]
        r = math.radians(float(w.get("yaw", 0) or 0))
        dx, dy = px - cx, py - cy
        lx, ly = dx * math.cos(r) + dy * math.sin(r), -dx * math.sin(r) + dy * math.cos(r)
        ox, oy = max(0.0, abs(lx) - hx), max(0.0, abs(ly) - hy)
        d = math.hypot(ox, oy)
        if d <= margin and (bd is None or d < bd):
            best, bd = w, d
    return best


def load_project(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# =========================================================================================================== watcher
class LiveWatcher:
    """Tails poi_reg.log + geo_port_dbg\\<key>.json on a polling thread (Event.wait, no busy loop)."""

    def __init__(self, project_path, on_event=None, log_path=None, dbg_path=None, interval=0.5):
        self.project_path = project_path
        self.proj = load_project(project_path) if isinstance(project_path, str) else project_path
        self.key = self.proj["map"]
        self.frame = Frame(self.proj)
        self.on_event = on_event
        self.queue = queue.Queue()
        self.log_path = log_path or LOG_FILE
        self.dbg_path = dbg_path or os.path.join(DBG_DIR, self.key + ".json")
        self.interval = interval
        self._stop = threading.Event()
        self._thread = None
        self._pos = 0
        self._pid = None
        self._buf = ""
        self._dbg_mtime = None
        self._dbg_vals = {}
        self._reset_results()

    # ----------------------------------------------------------------------------------------------- lifecycle
    def start(self, from_start=False):
        if self._thread and self._thread.is_alive():
            return self
        if not from_start:
            self._skip_to_end()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="map_live_results", daemon=True)
        self._thread.start()
        return self

    def stop(self, timeout=2.0):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)
        self._thread = None

    def running(self):
        return bool(self._thread and self._thread.is_alive())

    def replay(self):
        """synchronous: read the whole log + dbg json from the start (tests / offline view) -> results()"""
        self._pos, self._pid, self._buf, self._dbg_mtime, self._dbg_vals = 0, None, "", None, {}
        self._reset_results()
        self.poll()
        if self._buf:                       # a last line without newline: take it in replay
            self._line(self._buf)
            self._buf = ""
        return self.results()

    def _run(self):
        while not self._stop.is_set():
            try:
                self.poll()
            except Exception as ex:          # never kill the thread on one bad read
                self._emit({"type": "watch_error", "source": "watcher", "raw": repr(ex)})
            self._stop.wait(self.interval)

    def _skip_to_end(self):
        try:
            self._pid = self._read_pid()
            self._pos = os.path.getsize(self.log_path)
        except OSError:
            self._pos = 0
        try:
            self._dbg_mtime = os.path.getmtime(self.dbg_path)
            self._dbg_vals = self._read_dbg()
            self._apply_anchor(self._dbg_vals)
        except (OSError, ValueError):
            pass

    # -------------------------------------------------------------------------------------------------- polling
    def poll(self):
        self._poll_log()
        self._poll_dbg()

    def _read_pid(self):
        with open(self.log_path, "rb") as f:
            m = RE_PID.match(f.readline(200).decode("utf-8", "replace"))
        return m.group(1) if m else None

    def _poll_log(self):
        try:
            size = os.path.getsize(self.log_path)
        except OSError:
            return
        pid = None
        try:
            pid = self._read_pid()
        except OSError:
            return
        if size < self._pos or (pid and self._pid and pid != self._pid):
            self._emit({"type": "log_reset", "source": "log", "raw": "",
                        "why": "truncated" if size < self._pos else "new pid %s" % pid})
            self._pos, self._buf = 0, ""
            self._pid = None
        if size == self._pos:
            return
        with open(self.log_path, "rb") as f:
            f.seek(self._pos)
            data = f.read(size - self._pos)
        self._pos += len(data)
        text = self._buf + data.decode("utf-8", "replace")
        lines = text.split("\n")
        self._buf = lines.pop()
        for ln in lines:
            self._line(ln.rstrip("\r"))

    def _read_dbg(self):
        with open(self.dbg_path, encoding="utf-8", errors="replace") as f:
            return json.load(f).get("values", {})

    def _poll_dbg(self):
        try:
            mt = os.path.getmtime(self.dbg_path)
        except OSError:
            return
        if mt == self._dbg_mtime:
            return
        try:
            vals = self._read_dbg()
        except (OSError, ValueError):
            return                           # half-written: try again next poll
        self._dbg_mtime = mt
        self._apply_anchor(vals)
        pre = self.key + "."
        for k in sorted(vals):
            v = vals[k]
            if not k.startswith(pre) or self._dbg_vals.get(k) == v:
                continue
            self._gate(k[len(pre):], str(v), "dbg")
        self._dbg_vals = vals

    def _apply_anchor(self, vals):
        m = re.search(r"anchor (-?[\d.]+) (-?[\d.]+) (-?[\d.]+)", str(vals.get(self.key + ".anchor", "")))
        if m:
            self.frame.set_anchor([float(m.group(i)) for i in (1, 2, 3)])

    # --------------------------------------------------------------------------------------------------- lines
    def _line(self, ln):
        if not ln.strip():
            return
        m = RE_PID.match(ln)
        if m:
            self._pid = m.group(1)
            self._emit({"type": "log_start", "source": "log", "raw": ln, "pid": m.group(1)})
            return
        if "in-match loop running" in ln:
            self._emit({"type": "match_start", "source": "log", "raw": ln})
            return
        if "back from a match" in ln:
            self._emit({"type": "match_end", "source": "log", "raw": ln})
            return
        c = RE_CRASH.search(ln)
        if c:
            ev = {"type": "crash", "source": "log", "raw": ln, "code": c.group(1), "at": c.group(2),
                  "where": c.group(3), "addr": c.group(4)}
            self._res["crashes"].append(ev)
            self._emit(ev)
            return
        s = RE_STATUS.search(ln)
        if s:
            self._status(s.group(1), s.group(2).strip(), ln)
            return
        if RE_SUM.search(ln) and "selftest" in ln:
            self._summary(ln[ln.find("walls"):], "log", ln)

    def _status(self, dvar, val, raw):
        mine = dvar.startswith("geo_%s_" % self.key)
        if mine and dvar.endswith("_yaw"):
            try:
                self.frame.yaw = float(val)
            except ValueError:
                pass
        if mine and dvar.endswith("_anchor"):
            p = val.replace(",", " ").split()
            if len(p) >= 3:
                try:
                    self.frame.set_anchor([float(v) for v in p[:3]])
                except ValueError:
                    pass
        if mine and dvar == "geo_%s_st" % self.key:
            body = val[len("selftest:"):].strip() if val.startswith("selftest:") else val
            if RE_SUM.match(body):
                self._summary(body, "log", raw)
            else:
                self._emit({"type": "selftest_progress", "source": "log", "raw": raw, "text": body})
            return
        if mine and dvar == "geo_%s_dbg" % self.key:
            g = RE_GEO.match(val)
            if g and g.group(1) == self.key:
                self._gate(g.group(2), g.group(3), "log", raw)
                return
            self._counter(val, "log", raw)
            return
        self._emit({"type": "status", "source": "log", "raw": raw, "dvar": dvar, "value": val, "mine": mine})

    def _counter(self, val, source, raw):
        c = RE_COUNT.match(val)
        if c:
            ev = {"type": c.group(1), "source": source, "raw": raw, "n": int(c.group(2)), "text": val}
            self._res[c.group(1)] = ev
            self._emit(ev)
            return True
        self._emit({"type": "dbg", "source": source, "raw": raw, "gate": "", "text": val})
        return False

    def _gate(self, gate, msg, source, raw=None):
        raw = raw if raw is not None else "%s.%s = %s" % (self.key, gate, msg)
        if gate == "selftest":
            if RE_SUM.search(msg):
                self._summary(msg, source, raw)
            else:
                self._emit({"type": "selftest_progress", "source": source, "raw": raw, "text": msg})
        elif gate == "selftest_walls":
            self._walls(msg, source, raw)
        elif gate == "selftest_badspots":
            self._badspots(msg, source, raw)
        elif gate == "selftest_doorway":
            d = parse_doorway(msg.split(": ", 1)[1] if ": " in msg else msg)
            d.update({"type": "doorway", "source": source, "raw": raw, "door": msg.split(":", 1)[0]})
            self._res["doorway"] = d
            self._emit(d)
        elif gate in ("unstuck", "zspawn") or RE_COUNT.match(msg):
            self._counter(msg if RE_COUNT.match(msg) else "%s 0: %s" % (gate, msg), source, raw)
        elif gate == "anchor":
            self._emit({"type": "dbg", "source": source, "raw": raw, "gate": gate, "text": msg})
        else:
            if gate.startswith("selftest"):
                self._res["notes"][gate] = msg
            self._emit({"type": "dbg", "source": source, "raw": raw, "gate": gate, "text": msg})

    # ------------------------------------------------------------------------------------------------- results
    def _reset_results(self):
        self._res = {"summary": None, "tiles": [], "badspots": [], "jumps": [], "doorway": None, "unstuck": None,
                     "zspawn": None, "crashes": [], "notes": {}}

    def results(self):
        r = copy.deepcopy(self._res)
        r.update({"key": self.key, "bo7map": self.proj.get("bo7map"), "anchor_bo7": list(self.frame.a7),
                  "anchor_bo3": list(self.frame.a3), "yaw": self.frame.yaw})
        return r

    def _place(self, ev, x, y, z=None):
        ev["pos_bo7"] = [x, y, z]
        ev["pos"] = self.frame.to_project(x, y, z)
        w = None
        if ev.get("box"):
            w = next((w for w in self.proj.get("walls", []) if w.get("id") == ev["box"]), None)
        if w is None:
            w = wall_at(self.proj, ev["pos"][0], ev["pos"][1])
        ev["wall"] = w["id"] if w else None
        if ev["pos"][2] is None and w:
            ev["pos"][2] = w["center"][2]
        return ev

    def _summary(self, text, source, raw):
        s = parse_summary(text)
        if not s:
            return
        self._res["summary"] = s
        if s.get("doorway"):
            self._res["doorway"] = dict(s["doorway"], type="doorway", source=source, raw=raw)
        ev = dict(s, type="selftest_summary", source=source, raw=raw)
        self._emit(ev)

    def _walls(self, text, source, raw):
        tiles = parse_tiles(text)
        if not tiles:
            self._emit({"type": "dbg", "source": source, "raw": raw, "gate": "selftest_walls", "text": text})
            return
        self._res["tiles"], self._res["jumps"] = [], []
        for t in tiles:
            ev = dict(t, type="wall_tile", source=source, raw=raw)
            if t["at"]:
                self._place(ev, *t["at"])
            else:
                ev.update({"pos": None, "pos_bo7": None, "wall": t["box"]})
            self._res["tiles"].append(ev)
            self._emit(ev)
            if t["jump"]:
                je = {"type": "jump", "source": source, "raw": raw, "box": ev.get("box"), "wall": ev.get("wall"),
                      "result": t["jump"]["result"], "peak": t["jump"]["peak"], "cls": t["cls"],
                      "pos": ev.get("pos"), "pos_bo7": ev.get("pos_bo7")}
                self._res["jumps"].append(je)
                self._emit(je)

    def _badspots(self, text, source, raw):
        self._res["badspots"] = []
        for b in parse_badspots(text):
            ev = self._place({"type": "badspot", "source": source, "raw": raw, "box": b["box"]}, b["x"], b["y"])
            self._res["badspots"].append(ev)
            self._emit(ev)

    def _emit(self, ev):
        ev.setdefault("t", time.time())
        if self.on_event:
            try:
                self.on_event(ev)
            except Exception:
                pass
        else:
            self.queue.put(ev)


def collect_results(project_path, log_path=None, dbg_path=None, on_event=None):
    """one-shot offline read (no thread) of poi_reg.log + geo_port_dbg\\<key>.json -> results dict"""
    w = LiveWatcher(project_path, on_event=on_event or (lambda ev: None), log_path=log_path, dbg_path=dbg_path)
    return w.replay()


# ========================================================================================================= auto-fix
RAISE_MIN = 48.0          # raise a jumped-over band top by at least this much
RAISE_PAD = 40.0          # ... or by the jump's peak over the top + this


def _wall_sources(host):
    try:
        import wall_piece_check as WPC          # its own loader (data\wall_sources\<host>.json)
        r = WPC.load_results(host)
        if r is not None:
            return r
    except Exception:
        pass
    try:
        with open(os.path.join(WALL_SOURCES, host + ".json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _dims(cls):
    try:
        return [float(v) for v in cls.split("x")[:3]]
    except (ValueError, AttributeError):
        return None


def _proven_alternative(ws, cls):
    """a proven-blocking class on the host at least as tall as cls, closest in size -> (cls, best) or None"""
    d0 = _dims(cls)
    best = None
    for c, info in (ws or {}).get("classes", {}).items():
        if c == cls or info.get("status") != "proven" or not info.get("best"):
            continue
        d = _dims(c)
        if not d or not d0:
            continue
        if d[2] + 0.5 < d0[2]:
            continue
        score = sum(abs(a - b) for a, b in zip(d, d0))
        if best is None or score < best[0]:
            best = (score, c, info["best"])
    return (best[1], best[2]) if best else None


def fix_walls(project_path, results=None, out=None, dry_run=True, log=print):
    """failed wall boxes -> per-wall actions; unless dry_run writes a COPY <name>_wallfix.json (or out).
    results: LiveWatcher, its results() dict, or None (= collect_results from the default log + dbg files).
    -> {"key", "host", "walls": {wall id: {"fails", "jumped", "classes", "actions": [...]}}, "store": {...},
        "wall_piece_check": [classes], "unmatched": [...], "out": path|None, "written": bool}
    Action kinds: switch_source (store key -> proven census brush; apply with wall_piece_check.apply(keys=[key],
    bo7map=host, write=True)), swap_class (proven class of the host instead), wall_piece_check (class never
    proven: run the checker), raise_top (band top up, capped at the room ceiling), cannot_raise, doorway_closed."""
    proj = load_project(project_path) if isinstance(project_path, str) else copy.deepcopy(project_path)
    if isinstance(results, LiveWatcher):
        results = results.results()
    if results is None:
        results = collect_results(project_path if isinstance(project_path, str) else proj)
    key, host = proj["map"], proj.get("bo7map", "")
    walls = {w["id"]: w for w in proj.get("walls", [])}
    rooms = {r["id"]: r for r in proj.get("rooms", [])}
    ws = _wall_sources(host)
    per = {}
    unmatched = []

    def rec(wid):
        return per.setdefault(wid, {"fails": 0, "blocks": 0, "jumped": [], "classes": set(), "srcs": set(),
                                    "boxes_named": False, "actions": []})

    for t in results.get("tiles", []):
        wid = t.get("wall") or t.get("box")
        if t.get("result") not in ("FAILS", "BLOCKS"):
            continue
        if not wid or wid not in walls:
            unmatched.append({"what": "tile " + str(t.get("result")), "pos": t.get("pos"), "box": t.get("box")})
            continue
        r = rec(wid)
        r["classes"].add(t["cls"])
        if t.get("src"):
            r["srcs"].add("%d %d" % (t["src"]["x"], t["src"]["y"]))
        if t["result"] == "FAILS":
            r["fails"] += 1
        else:
            r["blocks"] += 1
        if t.get("jump") and t["jump"]["result"] == "Fail":
            r["jumped"].append(t["jump"]["peak"])
    summ = results.get("summary") or {}
    for box, n in (summ.get("fail_boxes") or {}).items():          # named in the summary but no tile row parsed
        if box in walls and box not in per:
            rec(box)["fails"] += n
    for box in ((summ.get("jump") or {}).get("over") or []):
        if box in walls and not rec(box)["jumped"]:
            rec(box)["jumped"].append(None)
    for b in results.get("badspots", []):
        wid = b.get("wall") or b.get("box")
        if wid in walls and wid not in per:
            rec(wid)["fails"] += 1
        elif wid not in walls:
            unmatched.append({"what": "badspot", "pos": b.get("pos"), "box": b.get("box")})

    store, wpc = {}, set()
    for wid, r in sorted(per.items()):
        w = walls[wid]
        if r["fails"]:
            for cls in sorted(r["classes"]) or ["?"]:
                c = (ws or {}).get("classes", {}).get(cls) if cls != "?" else None
                st = c.get("status") if c else None
                if st == "proven" and c.get("best"):
                    bx = c["best"].split()[:2]
                    if any(s == " ".join(bx) for s in r["srcs"]):
                        act = {"kind": "swap_class", "class": cls,
                               "why": "the proven source %s itself let the player through here" % c["best"]}
                        alt = _proven_alternative(ws, cls)
                        if alt:
                            act.update({"to_class": alt[0], "source": alt[1]})
                        else:
                            act = {"kind": "wall_piece_check", "class": cls,
                                   "why": "proven source still fails here; re-run the checker (host dead zone?)"}
                            wpc.add(cls)
                    else:
                        sk = "%s_src_%s" % (key, cls)
                        store[sk] = c["best"]
                        act = {"kind": "switch_source", "class": cls, "store_key": sk, "source": c["best"],
                               "was": sorted(r["srcs"]),
                               "why": "player went through; %s is proven to block on %s" % (c["best"], host)}
                elif st in ("none_block", "missing"):
                    alt = _proven_alternative(ws, cls)
                    if alt:
                        act = {"kind": "swap_class", "class": cls, "to_class": alt[0], "source": alt[1],
                               "why": "player went through; class %s is %s on %s" % (cls, st, host)}
                    else:
                        act = {"kind": "wall_piece_check", "class": cls,
                               "why": "class %s is %s on %s and no proven class to swap to" % (cls, st, host)}
                        wpc.add(cls)
                else:
                    act = {"kind": "wall_piece_check", "class": cls,
                           "why": "player went through; class %s never proven on %s (%s)"
                                  % (cls, host, "no wall_sources file" if ws is None else (st or "not tested"))}
                    if cls != "?":
                        wpc.add(cls)
                r["actions"].append(act)
        if r["jumped"]:
            z0, z1 = [float(v) for v in (w.get("band") or [w["center"][2] - w["half"][2],
                                                         w["center"][2] + w["half"][2]])]
            room = rooms.get(w.get("room"))
            ceil = float(room["bounds"].get("ceiling_z", z1 + 256)) if room else z1 + 256
            peaks = [p for p in r["jumped"] if p is not None]
            want = z1 + max(RAISE_MIN, (max(peaks) + RAISE_PAD) if peaks else RAISE_MIN)
            new = min(want, ceil)
            if new <= z1 + 1:
                r["actions"].append({"kind": "cannot_raise", "top": z1, "ceiling": ceil,
                                     "why": "jumped over but the top is already at the room ceiling"})
            else:
                r["actions"].append({"kind": "raise_top", "top": z1, "new_top": round(new, 1), "ceiling": ceil,
                                     "capped": new < want, "peak": max(peaks) if peaks else None,
                                     "why": "player jumped over (peak %s vs top)" % (max(peaks) if peaks else "?")})
    dw = results.get("doorway") or {}
    for box in dw.get("boxes", []) if dw.get("result") == "Fail" else []:
        if box in walls:
            rec(box)["actions"].append({"kind": "doorway_closed", "why": "doorway pass check: this wall closes "
                                        "the doorway - shorten or move it by hand"})

    report = {"key": key, "host": host, "wall_sources": None if ws is None else os.path.join(WALL_SOURCES, host + ".json"),
              "walls": {}, "store": store, "wall_piece_check": sorted(wpc), "unmatched": unmatched,
              "out": None, "written": False, "dry_run": dry_run}
    for wid, r in sorted(per.items()):
        if not r["actions"]:
            continue
        report["walls"][wid] = {"fails": r["fails"], "blocks": r["blocks"], "jumped": len(r["jumped"]),
                                "classes": sorted(r["classes"]), "sources": sorted(r["srcs"]), "actions": r["actions"]}
    if not dry_run and report["walls"]:
        new = copy.deepcopy(proj)
        for w in new.get("walls", []):
            info = report["walls"].get(w["id"])
            if not info:
                continue
            for a in info["actions"]:
                if a["kind"] == "raise_top":
                    w["band"] = [float((w.get("band") or [w["center"][2] - w["half"][2]])[0]), a["new_top"]]
                elif a["kind"] == "swap_class":
                    w["tile_class"] = a.get("to_class")
            w["wallfix"] = {"made": time.strftime("%Y-%m-%d %H:%M"), "actions": info["actions"]}
        new["wallfix"] = {"made": time.strftime("%Y-%m-%d %H:%M"),
                          "from": project_path if isinstance(project_path, str) else "", "store": store,
                          "wall_piece_check": sorted(wpc),
                          "note": "store keys apply via wall_piece_check.apply(keys=[key], bo7map=host, write=True); "
                                  "tile_class is a proposal for the plan builder"}
        new.setdefault("log", []).append("%s wallfix: %d wall(s) changed" % (time.strftime("%Y-%m-%d %H:%M"),
                                                                             len(report["walls"])))
        if not out:
            base = project_path if isinstance(project_path, str) else os.path.join(os.getcwd(), key + ".json")
            out = os.path.splitext(base)[0] + "_wallfix.json"
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(new, f, indent=1)
        report["out"], report["written"] = out, True
    for wid, info in report["walls"].items():
        for a in info["actions"]:
            log("  %s: %s - %s" % (wid, a["kind"], a["why"]))
    if report["written"]:
        log("wrote %s" % report["out"])
    elif report["walls"]:
        log("dry run: %d wall(s) with actions" % len(report["walls"]))
    else:
        log("no failed walls in the results")
    return report


# ================================================================================================================ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("replay", "fix"):
        p = sub.add_parser(n)
        p.add_argument("project")
        p.add_argument("--log")
        p.add_argument("--dbg")
        if n == "fix":
            p.add_argument("--write", action="store_true")
            p.add_argument("--out")
    a = ap.parse_args(argv)
    evs = []
    res = collect_results(a.project, a.log, a.dbg, on_event=evs.append)
    if a.cmd == "replay":
        for ev in evs:
            if ev["type"] in ("status", "dbg"):
                continue
            print(ev["type"], {k: v for k, v in ev.items() if k not in ("raw", "t", "type", "source")})
        print("summary:", res["summary"])
        return 0
    fix_walls(a.project, res, out=a.out, dry_run=not a.write)
    return 0


if __name__ == "__main__":
    sys.exit(main())
