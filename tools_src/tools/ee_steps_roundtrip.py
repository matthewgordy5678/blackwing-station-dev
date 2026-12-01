r"""ee_steps_roundtrip.py - round-trip check for Blackwing Map Maker Easter egg steps.

Standalone, stdlib only. Offline only; never starts BO7, never edits a project file.

What it does
------------
The EE Maker format is a single chain: every step's ``next`` is "" and the runner plays the
list in order. A Map Maker step list, though, is a requires-DAG — steps can branch in
parallel (s02 and s03 both requiring s01). Exporting such a DAG to the EE Maker format
silently linearises it, and importing the EE back rebuilds ``requires`` as [previous step
in the chain]: s03 comes back requiring s02 instead of s01, so in game s03 now waits for
s02 as well. Nothing in the old code warned about this — validate() said nothing at all
for a fan-out from one root (its "parallel" info only fires for more than one root), and
export() wrote the file.

This module provides the pure checks (no repo imports needed):

  is_linear(steps) / linear_drift(steps)   is the requires-DAG a single chain, and if not,
                                           which steps change meaning when linearised
  compare_steps(orig, back)                per-step drift between two step lists
                                           (requires / pos / trigger, plus missing / extra
                                           steps and order)
  roundtrip_check(proj, steps, ee_steps)   export to a temp EE dict with map_ee_steps,
                                           import it back, compare (needs the repo module)

CLI:
  py ee_steps_roundtrip.py roundtrip <project.json> <steps.json>
      exit 0 = identical round-trip, 1 = drift found, 2 = bad input
      (steps.json is {"steps": [...]} or a bare [...] list)

  The CLI needs map_ee_steps importable: put the repo tools_src/tools dir on PYTHONPATH,
  or set EE_STEPS_REPO to it (the tests/ folder in this delivery has pristine copies).
  It works against pristine and patched map_ee_steps.py; against the patched module the
  EE Maker problems it prints also include the error-level parallel-branch problem.

Nothing here makes BO7 load new BO3 models. This is an offline validation / export-gate
tool only; the loader question is untouched.
"""

import argparse
import copy
import json
import os
import sys

# --------------------------------------------------------------------------- pure helpers


def _is_num(v):
    """A real number for a coordinate (bool is not one)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _usable_id(s):
    return isinstance(s, dict) and isinstance(s.get("id"), str) and bool(s.get("id"))


def _req_list(s):
    """The step's requires as a list; malformed requires is [] (validate() reports it)."""
    r = s.get("requires") or []
    return list(r) if isinstance(r, (list, tuple)) else []


def topo_order(steps):
    """Topological order of the step ids (Kahn; ties keep the list order) -> (ids, cycle ids or []).

    Steps that are not dicts, or have no usable id, are skipped. Mirrors map_ee_steps.order().
    """
    ids = [s.get("id") for s in steps if _usable_id(s)]
    deps = {s["id"]: [r for r in _req_list(s) if r in ids] for s in steps if _usable_id(s)}
    done, out = set(), []
    while len(out) < len(ids):
        nxt = next((i for i in ids if i not in done and all(d in done for d in deps[i])), None)
        if nxt is None:
            return out, [i for i in ids if i not in done]
        done.add(nxt)
        out.append(nxt)
    return out, []


def linear_drift(steps, ordered=None):
    """[{"id", "expected_requires", "actual_requires", "plays_after"}] for every step the EE
    Maker chain cannot represent, [] when the DAG is already a single chain.

    The chain rule: step k must require exactly step k-1 (or nothing, for step 1). Anything
    else — an extra root, a step with two parents, a fan-out from one step — is lost on
    export, because from_ee_maker() rebuilds requires as [previous step in the chain].
    Steps in a requires cycle are not reported here (that is a cycle error, not drift).
    """
    if ordered is None:
        ordered, cyc = topo_order(steps)
        if cyc:
            return []
    by = {s["id"]: s for s in steps if _usable_id(s)}
    ids = set(by)
    drift = []
    for k, sid in enumerate(ordered):
        want = [] if k == 0 else [ordered[k - 1]]
        got = [r for r in _req_list(by[sid]) if r in ids]
        if got != want:
            drift.append({"id": sid, "expected_requires": want, "actual_requires": got,
                          "plays_after": ordered[k - 1] if k else None})
    return drift


def is_linear(steps):
    """True when the requires-DAG is already a single chain (export + import loses nothing)."""
    return not linear_drift(steps)


def _round_pos(pos):
    """A position rounded the way to_ee_maker()/from_ee_maker() round it (0.1), or None."""
    if not isinstance(pos, (list, tuple)) or len(pos) < 2 or not all(_is_num(v) for v in pos[:2]):
        return None
    p = [round(float(v), 1) for v in list(pos)[:3]]
    while len(p) < 3:
        p.append(0.0)
    return p


def compare_steps(orig, back):
    """[{"id", "field", "expected", "actual"}] drift between two step lists.

    Compares, per step id: requires (as sorted lists — order inside requires is not
    meaningful), pos (rounded to 0.1, the export precision), trigger. Also reports steps
    missing from / extra in the imported list, and a changed play order.
    """
    drift = []
    by_orig = {s["id"]: s for s in orig if _usable_id(s)}
    by_back = {s["id"]: s for s in back if _usable_id(s)}
    for sid, s in by_orig.items():
        if sid not in by_back:
            drift.append({"id": sid, "field": "missing",
                          "expected": "step present", "actual": "step missing after round-trip"})
            continue
        b = by_back[sid]
        req_o = sorted(r for r in _req_list(s) if r in by_orig)
        req_b = sorted(r for r in _req_list(b) if r in by_back)
        if req_o != req_b:
            drift.append({"id": sid, "field": "requires", "expected": req_o, "actual": req_b})
        pos_o, pos_b = _round_pos(s.get("pos")), _round_pos(b.get("pos"))
        if pos_o is not None and pos_b is not None and pos_o != pos_b:
            drift.append({"id": sid, "field": "pos", "expected": pos_o, "actual": pos_b})
        if s.get("trigger", "interact") != b.get("trigger", "interact"):
            drift.append({"id": sid, "field": "trigger",
                          "expected": s.get("trigger", "interact"),
                          "actual": b.get("trigger", "interact")})
    for sid in by_back:
        if sid not in by_orig:
            drift.append({"id": sid, "field": "extra",
                          "expected": "no such step", "actual": "step gained in round-trip"})
    order_o = [s["id"] for s in orig if _usable_id(s)]
    order_b = [s["id"] for s in back if _usable_id(s)]
    if order_o != order_b and sorted(order_o) == sorted(order_b):
        drift.append({"id": None, "field": "order", "expected": order_o, "actual": order_b})
    return drift


# --------------------------------------------------------------------------- round-trip check


def _load_ee_steps(repo_dir=None):
    """Import the repo's map_ee_steps module (patched or pristine). Raises RuntimeError."""
    if repo_dir:
        sys.path.insert(0, os.path.abspath(repo_dir))
    try:
        import map_ee_steps
        return map_ee_steps
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "map_ee_steps is not importable (%s). Put the repo tools_src/tools dir on "
            "PYTHONPATH or set EE_STEPS_REPO to it." % exc)


def roundtrip_check(proj, steps, ee_steps=None):
    """Export `steps` to a temp EE dict and import it back; compare per step.

    Returns {"identical": bool, "drift": [...], "problems": [...], "exported_order": [...],
    "imported": [...]}. `problems` is the (level, text) list from to_ee_maker() — against
    the patched module it includes the error-level parallel-branch problem; against
    pristine map_ee_steps.py it does not (that is the bug this upgrade fixes).
    Raises ValueError on unusable steps (no id / malformed pos) from the patched module,
    RuntimeError when map_ee_steps cannot be imported.
    """
    if ee_steps is None:
        ee_steps = _load_ee_steps(os.environ.get("EE_STEPS_REPO"))
    steps = copy.deepcopy(steps)
    import inspect
    try:
        _params = inspect.signature(ee_steps.to_ee_maker).parameters
    except (TypeError, ValueError):
        _params = {}
    if "allow_linearise" in _params:  # patched module: export the linearised chain for the check
        ee, probs = ee_steps.to_ee_maker(proj, steps, allow_linearise=True)
    else:  # pristine module: no such parameter
        ee, probs = ee_steps.to_ee_maker(proj, steps)
    back = ee_steps.from_ee_maker(copy.deepcopy(ee), proj)
    drift = compare_steps(steps, back)
    return {"identical": not drift,
            "drift": drift,
            "problems": list(probs),
            "exported_order": [s.get("id") for s in ee.get("steps", [])],
            "imported": back}


# --------------------------------------------------------------------------- CLI


def _load_json(path, what):
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise ValueError("cannot read %s %s (%s)" % (what, path, exc))


def _steps_from_doc(doc, path):
    if isinstance(doc, dict):
        if isinstance(doc.get("steps"), list):
            return doc["steps"]
        raise ValueError("%s has no 'steps' list" % path)
    if isinstance(doc, list):
        return doc
    raise ValueError("%s is not a step list or {'steps': [...]}" % path)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Round-trip check for Map Maker Easter egg steps: export to a temp EE dict, "
                    "import it back, report any drift. Exit 0 identical / 1 drift / 2 bad input.")
    sp = ap.add_subparsers(dest="cmd", required=True)
    rt = sp.add_parser("roundtrip")
    rt.add_argument("project", help="Map Maker project .json")
    rt.add_argument("steps", help="steps .json ({\"steps\": [...]} or a bare [...] list)")
    rt.add_argument("--repo", default=None,
                    help="repo tools_src/tools dir (overrides EE_STEPS_REPO)")
    a = ap.parse_args(argv)
    if a.cmd == "roundtrip":
        try:
            proj = _load_json(a.project, "project")
            steps = _steps_from_doc(_load_json(a.steps, "steps file"), a.steps)
        except ValueError as exc:
            print("roundtrip: bad input: %s" % exc, file=sys.stderr)
            return 2
        if not isinstance(proj, dict):
            print("roundtrip: bad input: %s is not a project {...}" % a.project, file=sys.stderr)
            return 2
        try:
            ee_steps = _load_ee_steps(a.repo or os.environ.get("EE_STEPS_REPO"))
        except RuntimeError as exc:
            print("roundtrip: bad input: %s" % exc, file=sys.stderr)
            return 2
        try:
            res = roundtrip_check(proj, steps, ee_steps)
        except ValueError as exc:
            print("roundtrip: bad input: %s" % exc, file=sys.stderr)
            return 2
        print("exported order: %s" % " > ".join(res["exported_order"]))
        for lv, text in res["problems"]:
            if lv == "error":
                print("EE ERROR  %s" % text)
        if res["identical"]:
            print("round-trip identical: requires / pos / trigger match for every step")
            return 0
        print("DRIFT: the round-trip changed %d thing(s):" % len(res["drift"]))
        for d in res["drift"]:
            print("  %s: %s: %r -> %r" % (d["id"] or "-", d["field"], d["expected"], d["actual"]))
        print("meaning: a step now waits for a different step than the Map Maker list said; "
              "in game the EE plays in the exported order, not the original branches")
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
