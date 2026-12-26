"""Blackwing HUD Maker - move and restyle our BO7 HUD pieces on a real match screenshot, then write them to the mod.
Double-click "Blackwing HUD Maker" (or: pyw -3.12 hud_maker.pyw). main pc helper HUD MAKER, 11-29.

Pieces (all in cod25\\kronos\\mods\\blackwing_menu):
  - zombie counter, BO3 top-right block   lua\\blackwing_qol_post.lua  (B3 table, bw_zcount_x/_y/_style defaults)
  - zombie counter, HUD theme box         lua\\blackwing_qol_post.lua  (STYLES table, one box per Kronos HUD theme)
  - HITS row damage per hit               scripts\\zm_blackwing_qol.gsc (getdvarint("bw_qol_hitdmg", 45) + fallback)
  - counter on by default                 scripts\\zm_blackwing_qol.gsc (bw_qol_default("bw_zcount", "1"))
  - perk row                              lua\\blackwing_menu_post.lua (step / size / cols, top y 948)
  - TEST MODE tag                         lua\\blackwing_testmode_post.lua (W, H, y, text size, colours)
What it writes: ONLY the numbers / colours / dvar defaults that data\\hud\\hud.json names with a pattern; never logic.
Put it in the game: re-reads the files, refuses on a pattern that no longer matches exactly or a value someone else changed
meanwhile, stages the new text, runs the checks (lupa: the Lua loads with the same globals as before + a mock-LUI run
of the counter / tag that must draw where the tool says; acts gscc + 0 GetZero for the GSC; the existing
hud_themes_smoke.py mock), backs up to <backups>\\<MMDD_HHMM>_hudmaker\\ (RESTORE.txt) and only then copies.
It never starts or touches the game.

Command line (no window):  python hud_maker.pyw --cli status | check | set id.field=value ... [--write] | restore <dir>
The last line printed by write/set/check is "RESULT <json>".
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
import datetime
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import game_targets as GT  # noqa: E402  (12-01 claude-cod-coverage: one target list, data\game_targets.json)
try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    import bw_paths
    WORKBENCH = bw_paths.workbench()
    KRONOS = bw_paths.kronos()
    BACKUP_ROOT = os.environ.get("BW_HUDMAKER_BACKUP") or bw_paths.backups()
    ACTS = bw_paths.acts()
except ImportError:
    bw_paths = None
    WORKBENCH = os.path.dirname(HERE)
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
    BACKUP_ROOT = os.environ.get("BW_HUDMAKER_BACKUP") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups")
    ACTS = os.path.join(KRONOS, "tools", "acts.exe")
KRONOS = os.environ.get("BW_HUDMAKER_KRONOS") or KRONOS   # tests: a copy of the mod folder
DATA_DIR = os.path.join(WORKBENCH, "data", "hud")
SPEC_PATH = os.path.join(DATA_DIR, "hud.json")
LOG_PATH = os.path.join(os.path.dirname(KRONOS), "poi_reg.log")
SMOKE = os.path.join(HERE, "hud_themes_smoke.py")
APP = "Blackwing HUD Maker"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
W1080, H1080 = 1920, 1080

try:  # perk wall (12-01): the Lua maths lives in tools/perk_wall.py, one copy
    from perk_wall import lua_wall as _perk_wall, live_perk_count as _live_perk_count
except ImportError:
    _perk_wall = None
    _live_perk_count = None

COLOR_RE = re.compile(r"^C\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)\s*\)$")


# ===================================================================================================== core (no Tk)
def load_spec():
    with open(SPEC_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def file_abs(spec, fid):
    return os.path.join(KRONOS, spec["files"][fid])


def read_text(p):
    with open(p, encoding="utf-8", newline="") as fh:
        return fh.read()


def write_text(p, t):
    tmp = p + ".hudmaker.tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(t)
    os.replace(tmp, p)


def all_settings(spec):
    """hud.json settings + one 'tc_<key>' setting per theme counter box (STYLES entry)"""
    out = dict(spec["settings"])
    seen = set()
    for th in spec["themes"]:
        k = th["counter"]
        if k in seen:
            continue
        seen.add(k)
        out["tc_" + k] = {"file": "qol", "label": "Counter box for HUD theme '%s'" % (th["name"]),
                          "pattern": spec["theme_counter_pattern"].replace("{key}", re.escape(k)),
                          "fields": dict(spec["theme_counter_fields"]), "theme_key": k}
    return out


def patterns(s):
    p = s["pattern"]
    return p if isinstance(p, list) else [p]


def ftype(kind):
    return kind.split(":")[0]


def parse_raw(kind, raw):
    t = ftype(kind)
    if t == "int":
        return int(raw)
    if t == "float":
        return float(raw)
    if t == "bool01":
        return raw == "1"
    if t == "bool":
        return raw == "true"
    if t == "rgb":
        if raw == "WHITE":
            return (1.0, 1.0, 1.0)
        if raw == "BLACK" or raw == "0":
            return (0.0, 0.0, 0.0)
        m = COLOR_RE.match(raw.strip())
        if not m:
            raise ValueError("colour %r" % raw)
        return tuple(float(x) for x in m.groups())
    return raw  # choice / text


def _num(x):
    s = ("%.3f" % float(x)).rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def fmt_val(kind, v, old_raw=None):
    """value -> source text; keeps the old spelling when the value did not change (WHITE stays WHITE)"""
    if old_raw is not None:
        try:
            if values_equal(kind, parse_raw(kind, old_raw), v):
                return old_raw
        except ValueError:
            pass
    t = ftype(kind)
    if t == "int":
        return str(int(v))
    if t == "float":
        return _num(v)
    if t == "bool01":
        return "1" if v else "0"
    if t == "bool":
        return "true" if v else "false"
    if t == "rgb":
        r, g, b = (max(0.0, min(1.0, float(c))) for c in v)
        if (r, g, b) == (1.0, 1.0, 1.0):
            return "WHITE"
        return "C(%s, %s, %s)" % (_num(r), _num(g), _num(b))
    return str(v)


def values_equal(kind, a, b):
    if ftype(kind) == "rgb":
        return all(abs(float(x) - float(y)) < 0.0006 for x, y in zip(a, b))
    if ftype(kind) == "float":
        return abs(float(a) - float(b)) < 1e-9
    return a == b


def validate(kind, v):
    """None = ok, else the problem"""
    parts = kind.split(":")
    t = parts[0]
    try:
        if t in ("int", "float"):
            x = int(v) if t == "int" else float(v)
            if t == "int" and float(v) != int(v):
                return "must be a whole number"
            if len(parts) >= 3 and not (float(parts[1]) <= x <= float(parts[2])):
                return "must be %s..%s" % (parts[1], parts[2])
        elif t == "choice":
            if v not in parts[1].split(","):
                return "must be one of " + parts[1]
        elif t == "text":
            if not isinstance(v, str) or any(c in v for c in '"\\\n\r'):
                return "no quotes, backslashes or new lines"
        elif t == "rgb":
            if len(v) != 3 or any(not (0 <= float(c) <= 1) for c in v):
                return "colour parts must be 0..1"
    except (TypeError, ValueError):
        return "not a valid value"
    return None


def read_values(spec, texts):
    """texts {fid: str} -> values {sid: {field: val}}, raws {sid: {field: raw}}, problems [str]"""
    vals, raws, probs = {}, {}, []
    for sid, s in all_settings(spec).items():
        t = texts.get(s["file"])
        if t is None:
            probs.append("%s: file %s not read" % (sid, s["file"]))
            continue
        got = None
        for p in patterns(s):
            ms = list(re.finditer(p, t))
            want = s.get("count", 1)
            if len(ms) != want:
                probs.append("%s: pattern found %d times in %s (want %d) - the file changed shape; that setting is "
                             "read-only until hud.json is updated" % (sid, len(ms), s["file"], want))
                got = None
                break
            for m in ms:
                cur = {f: m.group(f) for f in s["fields"]}
                if got is None:
                    got = cur
                elif cur != got:
                    probs.append("%s: the copies in %s disagree (%s vs %s)" % (sid, s["file"], got, cur))
        if got is None:
            continue
        try:
            vals[sid] = {f: parse_raw(k, got[f]) for f, k in s["fields"].items()}
            raws[sid] = got
        except ValueError as e:
            probs.append("%s: cannot read %s" % (sid, e))
            continue
        if s.get("theme_key"):  # extra read-only flags of the theme box
            m = re.search(patterns(s)[0], t)
            rest = m.group("rest") if m else ""
            vals[sid]["_flags"] = {"plate": "plate =" in rest, "accent": "accent =" in rest,
                                   "shadow": "shadow = true" in rest, "numFirst": "numFirst = true" in rest}
    return vals, raws, probs


def read_files(spec):
    texts = {}
    for fid in spec["files"]:
        p = file_abs(spec, fid)
        if os.path.isfile(p):
            texts[fid] = read_text(p)
    return texts


def apply_values(spec, texts, new_vals, base_vals=None):
    """returns new_texts, changes [(sid, field, old_raw, new_raw)], problems.
    base_vals: the values the editor started from; a field whose file value differs from base AND from the new
    value was changed by someone else meanwhile -> refused."""
    sets = all_settings(spec)
    cur_vals, cur_raws, probs = read_values(spec, texts)
    out = dict(texts)
    changes = []
    for sid, fields in new_vals.items():
        s = sets.get(sid)
        if s is None:
            probs.append("unknown setting " + sid)
            continue
        if sid not in cur_vals:
            if any(not f.startswith("_") for f in fields):
                probs.append("%s: cannot write (pattern not found)" % sid)
            continue
        want = {}
        for f, v in fields.items():
            if f.startswith("_") or f not in s["fields"]:
                continue
            kind = s["fields"][f]
            if ftype(kind) == "rgb":
                v = tuple(float(c) for c in v)
            bad = validate(kind, v)
            if bad:
                probs.append("%s.%s = %r: %s" % (sid, f, v, bad))
                continue
            cur = cur_vals[sid][f]
            if values_equal(kind, cur, v):
                continue
            if base_vals and sid in base_vals and f in base_vals[sid]:
                b = base_vals[sid][f]
                b = tuple(b) if ftype(kind) == "rgb" else b
                if not values_equal(kind, cur, b):
                    probs.append("%s.%s: changed in the file meanwhile (%r, you started from %r) - reload first"
                                 % (sid, f, cur, b))
                    continue
            want[f] = fmt_val(kind, v, cur_raws[sid][f])
        for a, b in s.get("same", []):
            if a in want or b in want:
                v = want.get(a, want.get(b))
                want[a] = want[b] = v
        if not want:
            continue
        t = out[s["file"]]
        for p in patterns(s):
            ms = list(re.finditer(p, t))
            pieces, last = [], 0
            for m in ms:
                spans = sorted((m.span(f), f) for f in want if m.span(f) != (-1, -1))
                for (a, b), f in spans:
                    pieces.append(t[last:a])
                    pieces.append(want[f])
                    last = b
            pieces.append(t[last:])
            t = "".join(pieces)
        out[s["file"]] = t
        for f, nr in want.items():
            changes.append((sid, f, cur_raws[sid][f], nr))
    return out, changes, probs


# ---------------------------------------------------------------- layout model (the same maths as the Lua)
ANCH = {"tl": (0, 0), "tr": (1, 0), "bl": (0, 1), "br": (1, 1), "tc": (0.5, 0)}


def theme_box(vals, key, nudge=True):
    tc = vals.get("tc_" + key)
    if not tc:
        return None
    ax, ay = ANCH.get(tc["a"], (0, 0))
    dx = vals.get("zcount_x", {}).get("v", 0) if nudge else 0
    dy = vals.get("zcount_y", {}).get("v", 0) if nudge else 0
    return (ax * W1080 + tc["l"] + dx, ay * H1080 + tc["t"] + dy, ax * W1080 + tc["r"] + dx, ay * H1080 + tc["b"] + dy)


def bo3_rows(vals, theme_key="default", rows=("ZOMBIES", "HITS")):
    """[(name, label_box, number_box)] in 1920x1080 pixels, like setBo3 in blackwing_qol_post.lua"""
    b = vals.get("b3")
    if not b:
        return []
    S = b["S"]
    right = W1080 - b["right_margin"] * S
    numW = b["digits"] * b["digit_width"] * S
    labW = b["label_width"] * S
    labX = right - numW - b["label_gap"] * S - labW
    y0 = b["top_y"] * S
    lh = b["line_height"] * S
    tc = vals.get("tc_" + theme_key) if theme_key and theme_key != "default" else None
    if tc and tc["a"] == "tr":   # trTop: under a top-right theme's round
        y0 = max(y0, tc["t"] + 6)
    dx, dy = vals.get("zcount_x", {}).get("v", 0), vals.get("zcount_y", {}).get("v", 0)
    y0 += dy
    out = []
    for i, name in enumerate(rows):
        t = y0 + i * lh
        lt = t + (lh - b["lsize"]) / 2 - 2
        nt = t + (lh - b["nsize"]) / 2 - 2
        out.append((name, (labX + dx, lt, labX + labW + dx, lt + b["lsize"] + 4),
                    (right - numW + dx, nt, right + dx, nt + b["nsize"] + 4)))
    return out


def tag_box(vals):
    w, h = vals["tm_box"]["w"], vals["tm_box"]["h"]
    y = vals["tm_y"]["y"]
    return (W1080 / 2 - w / 2, y, W1080 / 2 + w / 2, y + h)


def perk_layout(vals, pct=100, n=None):
    """(size, step, cols, lift) at PERK ICON SIZE pct %, the same maths as perkRowLayout in blackwing_menu_post.lua
    (11-29: Settings row bw_perk_scale 70 / 85 / 100 / 125 / 150; the row never gets wider than the 100 % row and
    icons above 100 % grow upward so the bottom edge stays put; past 40 perks the wall caps at 70 %, stops at
    3 rows, and hides the rest behind one "+N more" tile - see tools/perk_wall.py). n defaults to the live
    perk count: the cell size depends on how many perks there are, so a layout without n is meaningless."""
    pr = vals["perkrow"]
    step, size, cols = pr["step"], pr["size"], max(1, pr["cols"])
    if _perk_wall is None:  # perk_wall.py not installed yet: the old one-row maths
        sc = (pct or 100) / 100.0
        s2 = max(8, int(math.floor(size * sc + 0.5)))
        st2 = max(s2 + 1, int(math.floor(step * sc + 0.5)))
        c2 = max(1, (cols * step) // st2)
        return s2, st2, c2, max(0, s2 - size)
    if n is None:
        n = live_perk_count()
    w = _perk_wall(n, pct, step, size, cols, vals["perkrow_y"]["v"])
    return w["size"], w["step"], w["cols"], max(0, w["size"] - size)


def perk_wall(vals, n, pct=100):
    """The full wall for n perks: {"size","step","cols","shown","more","boxes","more_box","rows","top","bottom"}
    (boxes include the "+N more" tile when perks are hidden). Same maths as perkRowLayout; see perk_wall.py.
    Falls back to the old one-row maths (no tile) when perk_wall.py is missing."""
    pr = vals["perkrow"]
    step, size, cols = pr["step"], pr["size"], max(1, pr["cols"])
    if _perk_wall is None:  # old one-row maths, boxes built here (perk_boxes calls this)
        s2, st2, c2, lift = perk_layout(vals, pct, n)
        y = vals["perkrow_y"]["v"]
        boxes = []
        for i in range(n):
            col, row = i % c2, i // c2
            cnt = min(c2, n - row * c2)
            ix = (W1080 - cnt * st2) // 2 + col * st2
            iy = y - row * st2 - lift
            boxes.append((ix, iy, ix + s2, iy + s2))
        return {"size": s2, "step": st2, "cols": c2, "shown": n, "more": 0,
                "boxes": boxes, "more_box": None,
                "rows": (len(boxes) + c2 - 1) // c2 if boxes else 0,
                "top": min((b[1] for b in boxes), default=y), "bottom": y + s2}
    return _perk_wall(n, pct, step, size, cols, vals["perkrow_y"]["v"])


def live_perk_count():
    """How many perks the game has (data/research/icons.json counts.perk);
    12 when the file is absent, so old behaviour is the fallback, not a guess."""
    if _live_perk_count is not None:
        n = _live_perk_count(os.path.dirname(HERE))
        if n:
            return n
    return 12


def perk_boxes(vals, n, pct=100):
    """One box per drawn tile: the shown perk icons plus the "+N more" tile
    when perks are hidden (the tile is the last box). Callers that count
    icons should use perk_wall(vals, n, pct)["shown"] instead of len()."""
    return perk_wall(vals, n, pct)["boxes"]


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def piece_boxes(spec, vals, theme_key="default", perk_n=None, turned=False, perk_pct=100):
    """{piece id: box} for the warnings"""
    perk_n = live_perk_count() if perk_n is None else perk_n
    out = {}
    rows = ("ZOMBIES", "HITS", "TURNED") if turned else ("ZOMBIES", "HITS")
    out["bo3"] = union([r[1] for r in bo3_rows(vals, theme_key, rows)] + [r[2] for r in bo3_rows(vals, theme_key, rows)])
    out["theme_counter"] = theme_box(vals, theme_key)
    if "perkrow" in vals and "perkrow_y" in vals:
        out["perkrow"] = union(perk_boxes(vals, perk_n, perk_pct))
    if "tm_box" in vals and "tm_y" in vals:
        out["testtag"] = tag_box(vals)
    return out


def warnings(spec, vals, theme_key="default", style=None, perk_n=None, turned=False, bo7_hud=True, perk_pct=100):
    perk_n = live_perk_count() if perk_n is None else perk_n
    w = []
    boxes = piece_boxes(spec, vals, theme_key, perk_n, turned, perk_pct)
    style = style or vals.get("zcount_style", {}).get("v", "bo3")
    active = ["testtag", "perkrow", "bo3" if style == "bo3" else "theme_counter"]
    names = {p["id"]: p["name"] for p in spec["pieces"]}
    for pid in active:
        b = boxes.get(pid)
        if not b:
            continue
        if b[0] < 0 or b[1] < 0 or b[2] > W1080 or b[3] > H1080:
            w.append("%s goes off the screen" % names.get(pid, pid))
        if bo7_hud:
            for z in spec["nogo"]:
                if overlaps(b, z["rect"]):
                    w.append("%s overlaps BO7's %s" % (names.get(pid, pid), z["name"]))
    for i, a in enumerate(active):
        for c in active[i + 1:]:
            if boxes.get(a) and boxes.get(c) and overlaps(boxes[a], boxes[c]):
                w.append("%s overlaps %s" % (names.get(a, a), names.get(c, c)))
    if "perkrow_y" in vals:
        if vals["perkrow_y"]["v"] < spec["rules"]["perk_row_min_y"]:
            w.append("Perk row is above y %d: %s" % (spec["rules"]["perk_row_min_y"], spec["rules"]["perk_row_note"]))
    return w


# ---------------------------------------------------------------- checks
MOCK_LUA = r"""
local src, name, dv, themeKey = ...
local R = { els = {}, logs = {}, anims = {} }
local M = {}
local mt = { __index = function(t, k) return M[k] or function() end end }
local function mk(kind)
  local e = { __kind = kind, __kids = {} }
  setmetatable(e, mt)
  R.els[#R.els + 1] = e
  return e
end
function M.SetAnchorsAndPosition(self, ...) rawset(self, "__pos", { ... }) end
function M.addElement(self, c) table.insert(rawget(self, "__kids"), c); rawset(c, "__parent", self) end
function M.getParent(self) return rawget(self, "__parent") end
function M.setText(self, s) rawset(self, "__text", s) end
function M.SetFontSize(self, n) rawset(self, "__size", n) end
function M.SetRGB(self, c) rawset(self, "__rgb", c) end
function M.SetAlpha(self, a) rawset(self, "__alpha", a) end
function M.Wait(self, ms) local a = {}; R.anims[#R.anims + 1] = a; return a end
function M.closeTree(self) rawset(self, "__parent", nil); rawset(self, "__closed", true) end
local ROOT = mk("root")
rawset(ROOT, "__parent", {})
rawset(ROOT, "__pos", { 0, 0, 0, 0, 0, 0, 0, 0 })
LUI = { UIElement = { new = function() return mk("UIElement") end }, UIImage = { new = function() return mk("UIImage") end },
  UIStyledText = { new = function() return mk("UIStyledText") end }, GetRoot = function() return ROOT end }
Dvar = { GetDvarString = function(k) local v = dv[k]; if v == nil then return "" end; return v end }
Engine = { InFrontend = function() return false end }
KRONOS = { log = function(s) R.logs[#R.logs + 1] = tostring(s) end, gametype = function() return "zm" end }
local f, e = loadstring(src, name)
if not f then return { err = "syntax: " .. tostring(e) } end
local ok, e2 = pcall(f)
if not ok then return { err = "run: " .. tostring(e2) } end
local Q = rawget(_G, "BLACKWING_QOL")
if themeKey and themeKey ~= "" and type(Q) == "table" and Q.themeBuilt then
  local tr = mk("themeroot")
  tr:SetAnchorsAndPosition(0, 0, 0, 0, 0, 0, 0, 0)
  ROOT:addElement(tr)
  Q.themeBuilt(themeKey, tr, 0)
end
for i = 1, 6 do
  local l = R.anims; R.anims = {}
  for _, a in ipairs(l) do if a.onComplete then a.onComplete() end end
end
local function box(e)
  local p = rawget(e, "__parent")
  local px0, py0, px1, py1 = 0, 0, 1920, 1080
  if p and rawget(p, "__kind") ~= "root" and rawget(p, "__pos") then px0, py0, px1, py1 = box(p) end
  local q = rawget(e, "__pos") or { 0, 0, 0, 0, 0, 0, 0, 0 }
  local w, h = px1 - px0, py1 - py0
  return px0 + q[1] * w + q[5], py0 + q[3] * h + q[7], px0 + (1 - q[2]) * w + q[6], py0 + (1 - q[4]) * h + q[8]
end
local function attachedToRoot(e)
  local n = e
  for i = 1, 50 do
    if n == ROOT then return true end
    n = rawget(n, "__parent")
    if n == nil then return false end
  end
  return false
end
local out = { texts = {}, logs = R.logs }
for _, e in ipairs(R.els) do
  local t = rawget(e, "__text")
  if rawget(e, "__kind") == "UIStyledText" and t and t ~= "" and attachedToRoot(e) then
    local l, tp, r, b = box(e)
    out.texts[#out.texts + 1] = { text = t, size = rawget(e, "__size") or 0, l = l, t = tp, r = r, b = b, rgb = rawget(e, "__rgb") or -1,
      alpha = rawget(rawget(e, "__parent"), "__alpha") or 1 }
  end
end
return out
"""


def _lua():
    from lupa import lua51
    return lua51.LuaRuntime(unpack_returned_tuples=True)


def lua_load_globals(src, name):
    """(error or None, sorted new globals) for src run in an empty Lua 5.1 state"""
    L = _lua()
    fn = L.eval("function(s, n) local before = {} for k in pairs(_G) do before[k] = true end "
                "local f, e = loadstring(s, n); if not f then return 'syntax: ' .. tostring(e), {} end; "
                "local ok, e2 = pcall(f); local new = {} for k in pairs(_G) do if not before[k] then new[#new + 1] = tostring(k) end end "
                "if not ok then return 'run: ' .. tostring(e2), new end; return nil, new end")
    err, new = fn(src, name)
    return (None if err is None else str(err)), sorted(new.values()) if new is not None else []


def lua_mock(src, name, dvars, theme_key=None):
    L = _lua()
    dv = L.table_from(dvars)
    r = L.execute(MOCK_LUA, src, name, dv, theme_key or "")
    if r["err"]:
        return {"err": str(r["err"])}
    texts = []
    for i in range(1, len(r["texts"]) + 1):
        t = r["texts"][i]
        texts.append({k: (str(t[k]) if k == "text" else float(t[k])) for k in ("text", "size", "l", "t", "r", "b", "rgb", "alpha")})
    logs = [str(r["logs"][i]) for i in range(1, len(r["logs"]) + 1)]
    return {"err": None, "texts": texts, "logs": logs}


def _near(a, b, tol=0.51):
    return abs(float(a) - float(b)) <= tol


def mock_checks(spec, new_texts, vals):
    """mock-LUI runs: the counter / tag must draw where the tool's model says. [(name, ok, detail)]"""
    out = []
    if "qol" in new_texts and "b3" in vals:
        src = new_texts["qol"]
        m = lua_mock(src, "blackwing_qol_post.lua", {"bw_zleft": "24", "bw_qol_hits": "0 / 4"})
        if m["err"]:
            out.append(("mock: BO3 counter block", False, m["err"]))
        else:
            style = vals.get("zcount_style", {}).get("v", "bo3")
            want = bo3_rows(vals, "default")
            lab = [t for t in m["texts"] if t["text"] == "ZOMBIES"]
            num = [t for t in m["texts"] if t["text"] == "24"]
            if style != "bo3":
                ok = not lab and bool(num)
                out.append(("mock: counter style default 'theme' (BO7 plate top left)", ok,
                            "label texts %d, number %s" % (len(lab), num[:1])))
            elif not lab or not num or not want:
                out.append(("mock: BO3 counter block", False, "ZOMBIES / 24 not drawn (texts: %s)" % [t["text"] for t in m["texts"]][:8]))
            else:
                L0, N0 = lab[-1], num[-1]
                wl, wn = want[0][1], want[0][2]
                ok = all(_near(a, b) for a, b in zip((L0["l"], L0["t"], L0["r"], N0["l"], N0["r"]),
                                                     (wl[0], wl[1], wl[2], wn[0], wn[2])))
                ok = ok and L0["size"] == vals["b3"]["lsize"] and N0["size"] == vals["b3"]["nsize"]
                want_rgb = sum(int(math.floor(c * 255 + 0.5)) << sh for c, sh in zip(vals["b3"]["rgb"], (16, 8, 0)))
                ok = ok and int(L0["rgb"]) == want_rgb
                out.append(("mock: BO3 counter block draws where the tool shows it", ok,
                            "Lua: ZOMBIES x %.1f-%.1f y %.1f size %d, number x %.1f-%.1f | tool: x %.1f-%.1f y %.1f, number x %.1f-%.1f"
                            % (L0["l"], L0["r"], L0["t"], L0["size"], N0["l"], N0["r"], wl[0], wl[2], wl[1], wn[0], wn[2])))
            # one theme box (BO7 Blackwing) in 'theme' style
            m2 = lua_mock(src, "blackwing_qol_post.lua", {"bw_zleft": "24", "bw_zcount_style": "theme"}, "t11")
            tb = theme_box(vals, "t11")
            if m2["err"] or not tb:
                out.append(("mock: theme counter box (t11)", False, m2.get("err") or "no t11 box"))
            else:
                n2 = [t for t in m2["texts"] if t["text"] == "24"]
                ok = bool(n2) and tb[0] - 1 <= n2[-1]["l"] and n2[-1]["r"] <= tb[2] + 1 and tb[1] - 8 <= n2[-1]["t"] <= tb[3]
                out.append(("mock: theme counter (t11) inside its box", ok,
                            "number %s, box %s" % (("x %.0f-%.0f y %.0f" % (n2[-1]["l"], n2[-1]["r"], n2[-1]["t"])) if n2 else "-", tuple(round(x) for x in tb))))
    if "testmode" in new_texts and "tm_box" in vals:
        m = lua_mock(new_texts["testmode"], "blackwing_testmode_post.lua", {"bw_tm_active": "1"})
        if m["err"]:
            out.append(("mock: TEST MODE tag", False, m["err"]))
        else:
            tg = [t for t in m["texts"] if t["text"].startswith("TEST MODE")]
            want = tag_box(vals)
            ok = bool(tg) and _near(tg[-1]["l"], want[0]) and _near(tg[-1]["r"], want[2]) and _near(tg[-1]["t"], want[1] + 5) \
                and tg[-1]["size"] == vals["tm_font"]["v"]
            out.append(("mock: TEST MODE tag draws where the tool shows it", ok,
                        ("Lua: x %.0f-%.0f text top %.0f size %d | tool: x %.0f-%.0f top %.0f" %
                         (tg[-1]["l"], tg[-1]["r"], tg[-1]["t"], tg[-1]["size"], want[0], want[2], want[1] + 5)) if tg else "tag not drawn"))
    return out


def gsc_check(text, name):
    """(ok, detail) acts gscc -g bo7_19 + 0 GetZero; skipped (ok) without acts.exe"""
    if not ACTS or not os.path.isfile(ACTS):
        msg = getattr(bw_paths, "ACTS_MISSING_NOTE", "acts.exe not found") if bw_paths else "acts.exe not found"
        return True, "SKIPPED - " + msg
    st = tempfile.mkdtemp(prefix="hudmaker_gsc_")
    try:
        src = os.path.join(st, name)
        with open(src, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        base = os.path.join(st, os.path.splitext(name)[0])
        r = subprocess.run([ACTS, "-t", "gscc", "-g", "bo7_19", "-p", "pc", "-o", base, src], capture_output=True, text=True,
                           cwd=os.path.dirname(ACTS), timeout=600, creationflags=NOWIN)
        gscc = base + ".gscc"
        if r.returncode != 0 or not os.path.isfile(gscc):
            return False, ((r.stdout or "") + (r.stderr or "")).strip()[-600:]
        asm = base + "_asm"
        subprocess.run([ACTS, "-t", "gscd", "-a", "-o", asm, gscc], capture_output=True, text=True, cwd=os.path.dirname(ACTS),
                       timeout=600, creationflags=NOWIN)
        zero, files = 0, 0
        for root, _d, fs in os.walk(asm):
            for fn in fs:
                files += 1
                with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                    zero += len(re.findall(r"\bGetZero\b", fh.read()))
        return (zero == 0 and files > 0), "compiled %d bytes, GetZero %d (%d asm files)" % (os.path.getsize(gscc), zero, files)
    finally:
        shutil.rmtree(st, ignore_errors=True)


def run_smoke():
    if not os.path.isfile(SMOKE):
        return None
    try:
        r = subprocess.run([sys.executable.replace("pythonw.exe", "python.exe"), SMOKE], capture_output=True, text=True,
                           timeout=600, creationflags=NOWIN, cwd=HERE)
    except (OSError, subprocess.SubprocessError) as e:
        return False, "could not run: %s" % e
    tail = [ln for ln in (r.stdout or "").splitlines() if ln.strip()][-1:] or [(r.stderr or "").strip()[-200:]]
    return r.returncode == 0, "exit %d: %s" % (r.returncode, tail[0][:200])


def run_checks(spec, old_texts, new_texts, changed_fids, smoke=True, say=print):
    steps = []

    def step(name, ok, detail=""):
        steps.append({"step": name, "ok": bool(ok), "detail": detail})
        say("%s  %s%s" % ("OK  " if ok else "FAIL", name, ("  - " + detail) if detail else ""))
    try:
        import lupa  # noqa: F401
        have_lupa = True
    except ImportError:
        have_lupa = False
        step("lupa (Lua 5.1) available", False, "run with the Python that has lupa (py -3.12, or set Python 3.12 in Settings > Paths)")
    vals, _r, probs = read_values(spec, new_texts)
    for fid in sorted(changed_fids):
        name = os.path.basename(spec["files"][fid])
        if name.endswith(".lua") and have_lupa:
            e0, g0 = lua_load_globals(old_texts[fid], name)
            e1, g1 = lua_load_globals(new_texts[fid], name)
            ok = (e1 is None or (e0 is not None and e1.split(":")[0] == e0.split(":")[0] and not e1.startswith("syntax"))) \
                and g0 == g1
            step("lupa: %s loads, same globals as before" % name, ok,
                 "globals %s%s" % (",".join(g1) or "(none)", ("; error " + e1[:200]) if e1 else ""))
        elif name.endswith(".gsc"):
            ok, d = gsc_check(new_texts[fid], name)
            step("GSC compiles: %s (acts gscc -g bo7_19, 0 GetZero)" % name, ok, d)
    if have_lupa:
        for nm, ok, d in mock_checks(spec, {k: new_texts[k] for k in new_texts if k in ("qol", "testmode")}, vals):
            step(nm, ok, d)
    after_probs = [p for p in probs if "pattern found" in p]
    step("every hud.json pattern still matches after the edit", not after_probs, "; ".join(after_probs)[:300])
    if smoke:
        sm = run_smoke()
        if sm is not None:
            step("existing mock: hud_themes_smoke.py (11 HUD themes)", sm[0], sm[1])
    return steps


def backup(spec, fids):
    stamp = datetime.datetime.now().strftime("%m%d_%H%M%S")[:9]
    d = os.path.join(BACKUP_ROOT, "%s_hudmaker" % stamp[:9])
    n = 1
    while os.path.exists(d):
        n += 1
        d = os.path.join(BACKUP_ROOT, "%s_hudmaker_%d" % (stamp[:9], n))
    os.makedirs(d)
    man = {}
    for fid in fids:
        src = file_abs(spec, fid)
        rel = spec["files"][fid]
        dst = os.path.join(d, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        man[rel] = src
    with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"kronos": KRONOS, "files": man}, fh, indent=2)
    with open(os.path.join(d, "RESTORE.txt"), "w", encoding="utf-8") as fh:
        fh.write("HUD Maker backup %s. To put these files back: HUD Maker > Restore a backup, or\n"
                 "  python tools\\hud_maker.pyw --cli restore \"%s\"\nor copy each file back by hand:\n" % (stamp, d))
        for rel, src in man.items():
            fh.write("  %s  ->  %s\n" % (rel, src))
    return d


def restore(d, say=print):
    with open(os.path.join(d, "manifest.json"), encoding="utf-8") as fh:
        man = json.load(fh)
    spec = load_spec()
    rev = {v: k for k, v in spec["files"].items()}
    fids = [rev[rel] for rel in man["files"] if rel in rev]
    safety = backup(spec, fids)
    say("current files backed up first to " + safety)
    for rel, dst in man["files"].items():
        shutil.copy2(os.path.join(d, rel), dst)
        say("restored " + dst)
    return safety


import bw_put_in_game  # noqa: E402


@bw_put_in_game.guard("HUD Maker", "dict", when=lambda *a, **k: not k.get("dry"), log="say")
def write_values(new_vals, base_vals=None, smoke=True, dry=False, say=print):
    """the whole Put it in the game. Returns a RESULT dict."""
    spec = load_spec()
    old = read_files(spec)
    new, changes, probs = apply_values(spec, old, new_vals, base_vals)
    res = {"ok": False, "changes": [list(c) for c in changes], "problems": probs, "steps": [], "backup": None, "written": []}
    for p in probs:
        say("PROBLEM " + p)
    if probs:
        say("Nothing written: fix the problems above.")
        return res
    if not changes:
        say("Nothing to write: the mod already has these values.")
        res["ok"] = True
        return res
    for sid, f, a, b in changes:
        say("change %s.%s: %s -> %s" % (sid, f, a, b))
    fids = sorted({fid for fid in new if new[fid] != old[fid]})
    res["steps"] = run_checks(spec, old, new, fids, smoke=smoke, say=say)
    if not all(s["ok"] for s in res["steps"]):
        say("Nothing written: a check failed.")
        return res
    if dry:
        say("Checks passed (dry run: nothing written).")
        res["ok"] = True
        return res
    # last look: nobody changed the files while the checks ran
    for fid in fids:
        if read_text(file_abs(spec, fid)) != old[fid]:
            say("Nothing written: %s changed on disk while the checks ran - try again." % spec["files"][fid])
            return res
    res["backup"] = backup(spec, fids)
    say("backup: " + res["backup"])
    for fid in fids:
        write_text(file_abs(spec, fid), new[fid])
        res["written"].append(file_abs(spec, fid))
        say("written: " + file_abs(spec, fid))
    v2, _r, _p = read_values(spec, read_files(spec))
    bad = []
    for sid, f, _a, _b in changes:
        kind = all_settings(spec)[sid]["fields"][f]
        want = new_vals[sid][f]
        want = tuple(want) if ftype(kind) == "rgb" else want
        if not values_equal(kind, v2.get(sid, {}).get(f), want):
            bad.append("%s.%s" % (sid, f))
    res["ok"] = not bad
    say("read back: " + ("all values in the mod now" if not bad else "MISMATCH " + ", ".join(bad)))
    return res


def jsonable(vals):
    return {sid: {f: (list(v) if isinstance(v, tuple) else v) for f, v in fs.items() if not f.startswith("_")}
            for sid, fs in vals.items()}


def cli(argv):
    out = lambda s: print(s, flush=True)  # noqa: E731
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    spec = load_spec()
    if cmd == "status":
        vals, _raws, probs = read_values(spec, read_files(spec))
        for sid in sorted(vals):
            out("%-18s %s" % (sid, {k: v for k, v in vals[sid].items() if not k.startswith("_")}))
        for p in probs:
            out("PROBLEM " + p)
        for w in warnings(spec, vals):
            out("WARNING " + w)
        bx = piece_boxes(spec, vals)
        for k, b in bx.items():
            if b:
                out("box %-14s x %d-%d  y %d-%d" % (k, b[0], b[2], b[1], b[3]))
        return 1 if probs else 0
    if cmd == "check":
        t = read_files(spec)
        steps = run_checks(spec, t, t, list(t), smoke="--no-smoke" not in argv, say=out)
        ok = all(s["ok"] for s in steps)
        out("RESULT " + json.dumps({"ok": ok, "steps": steps}))
        return 0 if ok else 1
    if cmd == "restore":
        restore(argv[1], say=out)
        return 0
    if cmd in ("set", "write"):
        vals, _raws, _p = read_values(spec, read_files(spec))
        base = copy.deepcopy(jsonable(vals))
        new = {}
        rest = [a for a in argv[1:] if not a.startswith("--")]
        if "--values" in argv:
            with open(argv[argv.index("--values") + 1], encoding="utf-8") as fh:
                pend = json.load(fh)
            new, base = pend["values"], pend.get("base") or base
            rest = []
        sets = all_settings(spec)
        for a in rest:
            if a.endswith(".json") and os.path.isfile(a):
                continue
            k, v = a.split("=", 1)
            sid, f = k.split(".", 1) if "." in k else (k, "v")
            kind = sets[sid]["fields"][f]
            t = ftype(kind)
            if t == "int":
                if v.startswith(("+", "-")) and v[1:].isdigit() and v.startswith("+"):
                    v = vals[sid][f] + int(v[1:])
                else:
                    v = int(v)
            elif t == "float":
                v = float(v)
            elif t in ("bool", "bool01"):
                v = v.lower() in ("1", "true", "on", "yes")
            elif t == "rgb":
                v = parse_raw("rgb", v) if not v.startswith("#") else tuple(int(v[i:i + 2], 16) / 255 for i in (1, 3, 5))
            new.setdefault(sid, {})[f] = v
        res = write_values(new, base, smoke="--no-smoke" not in argv,
                           dry=(cmd == "set" and "--write" not in argv) or "--dry" in argv, say=out)
        out("RESULT " + json.dumps(res))
        return 0 if res["ok"] else 1
    out("unknown command " + cmd)
    return 2


# ===================================================================================================== window
def find_py():
    """a Python with lupa for the checks (the window itself may run without it)"""
    cands = [[sys.executable.replace("pythonw.exe", "python.exe")]] + (
        bw_paths.python312_candidates() if bw_paths else [["py", "-3.12"]])
    for c in cands:
        if len(c) == 1 and not os.path.isfile(c[0]):
            continue
        try:
            r = subprocess.run(c + ["-c", "import lupa"], capture_output=True, timeout=30, creationflags=NOWIN)
            if r.returncode == 0:
                return c
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def rgb_hex(c):
    return "#%02x%02x%02x" % tuple(int(round(max(0, min(1, x)) * 255)) for x in c)


def gui():
    import tkinter as tk
    from tkinter import colorchooser, messagebox, ttk

    BG, PANEL, FG, DIM, ACCENT, GOOD, WARN, BAD = ("#1b1f27", "#242a35", "#e8edf5", "#9aa5b8", "#38bdf8", "#4ade80",
                                                  "#fbbf24", "#f87171")
    CACHE = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or HERE, "BlackwingHudMaker")

    class App:
        def __init__(self, root):
            self.root = root
            self.spec = load_spec()
            self.sets = all_settings(self.spec)
            self.q = queue.Queue()
            self.busy = False
            self.py = None
            self.undo = []
            self.sel = "bo3"
            self.drag = None
            self.scale = 0.6
            self.bg_src = None
            self.bg_img = None
            root.title(APP)
            root.configure(bg=BG)
            root.geometry("1640x930")
            self.style()
            self.v_theme = tk.StringVar(value=self.spec["themes"][0]["name"])
            self.v_nogo = tk.BooleanVar(value=True)
            self.v_turned = tk.BooleanVar(value=False)
            self.v_perkn = tk.IntVar(value=live_perk_count())
            # 11-29 PERK ICON SIZE: preview the in-game Settings row (bw_perk_scale), hud.json "perk_scale"
            self.v_perkpct = tk.IntVar(value=int(self.spec.get("perk_scale", {}).get("default", 100)))
            self.v_drag_base = tk.BooleanVar(value=False)
            self.v_show = {p["id"]: tk.BooleanVar(value=True) for p in self.spec["pieces"]}
            self.v_preview_style = tk.StringVar(value="(mod default)")
            self.build_ui()
            self.load_bg()
            self.reload()
            threading.Thread(target=self._find_py, daemon=True).start()
            root.after(100, self.pump)

        # ------------------------------------------------------------ look
        def style(self):
            s = ttk.Style(self.root)
            try:
                s.theme_use("clam")
            except tk.TclError:
                pass
            s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, font=("Segoe UI", 10), bordercolor="#3a4252")
            s.configure("TFrame", background=BG)
            s.configure("P.TFrame", background=PANEL)
            s.configure("TLabel", background=BG, foreground=FG)
            s.configure("P.TLabel", background=PANEL, foreground=FG)
            s.configure("PDim.TLabel", background=PANEL, foreground=DIM, font=("Segoe UI", 9))
            s.configure("Head.TLabel", background=PANEL, font=("Segoe UI", 13, "bold"), foreground=ACCENT)
            s.configure("TButton", background="#334155", foreground=FG, padding=(10, 5))
            s.map("TButton", background=[("active", "#475569"), ("disabled", "#2a303b")], foreground=[("disabled", "#6b7487")])
            s.configure("Accent.TButton", background="#0e7490", font=("Segoe UI", 10, "bold"))
            s.map("Accent.TButton", background=[("active", "#0891b2"), ("disabled", "#2a303b")])
            s.configure("TCheckbutton", background=BG, foreground=FG)
            s.configure("P.TCheckbutton", background=PANEL, foreground=FG)
            s.configure("P.TRadiobutton", background=PANEL, foreground=FG)
            s.configure("TCombobox", fieldbackground=PANEL, foreground=FG, arrowcolor=FG)
            s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)])
            s.configure("TSpinbox", fieldbackground="#1b1f27", foreground=FG, arrowcolor=FG)
            s.configure("TEntry", fieldbackground="#1b1f27", foreground=FG, insertcolor=FG)
            self.root.option_add("*TCombobox*Listbox.background", PANEL)
            self.root.option_add("*TCombobox*Listbox.foreground", FG)

        def build_ui(self):
            r = self.root
            bar = ttk.Frame(r)
            bar.pack(fill="x", padx=10, pady=(8, 4))
            ttk.Label(bar, text="HUD theme:").pack(side="left")
            cb = ttk.Combobox(bar, textvariable=self.v_theme, state="readonly", width=24,
                              values=[t["name"] for t in self.spec["themes"]])
            cb.pack(side="left", padx=(4, 12))
            cb.bind("<<ComboboxSelected>>", lambda e: self.redraw())
            ttk.Label(bar, text="Counter style:").pack(side="left")
            cs = ttk.Combobox(bar, textvariable=self.v_preview_style, state="readonly", width=14,
                              values=["(mod default)", "bo3", "theme"])
            cs.pack(side="left", padx=(4, 12))
            cs.bind("<<ComboboxSelected>>", lambda e: self.redraw())
            for p in self.spec["pieces"]:
                ttk.Checkbutton(bar, text=p["name"].split(":")[-1].split("(")[0].strip(), variable=self.v_show[p["id"]],
                                command=self.redraw).pack(side="left", padx=3)
            ttk.Checkbutton(bar, text="No-go zones", variable=self.v_nogo, command=self.redraw).pack(side="left", padx=3)
            ttk.Checkbutton(bar, text="TURNED row", variable=self.v_turned, command=self.redraw).pack(side="left", padx=3)
            bar2 = ttk.Frame(r)
            bar2.pack(fill="x", padx=10, pady=(0, 4))
            # 12-01 claude-bo3-hud-snd-wpn: output game. BO7 = Put it in the game (unchanged); BO3 = the button writes a BO3
            # LUI widget + image GDT + zone lines (tools\hud_bo3_export.py) to D:\zm_bo7_staging\bo3_export\hud
            ttk.Label(bar2, text="Target:", foreground=DIM).pack(side="left", padx=(0, 2))
            self.v_target = tk.StringVar(value=GT.initial_target("hud_maker"))
            cb = ttk.Combobox(bar2, textvariable=self.v_target, values=GT.labels_for("hud_maker"),
                              state="readonly", width=5)
            cb.pack(side="left", padx=(0, 6))
            self.b_write = ttk.Button(bar2, text="Put it in the game", style="Accent.TButton", command=self.write)
            self.b_write.pack(side="left")
            cb.bind("<<ComboboxSelected>>", lambda e: self.b_write.config(
                text=("Write %s files" % self.v_target.get()) if self.v_target.get() != "BO7" else "Put it in the game"))
            ttk.Button(bar2, text="Check only", command=lambda: self.write(dry=True)).pack(side="left", padx=6)
            ttk.Button(bar2, text="Check game folders", command=lambda: __import__("kronos_folder_check").open_check(self.root, "images")).pack(side="left", padx=(0, 6))
            ttk.Button(bar2, text="Undo", command=self.do_undo).pack(side="left")
            ttk.Button(bar2, text="Reload from mod", command=self.reload).pack(side="left", padx=6)
            ttk.Button(bar2, text="Restore a backup...", command=self.restore_dlg).pack(side="left")
            ttk.Button(bar2, text="Counter lines from the last game log", command=self.show_log).pack(side="left", padx=6)
            self.status = ttk.Label(bar2, text="", foreground=DIM)
            self.status.pack(side="left", padx=10)

            body = ttk.Frame(r)
            body.pack(fill="both", expand=True, padx=10)
            left = ttk.Frame(body)
            left.pack(side="left", fill="both", expand=True)
            self.cv = tk.Canvas(left, bg="#000000", highlightthickness=0, width=1152, height=648)
            self.cv.pack(fill="both", expand=True)
            self.cv.bind("<Configure>", self.on_resize)
            self.cv.bind("<ButtonPress-1>", self.on_press)
            self.cv.bind("<B1-Motion>", self.on_drag)
            self.cv.bind("<ButtonRelease-1>", self.on_release)
            self.cv.bind("<MouseWheel>", self.on_wheel)
            r.bind("<Left>", lambda e: self.nudge(-1, 0, e))
            r.bind("<Right>", lambda e: self.nudge(1, 0, e))
            r.bind("<Up>", lambda e: self.nudge(0, -1, e))
            r.bind("<Down>", lambda e: self.nudge(0, 1, e))
            r.bind("<Control-z>", lambda e: self.do_undo())
            self.warn = tk.Text(left, height=5, bg=PANEL, fg=WARN, relief="flat", wrap="word", font=("Segoe UI", 9))
            self.warn.pack(fill="x", pady=(4, 0))
            self.out = tk.Text(left, height=9, bg=PANEL, fg=FG, relief="flat", wrap="word", font=("Consolas", 9))
            self.out.pack(fill="x", pady=(4, 8))
            self.side = ttk.Frame(body, style="P.TFrame", width=420)
            self.side.pack(side="left", fill="y", padx=(10, 0), pady=(0, 8))
            self.side.pack_propagate(False)
            ttk.Label(left, text="Click a piece to pick it, drag to move (arrow keys = 1 px, Shift = 10 px), mouse wheel = text size. "
                                 "Red hatched boxes = BO7's own HUD (keep out). Nothing changes in the mod until 'Put it in the game'.",
                      foreground=DIM).pack(anchor="w")

        # ------------------------------------------------------------ data
        def theme(self):
            for t in self.spec["themes"]:
                if t["name"] == self.v_theme.get():
                    return t
            return self.spec["themes"][0]

        def style_now(self):
            s = self.v_preview_style.get()
            return self.vals.get("zcount_style", {}).get("v", "bo3") if s == "(mod default)" else s

        def reload(self):
            texts = read_files(self.spec)
            self.vals, self.raws, probs = read_values(self.spec, texts)
            self.base = copy.deepcopy(self.vals)
            self.undo = []
            self.say("Read the mod files." + ("" if not probs else "  PROBLEMS:\n  " + "\n  ".join(probs)))
            self.redraw()
            self.build_side()

        def changes(self):
            n = []
            for sid, fs in self.vals.items():
                for f, v in fs.items():
                    if f.startswith("_"):
                        continue
                    if not values_equal(self.sets[sid]["fields"][f], v, self.base[sid][f]):
                        n.append((sid, f))
            return n

        def snapshot(self):
            self.undo.append(copy.deepcopy(self.vals))
            del self.undo[:-200]

        def do_undo(self):
            if self.undo:
                self.vals = self.undo.pop()
                self.redraw()
                self.build_side()

        def setv(self, sid, f, v, snap=True):
            if sid not in self.vals:
                return
            kind = self.sets[sid]["fields"][f]
            if validate(kind, v):
                return
            if snap:
                self.snapshot()
            self.vals[sid][f] = v
            for a, b in self.sets[sid].get("same", []):
                if f in (a, b):
                    self.vals[sid][a] = self.vals[sid][b] = v

        # ------------------------------------------------------------ canvas
        def load_bg(self):
            p = os.path.join(DATA_DIR, self.spec.get("background", ""))
            try:
                from PIL import Image
                self.bg_src = Image.open(p).convert("RGB")
            except Exception:  # noqa: BLE001
                self.bg_src = None

        def on_resize(self, e):
            s = min(e.width / W1080, e.height / H1080)
            if abs(s - self.scale) > 0.001:
                self.scale = s
                self.bg_img = None
                self.redraw()

        def X(self, v):
            return v * self.scale

        def rect(self, b, **kw):
            return self.cv.create_rectangle(self.X(b[0]), self.X(b[1]), self.X(b[2]), self.X(b[3]), **kw)

        def text(self, x, y, s, size, color, anchor, tags, shadow=False):
            f = ("Segoe UI", -max(6, int(round(size * self.scale * 0.92))), "bold")
            if shadow:
                self.cv.create_text(self.X(x) + max(1, 2 * self.scale), self.X(y) + max(1, 2 * self.scale), text=s,
                                    fill="#000000", font=f, anchor=anchor, tags=tags)
            self.cv.create_text(self.X(x), self.X(y), text=s, fill=color, font=f, anchor=anchor, tags=tags)

        def redraw(self):
            cv = self.cv
            cv.delete("all")
            if self.bg_src is not None:
                if self.bg_img is None:
                    from PIL import Image, ImageEnhance, ImageTk
                    im = self.bg_src.resize((max(1, int(W1080 * self.scale)), max(1, int(H1080 * self.scale))), Image.BILINEAR)
                    im = ImageEnhance.Brightness(im).enhance(0.55)
                    self.bg_img = ImageTk.PhotoImage(im)
                cv.create_image(0, 0, image=self.bg_img, anchor="nw")
            else:
                cv.create_rectangle(0, 0, self.X(W1080), self.X(H1080), fill="#20242c", outline="")
                cv.create_text(self.X(960), self.X(540), text="(no screenshot: install Pillow)", fill=DIM)
            th = self.theme()
            bo7 = th["id"] == ""
            if self.v_nogo.get():
                for z in self.spec["nogo"]:
                    self.rect(z["rect"], outline="#ef4444", width=1, fill="#ef4444" if bo7 else "", stipple="gray25" if bo7 else "",
                              dash=() if bo7 else (3, 3))
                    cv.create_text(self.X(z["rect"][0]) + 3, self.X(z["rect"][3]) - 2, text=z["name"], anchor="sw",
                                   fill="#fca5a5", font=("Segoe UI", 8))
                if not bo7:
                    cv.create_text(self.X(960), self.X(1060), text="Theme '%s' replaces BO7's HUD: the red zones are dashed (BO7 HUD only)"
                                   % th["name"], fill="#fca5a5", font=("Segoe UI", 9))
            style = self.style_now()
            v = self.vals
            sel_box = None
            if self.v_show["perkrow"].get() and "perkrow" in v and "perkrow_y" in v:
                pal = ["#d81b28", "#1f6feb", "#e8611a", "#16a34a", "#a855f7", "#eab308"]
                for i, b in enumerate(perk_boxes(v, max(1, self.v_perkn.get()), self.v_perkpct.get())):
                    self.rect(b, fill=pal[i % len(pal)], outline="#ffffff", tags=("perkrow",))
                if self.sel == "perkrow":
                    sel_box = union(perk_boxes(v, max(1, self.v_perkn.get()), self.v_perkpct.get()))
            if self.v_show["theme_counter"].get() and style == "theme":
                key = th["counter"]
                tc, b = v.get("tc_" + key), theme_box(v, key)
                if tc and b:
                    fl = tc.get("_flags", {})
                    if fl.get("plate"):
                        self.rect(b, fill="#0a0f14", stipple="gray50", outline="", tags=("theme_counter",))
                    if fl.get("accent"):
                        self.rect((b[0], b[1], b[0] + 4, b[3]), fill="#dc2626", outline="", tags=("theme_counter",))
                    if not fl.get("plate"):
                        self.rect(b, outline="#94a3b8", dash=(2, 3), tags=("theme_counter",))
                    pad = 12 if fl.get("accent") else (8 if fl.get("plate") else 0)
                    cy = (b[1] + b[3]) / 2
                    if fl.get("numFirst"):
                        self.text(b[0] + pad, cy, "24", tc["nsize"], rgb_hex(tc["nrgb"]), "w", ("theme_counter",), fl.get("shadow"))
                        self.text(b[0] + pad + 2 * tc["nsize"] * 0.62 + 10, cy, tc["label"], tc["lsize"], rgb_hex(tc["lrgb"]), "w",
                                  ("theme_counter",), fl.get("shadow"))
                    else:
                        self.text(b[2] - pad, cy, "24", tc["nsize"], rgb_hex(tc["nrgb"]), "e", ("theme_counter",), fl.get("shadow"))
                        self.text(b[0] + pad, cy, tc["label"], tc["lsize"], rgb_hex(tc["lrgb"]), "w", ("theme_counter",), fl.get("shadow"))
                    if self.sel == "theme_counter":
                        sel_box = b
            if self.v_show["bo3"].get() and style == "bo3" and "b3" in v:
                rows = ("ZOMBIES", "HITS", "TURNED") if self.v_turned.get() else ("ZOMBIES", "HITS")
                demo = {"ZOMBIES": "24", "HITS": "0 / 4", "TURNED": "1 / 4"}
                col = rgb_hex(v["b3"]["rgb"])
                sh = v.get("b3_shadow", {}).get("v", True)
                rr = bo3_rows(v, th["counter"], rows)
                for name, lb, nb in rr:
                    self.text((lb[0] + lb[2]) / 2, (lb[1] + lb[3]) / 2, name, v["b3"]["lsize"], col, "center", ("bo3",), sh)
                    self.text((nb[0] + nb[2]) / 2, (nb[1] + nb[3]) / 2, demo[name], v["b3"]["nsize"], col, "center", ("bo3",), sh)
                hb = union([x[1] for x in rr] + [x[2] for x in rr])
                if hb:
                    self.rect(hb, outline="", fill="", tags=("bo3",))
                    self.cv.tag_lower(self.rect(hb, outline="", fill="#000000", stipple="gray12", tags=("bo3",)))
                if self.sel == "bo3":
                    sel_box = hb
            if self.v_show["testtag"].get() and "tm_box" in v and "tm_y" in v:
                b = tag_box(v)
                self.rect(b, fill=rgb_hex(v["tm_plate"]["v"]), outline="", tags=("testtag",))
                self.text(960, b[1] + 5 + (b[3] - b[1] - 8) / 2, "TEST MODE  -  GOD + 500000 PTS", v["tm_font"]["v"],
                          rgb_hex(v["tm_text"]["v"]), "center", ("testtag",))
                if self.sel == "testtag":
                    sel_box = b
            if sel_box:
                self.rect((sel_box[0] - 3, sel_box[1] - 3, sel_box[2] + 3, sel_box[3] + 3), outline=ACCENT, width=2, dash=(4, 2))
                cv.create_text(self.X(sel_box[0]), self.X(sel_box[1]) - 6, anchor="sw", fill=ACCENT, font=("Segoe UI", 9, "bold"),
                               text="x %d  y %d  (%d x %d)" % (sel_box[0], sel_box[1], sel_box[2] - sel_box[0], sel_box[3] - sel_box[1]))
            self.update_status(th, style)

        def update_status(self, th, style):
            ws = warnings(self.spec, self.vals, th["counter"], style, max(1, self.v_perkn.get()), self.v_turned.get(), th["id"] == "",
                          self.v_perkpct.get())
            self.warn.delete("1.0", "end")
            self.warn.insert("end", ("\n".join("! " + w for w in ws)) if ws else "No overlaps: every piece is clear of BO7's HUD and of each other.")
            self.warn.configure(fg=WARN if ws else GOOD)
            n = len(self.changes())
            self.status.configure(text=("%d change(s) not written yet" % n) if n else "Same as the mod",
                                  foreground=WARN if n else DIM)

        # ------------------------------------------------------------ mouse
        def hit(self, x, y):
            for tag in ("testtag", "bo3", "theme_counter", "perkrow"):
                for it in self.cv.find_overlapping(x - 2, y - 2, x + 2, y + 2):
                    if tag in self.cv.gettags(it):
                        return tag
            return None

        def on_press(self, e):
            self.cv.focus_set()
            t = self.hit(e.x, e.y)
            if t:
                if t != self.sel:
                    self.sel = t
                    self.build_side()
                self.snapshot()
                self.drag = {"x": e.x, "y": e.y, "dx": 0, "dy": 0, "start": copy.deepcopy(self.vals)}
            self.redraw()

        def move_piece(self, pid, dx, dy, start):
            v = self.vals
            if pid == "bo3":
                if self.v_drag_base.get():
                    S = start["b3"]["S"]
                    v["b3"]["right_margin"] = int(round(start["b3"]["right_margin"] - dx / S))
                    v["b3"]["top_y"] = int(round(start["b3"]["top_y"] + dy / S))
                else:
                    v["zcount_x"]["v"] = start["zcount_x"]["v"] + dx
                    v["zcount_y"]["v"] = start["zcount_y"]["v"] + dy
            elif pid == "theme_counter":
                k = "tc_" + self.theme()["counter"]
                if k in v:
                    for f, d in (("l", dx), ("r", dx), ("t", dy), ("b", dy)):
                        v[k][f] = start[k][f] + d
            elif pid == "perkrow":
                v["perkrow_y"]["v"] = max(0, min(1080, start["perkrow_y"]["v"] + dy))
            elif pid == "testtag":
                y = max(0, min(1000, start["tm_y"]["y"] + dy))
                v["tm_y"]["y"] = v["tm_y"]["y2"] = y

        def on_drag(self, e):
            if not self.drag:
                return
            dx = int(round((e.x - self.drag["x"]) / self.scale))
            dy = int(round((e.y - self.drag["y"]) / self.scale))
            self.move_piece(self.sel, dx, dy, self.drag["start"])
            self.redraw()

        def on_release(self, e):
            if self.drag:
                if self.vals == self.drag["start"] and self.undo:
                    self.undo.pop()
                self.drag = None
                self.build_side()

        def nudge(self, dx, dy, e):
            if isinstance(self.root.focus_get(), (tk.Entry, ttk.Entry, ttk.Spinbox, ttk.Combobox)):
                return
            k = 10 if (e.state & 0x1) else 1
            self.snapshot()
            self.move_piece(self.sel, dx * k, dy * k, copy.deepcopy(self.vals))
            self.redraw()
            self.build_side()

        def on_wheel(self, e):
            d = 1 if e.delta > 0 else -1
            v = self.vals
            self.snapshot()
            if self.sel == "bo3" and "b3" in v:
                v["b3"]["lsize"] = max(8, min(80, v["b3"]["lsize"] + d))
                v["b3"]["nsize"] = max(8, min(80, v["b3"]["nsize"] + d))
            elif self.sel == "theme_counter":
                k = "tc_" + self.theme()["counter"]
                if k in v:
                    v[k]["lsize"] = max(6, min(80, v[k]["lsize"] + d))
                    v[k]["nsize"] = max(6, min(80, v[k]["nsize"] + d))
            elif self.sel == "perkrow":
                gap = v["perkrow"]["step"] - v["perkrow"]["size"]
                v["perkrow"]["size"] = max(8, min(200, v["perkrow"]["size"] + d))
                v["perkrow"]["step"] = v["perkrow"]["size"] + gap
            elif self.sel == "testtag":
                v["tm_font"]["v"] = max(6, min(80, v["tm_font"]["v"] + d))
            self.redraw()
            self.build_side()

        # ------------------------------------------------------------ side panel
        def side_rows(self):
            p = self.sel
            if p == "bo3":
                return ("Zombie counter: BO3 block", "blackwing_qol_post.lua + zm_blackwing_qol.gsc",
                        [("zcount_on", None), ("zcount_style", None), ("zcount_x", None), ("zcount_y", None),
                         ("b3", "lsize"), ("b3", "nsize"), ("b3", "rgb"), ("b3_shadow", None), ("b3", "right_margin"), ("b3", "top_y"),
                         ("b3", "line_height"), ("b3", "label_width"), ("b3", "label_gap"), ("hitdmg", None)])
            if p == "theme_counter":
                k = "tc_" + self.theme()["counter"]
                return ("Zombie counter: '%s' box" % self.theme()["name"],
                        "STYLES.%s in blackwing_qol_post.lua (used with counter style 'theme'). Box numbers are from the "
                        "'%s' corner." % (self.theme()["counter"], self.vals.get(k, {}).get("a", "?")),
                        [(k, f) for f in ("l", "r", "t", "b", "label", "lsize", "nsize", "lrgb", "nrgb")] +
                        [("zcount_x", None), ("zcount_y", None)])
            if p == "perkrow":
                return ("Perk row", "blackwing_menu_post.lua (centred; it only moves up / down). " + self.spec["rules"]["perk_row_note"],
                        [("perkrow_y", None), ("perkrow", "size"), ("perkrow", "step"), ("perkrow", "cols")])
            return ("TEST MODE tag", "blackwing_testmode_post.lua (centred at the top; shows only while test mode is on)",
                    [("tm_y", "y"), ("tm_box", "w"), ("tm_box", "h"), ("tm_font", None), ("tm_plate", None), ("tm_text", None)])

        def build_side(self):
            for w in self.side.winfo_children():
                w.destroy()
            title, note, rows = self.side_rows()
            ttk.Label(self.side, text=title, style="Head.TLabel").pack(anchor="w", padx=10, pady=(10, 0))
            ttk.Label(self.side, text=note, style="PDim.TLabel", wraplength=395, justify="left").pack(anchor="w", padx=10, pady=(0, 8))
            grid = ttk.Frame(self.side, style="P.TFrame")
            grid.pack(fill="x", padx=10)
            for i, (sid, f) in enumerate(rows):
                s = self.sets.get(sid)
                if not s or sid not in self.vals:
                    ttk.Label(grid, text="%s: not found in the file (read-only)" % sid, style="PDim.TLabel").grid(row=i, column=0, columnspan=2, sticky="w")
                    continue
                f = f or "v"
                kind = s["fields"][f]
                lab = s["label"] if f == "v" else "%s" % f.replace("_", " ")
                if sid == "b3" and f in ("right_margin", "top_y", "line_height", "label_width", "label_gap"):
                    lab += " (x %s)" % _num(self.vals["b3"]["S"])
                if f in ("y",):
                    lab = s["label"]
                ttk.Label(grid, text=lab, style="P.TLabel", wraplength=230, justify="left").grid(row=i, column=0, sticky="w", pady=2)
                self.field_widget(grid, sid, f, kind).grid(row=i, column=1, sticky="e", pady=2, padx=(6, 0))
            if self.sel == "bo3":
                ttk.Checkbutton(self.side, text="Dragging moves the base layout (right_margin / top_y)\ninstead of the nudge defaults",
                                variable=self.v_drag_base, style="P.TCheckbutton").pack(anchor="w", padx=10, pady=6)
            if self.sel == "perkrow":
                f2 = ttk.Frame(self.side, style="P.TFrame")
                f2.pack(anchor="w", padx=10, pady=6)
                ttk.Label(f2, text="Preview with this many perks:", style="P.TLabel").pack(side="left")
                sp = ttk.Spinbox(f2, from_=1, to=max(90, live_perk_count()), width=5, textvariable=self.v_perkn, command=self.redraw)
                sp.pack(side="left", padx=6)
                sp.bind("<Return>", lambda e: self.redraw())
                ps = self.spec.get("perk_scale", {})
                if ps.get("choices"):
                    f3 = ttk.Frame(self.side, style="P.TFrame")
                    f3.pack(anchor="w", padx=10, pady=(0, 6))
                    ttk.Label(f3, text="Preview PERK ICON SIZE (in-game setting) %:", style="P.TLabel").pack(side="left")
                    cb = ttk.Combobox(f3, values=[str(c) for c in ps["choices"]], width=5, state="readonly")
                    cb.set(str(self.v_perkpct.get()))
                    cb.pack(side="left", padx=6)

                    def _pick(e=None, cb=cb):
                        self.v_perkpct.set(int(cb.get()))
                        self.redraw()
                    cb.bind("<<ComboboxSelected>>", _pick)
            ch = self.changes()
            if ch:
                ttk.Label(self.side, text="Not written yet:", style="P.TLabel").pack(anchor="w", padx=10, pady=(12, 0))
                ttk.Label(self.side, text="\n".join("%s.%s: %s -> %s" % (s, f, self.show(self.base[s][f]), self.show(self.vals[s][f]))
                                                    for s, f in ch[:18]), style="PDim.TLabel", justify="left").pack(anchor="w", padx=10)
            ttk.Label(self.side, text="\nTEST IN BO7: write, then start a Zombies match (the main session launches the game). "
                                      "The log line 'blackwing qol: counter: BO3 block built (top right, x ..., y ...)' "
                                      "shows where it really went (button 'Counter lines from the last game log').",
                      style="PDim.TLabel", wraplength=395, justify="left").pack(anchor="w", padx=10, pady=(6, 0))

        @staticmethod
        def show(v):
            if isinstance(v, tuple):
                return rgb_hex(v)
            return str(v)

        def field_widget(self, parent, sid, f, kind):
            t = ftype(kind)
            v = self.vals[sid][f]
            if t in ("bool", "bool01"):
                var = tk.BooleanVar(value=bool(v))

                def upd():
                    self.setv(sid, f, bool(var.get()))
                    self.redraw()
                return ttk.Checkbutton(parent, variable=var, command=upd, style="P.TCheckbutton", text="on")
            if t == "choice":
                var = tk.StringVar(value=v)
                w = ttk.Combobox(parent, textvariable=var, state="readonly", width=10, values=kind.split(":")[1].split(","))

                def pick(e):
                    self.setv(sid, f, var.get())
                    self.redraw()
                w.bind("<<ComboboxSelected>>", pick)
                return w
            if t == "rgb":
                b = tk.Button(parent, text=rgb_hex(v), bg=rgb_hex(v), fg="#000000" if sum(v) > 1.5 else "#ffffff",
                              relief="flat", width=10)

                def pick_col():
                    got = colorchooser.askcolor(color=rgb_hex(self.vals[sid][f]), parent=self.root, title=self.sets[sid]["label"])
                    if got and got[0]:
                        self.setv(sid, f, tuple(round(c / 255.0, 3) for c in got[0]))
                        self.redraw()
                        self.build_side()
                b.configure(command=pick_col)
                return b
            var = tk.StringVar(value=_num(v) if t == "float" else str(v))
            parts = kind.split(":")
            if t in ("int", "float"):
                w = ttk.Spinbox(parent, from_=float(parts[1]), to=float(parts[2]), increment=1 if t == "int" else 0.1,
                                width=8, textvariable=var)
            else:
                w = ttk.Entry(parent, textvariable=var, width=16)

            def commit(*_a):
                raw = var.get().strip()
                try:
                    nv = int(float(raw)) if t == "int" else (float(raw) if t == "float" else raw)
                except ValueError:
                    return
                bad = validate(kind, nv)
                if bad:
                    self.say("%s.%s: %s" % (sid, f, bad))
                    return
                if self.vals[sid][f] != nv:
                    self.setv(sid, f, nv)
                    self.redraw()
            w.bind("<Return>", commit)
            w.bind("<FocusOut>", commit)
            if t in ("int", "float"):
                w.configure(command=commit)
            return w

        # ------------------------------------------------------------ write / log
        def say(self, s):
            self.out.insert("end", s + "\n")
            self.out.see("end")

        def _find_py(self):
            self.py = find_py() or False

        def write_bo3(self):
            """Target BO3: the values on screen (saved or not) -> tools\\hud_bo3_export.py (staging only)"""
            if GT.is_other(self.v_target.get()):    # WaW / BO1: _zm_bw_hud.gsc from the mod's saved values
                return GT.gui_export(self.root, 'hud_maker', self.v_target.get(), log=self.say, app=APP)
            if not self.py:
                messagebox.showerror(APP, "Python 3.12 (py -3.12) was not found on this PC." if self.py is False
                                     else "Still looking for Python - try again in a few seconds.")
                return
            os.makedirs(CACHE, exist_ok=True)
            vals_p = os.path.join(CACHE, "bo3_values.json")
            with open(vals_p, "w", encoding="utf-8") as fh:
                json.dump(jsonable(self.vals), fh, indent=1)
            cmd = self.py + [os.path.join(HERE, "hud_bo3_export.py"), "--values", vals_p,
                             "--perks", str(max(1, self.v_perkn.get()))]
            self.busy = True
            self.b_write.state(["disabled"])
            self.say("\n> Write BO3 files (Target: BO3) ...")

            def work():
                code = -1
                try:
                    p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                         encoding="utf-8", errors="replace", creationflags=NOWIN)
                    for ln in p.stdout:
                        if not ln.startswith("RESULT "):
                            self.q.put(("line", ln.rstrip("\n")))
                    code = p.wait()
                except OSError as e:
                    self.q.put(("line", "could not start: %s" % e))
                self.q.put(("bo3done", code))
            threading.Thread(target=work, daemon=True).start()

        def write(self, dry=False):
            if self.busy:
                return
            if not dry and getattr(self, "v_target", None) is not None and self.v_target.get() != "BO7":
                return self.write_bo3()
            ch = self.changes()
            if not ch and not dry:
                messagebox.showinfo(APP, "Nothing changed: the mod already has these values.")
                return
            th = self.theme()
            ws = warnings(self.spec, self.vals, th["counter"], None, max(1, self.v_perkn.get()), self.v_turned.get(), True,
                          self.v_perkpct.get())
            if ws and not dry and not messagebox.askyesno(APP, "Warnings:\n\n- " + "\n- ".join(ws) + "\n\nWrite anyway?"):
                return
            if not self.py:
                messagebox.showerror(APP, "The checks need Python 3.12 with lupa (py -3.12). It was not found on this PC." if self.py is False
                                     else "Still looking for Python with lupa - try again in a few seconds.")
                return
            os.makedirs(CACHE, exist_ok=True)
            pend = os.path.join(CACHE, "pending.json")
            with open(pend, "w", encoding="utf-8") as fh:
                json.dump({"values": jsonable({s: {f: self.vals[s][f] for f in self.vals[s]} for s in {c[0] for c in ch}}),
                           "base": jsonable(self.base)}, fh, indent=1)
            cmd = self.py + [os.path.abspath(__file__), "--cli", "write", "--values", pend] + (["--dry"] if dry else [])
            self.busy = True
            self.b_write.state(["disabled"])
            self.say("\n> %s ..." % ("Check only" if dry else "Put it in the game"))

            def work():
                lines, code = [], -1
                try:
                    p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                         encoding="utf-8", errors="replace", creationflags=NOWIN)
                    for ln in p.stdout:
                        ln = ln.rstrip("\n")
                        lines.append(ln)
                        if not ln.startswith("RESULT "):
                            self.q.put(("line", ln))
                    code = p.wait()
                except OSError as e:
                    self.q.put(("line", "could not start: %s" % e))
                self.q.put(("done", (code, lines, dry)))
            threading.Thread(target=work, daemon=True).start()

        def pump(self):
            try:
                while True:
                    what, arg = self.q.get_nowait()
                    if what == "line":
                        self.say(arg)
                    elif what == "bo3done":
                        self.busy = False
                        self.b_write.state(["!disabled"])
                        self.say("DONE: BO3 files in D:\\zm_bo7_staging\\bo3_export\\hud (README.txt)." if arg == 0
                                 else "BO3 files written WITH PROBLEMS (see above).")
                    else:
                        code, lines, dry = arg
                        self.busy = False
                        self.b_write.state(["!disabled"])
                        if code == 0 and not dry:
                            self.say("DONE: written to the mod (backup listed above).")
                            keep = (self.v_theme.get(), self.sel)
                            self.reload()
                            self.v_theme.set(keep[0])
                            self.redraw()
                        elif code == 0:
                            self.say("DONE: all checks passed (nothing written).")
                        else:
                            self.say("NOT WRITTEN (see above).")
            except queue.Empty:
                pass
            self.root.after(100, self.pump)

        def show_log(self):
            if not os.path.isfile(LOG_PATH):
                self.say("No game log at " + LOG_PATH)
                return
            with open(LOG_PATH, encoding="utf-8", errors="replace") as fh:
                ls = [ln.rstrip() for ln in fh if ("blackwing qol: counter" in ln or "blackwing testmode: tag" in ln)]
            self.say("\n".join(ls[-8:]) or "No counter lines in " + LOG_PATH)

        def restore_dlg(self):
            from tkinter import filedialog
            d = filedialog.askdirectory(parent=self.root, title="Pick a ..._hudmaker backup folder", initialdir=BACKUP_ROOT)
            if not d:
                return
            if not os.path.isfile(os.path.join(d, "manifest.json")):
                messagebox.showerror(APP, "That folder has no manifest.json (not a HUD Maker backup).")
                return
            if messagebox.askyesno(APP, "Put the files from\n%s\nback into the mod? (The current files are backed up first.)" % d):
                try:
                    restore(d, say=self.say)
                except (OSError, ValueError, KeyError) as e:
                    self.say("restore failed: %s" % e)
                self.reload()

    root = tk.Tk()
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass
    app = App(root)
    shot = os.environ.get("BW_HUDMAKER_SHOT")  # automated look: "<png>[|theme name|piece|style]", grab + close
    if shot:
        parts = (shot.split("|") + ["", "", ""])[:4]

        def grab():
            from PIL import ImageGrab
            if parts[1]:
                app.v_theme.set(parts[1])
            if parts[3]:
                app.v_preview_style.set(parts[3])
            if parts[2]:
                app.sel = parts[2]
                app.build_side()
            app.redraw()
            root.update()
            try:  # PrintWindow: works even when a full-screen game covers the window
                import ctypes
                from ctypes import wintypes
                from PIL import Image
                u, g = ctypes.windll.user32, ctypes.windll.gdi32
                hwnd = u.GetParent(root.winfo_id()) or root.winfo_id()
                rc = wintypes.RECT()
                u.GetWindowRect(hwnd, ctypes.byref(rc))
                w, h = rc.right - rc.left, rc.bottom - rc.top
                hdc = u.GetWindowDC(hwnd)
                mdc = g.CreateCompatibleDC(hdc)
                bmp = g.CreateCompatibleBitmap(hdc, w, h)
                g.SelectObject(mdc, bmp)
                u.PrintWindow(hwnd, mdc, 2)
                buf = ctypes.create_string_buffer(w * h * 4)
                bi = (ctypes.c_uint32 * 10)(40, w, -h, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
                g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
                Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB").save(parts[0])
                g.DeleteObject(bmp)
                g.DeleteDC(mdc)
                u.ReleaseDC(hwnd, hdc)
            except Exception:  # noqa: BLE001
                x, y = root.winfo_rootx(), root.winfo_rooty()
                ImageGrab.grab((x, y, x + root.winfo_width(), y + root.winfo_height())).save(parts[0])
            root.destroy()
        root.after(2500, grab)
    root.mainloop()


if __name__ == "__main__":
    if "--cli" in sys.argv:
        i = sys.argv.index("--cli")
        sys.exit(cli(sys.argv[i + 1:]))
    gui()
