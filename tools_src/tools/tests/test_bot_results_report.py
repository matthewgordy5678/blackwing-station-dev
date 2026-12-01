"""Tests for bot_results_report.py — all synthetic, no repo data, no BO7.

Run:  py -3 test_bot_results_report.py
Each check prints PASS/FAIL; the script exits non-zero on any failure.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)  # merged f1: module in tools, this test in tools/tests
MOD = os.path.join(TOOLS, "bot_results_report.py")
sys.path.insert(0, TOOLS)
import bot_results_report as brr

PASSES = []
FAILURES = []


def check(name, cond, detail=""):
    if cond:
        PASSES.append(name)
        print("PASS " + name)
    else:
        FAILURES.append(name)
        print("FAIL " + name + (" — " + detail if detail else ""))


def write_tmp(name, text):
    path = os.path.join(tempfile.mkdtemp(), name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def brain_tmp():
    return write_tmp("brain.json", json.dumps({
        "profiles": [{"name": "Rookie"}, {"name": "Veteran"},
                     {"name": "Elite"}, {"name": "Custom"}]}))


VALID = {
    "values": {
        "time": "12:30", "round": "7", "computers": "3", "revives": "5",
        "spent": "12000", "deaths": "4", "stuck": "3", "teleports": "6",
        "retreats": "2", "kites": "1", "targets": "100", "misses": "20",
        "doors": "4", "perks": "6", "walls": "3", "pap": "2", "box": "1",
        "powerups": "2", "ee_steps_aside": "1", "explore_goals": "3",
        "chat": "8", "stalls": "0", "thinks": "100", "warn": "",
        # slot,profile,revives,spent,stuck,deaths,wallet,perks,pap,personality
        "slots": "1,1,3,4000,1,1,1500,2,1,chatty;"
                 "2,2,2,7000,2,2,800,3,1,careful;"
                 "3,3,0,6000,0,1,2000,0,0,quiet",
    }
}

# --- 1. valid file: hand-checked aggregates ---------------------------------
brain = brain_tmp()
p = write_tmp("valid.json", json.dumps(VALID))
parsed = brr.parse_results(p, brain_path=brain)
check("valid: no rows skipped", parsed["skipped_rows"] == 0, str(parsed["skipped_detail"]))
check("valid: 3 rows", len(parsed["rows"]) == 3)
check("valid: totals parsed as ints", parsed["totals"]["round"] == 7 and parsed["totals"]["teleports"] == 6
      and parsed["totals"]["time"] == "12:30")
check("valid: profile index resolved to name",
      [r["profile"] for r in parsed["rows"]] == ["Rookie", "Veteran", "Elite"],
      str([r["profile"] for r in parsed["rows"]]))
s = brr.summarize(parsed["totals"], parsed["rows"], profiles=["Rookie", "Veteran", "Elite", "Custom"])
check("valid: Rookie aggregate revives=3 stuck=1 spent=4000",
      s["per_profile"]["Rookie"]["revives"] == 3 and s["per_profile"]["Rookie"]["stuck"] == 1
      and s["per_profile"]["Rookie"]["spent"] == 4000, str(s["per_profile"]["Rookie"]))
check("valid: Veteran aggregate deaths=2 perks=3 pap=1",
      s["per_profile"]["Veteran"]["deaths"] == 2 and s["per_profile"]["Veteran"]["perks"] == 3
      and s["per_profile"]["Veteran"]["pap"] == 1)
check("valid: Elite aggregate revives=0 deaths=1 wallet=2000",
      s["per_profile"]["Elite"]["revives"] == 0 and s["per_profile"]["Elite"]["deaths"] == 1
      and s["per_profile"]["Elite"]["wallet"] == 2000)
check("valid: Custom present with 0 bots", s["per_profile"]["Custom"]["bots"] == 0)
check("valid: leaders most_revives=Rookie most_stuck=Veteran",
      s["leaders"]["most_revives"] == "Rookie" and s["leaders"]["most_stuck"] == "Veteran",
      str(s["leaders"]))
codes = [f["code"] for f in s["flags"]]
check("valid: stuck_bot flags for slots 1 and 2", codes.count("stuck_bot") == 2, str(codes))
check("valid: teleport_heavy flagged (6 teleports in 100 thinks = 6%)",
      "teleport_heavy" in codes, str(codes))
check("valid: no_revive_with_deaths flagged for Elite",
      any(f["code"] == "no_revive_with_deaths" and f.get("profile") == "Elite" for f in s["flags"]),
      str(codes))
check("valid: spent_no_buy flagged for Elite (6000 spent, 0 perks, 0 pap)",
      any(f["code"] == "spent_no_buy" and f.get("slot") == 3 for f in s["flags"]), str(codes))
check("valid: no stalls flag when stalls=0", "stalls" not in codes)
check("valid: no brain_warn flag when warn empty", "brain_warn" not in codes)

# --- 2. missing file ---------------------------------------------------------
try:
    brr.parse_results(os.path.join(tempfile.mkdtemp(), "nope.json"))
    check("missing: raises BotResultsError", False, "no exception")
except brr.BotResultsError as exc:
    check("missing: raises BotResultsError kind=missing", exc.kind == "missing", exc.kind)
    check("missing: message says 'no results yet'", "no results yet" in str(exc), str(exc))

# --- 3. corrupt JSON ---------------------------------------------------------
bad = write_tmp("bad.json", '{"values": {"round": 7,')
try:
    brr.parse_results(bad)
    check("corrupt: raises BotResultsError", False, "no exception")
except brr.BotResultsError as exc:
    check("corrupt: kind=corrupt", exc.kind == "corrupt", exc.kind)
    check("corrupt: message names file and JSON position",
          "bad.json" in str(exc) and "line" in str(exc) and "column" in str(exc), str(exc))
    check("corrupt: message is not a traceback", "Traceback" not in str(exc))

# --- 4. top level is a list --------------------------------------------------
lst = write_tmp("list.json", '[1, 2, 3]')
try:
    brr.parse_results(lst)
    check("toplist: raises BotResultsError", False, "no exception")
except brr.BotResultsError as exc:
    check("toplist: kind=corrupt, says top level is list",
          exc.kind == "corrupt" and "list" in str(exc), str(exc))

# --- 5. truncated slot rows: counted, not silently dropped -------------------
trunc = {"values": dict(VALID["values"])}
trunc["values"]["slots"] = ("1,1,3,4000,1,1,1500,2,1,chatty;"
                            "2,2,2,7000;"            # too few fields
                            "3,3,0,6000,0,1,2000,0,0,quiet;"
                            "4,2,1,1000,0,0,500,1,0")  # 9 of 10 fields
p2 = write_tmp("trunc.json", json.dumps(trunc))
parsed2 = brr.parse_results(p2, brain_path=brain)
check("trunc: 2 rows kept", len(parsed2["rows"]) == 2, str(len(parsed2["rows"])))
check("trunc: 2 rows skipped and counted", parsed2["skipped_rows"] == 2, str(parsed2["skipped_rows"]))
check("trunc: skipped detail names too few fields",
      all("too few fields" in d for d in parsed2["skipped_detail"]), str(parsed2["skipped_detail"]))
check("trunc: warning mentions skipped rows",
      any("2 slot row(s) skipped" in w for w in parsed2["warnings"]), str(parsed2["warnings"]))

# --- 6. non-numeric totals ---------------------------------------------------
nonnum = {"values": dict(VALID["values"])}
nonnum["values"]["round"] = "seven"
nonnum["values"]["stuck"] = "lots"
p3 = write_tmp("nonnum.json", json.dumps(nonnum))
parsed3 = brr.parse_results(p3, brain_path=brain)
check("nonnum: bad totals become None", parsed3["totals"]["round"] is None and parsed3["totals"]["stuck"] is None)
check("nonnum: good totals still parsed", parsed3["totals"]["teleports"] == 6)
check("nonnum: warning names each bad key",
      any("round" in w for w in parsed3["warnings"]) and any("stuck" in w for w in parsed3["warnings"]),
      str(parsed3["warnings"]))
check("nonnum: rows still parsed", len(parsed3["rows"]) == 3)

# --- 7. empty slots string ---------------------------------------------------
empty = {"values": dict(VALID["values"])}
empty["values"]["slots"] = ""
p4 = write_tmp("empty.json", json.dumps(empty))
parsed4 = brr.parse_results(p4, brain_path=brain)
check("empty slots: 0 rows, 0 skipped", len(parsed4["rows"]) == 0 and parsed4["skipped_rows"] == 0)
s4 = brr.summarize(parsed4["totals"], parsed4["rows"])
check("empty slots: per_profile empty, no leaders",
      s4["per_profile"] == {} and s4["leaders"]["most_revives"] is None)

# --- 8. warn field set + stalls ----------------------------------------------
warned = {"values": dict(VALID["values"])}
warned["values"]["warn"] = "think loop slow"
warned["values"]["stalls"] = "2"
p5 = write_tmp("warned.json", json.dumps(warned))
parsed5 = brr.parse_results(p5, brain_path=brain)
s5 = brr.summarize(parsed5["totals"], parsed5["rows"])
codes5 = [f["code"] for f in s5["flags"]]
check("warn: brain_warn flag carries the text",
      any(f["code"] == "brain_warn" and "think loop slow" in f["message"] for f in s5["flags"]), str(codes5))
check("warn: stalls flag present", "stalls" in codes5, str(codes5))

# --- 9. unknown keys reported, not used ---------------------------------------
unk = {"values": dict(VALID["values"])}
unk["values"]["secret_sauce"] = "1"
unk["values"]["slots"] = VALID["values"]["slots"]
p6 = write_tmp("unk.json", json.dumps(unk))
parsed6 = brr.parse_results(p6, brain_path=brain)
check("unknown: key listed", parsed6["unknown_keys"] == ["secret_sauce"], str(parsed6["unknown_keys"]))
check("unknown: warning mentions it",
      any("secret_sauce" in w for w in parsed6["warnings"]), str(parsed6["warnings"]))

# --- 10. non-numeric slot field -> row skipped and counted --------------------
badrow = {"values": dict(VALID["values"])}
badrow["values"]["slots"] = ("1,1,3,4000,1,1,1500,2,1,chatty;"
                             "2,2,xx,7000,0,0,800,3,1,careful")
p7 = write_tmp("badrow.json", json.dumps(badrow))
parsed7 = brr.parse_results(p7, brain_path=brain)
check("badrow: 1 row kept, 1 skipped", len(parsed7["rows"]) == 1 and parsed7["skipped_rows"] == 1)
check("badrow: reason names the bad column",
      any("revives" in d for d in parsed7["skipped_detail"]), str(parsed7["skipped_detail"]))

# --- 11. two-match compare ----------------------------------------------------
older = {"values": dict(VALID["values"])}
older["values"]["slots"] = ("1,1,1,2000,0,0,1000,1,0,chatty;"
                            "2,2,1,3000,1,1,500,1,0,careful")
older["values"]["round"] = "4"
older["values"]["teleports"] = "2"
p_old = write_tmp("older.json", json.dumps(older))
po = brr.parse_results(p_old, brain_path=brain)
so = brr.summarize(po["totals"], po["rows"], profiles=["Rookie", "Veteran", "Elite", "Custom"])
cmpd = brr.compare_summaries(so, s)
check("compare: Rookie revives delta +2", cmpd["per_profile"]["Rookie"]["revives"] == 2,
      str(cmpd["per_profile"]["Rookie"]))
check("compare: Veteran stuck delta +1", cmpd["per_profile"]["Veteran"]["stuck"] == 1)
check("compare: Elite appears (new profile) with deaths +1",
      cmpd["per_profile"]["Elite"]["deaths"] == 1)
check("compare: round delta +3, teleports delta +4",
      cmpd["totals"]["round"] == 3 and cmpd["totals"]["teleports"] == 4, str(cmpd["totals"]))

# --- 12. CLI end to end -------------------------------------------------------
def run_cli(*args):
    return subprocess.run([sys.executable, MOD] + list(args),
                          capture_output=True, text=True, cwd=HERE)

r = run_cli("report", p, "--brain", brain)
check("cli: valid file exits 0", r.returncode == 0, r.stderr)
check("cli: text names Rookie and Elite", "Rookie" in r.stdout and "Elite" in r.stdout, r.stdout[:300])
check("cli: text shows a stuck flag", "stuck 2 time(s)" in r.stdout or "stuck" in r.stdout.lower())
md_out = os.path.join(tempfile.mkdtemp(), "out.md")
json_out = os.path.join(tempfile.mkdtemp(), "out.json")
r2 = run_cli("report", p, "--brain", brain, "--md", md_out, "--json", json_out,
             "--compare", p_old)
check("cli: --md/--json/--compare exits 0", r2.returncode == 0, r2.stderr)
check("cli: md file written with tables",
      os.path.isfile(md_out) and "| Profile |" in open(md_out, encoding="utf-8").read())
check("cli: json file written and parses",
      json.load(open(json_out, encoding="utf-8"))["leaders"]["most_revives"] == "Rookie")
check("cli: compare delta shown in text", "Compared with the older match" in r2.stdout, r2.stdout[-500:])
r3 = run_cli("report", os.path.join(tempfile.mkdtemp(), "nope.json"))
check("cli: missing file exits 1 with 'no results yet'",
      r3.returncode == 1 and "no results yet" in r3.stderr, "rc=%d %s" % (r3.returncode, r3.stderr))
r4 = run_cli("report", bad)
check("cli: corrupt file exits 2 naming the file",
      r4.returncode == 2 and "bad.json" in r4.stderr, "rc=%d %s" % (r4.returncode, r4.stderr))
r5 = run_cli("report", p2, "--brain", brain)
check("cli: truncated file still exits 0 and reports skipped rows",
      r5.returncode == 0 and "2 slot row(s) skipped" in r5.stdout, r5.stdout[:400])

# merged f1: the copied RESULT_KEYS / SLOT_COLS must still match bot_brain_core.py (read as text, no import)
import ast as _ast
_core = _ast.parse(open(os.path.join(TOOLS, "bot_brain_core.py"), encoding="utf-8").read())
_vals = {n.targets[0].id: _ast.literal_eval(n.value) for n in _core.body
         if isinstance(n, _ast.Assign) and isinstance(n.targets[0], _ast.Name)
         and n.targets[0].id in ("RESULT_KEYS", "SLOT_COLS")}
check("format: RESULT_KEYS match bot_brain_core.py", _vals.get("RESULT_KEYS") == brr.RESULT_KEYS)
check("format: SLOT_COLS match bot_brain_core.py", _vals.get("SLOT_COLS") == brr.SLOT_COLS)

print()
print("TOTAL: %d PASS, %d FAIL" % (len(PASSES), len(FAILURES)))
if FAILURES:
    print("FAILURES: " + ", ".join(FAILURES))
    sys.exit(1)
print("ALL TESTS PASSED")
