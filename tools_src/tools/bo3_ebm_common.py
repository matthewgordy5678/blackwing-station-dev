r"""bo3_ebm_common.py - shared bits of the Target: BO3 exports of the Enemy Maker, Bot Brain Maker, Mode Maker,
Relic Maker and Battle Pass Maker (12-01, claude-bo3-enemy-bots-modes).

Each tool keeps its BO7 output unchanged; its BO3 export (tools\<x>_bo3_export.py) writes a self-contained Black Ops III
(T7) pack OFFLINE into D:\zm_bo7_staging\bo3_export\<kind>\ (env BW_BO3_EXPORT_OUT moves the root; tests use a temp
folder):
    scripts\zm\zm_bw_<kind>.gsc     T7 GSC in the owner's BO3 map style (REGISTER via system::register, round zombies
                                    promoted by script, AddTestClient computers, dvar switches, IPrintLn HUD)
    zone\zm_bw_<kind>.zone          the lines to add to the map's / mod's .zone
    README.md                       install steps, what maps how, what cannot be ported
    bo3_<kind>_report.json          checks + per-feature mapping (full / partial / none)
The GSC follows the rules that let acts gscc -g bo3 compile it (no #insert / macros, no [] literals, no foreach).
Never runs the BO3 linker, never writes into the owner's BO3 project, a usermap, a mod or Kronos.
"""
import datetime
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bo3_target as T  # noqa: E402
from bo3_gums_ee import common as B  # noqa: E402

gsc_str = B.gsc_str
gsc_num = B.gsc_num
safe_name = B.safe_name
braces_ok = B.braces_ok
acts_exe = B.acts_exe


def default_out(kind):
    return os.path.join(T.out_root(), kind)


def stamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def gint(v, d=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return d


def gflt(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def gbool(v):
    return "true" if (v and str(v) not in ("0", "false", "False")) else "false"


class Report:
    """checks + mapping rows + warnings of one export; .result is printed as 'RESULT <json>' (last line)"""

    def __init__(self, kind, out, log=print):
        self.kind, self.out, self.log = kind, out, log
        self.checks, self.warnings, self.mapping = [], [], []

    def check(self, name, ok, detail=""):
        self.checks.append({"check": name, "ok": bool(ok), "detail": detail})
        self.log(("OK   " if ok else "FAIL ") + name + (" - " + detail if detail else ""))
        return ok

    def warn(self, text):
        self.warnings.append(text)
        self.log("WARN " + text)

    def map(self, feature, status, how):
        """status: full = same behaviour in BO3 / partial = works with a difference / none = cannot be ported"""
        self.mapping.append({"feature": feature, "status": status, "bo3": how})

    @property
    def ok(self):
        return all(c["ok"] for c in self.checks)

    def unmappable(self):
        return [m for m in self.mapping if m["status"] == "none"]

    def result(self, **extra):
        r = {"ok": self.ok, "kind": self.kind, "out": self.out, "checks": self.checks, "warnings": self.warnings,
             "unmappable": [m["feature"] for m in self.unmappable()]}
        r.update(extra)
        return r


def prepare(out):
    """empties the out folder (only a folder under the export root or a temp folder) and makes the sub folders"""
    out = os.path.abspath(out)
    root = os.path.abspath(T.out_root())
    tmp = os.path.abspath(os.environ.get("TEMP") or os.environ.get("TMP") or "")
    try:
        under_root = os.path.commonpath([root, out]) == root and out != root
    except ValueError:      # another drive
        under_root = False
    inside = under_root or bool(tmp and out.lower().startswith(tmp.lower()))
    if not inside:
        raise RuntimeError("refusing to clean a folder outside the BO3 export root / temp: " + out)
    B.clean_dir(out)
    for d in ("scripts\\zm", "zone"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    return out


def write(path, text, crlf=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\r\n" if crlf else "\n") as fh:
        fh.write(text)
    return path


def chunk_funcs(prefix, lines_per_item, per_func=25):
    """[[lines of item 1], [lines of item 2], ...] -> (calls text, functions text): GSC functions of <= per_func items"""
    calls, funcs = [], []
    items = list(lines_per_item)
    for i in range(0, max(1, len(items)), per_func):
        fn = "%s_%d" % (prefix, i // per_func + 1)
        calls.append("    %s();" % fn)
        body = [l for it in items[i:i + per_func] for l in it] or ["    // (none)"]
        funcs.append("function %s()\n{\n%s\n}\n" % (fn, "\n".join(body)))
    return "\n".join(calls), "\n".join(funcs)


def common_checks(rep, gsc_text, gsc_path, out, compile_check=True):
    """the structure checks every exported GSC must pass + the offline acts compile"""
    rep.check("braces / parens balanced", braces_ok(gsc_text))
    rep.check("no [] literal (acts bo3 has no CreateArray)", not re.search(r"=\s*\[\]", gsc_text))
    rep.check("no foreach / #insert / IS_TRUE macro (acts bo3 rules)",
              not re.search(r"^\s*foreach\s*\(|^#insert|IS_TRUE\(", gsc_text, re.M))
    ns = re.search(r"^#namespace (\w+);", gsc_text, re.M)
    base = os.path.splitext(os.path.basename(gsc_path))[0]
    rep.check("namespace = file name", bool(ns) and ns.group(1) == base, ns.group(1) if ns else "no #namespace")
    rep.check("registers itself (system::register)", 'system::register("%s"' % base in gsc_text)
    if compile_check:
        work = os.path.join(out, "_compile")
        ok, detail = B.acts_compile(gsc_path, work)
        if ok is None:
            rep.warn(detail)
        else:
            rep.check("acts gscc -g bo3 compiles %s" % os.path.basename(gsc_path), ok, detail)
        shutil.rmtree(work, ignore_errors=True)


def zone_text(title, gsc_names, extra=()):
    z = ["// %s: add these lines to your map's or mod's .zone (zone_source)" % title]
    z += ["scriptparsetree,scripts/zm/%s.gsc" % n for n in gsc_names]
    z += list(extra)
    return "\n".join(z) + "\n"


def mapping_table(rep):
    rows = ["| Feature | BO3 | How |", "|---|---|---|"]
    rows += ["| %s | %s | %s |" % (m["feature"], m["status"], m["bo3"].replace("|", "/")) for m in rep.mapping]
    return "\n".join(rows)


def unmappable_list(rep):
    u = rep.unmappable()
    if not u:
        return "- none."
    return "\n".join("- **%s**: %s" % (m["feature"], m["bo3"]) for m in u)


INSTALL_COMMON = r"""## Install (`<root>` = the BO3 Mod Tools folder, e.g. `D:\SteamLibrary\steamapps\common\Call of Duty Black Ops III`)
1. Copy `scripts\zm\{gsc}.gsc` to `<root>\usermaps\<map>\scripts\zm\` (a mod: `<root>\mods\<mod>\scripts\zm\`).
2. Add `#using scripts\zm\{gsc};` to your map's main script (`scripts\zm\<map>.gsc`). The file registers itself
   (system::register) - nothing else to call.
3. Add the lines of `zone\{gsc}.zone` to `<map>\zone_source\<map>.zone` (or the mod's `zm_mod.zone`).
4. Compile + link with the Launcher as usual.
"""


def finish(rep, out, readme, report_name, extra=None, log=print):
    write(os.path.join(out, "README.md"), readme)
    res = rep.result(**(extra or {}))
    with open(os.path.join(out, report_name), "w", encoding="utf-8") as fh:
        json.dump({"result": res, "mapping": rep.mapping}, fh, indent=1)
    log("RESULT " + json.dumps({k: res[k] for k in res if k != "checks"}))
    return 0 if rep.ok else 1


# ---------------------------------------------------------------- window helpers (the 5 makers' "Target: BO7 / BO3")
def target_combo(parent, side="right", padx=(8, 0), tool=None, only=("bo7", "bo3")):
    """'Target: [BO7|BO3]' on a toolbar -> the StringVar (BO7 = the tool's normal Write to mod, unchanged).
    12-01 claude-cod-coverage: tool = its id in data\\game_targets.json -> the games it supports (restricted to only)
    and the Studio's preselected game (env BW_TARGET / --target)."""
    import tkinter as tk
    from tkinter import ttk
    values = T.TARGETS
    first = "BO7"
    try:
        import game_targets as GT
        if tool:
            values = GT.labels_for(tool, only=only) or T.TARGETS
        first = GT.initial_target(tool)
    except Exception:  # noqa: BLE001
        pass
    var = tk.StringVar(value=first if first in values else "BO7")
    f = ttk.Frame(parent)
    f.pack(side=side, padx=padx)
    ttk.Label(f, text="Target:").pack(side="left")
    ttk.Combobox(f, textvariable=var, values=values, state="readonly", width=5).pack(side="left", padx=(2, 0))
    return var


def _py():
    exe = shutil.which("py")
    if exe:
        return [exe, "-3.12"]
    e = sys.executable
    if e.lower().endswith("pythonw.exe"):
        e = e[:-len("pythonw.exe")] + "python.exe"
    return [e]


def run_export_async(root, script, args, on_line, on_done):
    """runs py -3.12 tools\\<script> <args> in a thread (the export writes only to the BO3 staging folder); every output
    line -> on_line(text) and at the end on_done(rc, result dict or None), both on the Tk thread (root.after)"""
    import subprocess
    import threading
    cmd = _py() + [os.path.join(HERE, script)] + list(args)

    def work():
        res, rc = None, 2
        try:
            p = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for ln in p.stdout:
                ln = ln.rstrip("\n")
                if ln.startswith("RESULT "):
                    try:
                        res = json.loads(ln[7:])
                    except ValueError:
                        pass
                root.after(0, on_line, ln)
            rc = p.wait()
        except OSError as ex:
            root.after(0, on_line, "BO3 export could not start: %s" % ex)
        root.after(0, on_done, rc, res)
    threading.Thread(target=work, daemon=True).start()


def done_text(kind, rc, res):
    """one status line for a finished BO3 export"""
    out = (res or {}).get("out") or default_out(kind)
    if rc == 0 and res and res.get("ok"):
        n = len(res.get("unmappable") or [])
        return True, "BO3 pack written -> %s (README.md: install steps; %d feature(s) cannot be ported)" % (out, n)
    return False, "BO3 export has problems - see the log (%s)" % out
