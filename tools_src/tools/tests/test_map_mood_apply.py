"""Tests for map_mood_apply (upgrade #2). Synthetic data + synthetic pack GSC only; no BO7, no acts.exe.

Run:  py -3.12 -B tests/test_map_mood_apply.py
Note: data/map_moods.json is NOT in the public repo, so every test uses a
synthetic data dict / file (that is also why apply takes --data).
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
UP = os.path.dirname(HERE)
sys.path.insert(0, UP)
import map_mood_apply as A  # noqa: E402
import map_mood  # noqa: E402

PASS = []

DATA = {"presets": {
            "lava_dusk": {"title": "test lava", "bank": {"zm_sat_ashes": 3}, "vision": "bw_test_vision",
                          "sun": [1.0, 0.5, 0.25, 1.0], "sundir": [30, 45]}},
        "maps": {"imp_mustafar": "lava_dusk", "imp_test": "lava_dusk"},
        "settings": {}}
KEY = "imp_mustafar_m_lf_v2"

PACK = """#using scripts\\common\\utility;
#using scripts\\zm\\common\\zm_utility;

gp_imp_mustafar_m_lf_v2_ip_gate()
{
    level.gp_imp_mustafar_m_lf_v2_want = getdvarint(@"geo_imp_mustafar_m_lf_v2", int("0"));
    if (level.gp_imp_mustafar_m_lf_v2_want != 1)
    {
        return;
    }
    level thread gp_imp_mustafar_m_lf_v2_rows_1();
}

gp_imp_mustafar_m_lf_v2_rows_1()
{
}
"""

PACK_MOODZS = """#using scripts\\common\\utility;

gp_imp_test_ip_gate()
{
    level.gp_imp_test_want = getdvarint(@"geo_imp_test", int("0"));
@MOODZS@    if (level.gp_imp_test_want != 1)
    {
        return;
    }
}
"""


def check(name, cond, extra=""):
    PASS.append((name, bool(cond), extra))
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


def main():
    # --- 1. generated pack: all three parts ------------------------------------------------------------
    new, rep = A.apply_text(PACK, KEY, DATA)
    check("preset resolved by map prefix", rep["preset"] == "lava_dusk", rep)
    check("usings applied (both banks)", rep["usings"].startswith("applied") and
          "#using scripts\\common\\lighting_pbg;" in new and "#using scripts\\mp\\zm\\systems\\zm_lighting_visionset;" in new, rep)
    check("tick call inserted before the want-check",
          new.index("gp_imp_mustafar_m_lf_v2_mood(level.gp_imp_mustafar_m_lf_v2_want);")
          < new.index("if (level.gp_imp_mustafar_m_lf_v2_want != 1)"), rep)
    check("block appended (function present)", "gp_imp_mustafar_m_lf_v2_mood(on)" in new, rep)
    check("block is after the pack's own functions", new.index("gp_imp_mustafar_m_lf_v2_rows_1()")
          < new.index("gp_imp_mustafar_m_lf_v2_mood(on)"))
    check("existing usings not duplicated", new.count("#using scripts\\common\\utility;") == 1)
    check("report says all three applied", rep["call"] == "applied" and rep["block"] == "applied", rep)

    # --- 2. idempotent -----------------------------------------------------------------------------------
    new2, rep2 = A.apply_text(new, KEY, DATA)
    check("second apply changes nothing", new2 == new, rep2)
    check("second apply reports already", rep2["usings"] == "already" and rep2["call"] == "already"
          and rep2["block"] == "already", rep2)

    # --- 3. @MOODZS@ marker ------------------------------------------------------------------------------
    new3, rep3 = A.apply_text(PACK_MOODZS, "imp_test", DATA)
    check("@MOODZS@ replaced by the tick call", "@MOODZS@" not in new3 and
          "gp_imp_test_mood(level.gp_imp_test_want);" in new3, rep3)
    check("@MOODZS@ call sits before the want-check on the same line",
          new3.index("gp_imp_test_mood(level.gp_imp_test_want);") < new3.index("if (level.gp_imp_test_want != 1)"))
    check("@MOODZS@ pack still gets usings + block", "lighting_pbg" in new3 and "gp_imp_test_mood(on)" in new3)

    # --- 4. errors ------------------------------------------------------------------------------------------
    for bad_key, why in (("imp_unknown_map", "no preset"), ("imp bad key!", "not GSC-safe")):
        try:
            A.apply_text(PACK, bad_key, DATA)
            check("error for %s (%s)" % (bad_key, why), False)
        except ValueError as e:
            check("error for %s (%s)" % (bad_key, why), True)
    try:
        A.apply_text("#using x;\nfoo()\n{\n}\n", KEY, DATA)
        check("error when the tick anchor is missing", False)
    except ValueError as e:
        check("error when the tick anchor is missing", "tick anchor" in str(e), e)

    # --- 5. file apply + CLI + check SKIP (no acts.exe here) --------------------------------------------------
    tmp = tempfile.mkdtemp(prefix="bw_mood_")
    data_p = os.path.join(tmp, "map_moods.json")
    with open(data_p, "w") as fh:
        json.dump(DATA, fh)
    pack_p = os.path.join(tmp, "pack.gsc")
    with open(pack_p, "w") as fh:
        fh.write(PACK)
    keep, map_mood.ACTS = map_mood.ACTS, os.path.join(tmp, "no_acts.exe")   # the same on a PC that has acts.exe: no compile, no wait for the lock
    rep = A.apply_file(pack_p, KEY, data_path=data_p, check=True, log=None)
    map_mood.ACTS = keep
    check("apply_file edits in place and reports changed", rep["changed"] is True and rep["file"] == pack_p, rep)
    check("check SKIPs without acts.exe (never a fake pass)", rep["check"]["ok"] is None, rep["check"])
    check("apply_file second run reports no change", A.apply_file(pack_p, KEY, data_path=data_p, log=None)["changed"] is False)
    out_p = os.path.join(tmp, "pack_out.gsc")
    p = subprocess.run([sys.executable, os.path.join(UP, "map_mood_apply.py"), "apply", KEY, pack_p,
                        "--data", data_p, "--out", out_p], capture_output=True, text=True)
    check("CLI apply --out exits 0", p.returncode == 0, p.stdout + p.stderr)
    check("CLI --out leaves the input untouched", open(pack_p).read().count("gp_imp_mustafar_m_lf_v2_mood(on)") == 1
          and "mood" in open(out_p).read())
    p = subprocess.run([sys.executable, os.path.join(UP, "map_mood_apply.py"), "apply", "imp_nope", pack_p,
                        "--data", data_p], capture_output=True, text=True)
    check("CLI exits 1 on a key with no preset", p.returncode == 1 and "FAILED" in p.stdout, p.stdout)
    try:
        A.apply_file(pack_p, KEY, data_path=os.path.join(tmp, "nope.json"), log=None)
        check("missing map_moods.json fails clearly", False)
    except ValueError as e:
        check("missing map_moods.json fails clearly", "--data" in str(e), e)

    # --- 6. the command is part of map_mood.py ------------------------------------------------------------------
    pack2 = os.path.join(tmp, "pack2.gsc")
    with open(pack2, "w") as fh:
        fh.write(PACK)
    p = subprocess.run([sys.executable, os.path.join(UP, "map_mood.py"), "apply", KEY, pack2, "--data", data_p], capture_output=True, text=True)
    check("map_mood.py apply works end to end", p.returncode == 0 and "gp_imp_mustafar_m_lf_v2_mood(on)" in open(pack2).read(), p.stdout + p.stderr)

    bad = [n for n, ok, _ in PASS if not ok]
    print("\n%d checks, %d failed" % (len(PASS), len(bad)))
    print("ALL TESTS PASSED" if not bad else "FAILURES: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
