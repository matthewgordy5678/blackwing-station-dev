"""ee_load_harden -- load/normalize hardening + the missing problems() checks
for the Blackwing EE Maker core (tools_src/tools/ee_core.py).

What this is
------------
Upgrade #2 for the EE tools. It does the two things ee_problems_crash.zip
explicitly left undone, plus the problems() gaps that upgrade found:

1. load()/normalize() hardening.  A hand-edited data/ee/<map>.json with a
   non-dict step, a non-dict boss/reward/phase, a non-list ``steps``, or
   malformed JSON used to crash normalize()/load() with a raw AttributeError
   / JSONDecodeError.  Now load() raises a named EEDataError that names the
   file (and the JSON line/column, or the step index / field), and
   normalize() never raises: it coerces what is safely coercible and leaves
   the rest in place for problems() to report.
2. problems() additions (new checks, not crash-proofing).  problems() did
   not check boss-phase numerics that rows_of() then crashes on, and did
   not validate boss / top-level rewards that the runner then pays
   silently-wrong (unknown kind: the boss is defeated and nothing happens;
   non-numeric points: the reward is silently 0).  The new checks mirror
   the step-reward checks that already exist.

What this is NOT
----------------
It does not make BO7 load new BO3 models, sounds, or anything else -- this
is an offline data-validation upgrade for the EE Maker only.  It does not
decide any EE design (boss stats, rewards, step order): those stay owner
decisions.  It does not harden rows_of() itself: rows_of() still assumes
the data passed problems(), and run_checks() (after ee_problems_crash)
refuses to stage data with errors, so a bad value never reaches rows_of()
through Write to mod.

How it fits together
--------------------
* ``ee_load_harden.py`` (this file, stdlib only) is the standalone
  reference implementation: it can check EE files without the Maker window
  (``python3 ee_load_harden.py check <ee.json...>``) and without ee_core.
* ``ee_load_harden.patch`` is the same logic as a patch for ee_core.py,
  for main-pc Claude to merge (see INTEGRATION.md).  After the merge,
  ee_core.problems() reports the new checks directly; this module's
  extra_problems() then dedupes to nothing.
* EEDataError subclasses ValueError on purpose: ee_maker.pyw open_map()
  already catches ``(OSError, ValueError)`` around E.load(m) and shows
  "Cannot read <map>: <message>", so a bad file now shows that dialog
  instead of a traceback.

Null policy (one rule, everywhere)
----------------------------------
JSON null is treated as "missing", exactly as ee_core already treats it
(``boss: null`` = no boss, ``(reward or {})`` = no reward, ``(phases or [])``
= no phases).  load() raises only for a non-null value of the wrong type
(a string / number / list where an object or a list is required).
normalize() never raises: a null frame/steps/phases is coerced to the
default (empty list / default frame) and the problem is recorded in the
optional notes list; any other wrong-type value is left in place so
problems() can report it.
"""

import json
import os
import sys

REWARD_KINDS = ("none", "points", "powerup", "perk", "text", "wonder")   # 12-01 wonder = the map BO6 wonder weapon


class EEDataError(ValueError):
    """A named, human-readable EE data error: file + field, never a raw
    traceback.  Subclasses ValueError so ee_maker.pyw open_map() (which
    catches ``(OSError, ValueError)`` around E.load) shows it in its
    "Cannot read" dialog."""


# ===================================================================================================== structure
def _typename(v):
    return type(v).__name__


def structure_problems(d, source="<data>"):
    """[str] structural problems in an EE dict: wrong-type values that
    load()/normalize() cannot safely use.  Never raises.  ``source`` is the
    file name (or map key) used in the messages.  Null counts as missing
    (see the module docstring); only non-null wrong types are listed."""
    out = []
    if not isinstance(d, dict):
        return ["%s: Easter egg data must be an object (map / steps / boss), got %s"
                % (source, _typename(d))]
    if "map" in d and d["map"] is not None and not isinstance(d["map"], str):
        out.append("%s: map must be a string (the BO7 map name), got %s"
                   % (source, _typename(d["map"])))
    fr = d.get("frame")
    if fr is not None and not isinstance(fr, dict):
        out.append("%s: frame: not an object (must hold mode / anchor / yaw / follow), got %s"
                   % (source, _typename(fr)))
    steps = d.get("steps")
    if steps is not None and not isinstance(steps, list):
        out.append("%s: steps must be a list of steps, got %s" % (source, _typename(steps)))
    elif isinstance(steps, list):
        for i, s in enumerate(steps):
            if not isinstance(s, dict):
                out.append("%s: step %d: not a step (must be an object with id / trigger / pos), got %s"
                           % (source, i + 1, _typename(s)))
            elif s.get("reward") is not None and not isinstance(s.get("reward"), dict):
                out.append("%s: step %d (%s): reward: not an object (must hold kind / value), got %s"
                           % (source, i + 1, s.get("id"), _typename(s.get("reward"))))
    rw = d.get("reward")
    if rw is not None and not isinstance(rw, dict):
        out.append("%s: reward: not an object (must hold kind / value), got %s"
                   % (source, _typename(rw)))
    b = d.get("boss")
    if b is not None and not isinstance(b, dict):
        out.append("%s: boss: not an object (must hold ai_type / health / arena / phases), got %s"
                   % (source, _typename(b)))
    elif isinstance(b, dict):
        brw = b.get("reward")
        if brw is not None and not isinstance(brw, dict):
            out.append("%s: boss reward: not an object (must hold kind / value), got %s"
                       % (source, _typename(brw)))
        arena = b.get("arena")
        if arena is not None and not isinstance(arena, dict):
            out.append("%s: boss arena: not an object (needs pos + radius), got %s"
                       % (source, _typename(arena)))
        phs = b.get("phases")
        if phs is not None and not isinstance(phs, list):
            out.append("%s: boss phases must be a list of phases, got %s" % (source, _typename(phs)))
        elif isinstance(phs, list):
            for k, ph in enumerate(phs):
                if not isinstance(ph, dict):
                    out.append("%s: boss phase %d: not a phase (must be an object with health_pct / ability), got %s"
                               % (source, k + 1, _typename(ph)))
    return out


# ===================================================================================================== normalize
def _new_step(n=1):
    return {"id": "s%02d" % n, "name": "New step", "hint": "", "trigger": "interact",
            "pos": [0.0, 0.0, 0.0], "radius": 80, "count": 1, "seconds": 0, "item": "",
            "needs": "", "colour": "yellow", "reward": {"kind": "none", "value": ""},
            "next": "", "marker": True}


def _new_boss():
    return {"name": "THE BOSS", "ai_type": "sat_spawner_zombie_abom_zm",
            "fallbacks": ["sat_spawner_zombie_mangler_zm", "sat_spawner_zombie_amalgam_zm",
                          "sat_spawner_zombie_base_armored_heavy_zm"],
            "health_base": 20000, "health_per_player": 10000,
            "arena": {"pos": [0.0, 0.0, 0.0], "radius": 900},
            "lockdown": True, "scale": 1.0, "reward": {"kind": "points", "value": "5000"},
            "start_text": "The boss is here!", "end_text": "",
            "phases": [{"health_pct": 100, "name": "Phase 1", "ability": "summon", "value": 0,
                        "every_s": 20, "adds_type": "sat_spawner_zombie_base_zm",
                        "adds_count": 3, "text": "It calls for help!"}]}


def _new_ee(map_key):
    return {"version": 1, "id": map_key + "_ee", "name": "NEW EASTER EGG", "map": map_key,
            "map_title": "",
            "frame": {"mode": "world", "anchor": [0.0, 0.0, 0.0], "yaw": 0, "follow": "-"},
            "start_text": "An Easter egg is active on this map.", "end_text": "",
            "reward": {"kind": "none", "value": ""}, "steps": [_new_step(1)], "boss": None}


def normalize_hardened(d, notes=None):
    """Fill missing keys with defaults (same defaults as ee_core.new_ee /
    new_step / new_boss).  Never raises.  Per-field behaviour:

    * top-level non-dict: cannot hold anything, so return a fresh empty EE
      for "unknown_map" and record the problem in ``notes``.
    * ``map`` missing / non-string: "unknown_map" (recorded when non-string;
      a missing map was already "unknown_map" before).
    * ``frame`` / ``steps`` / ``phases`` null: coerced to the default
      (default frame / [] / []) and recorded -- the old code crashed on
      null frame/steps (``None.setdefault`` / ``enumerate(None)``).
    * ``frame`` / ``steps`` / ``boss`` / ``reward`` / ``arena`` /
      ``phases`` a non-null wrong type: left in place and recorded, so
      problems() can report it (load() raises for these instead).
    * non-dict step / phase: left in place and recorded.
    * step reward non-dict: replaced with {"kind": "none", "value": ""}
      (the pre-existing coerce in ee_core.normalize, kept so problems()
      never crashes on it) and recorded.
    * valid data is returned unchanged (deep-equal, no keys added that
      were not already added by the old normalize()).

    ``notes`` (optional list) collects the recorded problems; when None a
    throwaway list is used.  Returns the (possibly same) dict."""
    if notes is None:
        notes = []
    if not isinstance(d, dict):
        notes.append("top-level Easter egg data must be an object (map / steps / boss)")
        return _new_ee("unknown_map")
    if "map" in d and d["map"] is not None and not isinstance(d["map"], str):
        notes.append("map must be a string (the BO7 map name)")
        d["map"] = "unknown_map"
    map_key = d.get("map") if isinstance(d.get("map"), str) and d.get("map") else "unknown_map"
    base = _new_ee(map_key)
    import copy as _copy
    for k, v in base.items():
        if k not in d:
            d[k] = _copy.deepcopy(v) if k != "steps" else []
    fr = d.get("frame")
    if fr is None:
        notes.append("frame: missing (default world frame used)")
        d["frame"] = _copy.deepcopy(base["frame"])
    elif isinstance(fr, dict):
        for k, v in base["frame"].items():
            fr.setdefault(k, v)
    else:
        notes.append("frame: not an object (must hold mode / anchor / yaw / follow)")
    steps = d.get("steps")
    if steps is None:
        notes.append("steps: missing (no steps)")
        d["steps"] = []
    elif isinstance(steps, list):
        for i, s in enumerate(steps):
            if not isinstance(s, dict):
                notes.append("step %d: not a step (must be an object with id / trigger / pos)" % (i + 1))
                continue
            for k, v in _new_step(i + 1).items():
                s.setdefault(k, _copy.deepcopy(v))
            if not isinstance(s.get("reward"), dict):
                notes.append("step %d (%s): reward: not an object (must hold kind / value)"
                             % (i + 1, s.get("id")))
                s["reward"] = {"kind": "none", "value": ""}
    else:
        notes.append("steps must be a list of steps")
    if "reward" in d and d.get("reward") is not None and not isinstance(d.get("reward"), dict):
        notes.append("reward: not an object (must hold kind / value)")
    b = d.get("boss")
    if isinstance(b, dict) and b:
        nb = _new_boss()
        for k, v in nb.items():
            b.setdefault(k, _copy.deepcopy(v) if k != "phases" else [])
        if b.get("reward") is not None and not isinstance(b.get("reward"), dict):
            notes.append("boss reward: not an object (must hold kind / value)")
        if b.get("arena") is not None and not isinstance(b.get("arena"), dict):
            notes.append("boss arena: not an object (needs pos + radius)")
        phs = b.get("phases")
        if phs is None:
            notes.append("boss phases: missing (no phases)")
            b["phases"] = []
        elif isinstance(phs, list):
            for k, ph in enumerate(phs):
                if not isinstance(ph, dict):
                    notes.append("boss phase %d: not a phase (must be an object with health_pct / ability)"
                                 % (k + 1))
        else:
            notes.append("boss phases must be a list of phases")
    elif isinstance(b, dict):
        pass  # {} means "no boss", exactly as before (problems() skips it)
    elif b is not None:
        notes.append("boss: not an object (must hold ai_type / health / arena / phases)")
    return d


# ===================================================================================================== load
def load_file(path):
    """Load one EE json file the hardened way.  Returns the normalized
    dict.  Raises EEDataError (a ValueError) naming the file when the JSON
    is malformed (with line/column) or the structure is wrong (every
    structural problem is listed, not just the first).  OSError (missing /
    unreadable file) propagates unchanged.  Valid data comes back exactly
    as ee_core.load() returns it today."""
    try:
        with open(path, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except json.JSONDecodeError as e:
        raise EEDataError("%s: invalid JSON: %s (line %d, column %d)"
                          % (path, e.msg, e.lineno, e.colno)) from None
    probs = structure_problems(d, source=path)
    if probs:
        raise EEDataError("; ".join(probs))
    return normalize_hardened(d)


# ===================================================================================================== new problems() checks
def _reward_problems(rw, tag):
    """[(level, text)] for one reward dict: kind must be known, and a
    points reward needs a whole number.  Mirrors the step-reward checks in
    ee_core.problems().  ``tag`` is "reward" (top-level) or "boss reward".
    Never raises: a non-dict / null reward is a structural problem, not
    one of these checks, so it is skipped here."""
    out = []
    if not isinstance(rw, dict):
        return out
    kind = rw.get("kind", "none")
    if kind not in REWARD_KINDS:
        out.append(("error", "%s: unknown reward kind '%s'" % (tag, kind)))
    elif kind == "points" and not str(rw.get("value", "")).strip().isdigit():
        out.append(("error", "%s: points reward needs a whole number" % tag))
    return out


def extra_problems(d):
    """[(level, text)] -- the problems() checks this upgrade adds, as a
    standalone function (same messages as the ee_core patch).  Never
    raises: anything structurally wrong is skipped here because
    structure_problems()/load() already reports it.

    * boss phase every_s / value must be numbers (rows_of() does
      float() on both and crashes otherwise).
    * boss scale must be a number (rows_of() does float() on it).
    * boss reward kind must be in REWARDS and a points value numeric
      (the runner pays it on boss defeat; an unknown kind falls through
      bwe_reward() silently, a non-numeric points value pays 0).
    * top-level reward kind must be in REWARDS and a points value
      numeric (the runner pays it on EE complete)."""
    out = []
    if not isinstance(d, dict):
        return out
    out += _reward_problems(d.get("reward"), "reward")
    b = d.get("boss")
    if not isinstance(b, dict):
        return out
    try:
        float(b.get("scale", 1))
    except (TypeError, ValueError):
        out.append(("error", "boss: scale must be a number"))
    out += _reward_problems(b.get("reward"), "boss reward")
    phs = b.get("phases")
    if isinstance(phs, list):
        for k, ph in enumerate(phs):
            if not isinstance(ph, dict):
                continue
            tag = "boss phase %d" % (k + 1)
            try:
                float(ph.get("every_s", 10))
            except (TypeError, ValueError):
                out.append(("error", tag + ": every_s must be a number"))
            try:
                float(ph.get("value", 0))
            except (TypeError, ValueError):
                out.append(("error", tag + ": value must be a number"))
    return out


def problems_all(d, ee_core_problems=None):
    """ee_core.problems() output (when supplied) plus extra_problems(),
    deduped by message text -- so after the ee_core patch lands, the new
    checks are reported once, not twice."""
    out = list(ee_core_problems or [])
    seen = {t for _lv, t in out}
    for lv, t in extra_problems(d):
        if t not in seen:
            out.append((lv, t))
            seen.add(t)
    return out


# ===================================================================================================== check CLI
def _load_ee_core(repo_tools=None):
    """Import ee_core from a tools dir (or from sys.path) when available;
    None when it is not importable -- the CLI then runs the structural +
    extra checks only and says so."""
    for cand in ([repo_tools] if repo_tools else []) + [os.path.join(os.getcwd(), "tools_src", "tools"), None]:
        try:
            if cand:
                if cand not in sys.path:
                    sys.path.insert(0, cand)
                import ee_core
                return ee_core
            import ee_core  # noqa: F401
            return ee_core
        except ImportError:
            continue
    return None


def check_file(path, ee_core=None):
    """(exit_code, [lines]) for one file.  0 = no errors (warnings pass),
    1 = problems() errors, 2 = the file could not be loaded.  Loads via
    the hardened load_file(); navmesh is skipped (grids=[]) because this
    CLI runs standalone without the repo's geo probe grids -- the Maker /
    ee_core check does the navmesh part."""
    try:
        d = load_file(path)
    except EEDataError as e:
        return 2, ["ERROR %s" % e]
    except OSError as e:
        return 2, ["ERROR %s: cannot read (%s)" % (path, e)]
    except ValueError as e:  # a JSON error that is not a JSONDecodeError
        return 2, ["ERROR %s: invalid JSON (%s)" % (path, e)]
    lines = []
    if ee_core is not None:
        try:
            core = ee_core.problems(d, grids=[])
        except Exception as e:  # noqa: BLE001 - a pristine ee_core can still crash on odd data; report, don't die
            core = [("error", "ee_core.problems() crashed on this data (%s: %s)"
                     % (type(e).__name__, e))]
        pr = problems_all(d, core)
    else:
        pr = problems_all(d, None)
        lines.append("note: ee_core not found -- structural + reward/phase checks only (no navmesh, no full checks)")
    name = os.path.basename(path)
    lines.append("== %s: %d steps, boss %s" % (name, len(d.get("steps") or []),
                                               (d.get("boss") or {}).get("name", "-")
                                               if isinstance(d.get("boss"), dict) else "-"))
    bad = 0
    for lv, t in pr:
        lines.append("  %s %s" % ("ERROR" if lv == "error" else "warn ", t))
        bad += lv == "error"
    if not pr:
        lines.append("  OK no problems")
    return (1 if bad else 0), lines


def main(argv):
    """check [--repo-tools <tools_src/tools>] <ee.json...>   exit 0/1/2:
    0 no errors in any file, 1 problems() errors in at least one file,
    2 a file could not be loaded, or the usage is wrong."""
    repo_tools = None
    args = list(argv)
    if "--repo-tools" in args:
        i = args.index("--repo-tools")
        if i + 1 >= len(args):
            print("usage: ee_load_harden.py check [--repo-tools <dir>] <ee.json...>")
            return 2
        repo_tools = args[i + 1]
        del args[i:i + 2]
    if not args or args[0] != "check" or len(args) < 2:
        print("usage: ee_load_harden.py check [--repo-tools <dir>] <ee.json...>")
        print("  exit 0 = no errors, 1 = problems() errors, 2 = a file could not be loaded / bad usage")
        return 2
    ee_core = _load_ee_core(repo_tools)
    worst = 0
    for path in args[1:]:
        code, lines = check_file(path, ee_core)
        for ln in lines:
            print(ln)
        worst = max(worst, code)
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
