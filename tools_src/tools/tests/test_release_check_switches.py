"""release_check test-switch tests (12-01, adapted from Muse's release_check_switches). Synthetic files only.

Run:  py -3.12 tools\tests\test_release_check_switches.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import release_check as RC  # noqa: E402

PASS = []


def check(name, cond, extra=""):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


def jw(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(obj, open(path, "w"))
    return path


def main():
    t = tempfile.mkdtemp(prefix="bw_rc_")
    k = os.path.join(t, "kronos")
    w = jw(os.path.join(k, "blackwing_weapontest", "settings.json"), {"values": {"give": "dl44"}})
    check("weapon test with a gun is ON", RC.store_give(w)[0])
    jw(w, {"values": {"give": ""}})
    check("weapon test with no gun is off", not RC.store_give(w)[0])
    b = jw(os.path.join(k, "blackwing_botbrain_cfg", "settings.json"), {"values": {"kind": "player_lobby"}})
    check("bot brain kind player_lobby is ON", RC.bots_cfg_on(b)[0])
    jw(b, {"values": {"kind": "zombie", "player_risky": 0, "prep": "none"}})
    check("bot brain zombie / safe is off", not RC.bots_cfg_on(b)[0])
    pc = os.path.join(t, "players", "progression.cfg")
    os.makedirs(os.path.dirname(pc))
    open(pc, "w").write("x 1\ntest_bots 2\n")
    check("test_bots 2 is ON", RC.cfg_test_bots(pc)[0])
    open(pc, "w").write("test_bots 0\nseta bw_nav_dbg 1\nbw_rm_dbg 0\n")
    check("test_bots 0 is off", not RC.cfg_test_bots(pc)[0])
    dw = RC.debug_dvar_warnings(k, os.path.dirname(pc))
    check("bw_nav_dbg 1 in players cfg is a warning, bw_rm_dbg 0 is not", len(dw) == 1 and "bw_nav_dbg" in dw[0], dw)
    jw(os.path.join(k, "geo_x_cfg", "settings.json"), {"dvars": {"bw_rs_dbg": "1"}, "values": {"selftest": 1, "run": 1}})
    jw(os.path.join(k, "geo_imp_cfg", "settings.json"), {"values": {"imp_a_tour": 1, "imp_b_selftest": 0}})
    iw = RC.import_test_warnings(k)
    check("import selftest + tour stores warn (2 files)", len(iw) == 2 and "imp_a_tour" in " ".join(iw), iw)
    check("store dvar bw_rs_dbg 1 warns", any("bw_rs_dbg" in x for x in RC.debug_dvar_warnings(k, os.path.dirname(pc))))
    g = os.path.join(t, "gsc")
    os.makedirs(g)
    open(os.path.join(g, "a.gsc"), "w").write("#define ANY_TEST 1  // test\n#define ANY_TEST_BOTS 0\n")
    open(os.path.join(g, "b.gsh"), "w").write("#define FOO_DEBUG 0\n")
    dw = RC.define_warnings([g])
    check("#define ANY_TEST 1 warns, zeros do not", len(dw) == 1 and "ANY_TEST 1" in dw[0], dw)
    check("zip GSC text is scanned too", len(RC.define_warnings([], [("x.gsc", "#define ANY_TEST 2\n")])) == 1)
    check("new switches are in CHECKS as 4-tuples (release_maker reads them)",
          all(len(c) == 4 for c in RC.CHECKS) and any("WEAPON TEST" in c[0] for c in RC.CHECKS))
    bad = [n for n, ok in PASS if not ok]
    print("\n%d checks, %d failed" % (len(PASS), len(bad)))
    print("ALL TESTS PASSED" if not bad else "FAILURES: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
