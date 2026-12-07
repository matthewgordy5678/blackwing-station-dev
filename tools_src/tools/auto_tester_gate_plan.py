# owner: Claude 10 (GATE-PANEL-114, 2026-12-07); used by auto_tester_probe_panel.py (Claude 4's), hook only
"""Auto Tester pre-live gate panel: the map choice (--expect), the planned set (--with) and plain words for the gate's rows.

  EXPECTS        ashes / kino / nacht / harvest (kino adds --keep-theater: the gate refuses a Kino plan without it)
  DEFAULT_PLAN   the planned own-map set, Claude 1 2026-12-07: Kino coll2d + Harvest 49f44228 + Nacht v4 (cell 529) 85e0e7a0
  gate_cmd()     the kino_prelive_check.py command: the candidate (the From folder when it is the package being armed), --expect,
                 --helper, and --with = the planned set minus the candidate itself. An Ashes probe gate takes no planned set.
  plain()        rows "c planned set" and "c mod.ff tiles" in plain words (the raw detail stays in the output box)

Pure functions, no Tk: tested headless. Nothing here arms, installs or launches anything; the gate itself is read-only.
"""
import hashlib
import os
import re

import auto_tester_probe_panel as PP

HERE = os.path.dirname(os.path.abspath(__file__))
EXPECTS = ("ashes", "kino", "nacht", "harvest")
OWN_MAPS = ("kino", "nacht", "harvest")
# (map, folder, mod.ff sha256[:8] the plan was decided on). Staged folders are relative to the workbench.
DEFAULT_PLAN = (
    ("kino", "E:/zm_bo7_custom_ff/bw_own_theater_coll2d", "cc8f21b1"),
    ("harvest", "staged/harvest_head_107/bw_own_harvest_coll", "49f44228"),
    ("nacht", "staged/nacht_geo_100/v4_529/bw_own_nacht_coll106b", "85e0e7a0"),
)
MAP_PREFIX = {"kino": "bw_own_theater_coll", "nacht": "bw_own_nacht_", "harvest": "bw_own_harvest_"}
ROLE = (("bw_own_theater_coll", "Kino floor"), ("bw_own_nacht_", "Nacht floor"), ("bw_own_harvest_", "Harvest floor"),
        ("bw_coll_probe", "probe"), ("bw_own_theater_", "Kino zone"))
SEP = ";"
PROBE_DEFAULTS = {"name": "bw_coll_probe3b", "src": "", "helper": "bw_coll_probe_tp"}


def workbench():
    try:
        import bw_paths
        return bw_paths.workbench()
    except Exception:  # noqa: BLE001  (from source the workbench is the folder above tools\)
        return os.path.dirname(HERE)


def resolve(p):
    p = (p or "").strip().strip('"').strip("'").strip()
    if not p:
        return ""
    return os.path.normpath(p if os.path.isabs(p) else os.path.join(workbench(), p))


def default_plan_text():
    return (SEP + " ").join(p for _m, p, _h in DEFAULT_PLAN)


def parse_plan(text, check=True):
    """'a; b; c' (or one per line) -> resolved folders. check: every one must be a package folder (mod.json + mod.ff)."""
    out = []
    for part in re.split(r"[;\r\n]+", text or ""):
        p = resolve(part)
        if not p or os.path.normcase(p) in {os.path.normcase(x) for x in out}:
            continue
        if check and not (os.path.isfile(os.path.join(p, "mod.json")) and os.path.isfile(os.path.join(p, "mod.ff"))):
            raise ValueError("Planned set: %s is not a package folder (needs mod.json and mod.ff)." % p)
        out.append(p)
    return out


def sha8(folder):
    try:
        with open(os.path.join(folder, "mod.ff"), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:8]
    except OSError:
        return None


def role(name):
    for prefix, r in ROLE:
        if name.startswith(prefix):
            return r
    return None


def nice(name):
    r = role(name)
    return "%s (%s)" % (name, r) if r else name


def plan_notes(paths):
    """one line per planned folder: which map, which mod.ff, and whether it is the build the plan was decided on"""
    planned = {os.path.normcase(resolve(p)): (m, h) for m, p, h in DEFAULT_PLAN}
    notes = []
    for p in paths:
        h = sha8(p)
        m, want = planned.get(os.path.normcase(p), (None, None))
        line = "%s: mod.ff %s" % (nice(os.path.basename(p)), h or "missing")
        if want:
            line += " (the planned build)" if h == want else " - NOT the planned build %s" % want
        notes.append(line)
    return notes


def plan_member(expect, paths):
    pre = MAP_PREFIX.get(expect)
    if not pre:
        return None
    return next((p for p in paths if os.path.basename(p).startswith(pre)), None)


def fill_for_expect(expect, fields, plan_text):
    """the panel's map choice: an own map takes its package from the planned set (name + From folder, no helper); Ashes goes
    back to the probe defaults. fields = {name/src/helper: object with get()/set()}. -> a note for the status line"""
    try:
        member = plan_member(expect, parse_plan(plan_text, check=False))
    except ValueError:
        member = None
    if member:
        fields["name"].set(os.path.basename(member))
        fields["src"].set(member)
        fields["helper"].set("")
        note = "%s gate: package %s from the planned set." % (expect.capitalize(), os.path.basename(member))
        if expect in ("nacht", "harvest"):
            note += " Gate only: do not arm a %s floor before its stage move is in the installed own_maps." % expect.capitalize()
        return note
    if expect == "ashes" and fields["name"].get().startswith("bw_own_"):
        for k, v in PROBE_DEFAULTS.items():
            fields[k].set(v)
        return "Ashes probe gate: probe defaults back (%s, helper %s)." % (PROBE_DEFAULTS["name"], PROBE_DEFAULTS["helper"])
    return ""


def gate_target(package, src=""):
    """the folder the gate checks: a full path as given; the From folder when it holds this package (the build arm installs);
    otherwise the installed kronos\\mods folder"""
    package = (package or "").strip()
    if not package:
        raise ValueError("Enter the package folder (name under kronos\\mods or a full path).")
    if os.path.isabs(package):
        return os.path.normpath(package)
    s = resolve(src)
    if s and os.path.basename(s) == package:
        return s
    return os.path.join(PP.KRONOS_MODS, package)


def gate_cmd(package, expect, helper="", src="", planned=()):
    """-> (argv for kino_prelive_check.py, notes for the panel)"""
    if expect not in EXPECTS:
        raise ValueError("expect must be one of: %s" % ", ".join(EXPECTS))
    path = gate_target(package, src)
    name = os.path.basename(path)
    cmd = PP.python_cmd() + [PP.find_script("kino_prelive_check.py"), path, "--expect", expect, "--json"]
    notes = ["Candidate: %s (%s)" % (path, "mod.ff %s" % (sha8(path) or "missing"))]
    if (helper or "").strip():
        cmd += ["--helper", helper.strip()]
    if expect == "kino":
        cmd.append("--keep-theater")
        notes.append("Kino gate: --keep-theater (Kino's zones stay ON; arm with --keep-theater too).")
    planned = list(planned or [])
    if planned and expect == "ashes":
        notes.append("Planned set not used: an Ashes probe gate checks the probe alone (probes go one at a time).")
        planned = []
    with_ = []
    for p in planned:
        if os.path.normcase(p) == os.path.normcase(path):
            continue
        if os.path.basename(p) == name:
            a, b = sha8(path), sha8(p)
            notes.append("Planned %s has the candidate's name: the gate checks the candidate's build in its place%s." % (
                p, "" if a == b else " (candidate mod.ff %s, planned %s)" % (a, b)))
            continue
        with_.append(p)
    if with_:
        cmd += ["--with"] + with_
        notes.append("Planned set (--with):")
        notes += ["  " + n for n in plan_notes(with_)]
    elif expect in OWN_MAPS:
        notes.append("No planned set: row c planned set is not run.")
    return cmd, notes


def panel_gate_cmd(package, expect, helper, src, plan_text):
    """the panel's Pre-live gate button: the planned set is read (and must exist) only for an own-map gate"""
    if expect in OWN_MAPS:
        return gate_cmd(package, expect, helper, src, parse_plan(plan_text))
    cmd, notes = gate_cmd(package, expect, helper, src, ())
    if (plan_text or "").strip():
        notes.append("Planned set not used: an Ashes probe gate checks the probe alone (probes go one at a time).")
    return cmd, notes


def _who(names):
    names = [nice(n.strip()) for n in names.split(",") if n.strip()]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


_CLAIM = {"cell": "use Ashes collision cell %s", "slot": "fill collision slot %s",
          "name": "carry the same collision tile %s", "off": "switch off Ashes' own tile %s"}
_ORDER = ("cell", "slot", "name", "off")


def _and(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _problems(probs):
    """the gate's clash list -> sentences; claims shared by the same packages are merged into one sentence"""
    shared, other = {}, []
    for s in [x.strip() for x in probs.split("; ") if x.strip()]:
        m = re.match(r"^(cell|slot|name|off) (\S+) claimed by (.+)$", s)
        if m:
            kind, v, who = m.groups()
            key = tuple(n.strip() for n in who.split(",") if n.strip())
            shared.setdefault(key, []).append((_ORDER.index(kind), _CLAIM[kind] % v))
            continue
        m = re.match(r"^tile (\S+) is provided by (.+) but switched off by (.+)$", s)
        if m:
            other.append("%s switches off tile %s that %s provides" % (_who(m.group(3)), m.group(1), _who(m.group(2))))
            continue
        m = re.match(r"^--with (.+): no mod\.json$", s)
        if m:
            other.append("%s is not a package folder (no mod.json)" % m.group(1))
            continue
        m = re.match(r"^--with (.+) has the candidate's name (\S+): two builds of one package$", s)
        if m:
            other.append("%s is a second build of the candidate %s: plan one of them" % (m.group(1), m.group(2)))
            continue
        other.append(s)
    out = ["%s %s %s" % (_who(", ".join(k)), "both" if len(k) == 2 else "all", _and([t for _i, t in sorted(v)]))
           for k, v in shared.items()]
    return out + other


def _cells(info):
    m = re.search(r"cells (.*?)(?:; no overlap|; other host, not checked:|$)", info)
    if not m or m.group(1).strip() == "none":
        return ""
    parts = []
    for item in m.group(1).split("; "):
        bits = item.rsplit(" ", 1)
        if len(bits) == 2:
            parts.append("%s %s" % (nice(bits[0]), bits[1].replace("/", " + ")))
    return ", ".join(parts)


def plain_planned_set(result, detail):
    if " | " in detail:
        probs, info = detail.split(" | ", 1)
    elif result == "FAIL":
        probs, info = detail, ""
    else:
        probs, info = "", detail
    other = re.search(r"other host, not checked: (.+)$", info)
    m = re.match(r"(\d+) packages \((\d+) enabled, staged: (.*?)\)", info)
    staged = m.group(3) if m else ""
    cells = _cells(info)
    tail = (" Not checked (made for another map): %s." % other.group(1)) if other else ""
    if result == "PASS":
        who = "the %s packages switched on in the planned run" % m.group(2) if m else "the packages switched on in the planned run"
        return ("Fits together: the candidate, %s and the planned set (%s) use different collision cells, slots and Ashes "
                "tiles, so they can be ON together. Cells: %s.%s" % (who, staged or "none", cells or "none", tail))
    return ("CLASH - these can never be ON together: %s.%s%s" % ("; ".join(_problems(probs)), (" Cells: %s." % cells) if cells else "", tail))


def plain_ff_tiles(result, detail):
    if result == "FAIL":
        bad, _sep, rest = detail.partition(" | ")
        bad = bad.split("(fail closed): ", 1)[-1]
        names = [x.split(": ", 1)[0] for x in bad.split("; ") if x.strip()]
        return ("Could not read the mod.ff of %s, so the gate can not tell which collision tiles it holds. It FAILs to be safe: "
                "rebuild or fix that package, or leave it out of the plan. Reason: %s" % (_who(", ".join(names)) if names else "a package", bad))
    m = re.match(r"(\d+) packages? without build_report\.json read from mod\.ff(?::|,)\s*(.*)$", detail)
    if not m:
        return None
    n, rest = int(m.group(1)), m.group(2)
    head = "%d package%s %s no build report, so the gate read %s mod.ff directly." % (n, "" if n == 1 else "s", "has" if n == 1 else "have",
                                                                                     "its" if n == 1 else "their")
    if rest.startswith("none holds"):
        return head + (" It holds no collision tile." if n == 1 else " None of them holds a collision tile.")
    held, _sep, empty = rest.rpartition("; ")
    lines = []
    for item in held.split("; "):
        mm = re.match(r"(\S+) (.+)$", item)
        if mm:
            tiles = re.findall(r"cell (\d+) slot (\d+)", mm.group(2))
            lines.append("%s holds a collision tile for %s" % (nice(mm.group(1)), ", ".join("cell %s (slot %s)" % t for t in tiles)))
    me = re.match(r"(\d+) without", empty)
    return "%s %s.%s" % (head, "; ".join(lines), (" %s hold none." % me.group(1)) if me and me.group(1) != "0" else "")


def plain(check, result, detail):
    """plain words for one gate row, or None (then the panel shows the gate's own detail)"""
    try:
        if check == "c planned set":
            return plain_planned_set(result, detail or "")
        if check == "c mod.ff tiles":
            return plain_ff_tiles(result, detail or "")
    except Exception:  # noqa: BLE001  (never hide a row because its text changed: fall back to the raw detail)
        return None
    return None


def report_text(overall, rows, notes=()):
    """the text above the raw gate output in the panel's output box"""
    out = ["PRE-LIVE GATE: %s" % overall]
    out += list(notes or [])
    words = [(c, r, plain(c, r, d)) for c, r, d in rows]
    words = [(c, r, w) for c, r, w in words if w]
    if words:
        out.append("")
        out.append("In plain words:")
        out += ["- %s %s: %s" % (c, r, w) for c, r, w in words]
    return "\n".join(out) + "\n\n"
