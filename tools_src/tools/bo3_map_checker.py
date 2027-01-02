r"""bo3_map_checker.py - Blackwing BO3 Map Checker (12-01, claude-bo3-checker).

Checks a Black Ops III usermap / mod project, or one of the BO3 packages our tools write
(D:\zm_bo7_staging\bo3_export\<x>, D:\zm_bo7_staging\bo3_perks), BEFORE you run the BO3 linker,
so a build does not fail half an hour in. READ ONLY: it never writes into the checked folder and
never runs the linker, Radiant or the game.

Checks (each finding = level red / yellow / info, plain-English message, file + line, how to fix):
  zone_refs      every xmodel / material / image / weapon / fx / xanim / rawfile / stringtable / scriptparsetree /
                 sound / col_map line of the .zone (and its include,x packages) exists: in our GDTs, the Mod Tools
                 GDTs (source_data), the stock asset lists (zone_source\all\assetlist) or as a file
  gdt_files      GDT entries point at files that exist (image baseImage, xmodel filename / LOD files),
                 materials name images that exist
  scripts        zone scripts exist; every #using / #insert target exists
  gsc_syntax     brace / paren / bracket balance, probable missing semicolons (+ optional acts gscc compile)
  hud_materials  #precache( "material", ... ) names vs the 512 per-map limit (Blackwing safe line ~451)
  sound_aliases  the .szc alias CSVs exist, every FileSpec file exists, rows per CSV (~4096 limit), duplicate names
  images         image size / format: missing, huge (> 4096), not a multiple of 4, not power of 2, _c/_n/_s naming
  duplicates     one asset name defined twice in our GDTs (or in ours and a Mod Tools GDT)
  size           a rough size estimate of what the GDTs + sounds can add to the fast file
  bsp            stale BSP: the .map is newer than the compiled .d3dbsp (11-23: BUILD OK + BSP STALE shipped old geometry)
  workshop       zone\workshop.json fields, previewimage.png present and under Steam's 1 MB

CLI:
    py -3.12 tools\bo3_map_checker.py [<project or package folder>] [--zone FILE] [--tools-root DIR]
                                      [--compile] [--json OUT.json] [--txt OUT.txt] [--quiet] [--no-cache]
    no folder = bw_paths.bo3_project() (Desktop\zm_battlefront_outbreak\zm_battlefront_outbreak).
Exit code: 0 = green, 1 = yellow only, 2 = red, 3 = could not run.
Standard library only (Pillow used for image sizes when present; otherwise PNG/TGA/DDS/JPG headers are read by hand).
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    import bw_paths  # noqa: E402
except Exception:  # noqa: BLE001 - optional (portable copies)
    bw_paths = None

try:
    from PIL import Image as _PILImage  # noqa: E402
    _PILImage.MAX_IMAGE_PIXELS = None
except Exception:  # noqa: BLE001 - optional
    _PILImage = None

APP = "Blackwing BO3 Map Checker"
CACHE_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or HERE, "BlackwingBO3Checker")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STAGING_DIRS = [os.environ.get("BW_BO3_EXPORT_STAGING", r"D:\zm_bo7_staging\bo3_export"),
                os.environ.get("BW_BO3_PERKS_STAGING", r"D:\zm_bo7_staging\bo3_perks")]

HUD_SAFE = 451        # Blackwing: 449 + 14 = 463 died at load (11-19); 451 loaded (11-12)
HUD_NEAR = 430
HUD_HARD = 512
ALIAS_ROWS_HARD = 4096  # per-CSV limit (memory sound-zone-budget 11-23)
ALIAS_ROWS_NEAR = 3800
IMG_HUGE = 4096
PREVIEW_MAX = 1024 * 1024
MAX_PER_CHECK = 400   # findings kept per check in the report (the count is always exact)

CHECKS = [
    ("zone_refs", "Zone file references"),
    ("gdt_files", "GDT entries point at real files"),
    ("scripts", "Scripts and #using targets"),
    ("gsc_syntax", "GSC / CSC syntax"),
    ("hud_materials", "HUD materials (512 limit)"),
    ("sound_aliases", "Sound alias CSVs"),
    ("images", "Image size, format and naming"),
    ("duplicates", "Duplicate asset names"),
    ("size", "Size estimate"),
    ("bsp", "Stale BSP"),
    ("workshop", "Workshop readiness"),
]
CHECK_TITLES = dict(CHECKS)
LEVEL_RANK = {"red": 3, "yellow": 2, "info": 1, "green": 0}

CONTROL_KW = ("if", "else", "for", "foreach", "while", "switch", "do", "case", "default")
SKIP_TOP = {"usermaps", "mods", "share", "bin", "zone", "sound", "radiant", "gdtdb", "deffiles", "docs", "docs_modtools",
            "pc", "win64", "rex", "sw4", "map_source", "zone_source", "assetworks", "sound_assets"}
IMAGE_EXTS = {".tif", ".tiff", ".tga", ".png", ".dds", ".exr", ".psd", ".hdr"}


# ---------------------------------------------------------------------------------------------- small helpers
def norm(p):
    return os.path.normcase(os.path.normpath(p))


def rel(path, root):
    try:
        r = os.path.relpath(path, root)
        return path if r.startswith("..") else r
    except ValueError:
        return path


def read_text(path):
    with open(path, "rb") as f:
        data = f.read()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", "replace")


def is_pow2(n):
    return n > 0 and (n & (n - 1)) == 0


def gdt_unescape(v):
    return v.replace("\\\\", "\\")


# ---------------------------------------------------------------------------------------------- the report
class Report:
    def __init__(self, target):
        self.target = target
        self.findings = []
        self.counts = {cid: {"red": 0, "yellow": 0, "info": 0} for cid, _ in CHECKS}
        self.kept = {cid: 0 for cid, _ in CHECKS}
        self.ran = {cid: False for cid, _ in CHECKS}
        self.skipped = {}
        self.summary = {}
        self.stats = {}
        self.env = {}

    def add(self, check, level, message, file=None, line=None, fix="", key=None, always=False):
        """always=True: a whole-file / whole-map finding that must never be cut by the per-check cap"""
        self.counts[check][level] += 1
        if not always and self.kept[check] >= MAX_PER_CHECK and level != "red":
            return
        if not always and self.kept[check] >= MAX_PER_CHECK * 2:
            return
        self.kept[check] += 1
        self.findings.append({"check": check, "level": level, "message": message,
                              "file": file or "", "line": line or 0, "fix": fix or "", "key": key or ""})

    def status(self, check):
        if check in self.skipped:
            return "skipped"
        c = self.counts[check]
        if c["red"]:
            return "red"
        if c["yellow"]:
            return "yellow"
        return "green"

    def verdict(self):
        st = [self.status(c) for c, _ in CHECKS]
        if "red" in st:
            return "red"
        if "yellow" in st:
            return "yellow"
        return "green"

    def to_dict(self):
        return {
            "app": APP, "target": self.target, "when": datetime.datetime.now().isoformat(timespec="seconds"),
            "verdict": self.verdict(), "env": self.env, "stats": self.stats,
            "checks": [{"id": c, "title": t, "status": self.status(c), "red": self.counts[c]["red"],
                        "yellow": self.counts[c]["yellow"], "info": self.counts[c]["info"],
                        "summary": self.summary.get(c, ""), "skipped": self.skipped.get(c, "")} for c, t in CHECKS],
            "findings": sorted(self.findings, key=lambda f: (-LEVEL_RANK[f["level"]], [c for c, _ in CHECKS].index(f["check"]),
                                                              f["file"], f["line"])),
        }

    def to_text(self):
        d = self.to_dict()
        out = ["%s - %s" % (APP, d["when"]), "Checked: %s" % self.target,
               "Mod Tools: %s" % (self.env.get("tools_root") or "(not found)"),
               "RESULT: %s" % {"red": "RED - fix the red items before you build",
                               "yellow": "YELLOW - it should build; read the warnings",
                               "green": "GREEN - nothing found"}[d["verdict"]], ""]
        for c in d["checks"]:
            tag = c["status"].upper()
            line = "[%-7s] %-34s" % (tag, c["title"])
            if c["skipped"]:
                line += " skipped: " + c["skipped"]
            else:
                line += " red %d, yellow %d, info %d" % (c["red"], c["yellow"], c["info"])
            out.append(line)
            if c["summary"]:
                out.append("           " + c["summary"])
        out.append("")
        for f in d["findings"]:
            loc = f["file"] + (":%d" % f["line"] if f["line"] else "")
            out.append("%-6s %-13s %s" % (f["level"].upper(), f["check"], f["message"]))
            if loc:
                out.append("       at  " + loc)
            if f["fix"]:
                out.append("       fix " + f["fix"])
        trunc = [c for c, _ in CHECKS if sum(self.counts[c].values()) > self.kept[c]]
        if trunc:
            out.append("")
            out.append("(only the first %d findings of %s are listed; counts above are exact)" % (MAX_PER_CHECK, ", ".join(trunc)))
        return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------------------------- finding Mod Tools
def steam_libraries():
    libs = []
    for steam in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"):
        vdf = os.path.join(steam, "steamapps", "libraryfolders.vdf")
        if os.path.isfile(vdf):
            libs.append(steam)
            try:
                for m in re.finditer(r'"path"\s+"([^"]+)"', read_text(vdf)):
                    libs.append(m.group(1).replace("\\\\", "\\"))
            except OSError:
                pass
    for d in "CDEFGH":
        libs.append(d + r":\SteamLibrary")
    seen, out = set(), []
    for lib in libs:
        k = norm(lib)
        if k not in seen and os.path.isdir(os.path.join(lib, "steamapps", "common")):
            seen.add(k)
            out.append(lib)
    return out


def find_tools_root(explicit=None):
    """the BO3 Mod Tools install (has bin\\linker_modtools.exe) or ''"""
    cands = []
    if explicit:
        cands.append(explicit)
    if os.environ.get("BW_BO3_TOOLS"):
        cands.append(os.environ["BW_BO3_TOOLS"])
    if bw_paths is not None:
        try:
            v = bw_paths.bo3_tools_root()
            if v:
                cands.append(v)
        except Exception:  # noqa: BLE001
            pass
    for lib in steam_libraries():
        common = os.path.join(lib, "steamapps", "common")
        try:
            names = sorted(os.listdir(common), key=lambda n: ("old" in n.lower(), n))
        except OSError:
            continue
        for n in names:
            if n.lower().startswith("call of duty black ops iii"):
                cands.append(os.path.join(common, n))
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "bin", "linker_modtools.exe")):
            return os.path.normpath(c)
    return ""


def default_target():
    if bw_paths is not None:
        try:
            return bw_paths.bo3_project()
        except Exception:  # noqa: BLE001
            pass
    return os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak")


def staging_packages():
    """[(label, path)] of the BO3 packages our tools write"""
    def is_pkg(p):
        return any(os.path.exists(os.path.join(p, x)) for x in ("source_data", "scripts", "zone", "zone_source", "sound",
                                                                 "zone_lines.txt", "gamedata", "map_source")) \
            or bool(glob.glob(os.path.join(p, "*.zone")) or glob.glob(os.path.join(p, "*.map")))

    out = []

    def walk(d, label, depth):
        if is_pkg(d):
            out.append((label, d))
            return
        if depth >= 2:
            return
        for n in sorted(os.listdir(d)):
            p = os.path.join(d, n)
            if os.path.isdir(p) and not n.startswith("_"):
                walk(p, label + "\\" + n, depth + 1)

    for d in STAGING_DIRS:
        if os.path.isdir(d):
            walk(d, os.path.basename(d), 0)
    return out


# ---------------------------------------------------------------------------------------------- GDT reading
GDT_HEAD = re.compile(rb'^[ \t]*"([^"\r\n]+)"[ \t]*([\(\[])[ \t]*"([^"\r\n]*)"[ \t]*[\)\]]', re.M)
GDT_HEAD_S = re.compile(r'^\s*"([^"]+)"\s*([\(\[])\s*"([^"]*)"\s*[\)\]]')
GDT_KV = re.compile(r'^\s*"([^"]+)"\s+"(.*)"\s*$')


def gdt_names(path):
    """[(name, kind)] fast: header lines only. kind = gdf name without .gdf, or 'derived'"""
    with open(path, "rb") as f:
        data = f.read()
    out = []
    for m in GDT_HEAD.finditer(data):
        name = m.group(1).decode("latin-1")
        kind = m.group(3).decode("latin-1")
        kind = kind[:-4] if kind.lower().endswith(".gdf") else ("derived" if m.group(2) == b"[" else kind)
        out.append((name.lower(), kind.lower()))
    return out


def _interesting(key):
    k = key.lower()
    return (k in ("filename", "baseimage", "semantic", "compressionmethod", "imagetype", "type", "materialtype",
                  "template", "nopicmip", "streamable")
            or k.endswith("map") or k.endswith("file") or k.endswith("lod"))


def parse_gdt(path):
    """[{name, kind, line, keys{lower key: value}}] - keeps only the keys the checks need"""
    entries, cur, depth = [], None, 0
    with open(path, "rb") as f:
        for ln, raw in enumerate(f, 1):
            line = raw.decode("latin-1").rstrip("\r\n")
            s = line.strip()
            if not s:
                continue
            if s == "{":
                depth += 1
                continue
            if s == "}":
                depth -= 1
                if depth <= 1:
                    cur = None
                continue
            if depth <= 1:
                m = GDT_HEAD_S.match(line)
                if m:
                    kind = m.group(3)
                    kind = kind[:-4] if kind.lower().endswith(".gdf") else ("derived" if m.group(2) == "[" else kind)
                    cur = {"name": m.group(1), "kind": kind.lower(), "line": ln, "keys": {},
                           "parent": m.group(3) if m.group(2) == "[" else ""}
                    entries.append(cur)
                continue
            if cur is not None:
                m = GDT_KV.match(line)
                if m and _interesting(m.group(1)):
                    cur["keys"][m.group(1).lower()] = gdt_unescape(m.group(2))
    return entries


# ---------------------------------------------------------------------------------------------- the stock index
def _fingerprint(files):
    h = hashlib.sha1()
    for p in files:
        try:
            st = os.stat(p)
            h.update(("%s|%d|%d\n" % (p, st.st_size, int(st.st_mtime))).encode("utf-8", "replace"))
        except OSError:
            pass
    return h.hexdigest()


def stock_index(tools_root, use_cache=True, log=None):
    """{"names": {name: [kinds]}, "gdt_of": {name: gdt basename}} for every Mod Tools GDT + asset list"""
    if not tools_root:
        return {"names": {}, "gdt_of": {}, "files": 0}
    gdts = []   # gdtdb reads GDTs from the whole Mod Tools tree (source_data, model_export, _custom, ...)
    for top in sorted(os.listdir(tools_root)):
        low = top.lower()
        if low in SKIP_TOP or "old" in low or "parked" in low or not os.path.isdir(os.path.join(tools_root, top)):
            continue
        for dp, dn, fn in os.walk(os.path.join(tools_root, top)):
            dn[:] = [d for d in dn if "parked" not in d.lower() and not d.lower().endswith("_old")]
            gdts += [os.path.join(dp, f) for f in fn if f.lower().endswith(".gdt")]
    gdts.sort()
    lists = sorted(glob.glob(os.path.join(tools_root, "zone_source", "all", "assetlist", "*.csv")))
    fp = _fingerprint(gdts + lists)
    cache = os.path.join(CACHE_DIR, "stock_index_%s.json" % hashlib.sha1(norm(tools_root).encode("utf-8")).hexdigest()[:10])
    if use_cache and os.path.isfile(cache):
        try:
            with open(cache, "r", encoding="utf-8") as f:
                d = json.load(f)
            if d.get("fp") == fp and d.get("tools_root") == tools_root and d.get("v") == 2:
                return d
        except (OSError, ValueError):
            pass
    names, gdt_of = {}, {}
    t0 = time.time()
    for i, g in enumerate(gdts):
        if log and i % 50 == 0:
            log("Reading Mod Tools GDTs %d / %d ..." % (i, len(gdts)))
        try:
            for n, k in gdt_names(g):
                names.setdefault(n, [])
                if k not in names[n]:
                    names[n].append(k)
                gdt_of.setdefault(n, os.path.basename(g))
        except OSError:
            continue
    for c in lists:
        try:
            with open(c, "r", encoding="latin-1") as f:
                for row in f:
                    parts = row.strip().split(",")
                    if len(parts) >= 2 and parts[0] and parts[1]:
                        n, k = parts[1].strip().lower(), "list:" + parts[0].strip().lower()
                        names.setdefault(n, [])
                        if k not in names[n]:
                            names[n].append(k)
        except OSError:
            continue
    d = {"v": 2, "fp": fp, "tools_root": tools_root, "names": names, "gdt_of": gdt_of, "files": len(gdts),
         "seconds": round(time.time() - t0, 1)}
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(cache + ".tmp", "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(cache + ".tmp", cache)
    except OSError:
        pass
    return d


# ---------------------------------------------------------------------------------------------- image headers
def image_size(path):
    """(w, h, mode) or None"""
    if _PILImage is not None:
        try:
            with _PILImage.open(path) as im:
                return im.size[0], im.size[1], im.mode
        except Exception:  # noqa: BLE001 - fall back to the hand readers
            pass
    try:
        with open(path, "rb") as f:
            head = f.read(64)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", head[16:24])
                return w, h, "png"
            if head[:4] == b"DDS ":
                h, w = struct.unpack("<II", head[12:20])
                return w, h, "dds"
            if head[:2] == b"\xff\xd8":
                f.seek(2)
                while True:
                    b = f.read(4)
                    if len(b) < 4:
                        return None
                    marker, ln = b[1], struct.unpack(">H", b[2:4])[0]
                    if marker in (0xC0, 0xC1, 0xC2):
                        d = f.read(5)
                        hh, ww = struct.unpack(">HH", d[1:5])
                        return ww, hh, "jpg"
                    f.seek(ln - 2, 1)
            if path.lower().endswith(".tga") and len(head) >= 18:
                w, h = struct.unpack("<HH", head[12:16])
                return w, h, "tga"
    except (OSError, struct.error):
        return None
    return None


# ---------------------------------------------------------------------------------------------- GSC text tools
def strip_code(text):
    """strings -> "" and comments -> spaces, newlines kept (so line numbers stay right). /# #/ dev blocks kept as code."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                if text[j] == "\\":
                    j += 1
                elif text[j] == "\n":
                    break
                j += 1
            out.append('""')
            i = j + 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            seg = text[i:j]
            out.append("".join("\n" if ch == "\n" else " " for ch in seg))
            i = j
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "#":
            out.append("  ")
            i += 2
            continue
        if c == "#" and i + 1 < n and text[i + 1] == "/":
            out.append("  ")
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


PAIRS = {")": "(", "]": "[", "}": "{"}


def balance_problems(code):
    """[(line, message)] for unmatched ( [ { in already-stripped code"""
    stack, probs, line = [], [], 1
    for ch in code:
        if ch == "\n":
            line += 1
        elif ch in "([{":
            stack.append((ch, line))
        elif ch in ")]}":
            if not stack:
                probs.append((line, "a '%s' that closes nothing" % ch))
                return probs
            top, tl = stack.pop()
            if top != PAIRS[ch]:
                probs.append((line, "'%s' closes the '%s' opened on line %d" % (ch, top, tl)))
                return probs
    for ch, tl in stack[-3:]:
        probs.append((tl, "'%s' is never closed" % ch))
    return probs


_WORD_START = re.compile(r"^(\[\[|[A-Za-z_])")
_ENDS_TOKEN = re.compile(r"[A-Za-z0-9_\)\]\"']$")


def semicolon_suspects(code):
    """[line] where a statement probably lacks its ';' (heuristic - yellow only)"""
    lines = code.split("\n")
    out = []
    depth = 0          # { depth at line start
    par = 0            # ( [ depth at line start
    stmt = ""          # code since the last ; { }
    stmt_line = 0
    for idx, ln in enumerate(lines):
        s = ln.strip()
        start_depth = depth
        if s.startswith("#"):
            stmt = ""
            continue
        for ch in ln:
            if ch == "{":
                depth += 1
                if par == 0:
                    stmt = ""
                    continue
            elif ch == "}":
                depth -= 1
                if par == 0:
                    stmt = ""
                    continue
            elif ch in "([":
                par += 1
            elif ch in ")]":
                par -= 1
            elif ch == ";" and par == 0:
                stmt = ""
                continue
            if not stmt.strip() and not ch.isspace():
                stmt_line = idx + 1
            stmt += ch
        stmt = stmt.strip() + " " if stmt.strip() else ""
        if not s:
            continue
        stmt_s = stmt.strip()
        if not stmt_s or par != 0 or depth <= 0 or start_depth <= 0:
            continue
        if not _ENDS_TOKEN.search(s):
            continue
        first = re.match(r"[A-Za-z_]+", stmt_s)
        if first and first.group(0) in CONTROL_KW:
            continue
        if stmt_s.endswith(":"):
            continue
        # the next code line
        nxt = ""
        for j in range(idx + 1, len(lines)):
            if lines[j].strip():
                nxt = lines[j].strip()
                break
        if not nxt or not _WORD_START.match(nxt):
            continue
        if re.match(r"^(and|or)\b", nxt):
            continue
        out.append(stmt_line if stmt_line else idx + 1)
        stmt = ""
    return out


USING_RE = re.compile(r"^\s*#(using|insert|using_animtree|precache)\b(.*)$", re.M)
def map_entity_models(text):
    """[(classname, model, line)] for every entity of a Radiant .map that has a "model" key"""
    out, depth, cls, model, mline = [], 0, "", "", 0
    for ln, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if s.startswith("{"):
            depth += 1
            if depth == 1:
                cls, model, mline = "", "", 0
            continue
        if s.startswith("}"):
            if depth == 1 and model:
                out.append((cls.lower(), model, mline))
            depth = max(0, depth - 1)
            continue
        if depth == 1 and s.startswith('"'):
            m = re.match(r'"([^"]+)"\s+"([^"]*)"', s)
            if m:
                k = m.group(1).lower()
                if k == "classname":
                    cls = m.group(2)
                elif k == "model":
                    model, mline = m.group(2).strip(), ln
    return out


def asset_family(kind):
    """GDT kinds that share one asset namespace: every *weapon.gdf is a weapon"""
    k = (kind or "").lower()
    if k.startswith("list:"):
        k = k[5:]
    return "weapon" if k.endswith("weapon") else k


def directive_arg(s):
    """'scripts\\zm\\x;   // note' -> 'scripts\\zm\\x'"""
    s = s.split("//")[0].strip()
    return s.rstrip(";").strip().strip('"')


def looks_stock_script(arg):
    a = arg.lower().replace("/", "\\")
    base = a.rsplit("\\", 1)[-1]
    return a.startswith(("scripts\\shared\\", "scripts\\codescripts\\", "scripts\\core\\", "scripts\\mp\\",
                         "scripts\\cp\\")) or base.startswith("_")


PRECACHE_MAT = re.compile(r'#precache\s*\(\s*"material"\s*,\s*"([^"]+)"\s*\)')
PRECACHE_ANY = re.compile(r'#precache\s*\(\s*"material"\s*,\s*("[^"]+"|[A-Za-z_][A-Za-z0-9_]*)\s*\)')
DEFINE_STR = re.compile(r'^\s*#define\s+([A-Za-z_][A-Za-z0-9_]*)\s+"([^"]+)"', re.M)


# ---------------------------------------------------------------------------------------------- the checker
class Checker:
    def __init__(self, target, tools_root=None, zone=None, compile_gsc=False, use_cache=True, log=None):
        self.target = os.path.normpath(target)
        self.tools_root = find_tools_root(tools_root)
        self.zone_arg = zone
        self.compile_gsc = compile_gsc
        self.use_cache = use_cache
        self.log = log or (lambda s: None)
        self.r = Report(self.target)
        self.r.env = {"tools_root": self.tools_root, "python": sys.version.split()[0],
                      "pillow": bool(_PILImage)}
        self.map_name = ""
        self.kind = "project"
        self.zone_files = []      # [(path, [(line, type, name)])]
        self.gdt_entries = {}     # path -> entries
        self.our_names = {}       # lower name -> [(kind, gdt path, line)]
        self.stock = {"names": {}, "gdt_of": {}}
        self.zone_scripts = []    # (path or None, rel name, zone file, line)
        self.alias_files = []

    # ---------------------------------------------------------------- paths
    def roots(self):
        """where files named in zones / GDTs are looked for, best first"""
        out = [self.target]
        if self.tools_root:
            if self.map_name:
                for sub in ("usermaps", "mods"):
                    p = os.path.join(self.tools_root, sub, self.map_name)
                    if os.path.isdir(p):
                        out.append(p)
            out.append(self.tools_root)
        return out

    def raw_roots(self):
        out = [self.target]
        if self.tools_root:
            if self.map_name:
                for sub in ("usermaps", "mods"):
                    p = os.path.join(self.tools_root, sub, self.map_name)
                    if os.path.isdir(p):
                        out.append(p)
            out.append(os.path.join(self.tools_root, "share", "raw"))
        return out

    def find_file(self, relpath, roots=None, prefixes=("",)):
        relpath = relpath.replace("/", os.sep).replace("\\", os.sep).lstrip(os.sep)
        if os.path.isabs(relpath) and os.path.isfile(relpath):
            return relpath
        for root in roots or self.roots():
            for pre in prefixes:
                p = os.path.join(root, pre, relpath)
                if os.path.isfile(p):
                    return p
        return None

    def rel(self, p):
        return rel(p, self.target) if p else ""

    # ---------------------------------------------------------------- discovery
    def discover(self):
        t = self.target
        zs = []
        if self.zone_arg:
            zs = [self.zone_arg]
        else:
            zs = sorted(glob.glob(os.path.join(t, "zone_source", "*.zone")))
            if not zs:
                zs = sorted(glob.glob(os.path.join(t, "*.zone")) + glob.glob(os.path.join(t, "zone", "*.zone")))
            if not zs:
                for cand in ("zone_lines.txt",):
                    if os.path.isfile(os.path.join(t, cand)):
                        zs.append(os.path.join(t, cand))
                for p in sorted(glob.glob(os.path.join(t, "zone", "*.txt"))):
                    zs.append(p)
        self.main_zones = [z for z in zs if os.path.isfile(z)]
        if os.path.isdir(os.path.join(t, "zone_source")) and os.path.isdir(os.path.join(t, "map_source")):
            self.kind = "project"
        elif glob.glob(os.path.join(t, "zone_source", "*.zone")):
            self.kind = "project"
        else:
            self.kind = "package"
        zn = [os.path.splitext(os.path.basename(z))[0] for z in self.main_zones if z.lower().endswith(".zone")]
        if self.kind == "project" and zn:
            self.map_name = zn[0]
        if not self.map_name and os.path.isfile(os.path.join(t, "zone", "workshop.json")):
            try:
                self.map_name = json.loads(read_text(os.path.join(t, "zone", "workshop.json"))).get("FolderName", "")
            except ValueError:
                pass
        if not self.map_name:
            self.map_name = os.path.basename(t)
        self.gdts = sorted(glob.glob(os.path.join(t, "source_data", "**", "*.gdt"), recursive=True))
        if not self.gdts:
            self.gdts = sorted(glob.glob(os.path.join(t, "**", "*.gdt"), recursive=True))[:200]
        self.r.env.update({"map_name": self.map_name, "kind": self.kind,
                           "zones": [self.rel(z) for z in self.main_zones], "gdts": len(self.gdts)})

    # ---------------------------------------------------------------- zone parsing
    def resolve_include(self, name):
        name = name.replace("/", os.sep)
        bases = [os.path.join(self.target, "zone_source")]
        if self.tools_root:
            for sub in ("usermaps", "mods"):
                bases.append(os.path.join(self.tools_root, sub, self.map_name, "zone_source"))
            bases.append(os.path.join(self.tools_root, "share", "zone_source"))
            bases.append(os.path.join(self.tools_root, "zone_source"))
        for b in bases:
            for ext in (".zpkg", ".zone", ""):
                p = os.path.join(b, name + ext)
                if os.path.isfile(p):
                    return p
        return None

    def read_zones(self):
        seen, todo = set(), list(self.main_zones)
        while todo:
            z = todo.pop(0)
            if norm(z) in seen:
                continue
            seen.add(norm(z))
            rows = []
            try:
                text = read_text(z)
            except OSError as e:
                self.r.add("zone_refs", "red", "Cannot read the zone file: %s" % e, self.rel(z))
                continue
            for ln, line in enumerate(text.splitlines(), 1):
                s = line.strip()
                if not s or s.startswith("//") or s.startswith(">"):
                    continue
                if "," not in s:
                    continue
                typ, name = s.split(",", 1)
                typ, name = typ.strip().lower(), name.split("//")[0].strip()
                if not name:
                    continue
                rows.append((ln, typ, name))
                if typ == "include":
                    p = self.resolve_include(name)
                    if p:
                        todo.append(p)
                    else:
                        self.r.add("zone_refs", "red", "include,%s: no zone package with that name" % name, self.rel(z), ln,
                                   "Put %s.zpkg in zone_source (yours or Mod Tools share\\zone_source), or remove the line." % name)
            self.zone_files.append((z, rows))
        self.r.stats["zone_lines"] = sum(len(r) for _, r in self.zone_files)

    # ---------------------------------------------------------------- GDTs
    def read_gdts(self):
        for i, g in enumerate(self.gdts):
            self.log("Reading %s (%d / %d) ..." % (os.path.basename(g), i + 1, len(self.gdts)))
            try:
                ents = parse_gdt(g)
            except OSError as e:
                self.r.add("gdt_files", "red", "Cannot read GDT: %s" % e, self.rel(g))
                continue
            self.gdt_entries[g] = ents
            for e in ents:
                self.our_names.setdefault(e["name"].lower(), []).append((e["kind"], g, e["line"]))
        self.r.stats["gdt_entries"] = sum(len(v) for v in self.gdt_entries.values())

    def known(self, name):
        n = name.lower()
        if n in self.our_names or n in self.stock["names"]:
            return True
        # materials come back from the converter with a technique prefix: mc/ (model), wc/ (world), ...
        m = re.match(r"^[a-z]{1,4}/(.+)$", n)
        return bool(m) and (m.group(1) in self.our_names or m.group(1) in self.stock["names"])

    # ---------------------------------------------------------------- check: zone refs
    def check_zone_refs(self):
        cid = "zone_refs"
        if not self.main_zones:
            self.r.skipped[cid] = "no .zone file found (zone_source\\*.zone, *.zone or zone_lines.txt)"
            return
        self.r.ran[cid] = True
        n_ok = 0
        no_index = not self.stock["names"]
        for _z, rows in self.zone_files:
            for _ln, _typ, _name in rows:
                self.zone_names.add(_name.lower())
        for z, rows in self.zone_files:
            zr = self.rel(z)
            for ln, typ, name in rows:
                if typ in ("include", "localize", "localizedstring"):
                    continue
                if typ in ("scriptparsetree",):
                    p = self.find_file(name, self.raw_roots())
                    self.zone_scripts.append((p, name, zr, ln))
                    if p:
                        n_ok += 1
                    else:
                        self.r.add(cid, "red", "Script %s is listed in the zone but the file does not exist" % name, zr, ln,
                                   "Create %s in your project's scripts folder, or remove the zone line." % name)
                    continue
                if typ in ("rawfile", "stringtable", "luafile", "xcam", "ttf"):
                    p = self.find_file(name, self.raw_roots())
                    if p or self.known(name) or (typ == "rawfile" and self.known(os.path.splitext(name)[0])):
                        n_ok += 1
                    else:
                        self.r.add(cid, "red", "%s %s: file not found" % (typ, name), zr, ln,
                                   "Copy the file to <project>\\%s (or Mod Tools share\\raw), or remove the line." % name.replace("/", "\\"))
                    continue
                if typ in ("col_map", "gfx_map"):
                    p = self.find_file(name, self.raw_roots())
                    if p:
                        n_ok += 1
                    else:
                        stem = os.path.splitext(os.path.basename(name))[0]
                        self.r.add(cid, "yellow", "%s %s is not compiled yet (no .d3dbsp)" % (typ, name), zr, ln,
                                   "Compile the map once in Launcher (Compile + Light) before Link, or the link stops with missing BSP.")
                        self.map_stem = stem
                    continue
                if typ == "sound":
                    p = self.find_szc(name)
                    if p:
                        self.sound_banks.append((name, p, zr, ln))
                        n_ok += 1
                    else:
                        self.r.add(cid, "red", "sound,%s: no sound\\zoneconfig\\%s.szc" % (name, name), zr, ln,
                                   "Make the .szc (Mod Tools copies one when you create a map) or remove the line.")
                    continue
                if typ == "fx":
                    if (self.known(name) or self.find_file(name + ".efx", self.raw_roots(), ("fx",))
                            or self.find_file(name, self.raw_roots(), ("fx",))):
                        n_ok += 1
                    elif no_index:
                        pass
                    else:
                        self.r.add(cid, "red", "fx %s: no .efx file in share\\raw\\fx or your project" % name, zr, ln,
                                   "Check the spelling (folders use /), copy the .efx into <project>\\fx\\, or remove the line.")
                    continue
                # GDT-defined kinds: xmodel material image weapon xanim and the rest
                if self.known(name):
                    n_ok += 1
                    continue
                if no_index:
                    continue
                where = "your GDTs, the Mod Tools GDTs or the stock asset lists"
                fix = {"xmodel": "Add the model to a GDT in source_data (Asset Property Editor), or fix the name.",
                       "material": "Add the material to a GDT (with its images), or fix the name.",
                       "image": "Add an image entry to a GDT (baseImage = your file), or fix the name.",
                       "weapon": "Add the weapon file/GDT entry, or check the name (zm weapons often end _zm).",
                       "xanim": "Export the animation (xanim_export) and add it to a GDT, or fix the name."
                       }.get(typ, "Add it to a GDT in source_data, or remove the line.")
                lvl = "red" if typ in ("xmodel", "material", "image", "weapon", "xanim") else "yellow"
                self.r.add(cid, lvl, "%s %s is not in %s" % (typ, name, where), zr, ln, fix)
        self.r.summary[cid] = "%d zone lines in %d file(s), %d resolved" % (
            self.r.stats.get("zone_lines", 0), len(self.zone_files), n_ok)
        if no_index:
            self.r.add(cid, "yellow", "Mod Tools not found, so stock assets could not be looked up (only files were checked)", "",
                       0, "Install Black Ops III Mod Tools or pass --tools-root.")

    def check_map_models(self):
        """models placed in the Radiant .map (misc_model) must exist as xmodel assets, or the compile shows a default box"""
        cid = "zone_refs"
        if not self.stock["names"] and not self.our_names:
            return
        if self.kind == "package":
            maps = glob.glob(os.path.join(self.target, "*.map")) + glob.glob(os.path.join(self.target, "map_source", "**", "*.map"),
                                                                             recursive=True)
        else:
            maps = glob.glob(os.path.join(self.target, "map_source", "**", self.map_name + ".map"), recursive=True)
        n = 0
        for m in maps:
            try:
                text = read_text(m)
            except OSError:
                continue
            seen = set()
            for cls, name, ln in map_entity_models(text):
                # only placed props are compiled; spawners / actors carry an editor preview model only
                if cls not in ("misc_model", "script_model", "dyn_model", "misc_prefab_model"):
                    continue
                if not name or name.startswith("*") or "." in name or "/" in name or "\\" in name or name.lower() in seen:
                    continue
                seen.add(name.lower())
                n += 1
                if not self.known(name):
                    self.r.add(cid, "red", "The map places model %s (%s), which is not an xmodel in any GDT" % (name, cls),
                               self.rel(m), ln, "Add the model to a GDT (or copy the stock prop's GDT), or swap it in Radiant.")
        if n:
            self.r.skipped.pop(cid, None)
            self.r.ran[cid] = True
            self.r.summary[cid] = (self.r.summary.get(cid, "") + "; %d model(s) placed in the .map" % n).lstrip("; ")

    def find_szc(self, name):
        bases = [self.target]
        if self.tools_root:
            for sub in ("usermaps", "mods"):
                bases.append(os.path.join(self.tools_root, sub, self.map_name))
            bases.append(os.path.join(self.tools_root, "share", "raw"))
        for b in bases:
            p = os.path.join(b, "sound", "zoneconfig", name + ".szc")
            if os.path.isfile(p):
                return p
        return None

    # ---------------------------------------------------------------- check: GDT files
    def lvl(self, e):
        """red when the zone names this asset (the link fails), yellow when nothing in the zone uses it directly"""
        return "red" if e["name"].lower() in self.zone_names else "yellow"

    def check_gdt_files(self):
        cid = "gdt_files"
        if not self.gdts:
            self.r.skipped[cid] = "no .gdt files in source_data"
            return
        self.r.ran[cid] = True
        self.images = []   # (entry, gdt, path)
        n_files = 0
        for g, ents in self.gdt_entries.items():
            gr = self.rel(g)
            for e in ents:
                k, keys = e["kind"], e["keys"]
                if k == "image":
                    bi = keys.get("baseimage", "")
                    if not bi:
                        self.r.add(cid, self.lvl(e), "Image %s has no baseImage file" % e["name"], gr, e["line"],
                                   "Set baseImage to the texture file in the Asset Property Editor.")
                        continue
                    p = self.find_file(bi)
                    n_files += 1
                    if not p:
                        self.r.add(cid, self.lvl(e), "Image %s points at %s, which does not exist" % (e["name"], bi), gr, e["line"],
                                   "Put the file there (paths are from the BO3 root, e.g. texture_assets\\...), or fix baseImage.")
                    else:
                        self.images.append((e, g, p))
                elif k == "xmodel":
                    for key in ("filename", "mediumlod", "lowlod", "lowestlod", "lod4file", "lod5file", "lod6file",
                                "lod7file", "bulletcollisionfile"):
                        v = keys.get(key, "")
                        if not v:
                            if key == "filename":
                                self.r.add(cid, self.lvl(e), "Model %s has no filename" % e["name"], gr, e["line"],
                                           "Set filename to the .xmodel_bin / .xmodel_export in model_export.")
                            continue
                        n_files += 1
                        p = self.find_file(v, prefixes=("model_export", ""))
                        if not p:
                            self.r.add(cid, self.lvl(e), "Model %s: %s %s does not exist" % (e["name"], key, v), gr, e["line"],
                                       "Export the model again into model_export\\%s, or fix the path." % v)
                        else:
                            self.model_files.append(p)
                elif k == "material":
                    for key, v in keys.items():
                        if not key.endswith("map") or not v:
                            continue
                        if v.lower() in ("$white", "$black", "$identitynormalmap", "$default"):
                            continue
                        if "\\" in v or "/" in v or "." in v:
                            continue
                        if not self.known(v) and self.stock["names"]:
                            self.r.add(cid, self.lvl(e), "Material %s uses image %s (%s), which is not defined anywhere"
                                       % (e["name"], v, key), gr, e["line"],
                                       "Add an image entry named %s to a GDT, or pick an existing image." % v)
        self.r.summary[cid] = "%d GDT(s), %d entries, %d file paths checked" % (len(self.gdts),
                                                                               self.r.stats.get("gdt_entries", 0), n_files)

    # ---------------------------------------------------------------- check: scripts + syntax + HUD
    def script_closure(self):
        """{path: text} - zone scripts + everything they #using inside our own folders"""
        texts, todo = {}, [p for p, _, _, _ in self.zone_scripts if p]
        if not self.zone_scripts:   # a package without zone script lines: take its own scripts
            todo = sorted(glob.glob(os.path.join(self.target, "scripts", "**", "*.gsc"), recursive=True)
                          + glob.glob(os.path.join(self.target, "scripts", "**", "*.csc"), recursive=True))
        own = self.own_roots()
        while todo:
            p = todo.pop()
            if norm(p) in {norm(k) for k in texts}:
                continue
            try:
                texts[p] = read_text(p)
            except OSError:
                continue
            ext = os.path.splitext(p)[1].lower()
            for m in USING_RE.finditer(texts[p]):
                if m.group(1) != "using":
                    continue
                tgt = directive_arg(m.group(2))
                q = self.resolve_using(tgt, ext)
                if q and any(norm(q).startswith(o) for o in own):
                    todo.append(q)
        return texts

    def own_roots(self):
        own = [norm(self.target)]
        if self.tools_root and self.map_name:
            for sub in ("usermaps", "mods"):
                own.append(norm(os.path.join(self.tools_root, sub, self.map_name)))
        return own

    def resolve_using(self, tgt, ext):
        tgt = tgt.replace("/", "\\")
        exts = [ext, ".gsc", ".csc"] if ext else [".gsc", ".csc"]
        for e in exts:
            p = self.find_file(tgt + e, self.raw_roots())
            if p:
                return p
        return None

    def check_scripts(self):
        cid = "scripts"
        self.texts = self.script_closure()
        if not self.texts:
            self.r.skipped[cid] = "no scripts in the zone or the scripts folder"
            return
        self.r.ran[cid] = True
        n_using = 0
        own = self.own_roots()
        for p, text in self.texts.items():
            if not any(norm(p).startswith(o) for o in own):
                continue   # stock share\raw scripts: not ours to check
            pr = self.rel(p)
            ext = os.path.splitext(p)[1].lower()
            for m in USING_RE.finditer(text):
                kw, arg = m.group(1), directive_arg(m.group(2))
                ln = text.count("\n", 0, m.start()) + 1
                if kw == "using":
                    n_using += 1
                    if not self.resolve_using(arg, ext):
                        if looks_stock_script(arg):
                            self.r.add(cid, "info", "#using %s: not in share\\raw (fine if it is a stock script inside the game, "
                                       "like _bb)" % arg, pr, ln, "If it is not a stock script, add the file or fix the path.")
                            continue
                        self.r.add(cid, "red", "#using %s: no .gsc/.csc with that name" % arg, pr, ln,
                                   "Create %s%s in your project, fix the path, or remove the #using." % (arg, ext))
                elif kw == "insert":
                    if not self.find_file(arg, self.raw_roots()):
                        self.r.add(cid, "red", "#insert %s: file not found" % arg, pr, ln,
                                   "Put the .gsh where the path says (from the project root or share\\raw), or fix it.")
        self.r.summary[cid] = "%d script(s) read (zone + their #using), %d #using lines" % (len(self.texts), n_using)

    def check_gsc_syntax(self):
        cid = "gsc_syntax"
        if not getattr(self, "texts", None):
            self.r.skipped[cid] = "no scripts"
            return
        self.r.ran[cid] = True
        n_semi = 0
        for p, text in self.texts.items():
            pr = self.rel(p)
            code = strip_code(text)
            for ln, msg in balance_problems(code):
                self.r.add(cid, "red", "Unbalanced brackets: %s" % msg, pr, ln,
                           "Count the ( ) [ ] { } around this line; one is missing or extra.")
            for ln in semicolon_suspects(code):
                n_semi += 1
                self.r.add(cid, "yellow", "Probably a missing ';' at the end of this statement", pr, ln,
                           "Add ';' at the end of the line (ignore if the statement really goes on).")
        if self.compile_gsc:
            self.compile_with_acts()
        self.r.summary[cid] = "%d file(s): brackets + ';' heuristic%s" % (
            len(self.texts), ", acts compile" if self.compile_gsc else "")

    def compile_with_acts(self):
        cid = "gsc_syntax"
        acts = None
        if bw_paths is not None:
            try:
                acts = bw_paths.acts()
            except Exception:  # noqa: BLE001
                acts = None
        if not acts or not os.path.isfile(acts):
            self.r.add(cid, "info", "acts.exe not found: compile check skipped", "", 0, "Set the acts path in Blackwing paths.")
            return
        work = os.path.join(CACHE_DIR, "acts_work")
        os.makedirs(work, exist_ok=True)
        own = [p for p in self.texts if norm(p).startswith(norm(self.target))]
        for i, p in enumerate(own):
            self.log("Compiling %s (%d / %d) ..." % (os.path.basename(p), i + 1, len(own)))
            out = os.path.join(work, "chk")
            try:
                from bw_build_guard import assert_build_allowed
                assert_build_allowed("map checker acts gscc")
            except Exception as _gm_exc:
                # fail closed: no compiler run happens, and the reason is recorded, not swallowed
                self.r.add(cid, "error", str(_gm_exc), self.rel(p))
                return
            try:
                res = subprocess.run([acts, "gscc", "-g", "bo3", "-p", "pc", "-o", out, p], cwd=os.path.dirname(p),
                                     capture_output=True, text=True, timeout=120, creationflags=NOWIN)
            except (OSError, subprocess.SubprocessError) as e:
                self.r.add(cid, "info", "acts did not run: %s" % e, self.rel(p))
                return
            txt = ((res.stdout or "") + (res.stderr or "")).strip()
            if res.returncode != 0:
                m = re.search(r"line[: ]+(\d+)", txt, re.I)
                last = [ln for ln in txt.splitlines() if ln.strip()][-3:]
                self.r.add(cid, "red", "Compiler (acts gscc -g bo3): " + " | ".join(last)[:300], self.rel(p),
                           int(m.group(1)) if m else 0, "Fix the line the compiler names.")

    def check_hud(self):
        cid = "hud_materials"
        texts = dict(getattr(self, "texts", {}) or {})
        # the menu mod's scripts load on every map (memory 11-19): count them too
        for p in glob.glob(os.path.join(self.target, "companion_mod", "*", "scripts", "**", "*.[gc]sc"), recursive=True):
            if p not in texts:
                try:
                    texts[p] = read_text(p)
                except OSError:
                    pass
        # #define NAME "value" in the scripts and the .gsh files they #insert (perk packs write #precache( "material", ICON ))
        defines = {}
        gsh = set()
        for p, text in texts.items():
            for m in USING_RE.finditer(text):
                if m.group(1) == "insert":
                    q = self.find_file(directive_arg(m.group(2)), self.raw_roots())
                    if q:
                        gsh.add(q)
        for p in list(texts) + sorted(gsh):
            try:
                t = texts[p] if p in texts else read_text(p)
            except OSError:
                continue
            for m in DEFINE_STR.finditer(t):
                defines.setdefault(m.group(1), m.group(2))
        names, first = set(), {}
        for p, text in texts.items():
            for m in PRECACHE_ANY.finditer(text):
                arg = m.group(1).strip()
                if arg.startswith('"'):
                    n = arg.strip('"').lower()
                else:
                    n = defines.get(arg, "macro:" + arg).lower()
                if n not in names:
                    names.add(n)
                    first[n] = (p, text.count("\n", 0, m.start()) + 1)
        self.r.ran[cid] = True
        n = len(names)
        self.r.stats["hud_materials"] = n
        self.r.summary[cid] = "%d different #precache( \"material\" ) names (hard limit %d incl. stock; Blackwing safe line ~%d)" % (
            n, HUD_HARD, HUD_SAFE)
        if n > HUD_SAFE:
            self.r.add(cid, "red", "%d HUD materials registered: over the ~%d safe line. The map can drop to the title "
                       "screen (Com_ERROR Exceeded '512' items for type 'material')" % (n, HUD_SAFE), "", 0,
                       "Replace pictures instead of adding (map-only sets by renaming), or move stock-map-only pictures to Lua RegisterImage.")
        elif n >= HUD_NEAR:
            self.r.add(cid, "yellow", "%d HUD materials registered: only %d left before the ~%d safe line" % (n, HUD_SAFE - n, HUD_SAFE),
                       "", 0, "New HUD pictures should replace old ones, not add.")
        self.hud_first = first

    # ---------------------------------------------------------------- check: sound
    def check_sound(self):
        cid = "sound_aliases"
        banks = list(self.sound_banks)
        if not banks:
            for p in glob.glob(os.path.join(self.target, "sound", "zoneconfig", "*.szc")):
                banks.append((os.path.splitext(os.path.basename(p))[0], p, "", 0))
        loose = sorted(glob.glob(os.path.join(self.target, "sound", "aliases", "**", "*.csv"), recursive=True))
        if not banks and not loose:
            self.r.skipped[cid] = "no sound bank (.szc) or alias CSV"
            return
        self.r.ran[cid] = True
        csvs = []
        for name, szc, zr, ln in banks:
            try:
                txt = read_text(szc)
                txt = re.sub(r",\s*([\]\}])", r"\1", txt)
                d = json.loads(txt)
            except (OSError, ValueError) as e:
                self.r.add(cid, "red", "Sound zone config %s cannot be read: %s" % (name, e), self.rel(szc), 0,
                           "Fix the JSON (quotes, commas) in the .szc.")
                continue
            for src in d.get("Sources", []):
                fn = src.get("Filename", "")
                if not fn:
                    continue
                p = self.find_alias_csv(fn, src.get("Type", "ALIAS"))
                if not p:
                    self.r.add(cid, "red", "Sound bank %s lists %s, which does not exist" % (name, fn), self.rel(szc), 0,
                               "Put the CSV in sound\\aliases\\%s or remove it from the .szc Sources." % fn.replace("/", "\\"))
                    continue
                csvs.append((p, src.get("Type", "ALIAS")))
        if not banks:
            csvs = [(p, "ALIAS") for p in loose]
        seen_alias, n_rows, n_files, self.sound_files = {}, 0, 0, []
        done = set()
        for p, typ in csvs:
            if norm(p) in done or typ.upper() != "ALIAS":
                continue
            done.add(norm(p))
            pr = self.rel(p)
            try:
                lines = read_text(p).splitlines()
            except OSError:
                continue
            if not lines:
                continue
            hdr = [h.strip().lower() for h in lines[0].split(",")]
            try:
                ni = hdr.index("name")
            except ValueError:
                ni = 0
            specs = [i for i, h in enumerate(hdr) if h in ("filespec", "filespecsustain", "filespecrelease")]
            n_data = sum(1 for row in lines[1:] if row.strip() and not row.lstrip().startswith("#") and not row.startswith("//"))
            if n_data > ALIAS_ROWS_HARD:
                self.r.add(cid, "red", "%d rows in one alias CSV: over the ~%d per-CSV limit" % (n_data, ALIAS_ROWS_HARD), pr, 0,
                           "Split it into two CSVs and list both in the .szc Sources.", always=True)
            elif n_data >= ALIAS_ROWS_NEAR:
                self.r.add(cid, "yellow", "%d rows in one alias CSV: near the ~%d per-CSV limit (%d left)" % (
                    n_data, ALIAS_ROWS_HARD, ALIAS_ROWS_HARD - n_data), pr, 0,
                    "Start the next voices in a new CSV (listed in the .szc).", always=True)
            rows = 0
            for ln, row in enumerate(lines[1:], 2):
                if not row.strip() or row.lstrip().startswith("#") or row.startswith("//"):
                    continue
                cols = row.split(",")
                rows += 1
                nm = cols[ni].strip().lower() if ni < len(cols) else ""
                if nm and nm != "name":
                    if nm in seen_alias and seen_alias[nm][0] != p:
                        self.r.add(cid, "yellow", "Alias %s is in two CSVs (also %s:%d)" % (nm, self.rel(seen_alias[nm][0]),
                                                                                          seen_alias[nm][1]), pr, ln,
                                   "Keep one row; the second one wins or the link warns.")
                    seen_alias.setdefault(nm, (p, ln))
                for i in specs:
                    v = cols[i].strip() if i < len(cols) else ""
                    if not v:
                        continue
                    n_files += 1
                    f = self.find_file(v, prefixes=("sound_assets",))
                    if not f:
                        self.r.add(cid, "red", "Alias %s plays %s, which is not in sound_assets" % (nm, v), pr, ln,
                                   "Copy the sound to sound_assets\\%s, or fix FileSpec." % v)
                    else:
                        self.sound_files.append(f)
            n_rows += rows
        self.r.stats["alias_rows"] = n_rows
        self.r.summary[cid] = "%d alias CSV(s), %d rows, %d sound files checked" % (len(done), n_rows, n_files)

    def find_alias_csv(self, fn, typ="ALIAS"):
        fn = fn.replace("/", os.sep)
        folder = {"ALIAS": "aliases", "AMBIENT": "ambients", "REVERB": "reverbs", "DUCK": "ducks"}.get(
            str(typ).upper(), str(typ).lower() + "s")
        bases = [os.path.join(self.target, "sound", folder)]
        if self.tools_root:
            for sub in ("usermaps", "mods"):
                bases.append(os.path.join(self.tools_root, sub, self.map_name, "sound", folder))
            bases.append(os.path.join(self.tools_root, "share", "raw", "sound", folder))
            bases.append(os.path.join(self.tools_root, "sound", folder))
        for b in bases:
            p = os.path.join(b, fn)
            if os.path.isfile(p):
                return p
        return None

    # ---------------------------------------------------------------- check: images
    def check_images(self):
        cid = "images"
        imgs = getattr(self, "images", [])
        if not imgs:
            self.r.skipped[cid] = "no image entries with existing files"
            return
        self.r.ran[cid] = True
        self.img_bytes = 0
        n_npot = n_name = 0
        seen = set()
        for i, (e, g, p) in enumerate(imgs):
            if i % 500 == 0:
                self.log("Reading image sizes %d / %d ..." % (i, len(imgs)))
            gr = self.rel(g)
            ext = os.path.splitext(p)[1].lower()
            if ext not in IMAGE_EXTS:
                self.r.add(cid, "yellow", "Image %s is a %s file; the converter wants .tif .tga .png .dds .exr" % (e["name"], ext),
                           gr, e["line"], "Save it as .tif or .png.")
            sz = image_size(p)
            if not sz:
                self.r.add(cid, "red", "Image %s: %s cannot be read (broken or unknown format)" % (e["name"], self.rel(p)),
                           gr, e["line"], "Open and re-save it as .tif / .png.")
                continue
            w, h, mode = sz
            keys = e["keys"]
            comp = keys.get("compressionmethod", "").lower()
            est = w * h * (0.5 if "no alpha" in comp else (4 if "uncompressed" in comp else 1)) * (1.0 if keys.get("nomipmaps") == "1" else 1.33)
            if norm(p) not in seen:
                seen.add(norm(p))
                self.img_bytes += est
            if w > IMG_HUGE or h > IMG_HUGE:
                self.r.add(cid, "yellow", "Image %s is %dx%d: huge (~%.0f MB in the fast file)" % (e["name"], w, h, est / 1048576.0),
                           gr, e["line"], "Scale it to 2048 (or 4096 at most) unless it really needs it.")
            if w % 4 or h % 4:
                self.r.add(cid, "red" if comp and "uncompressed" not in comp else "yellow",
                           "Image %s is %dx%d: not a multiple of 4, block compression fails" % (e["name"], w, h), gr, e["line"],
                           "Resize to a multiple of 4 (best: a power of 2 like 512 / 1024 / 2048).")
            elif not (is_pow2(w) and is_pow2(h)) and keys.get("semantic", "").lower() not in ("2d", "hud", ""):
                n_npot += 1
                self.r.add(cid, "info", "Image %s is %dx%d: not a power of 2 (mips are worse; fine for HUD pictures)" % (e["name"], w, h),
                           gr, e["line"], "Resize to 256 / 512 / 1024 / 2048 for 3D textures.")
            sem = keys.get("semantic", "").lower()
            stem = os.path.splitext(os.path.basename(p))[0].lower()
            want = {"diffusemap": ("_c", "_col", "_d", "_diffuse", "_albedo", "_alb", "_color"),
                    "normalmap": ("_n", "_nml", "_normal", "_nrm"),
                    "glossmap": ("_g", "_gls", "_s", "_spec"), "specularmap": ("_s", "_spec", "_g")}.get(sem)
            if want and not re.search(r"(%s)(_\d+|\d+)?$" % "|".join(re.escape(x) for x in want), stem):
                n_name += 1
                self.r.add(cid, "info", "Image %s (%s) file %s does not end in %s" % (e["name"], sem, os.path.basename(p), want[0]),
                           gr, e["line"], "Name colour maps *_c, normal maps *_n, specular/gloss *_s / *_g so the semantic is obvious.")
        self.r.stats["images"] = len(imgs)
        self.r.summary[cid] = "%d image(s) read; %d not power of 2, %d off the _c/_n/_s naming" % (len(imgs), n_npot, n_name)

    # ---------------------------------------------------------------- check: duplicates
    def check_duplicates(self):
        cid = "duplicates"
        if not self.our_names:
            self.r.skipped[cid] = "no GDT entries"
            return
        self.r.ran[cid] = True
        ours = {os.path.basename(g).lower() for g in self.gdts}
        n_dup = n_stock = 0
        for name, defs in self.our_names.items():
            by_kind = {}
            for d in defs:   # a material and a model may share a name; the same KIND twice is the problem
                by_kind.setdefault(asset_family(d[0]), []).append(d)
            for fam, ds in by_kind.items():
                if len(ds) < 2 or fam == "derived":
                    continue
                n_dup += 1
                (k1, g1, l1), (k2, g2, l2) = ds[0], ds[1]
                self.r.add(cid, "red", "%s %s is defined %d times (first at %s:%d)" % (
                    fam, name, len(ds), os.path.basename(g1), l1), self.rel(g2), l2,
                    "Delete or rename one of them: two GDT entries with one name make the gdtdb / linker pick one at random or fail.")
            sg = self.stock["gdt_of"].get(name)
            stock_fams = {asset_family(k) for k in self.stock["names"].get(name, []) if not k.startswith("list:")}
            if sg and sg.lower() not in ours and asset_family(defs[0][0]) in stock_fams:
                n_stock += 1
                k, g, l = defs[0]
                self.r.add(cid, "yellow", "%s is also defined in the Mod Tools GDT %s" % (name, sg), self.rel(g), l,
                           "Rename ours (e.g. add a zm_bw_ prefix) so the two never fight.")
        self.r.summary[cid] = "%d names defined twice in our GDTs, %d clash with Mod Tools GDTs" % (n_dup, n_stock)

    # ---------------------------------------------------------------- check: size
    def check_size(self):
        cid = "size"
        self.r.ran[cid] = True
        img = getattr(self, "img_bytes", 0)
        mdl = sum(os.path.getsize(p) for p in set(self.model_files) if os.path.isfile(p))
        snd = sum(os.path.getsize(p) for p in set(getattr(self, "sound_files", [])) if os.path.isfile(p))
        total = img + mdl + snd
        mb = total / 1048576.0
        self.r.stats["size_mb"] = {"images": round(img / 1048576.0, 1), "models": round(mdl / 1048576.0, 1),
                                   "sounds": round(snd / 1048576.0, 1), "total": round(mb, 1)}
        self.r.summary[cid] = ("upper bound ~%.0f MB: images ~%.0f MB (compressed estimate), models ~%.0f MB, sounds ~%.0f MB "
                               "(raw .wav; the linker compresses)" % (mb, img / 1048576.0, mdl / 1048576.0, snd / 1048576.0))
        if mb > 4096:
            self.r.add(cid, "info", "Upper bound %.1f GB of assets in the GDTs (only what the zone uses is built)" % (mb / 1024.0), "", 0,
                       "Drop unused GDT entries / huge textures; only assets the zone uses end up in the build.")

    # ---------------------------------------------------------------- check: BSP
    def check_bsp(self):
        cid = "bsp"
        maps = []
        for pat in ("map_source/**/*.map", "*.map", "map*/*.map"):
            maps += glob.glob(os.path.join(self.target, pat.replace("/", os.sep)), recursive=True)
        if self.tools_root and self.map_name:
            maps += glob.glob(os.path.join(self.tools_root, "map_source", "**", self.map_name + ".map"), recursive=True)
        maps = sorted({norm(m): m for m in maps}.values())
        if not maps:
            self.r.skipped[cid] = "no .map file"
            return
        self.r.ran[cid] = True
        newest = {}   # one .map per map name: the newest copy (project map_source, mapN\, Mod Tools map_source)
        for m in maps:
            stem = os.path.splitext(os.path.basename(m))[0]
            if " " in stem or "(" in stem:
                continue
            if stem not in newest or os.path.getmtime(m) > os.path.getmtime(newest[stem]):
                newest[stem] = m
        n = 0
        for stem, m in sorted(newest.items()):
            bsps = []
            for root in self.raw_roots():
                bsps += glob.glob(os.path.join(root, "maps", "**", stem + ".d3dbsp"), recursive=True)
            if not bsps:
                if self.kind == "project" and stem == self.map_name:
                    self.r.add(cid, "yellow", "%s has never been compiled (no %s.d3dbsp)" % (os.path.basename(m), stem),
                               self.rel(m), 0, "Run Compile (BSP) + Light in Launcher before linking.")
                continue
            n += 1
            b = max(bsps, key=os.path.getmtime)
            mt, bt = os.path.getmtime(m), os.path.getmtime(b)
            if mt > bt + 2:
                hours = (mt - bt) / 3600.0
                main = stem.lower() == self.map_name.lower()
                self.r.add(cid, "red" if main else "yellow",
                           "BSP STALE: %s is newer than its compiled %s.d3dbsp by %.1f h; a link now ships the OLD geometry "
                           "(and new zones/volumes throw script errors)%s" % (
                               os.path.basename(m), stem, hours, "" if main else " - matters when you build " + stem),
                           self.rel(m), 0, "Compile the BSP (+ lights) again before Link; never upload a BSP STALE build.")
        self.r.summary[cid] = "%d .map file(s), %d compared with their .d3dbsp" % (len(maps), n)

    # ---------------------------------------------------------------- check: workshop
    def _steam_status(self, total):
        app, item = os.path.split(os.path.abspath(self.target))
        content, app_id = os.path.split(app)
        root, area = os.path.split(content)
        if app_id != "311210" or not item.isdecimal() or area.lower() != "content":
            return "unconfirmed"
        try:
            text = read_text(os.path.join(root, "appworkshop_311210.acf"))
        except (OSError, ValueError):
            return "unconfirmed"
        # Steam also lists incomplete subscriptions under WorkshopItemDetails.
        section = re.search(r'"WorkshopItemsInstalled"\s*\{((?:[^{}]|\{[^{}]*\})*)\}', text)
        entry = section and re.search(r'"%s"\s*\{([^{}]*)\}' % item, section[1])
        if not entry or not re.search(r'"manifest"\s*"[1-9]\d*"', entry[1]):
            return "unconfirmed"
        size = re.search(r'"size"\s*"(\d{1,20})"', entry[1])
        if not size or not total:
            return "unconfirmed"
        return "manifest size matched" if int(size[1]) == total else "size mismatch"

    def workshop_inventory(self):
        """01-02: downloaded Workshop packages keep metadata at the root.

        Inventory names only. Never open binary packs or treat a preallocated
        file as proof of installation, source access or a successful build.
        """
        root = os.path.join(self.target, "workshop.json")
        if (os.getenv("BW_WORKSHOP_INVENTORY", "1") == "0"
                or self.kind != "package" or not os.path.isfile(root)
                or os.path.isfile(os.path.join(self.target, "zone", "workshop.json"))):
            return False
        self.r.ran["workshop"] = True
        try:
            metadata = json.loads(read_text(root))
            name = metadata.get("FolderName") if isinstance(metadata, dict) else None
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Missing FolderName")
        except (OSError, ValueError) as exc:
            self.r.add("workshop", "red", "Invalid Workshop metadata: %s" % exc,
                       "workshop.json", 0, "Check the downloaded package.")
            return False
        counts = dict(packs=0, scripts=0, animations=0)
        total = 0
        incomplete = False
        for folder, _, files in os.walk(self.target):
            for filename in files:
                try:
                    total += os.path.getsize(os.path.join(folder, filename))
                except OSError:
                    incomplete = True
                ext = os.path.splitext(filename)[1].lower()
                if ext in (".ff", ".xpak"):
                    counts["packs"] += 1
                elif ext in (".gsc", ".csc", ".gsh", ".csh"):
                    counts["scripts"] += 1
                elif ext in (".seanim", ".xanim_bin", ".xanim_export"):
                    counts["animations"] += 1
        status = "unconfirmed" if incomplete else self._steam_status(total)
        self.r.env.update(map_name=name, workshop_inventory=counts, steam_status=status)
        self.r.add("workshop", "yellow",
                   "%s: %d compiled packs, %d loose scripts, %d animation files" %
                   (name, counts["packs"], counts["scripts"], counts["animations"]),
                   "workshop.json", 0,
                   "Steam: %s. Inventory only. Use the original project for build checks." % status)
        return bool(counts["packs"] and not self.main_zones and not self.gdts
                    and not counts["scripts"] and not counts["animations"])

    def check_workshop(self):
        cid = "workshop"
        if self.r.ran.get(cid):
            return
        wj = os.path.join(self.target, "zone", "workshop.json")
        if self.kind != "project" or not os.path.isdir(os.path.join(self.target, "zone")):
            if not os.path.isfile(wj):
                self.r.skipped[cid] = "not a Workshop project (no zone\\workshop.json) - packages are added to a map first"
                return
        self.r.ran[cid] = True
        if not os.path.isfile(wj):
            self.r.add(cid, "yellow", "No zone\\workshop.json yet", "zone", 0,
                       "Make it in Launcher (Workshop tab) or copy one: Title, Description, FolderName, Type, Tags.")
        else:
            try:
                d = json.loads(read_text(wj))
            except ValueError as e:
                self.r.add(cid, "red", "workshop.json is not valid JSON: %s" % e, self.rel(wj), 0, "Fix the quotes / commas.")
                d = None
            if d is not None:
                for k in ("Title", "Description", "FolderName", "Type"):
                    if not str(d.get(k, "")).strip():
                        self.r.add(cid, "red", "workshop.json has no %s" % k, self.rel(wj), 0, "Fill in %s." % k)
                if d.get("FolderName") and self.kind == "project" and d["FolderName"] != self.map_name:
                    self.r.add(cid, "red", "FolderName %s is not the map name %s" % (d["FolderName"], self.map_name), self.rel(wj), 0,
                               "FolderName must be the usermaps / mods folder name.")
                if str(d.get("Type", "")).lower() not in ("map", "mod", ""):
                    self.r.add(cid, "red", "Type must be map or mod, not %s" % d.get("Type"), self.rel(wj), 0, "Set Type.")
                if not str(d.get("Tags", "")).strip():
                    self.r.add(cid, "yellow", "workshop.json has no Tags", self.rel(wj), 0, "Add Tags (e.g. Zombies).")
                if not str(d.get("PublisherID", "")).strip():
                    self.r.add(cid, "info", "No PublisherID: the next upload makes a NEW Workshop item", self.rel(wj), 0,
                               "Put the existing item id in PublisherID to update it instead.")
                if len(str(d.get("Description", ""))) > 8000:
                    self.r.add(cid, "yellow", "Description is %d characters (Steam cuts at 8000)" % len(d["Description"]),
                               self.rel(wj), 0, "Shorten it.")
        pv = os.path.join(self.target, "zone", "previewimage.png")
        if not os.path.isfile(pv):
            pv2 = glob.glob(os.path.join(self.target, "zone", "previewimage.*"))
            pv = pv2[0] if pv2 else ""
        if not pv:
            self.r.add(cid, "red", "No zone\\previewimage.png (Steam needs a preview picture)", "zone", 0,
                       "Add a 16:9 PNG/JPG under 1 MB as zone\\previewimage.png.")
        else:
            s = os.path.getsize(pv)
            if s >= PREVIEW_MAX:
                self.r.add(cid, "red", "previewimage is %.2f MB: Steam refuses previews of 1 MB or more" % (s / 1048576.0),
                           self.rel(pv), 0, "Save it smaller (JPG quality 85, or 1280x720).")
            elif s >= PREVIEW_MAX * 0.9:
                self.r.add(cid, "yellow", "previewimage is %.0f KB: close to Steam's 1 MB limit" % (s / 1024.0), self.rel(pv), 0,
                           "Keep it under 1 MB when you change it.")
        self.r.summary[cid] = "workshop.json + preview image checked"

    # ---------------------------------------------------------------- run
    def run(self):
        t0 = time.time()
        if not os.path.isdir(self.target):
            raise FileNotFoundError("Folder not found: %s" % self.target)
        self.sound_banks, self.model_files, self.images, self.map_stem, self.zone_names = [], [], [], "", set()
        self.discover()
        if self.workshop_inventory():
            for cid in CHECK_TITLES:
                if cid != "workshop":
                    self.r.skipped[cid] = "Compiled Workshop inventory only"
            self.r.stats["seconds"] = round(time.time() - t0, 1)
            return self.r
        self.log("Indexing Mod Tools assets (first time takes a minute, then cached) ...")
        self.stock = stock_index(self.tools_root, self.use_cache, self.log)
        self.r.env["stock_names"] = len(self.stock["names"])
        self.read_zones()
        self.read_gdts()
        steps = [("zone_refs", self.check_zone_refs), ("zone_refs", self.check_map_models), ("gdt_files", self.check_gdt_files), ("scripts", self.check_scripts),
                 ("gsc_syntax", self.check_gsc_syntax), ("hud_materials", self.check_hud),
                 ("sound_aliases", self.check_sound), ("images", self.check_images),
                 ("duplicates", self.check_duplicates), ("size", self.check_size), ("bsp", self.check_bsp),
                 ("workshop", self.check_workshop)]
        for cid, fn in steps:
            self.log("Checking: %s ..." % CHECK_TITLES[cid])
            try:
                fn()
            except Exception as e:  # noqa: BLE001 - one broken check must not hide the others
                self.r.add(cid, "yellow", "This check crashed: %s: %s" % (type(e).__name__, e), "", 0,
                           "Tell Claude; the other checks still ran.")
        self.r.stats["seconds"] = round(time.time() - t0, 1)
        return self.r


def run_check(target, **kw):
    return Checker(target, **kw).run()


def save_reports(report, json_path=None, txt_path=None):
    os.makedirs(CACHE_DIR, exist_ok=True)
    json_path = json_path or os.path.join(CACHE_DIR, "last_report.json")
    txt_path = txt_path or os.path.join(CACHE_DIR, "last_report.txt")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report.to_dict(), f, indent=1)
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(report.to_text())
    return json_path, txt_path


def main(argv=None):
    ap = argparse.ArgumentParser(description=APP + ": checks a BO3 map / mod / package before you build it (read only).")
    ap.add_argument("target", nargs="?", help="project or package folder (default: our BO3 project)")
    ap.add_argument("--zone", help="the .zone file to check (default: zone_source\\*.zone)")
    ap.add_argument("--tools-root", help="BO3 Mod Tools folder (default: found in the Steam libraries)")
    ap.add_argument("--compile", action="store_true", help="also compile each of our scripts with acts gscc -g bo3")
    ap.add_argument("--json", help="write the JSON report here")
    ap.add_argument("--txt", help="write the text report here")
    ap.add_argument("--no-cache", action="store_true", help="re-read every Mod Tools GDT")
    ap.add_argument("--quiet", action="store_true", help="print only the summary")
    ap.add_argument("--list-packages", action="store_true", help="list the BO3 packages our tools wrote and stop")
    a = ap.parse_args(argv)
    if a.list_packages:
        for label, p in staging_packages():
            print("%-40s %s" % (label, p))
        return 0
    target = a.target or default_target()
    try:
        rep = run_check(target, tools_root=a.tools_root, zone=a.zone, compile_gsc=a.compile, use_cache=not a.no_cache,
                        log=(lambda s: None) if a.quiet else (lambda s: print(s, file=sys.stderr, flush=True)))
    except Exception as e:  # noqa: BLE001
        print("Could not run: %s" % e, file=sys.stderr)
        return 3
    jp, tp = save_reports(rep, a.json, a.txt)
    text = rep.to_text()
    if a.quiet:
        text = text.split("\n\n")[0] + "\n\n" + "\n".join(text.split("\n\n")[1].splitlines()) + "\n"
    try:
        sys.stdout.write(text)
    except UnicodeEncodeError:
        sys.stdout.write(text.encode("ascii", "replace").decode("ascii"))
    print("\nReports: %s\n         %s" % (jp, tp))
    return {"green": 0, "yellow": 1, "red": 2}[rep.verdict()]


if __name__ == "__main__":
    sys.exit(main())
