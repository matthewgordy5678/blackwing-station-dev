"""Shared helpers for the GobbleGum Maker and EE Maker BO3 targets (gum_bo3_export.py, ee_bo3_export.py), 12-01.

GDT entries (image + 2D material, copied from the stock HUD icon settings the owner's add_hud_icon.py uses), zone
lines, the acts gscc -g bo3 offline compile check, GSC string escaping. Offline only: never runs the BO3 linker,
never writes into a BO3 install, usermap or mod.
"""
import os
import re
import shutil
import subprocess
import os as _os289, sys as _sys289  # ACTS-LOCK-TESTS-289
_t289 = _os289.path.dirname(_os289.path.dirname(_os289.path.abspath(__file__)))
if _t289 not in _sys289.path:
    _sys289.path.insert(0, _t289)
try:  # ACTS-LOCK-TESTS-289: acts.exe runs under the shared acts lock (bw_acts_lock); other commands pass through
    from bw_acts_lock import subprocess_run as _acts_run
except ImportError:  # pragma: no cover - tool copied without bw_acts_lock: old behaviour
    _acts_run = subprocess.run

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
STAGING = r"D:\zm_bo7_staging\bo3_export"
ACTS_DEFAULT = r"C:\BO7 Kronos\cod25\kronos\tools\acts.exe"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def acts_exe():
    try:
        import sys
        sys.path.insert(0, TOOLS) if TOOLS not in sys.path else None
        import bw_paths
        p = bw_paths.acts()
        if p and os.path.isfile(p):
            return p
    except Exception:  # noqa: BLE001 - optional
        pass
    return ACTS_DEFAULT if os.path.isfile(ACTS_DEFAULT) else None


def gsc_str(s, limit=180):
    """a T7 GSC string literal (no \\ or " inside; long text split so no constant is over ~255 letters)"""
    s = str(s if s is not None else "").replace("\\", "/").replace('"', "'").replace("\r", " ").replace("\n", " ")
    s = s.encode("ascii", "replace").decode("ascii")
    parts = [s[i:i + limit] for i in range(0, len(s), limit)] or [""]
    return " + ".join('"%s"' % p for p in parts)


def gsc_num(v):
    v = float(v or 0)
    return ("%d" % v) if v == int(v) else ("%.3f" % v).rstrip("0")


def safe_name(s):
    return re.sub(r"[^a-z0-9_]", "_", str(s).lower()).strip("_") or "x"


def gdt_text(entries, header=""):
    """entries = [(material name, png path relative to the BO3 root)] -> a .gdt with one image + one 2D material each"""
    with open(os.path.join(HERE, "gdt_material.tmpl"), encoding="utf-8") as fh:
        mat = fh.read().rstrip("\n")
    with open(os.path.join(HERE, "gdt_image.tmpl"), encoding="utf-8") as fh:
        img = fh.read().rstrip("\n")
    parts = ["{"]
    for name, png in entries:
        parts.append('\t"%s" ( "material.gdf" )\n\t{\n%s\n\t}' % (name, mat.replace("@IMAGE@", "i_" + name)))
        parts.append('\t"i_%s" ( "image.gdf" )\n\t{\n%s\n\t}' % (name, img.replace("@PNG@", png.replace("\\", "\\\\"))))
    parts.append("}")
    return "\n".join(parts) + "\n"


def parse_gdt(text):
    """{entry name: (gdf kind, {key: value})} - a small reader for the structural tests"""
    out = {}
    for m in re.finditer(r'\t"([^"]+)" \( "([a-z0-9_]+)\.gdf" \)\n\t\{\n(.*?)\n\t\}', text, re.S):
        keys = dict(re.findall(r'^\t\t"([^"]+)" "([^"]*)"', m.group(3), re.M))
        out[m.group(1)] = (m.group(2), keys)
    return out


def braces_ok(text):
    """GSC brace / paren balance outside strings and comments"""
    t = re.sub(r'"(?:[^"\\]|\\.)*"', '""', text)
    t = re.sub(r"//[^\n]*", "", t)
    t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
    return t.count("{") == t.count("}") and t.count("(") == t.count(")") and t.count("[") == t.count("]")


def acts_compile(gsc_path, work):
    """(ok, detail): acts gscc -g bo3 -p pc. None = acts.exe not found (skipped). Offline; no BO3 linker."""
    acts = acts_exe()
    if not acts:
        return None, "acts.exe not found: BO3 compile check skipped"
    os.makedirs(work, exist_ok=True)
    out = os.path.join(work, os.path.splitext(os.path.basename(gsc_path))[0])
    if os.path.isfile(out + ".gscc"):
        os.remove(out + ".gscc")
    # acts has no #precache handler for bo3: compile a copy with those lines commented out (the BO3 linker reads them)
    staged = os.path.join(work, os.path.basename(gsc_path))
    with open(gsc_path, encoding="utf-8") as fh:
        text = fh.read()
    with open(staged, "w", encoding="utf-8") as fh:
        fh.write(re.sub(r"^#precache\(", "// #precache(", text, flags=re.M))
    try:
        from bw_build_guard import assert_build_allowed
        assert_build_allowed("bo3 gums acts gscc")
        p = _acts_run([acts, "gscc", "-g", "bo3", "-p", "pc", "-o", out, staged], cwd=work,
                           capture_output=True, text=True, timeout=300, creationflags=NOWIN)
    except (OSError, subprocess.SubprocessError) as e:
        return None, "acts did not run: %s" % e
    txt = ((p.stdout or "") + (p.stderr or "")).strip()
    if p.returncode != 0 or not os.path.isfile(out + ".gscc"):
        return False, "acts gscc -g bo3 failed:\n" + txt[-1500:]
    return True, "acts gscc -g bo3 OK (%d bytes)" % os.path.getsize(out + ".gscc")


def clean_dir(path, keep_root=True):
    """empties a staging output dir (only ever under STAGING or a test temp dir)"""
    if os.path.isdir(path):
        for fn in os.listdir(path):
            p = os.path.join(path, fn)
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    os.makedirs(path, exist_ok=True)
