"""map_script_budget real-count tests (12-01, adapted from Muse's script_budget_log). Synthetic logs + folders only.

Run:  py -3.12 tools\tests\test_map_script_budget.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import map_script_budget as MSB  # noqa: E402

PASS = []


def check(name, cond, extra=""):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


def log_text(*counts):
    out = ["boot line"]
    for n in counts:
        out.append("gsc: linker finalize count=3 frontend=0")
        out += ["gsc: s%02d.gsc -> %016x placed" % (i, i) for i in range(n)]
    return "\n".join(out) + "\n"


def main():
    tmp = tempfile.mkdtemp(prefix="bw_msb_")
    p = os.path.join(tmp, "poi_reg.log")
    for counts, want in (((62,), "OK"), ((64,), "AT CAP"), ((65,), "OVER"), ((10, 63), "OK")):
        open(p, "w").write(log_text(*counts))
        r = MSB.match_log(p)
        check("match log %s -> %s" % (counts, want), r["status"] == want and r["worst"]["count"] == max(counts), r["status"])
    open(p, "w").write("\n".join("gsc: a%d.gsc -> abcd placed" % i for i in range(5)))
    r = MSB.match_log(p)
    check("no finalize line = one whole-file match", len(r["matches"]) == 1 and r["matches"][0]["count"] == 5)
    open(p, "w").write("nothing here\n")
    check("no placed lines is NOT a pass", MSB.match_log(p)["status"] == "NO_PLACED_LINES")
    out = "bundle x: 3 packs\nKronos script cap: 2 part(s) + 60 scripts of the other enabled mods = 62 of 64\n"
    r = MSB.bundle_count_from_text(out)
    check("bundle output 62 of 64 is read back", r and r["total"] == 62 and r["status"] == "OK", r)
    check("no bundle line -> None", MSB.bundle_count_from_text("hello") is None)
    # synthetic kronos: custom_scripts 2 + mod_a 3 + an installed import pack 1; candidate pack 2 replaces the import
    k = os.path.join(tmp, "kronos")
    for d, n in (("custom_scripts", 2), ("mods/mod_a/scripts", 3), ("mods/blackwing_import_old/scripts", 1)):
        os.makedirs(os.path.join(k, d))
        for i in range(n):
            open(os.path.join(k, d, "f%d.gsc" % i), "w").write("//\n")
    json.dump({"enabled": {"mod_a": True, "blackwing_import_old": True}}, open(os.path.join(k, "mods.json"), "w"))
    r = MSB.real_count(k)
    check("real count of installed scripts = 6", r["total"] == 6 and r["status"] == "OK", r)
    c = os.path.join(tmp, "cand", "scripts")
    os.makedirs(c)
    for i in range(2):
        open(os.path.join(c, "part%d.gsc" % i), "w").write("//\n")
    r = MSB.real_count(k, os.path.dirname(c))
    check("candidate replaces installed import packs (2+3+2 = 7)", r["total"] == 7 and r["candidate"] == 2, r)
    rep = MSB.audit(k)
    check("audit() keeps working and carries the real count", rep["status"] == "ESTIMATED_ONLY" and rep["real"]["total"] == 6)
    check("format_report shows the real count first", MSB.format_report(rep).startswith("REAL SLOT COUNT"))
    bad = [n for n, ok in PASS if not ok]
    print("\n%d checks, %d failed" % (len(PASS), len(bad)))
    print("ALL TESTS PASSED" if not bad else "FAILURES: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
