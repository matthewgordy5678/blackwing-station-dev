"""Tests for the 12-01 Muse EE merge (f1): ee_core hardening (ee_problems_crash + ee_load_harden
+ ee_item_chain play-order needs), map_ee_steps validate/export hardening (ee_steps_roundtrip, adapted:
semantic branch check, branch = warn in validate, export refuses unless allow_linearise), and the
standalone ee_item_chain / ee_load_harden / ee_steps_roundtrip CLIs.

Offline only: the real data\\ee files are read, never written; every write goes to a temp dir.
Run: py -3 tests\\test_ee_merge_1201f.py
"""
import copy
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)

import ee_core as E  # noqa: E402
import map_ee_steps as ES  # noqa: E402

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok or not detail else " - " + str(detail)[:300]))


def errs(d, grids=None):
    return [t for lv, t in E.problems(d, grids if grids is not None else []) if lv == "error"]


def warns(d):
    return [t for lv, t in E.problems(d, []) if lv == "warn"]


def base():
    d = E.new_ee("zm_test_map")
    d["boss"] = E.new_boss()
    d["steps"][0]["trigger"] = "boss"
    return d


def no_raise(name, fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        check(name, False, "%s: %s" % (type(e).__name__, e))
        return None


# ------------------------------------------------------------------ ee_core.problems() never raises
check("valid EE: no errors", errs(base()) == [], errs(base()))
for label, mut, want in (
        ("adds_count 'many'", lambda d: d["boss"]["phases"][0].__setitem__("adds_count", "many"), "adds count"),
        ("arena None", lambda d: d["boss"].__setitem__("arena", None), "arena is missing"),
        ("phase not a dict", lambda d: d["boss"]["phases"].__setitem__(0, "phase one"), "not a phase"),
        ("step not a dict", lambda d: d["steps"].append("junk"), "not a step"),
        ("boss not a dict", lambda d: d.__setitem__("boss", "big"), "boss: not an object"),
        ("phase every_s 'soon'", lambda d: d["boss"]["phases"][0].__setitem__("every_s", "soon"), "every_s must be a number"),
        ("boss scale 'huge'", lambda d: d["boss"].__setitem__("scale", "huge"), "scale must be a number"),
        ("top reward kind bogus", lambda d: d.__setitem__("reward", {"kind": "bogus", "value": ""}), "unknown reward kind"),
        ("boss reward points 'lots'", lambda d: d["boss"].__setitem__("reward", {"kind": "points", "value": "lots"}),
         "points reward needs a whole number"),
):
    d = base()
    mut(d)
    r = no_raise("problems(): " + label, lambda: errs(d))
    if r is not None:
        check("problems(): " + label + " -> named error", any(want in t for t in r), r)

d = base()
d["steps"][0]["pos"] = "nowhere"
d["steps"][0]["trigger"] = "interact"
grids = [{"origin": [0.0, 0.0, 0.0], "step": 64.0, "n": 1, "rows": ["...", ".0.", "..."]}]
r = no_raise("problems(): bad pos with grids", lambda: errs(d, grids))
if r is not None:
    check("problems(): bad pos with grids -> named error", any("position" in t for t in r), r)

# run_checks() must not stage broken data
d = base()
d["boss"]["arena"] = None
lines = []
res = no_raise("run_checks(): broken EE", lambda: E.run_checks([d], log=lines.append))
if res is not None:
    check("run_checks(): broken EE -> ok False, nothing staged", res[0] is False and res[1] is None and res[2] == {}, res[:3])

# ------------------------------------------------------------------ needs in play order
def chain(*specs):
    d = E.new_ee("zm_test_map")
    d["steps"] = []
    for k, (sid, item, needs, nxt) in enumerate(specs):
        s = E.new_step(k + 1)
        s.update({"id": sid, "item": item, "needs": needs, "next": nxt})
        d["steps"].append(s)
    return d


d = chain(("a", "", "key", "c"), ("b", "", "", "end"), ("c", "key", "", "b"))  # plays a > c > b
w = warns(d)
check("needs: giver plays after needer -> warn", any("plays after this one" in t for t in w), w)
check("needs: not-enforced warn shown once", sum("not enforced by the runner" in t for t in w) == 1, w)
d = chain(("a", "key", "", "c"), ("b", "", "key", "end"), ("c", "", "", "b"))  # a gives, b needs, plays a > c > b
w = warns(d)
check("needs: giver plays first -> no needs warn", not any("needs item" in t for t in w), w)
d = chain(("a", "", "ghost", ""), ("b", "", "", ""))
check("needs: nobody gives -> old wording kept", any("no earlier step gives" in t for t in warns(d)))
d = chain(("a", "", ["x"], ""), ("b", "", "", ""))
r = no_raise("needs: non-text needs", lambda: errs(d))
if r is not None:
    check("needs: non-text needs -> named error (adapted)", any("needs must be an item name" in t for t in r), r)

# ------------------------------------------------------------------ load(): named EEDataError, real data unchanged
check("EEDataError is a ValueError (Maker's open_map catches it)", issubclass(E.EEDataError, ValueError))
tmpd = tempfile.mkdtemp(prefix="bw_ee_f1_")
_old_path_of = E.path_of
try:
    E.path_of = lambda m: os.path.join(tmpd, m + ".json")
    with open(os.path.join(tmpd, "badjson.json"), "w", encoding="utf-8") as fh:
        fh.write('{"map": "x", "steps": [oops]')
    try:
        E.load("badjson")
        check("load(): bad JSON -> EEDataError", False, "no error")
    except E.EEDataError as e:
        check("load(): bad JSON -> EEDataError naming line", "line 1" in str(e), e)
    with open(os.path.join(tmpd, "badstep.json"), "w", encoding="utf-8") as fh:
        json.dump({"map": "x", "steps": ["stray"]}, fh)
    try:
        E.load("badstep")
        check("load(): non-dict step -> EEDataError", False, "no error")
    except E.EEDataError as e:
        check("load(): non-dict step -> EEDataError naming step 1", "step 1" in str(e), e)
finally:
    E.path_of = _old_path_of
check("normalize(): never raises on junk", no_raise("normalize junk", lambda: E.normalize({"steps": "x", "boss": 5})) is not None)

for m in E.list_maps():
    d = E.load(m)
    pr = E.problems(copy.deepcopy(d))
    check("real EE %s: no errors from the merged checks" % m, not [t for lv, t in pr if lv == "error"],
          [t for lv, t in pr if lv == "error"])

# ------------------------------------------------------------------ standalone CLIs (on copies of the real data)
real = [E.path_of(m) for m in E.list_maps()]
r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "ee_item_chain.py"), "check"] + real,
                   capture_output=True, text=True, cwd=tmpd)
check("ee_item_chain check on real EEs: exit 1 = warns found (firefly never-needed items), no traceback",
      r.returncode == 1 and "never needed" in r.stdout and "Traceback" not in r.stderr, r.stdout[-400:] + r.stderr[-400:])
r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "ee_load_harden.py"), "check", "--repo-tools", TOOLS] + real,
                   capture_output=True, text=True, cwd=tmpd)
check("ee_load_harden check on real EEs: exit 0", r.returncode == 0, r.stdout[-400:] + r.stderr[-400:])
bad = os.path.join(tmpd, "scratch_bad.json")
dd = E.load(E.list_maps()[0])
dd["boss"] = dd.get("boss") or E.new_boss()
if not dd["boss"].get("phases"):
    dd["boss"]["phases"] = copy.deepcopy(E.new_boss()["phases"])
dd["boss"]["phases"][0]["every_s"] = "soon"
with open(bad, "w", encoding="utf-8") as fh:
    json.dump(dd, fh)
r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "ee_load_harden.py"), "check", "--repo-tools", TOOLS, bad],
                   capture_output=True, text=True, cwd=tmpd)
check("ee_load_harden: every_s 'soon' -> exit 1 + named error, no traceback",
      r.returncode == 1 and "every_s must be a number" in r.stdout and "Traceback" not in r.stderr, r.stdout[-300:] + r.stderr[-300:])

# ------------------------------------------------------------------ map_ee_steps (adapted)
proj = {"map": "t", "bo7map": "zm_t", "rooms": [{"id": "r1", "bounds": {"x0": -500, "x1": 500, "y0": -500, "y1": 500,
                                                                         "floor_z": 0, "ceiling_z": 400}}],
        "doors": []}


def st(sid, req, **kw):
    s = {"id": sid, "title": sid, "room": "r1", "pos": [0.0, 0.0, 10.0], "trigger": "interact", "requires": req,
         "reward": {"kind": "none", "value": ""}, "hint": "", "item": "", "radius": 80, "count": 1, "seconds": 0,
         "colour": "yellow"}
    s.update(kw)
    return s


chain_steps = [st("s01", []), st("s02", ["s01"]), st("s03", ["s02"])]
multi_ok = [st("s01", []), st("s02", ["s01"]), st("s03", ["s01", "s02"])]
parallel = [st("s01", []), st("s02", ["s01"]), st("s03", ["s01"])]
check("drift: clean chain -> none", ES._linear_drift(chain_steps) == [])
check("drift: s03 requires [s01,s02] (covered) -> none (adapted)", ES._linear_drift(multi_ok) == [], ES._linear_drift(multi_ok))
check("drift: s03 requires only s01 -> s03 flagged", [x[0] for x in ES._linear_drift(parallel)] == ["s03"], ES._linear_drift(parallel))
iss = no_raise("validate parallel", lambda: ES.validate(proj, parallel, reach={}))
if iss is not None:
    br = [i for i in iss if i.get("code") == "branch"]
    check("validate: branch reported as warn (adapted)", br and all(i["level"] == "warn" for i in br), br)
for label, steps in (("non-dict step", chain_steps + ["junk"]), ("pos string", [st("s01", [], pos="here")]),
                     ("radius text", [st("s01", [], radius="far")]), ("requires string", [st("s01", "s00")])):
    iss = no_raise("validate: " + label, lambda: ES.validate(proj, steps, reach={}))
    if iss is not None:
        check("validate: %s -> error issue" % label, any(i["level"] == "error" for i in iss), iss)
out = os.path.join(tmpd, "exp.json")
try:
    ES.export(proj, parallel, out, overwrite=True)
    check("export: parallel refused by default", False, "written")
except ValueError as e:
    check("export: parallel refused by default, names the fix", "link each listed step" in str(e), e)
p, probs = ES.export(proj, parallel, out, overwrite=True, allow_linearise=True)
with open(p, encoding="utf-8") as fh:
    note = json.load(fh)["frame"].get("note", "")
check("export: allow_linearise writes + LINEARISATION WARNING note", "LINEARISATION WARNING" in note, note[-200:])
p, probs = ES.export(proj, multi_ok, os.path.join(tmpd, "exp2.json"), overwrite=True)
check("export: covered multi-require exports without override", os.path.isfile(p))
sp = os.path.join(tmpd, "steps.json")
pp = os.path.join(tmpd, "proj.json")
with open(sp, "w", encoding="utf-8") as fh:
    json.dump({"steps": chain_steps}, fh)
with open(pp, "w", encoding="utf-8") as fh:
    json.dump(proj, fh)
r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "ee_steps_roundtrip.py"), "roundtrip", pp, sp, "--repo", TOOLS],
                   capture_output=True, text=True, cwd=tmpd)
check("ee_steps_roundtrip: clean chain -> exit 0", r.returncode == 0, r.stdout[-300:] + r.stderr[-300:])

print()
print("TOTAL: %d PASS, %d FAIL" % (len(PASS), len(FAIL)))
if FAIL:
    print("FAILURES: " + ", ".join(FAIL))
    sys.exit(1)
print("ALL TESTS PASSED")
