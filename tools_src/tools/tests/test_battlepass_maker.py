"""Battle Pass Maker tests (py -3.12 -m pytest tools\\tests\\test_battlepass_maker.py, or run directly).
Read only: nothing is written to the mod."""
import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import battlepass_core as C  # noqa: E402


def season():
    return C.load_season() if os.path.isfile(C.SEASON_JSON) else C.extract()


def test_roundtrip_is_byte_identical():
    S = C.extract()
    live = C.read(C.LUA_DATA)
    assert C.lua_from_season(S, "\r\n" if "\r\n" in live else "\n") == live
    assert C.patch_gsc(C.read(C.GSC), S) == C.read(C.GSC)


def test_checks_catch_problems():
    S = copy.deepcopy(season())
    S["tiers"][1]["reward_id"] = "bw_face_no_such_hero"
    S["tiers"][3]["xp"] = 1
    S["tiers"][5]["picture"] = "bw_no_such_picture"
    errs = {(i, m.split()[0]) for lvl, i, m in C.check(S) if lvl == "ERROR"}
    assert any(i == 2 for i, _ in errs)
    assert any(i == 4 for i, _ in errs)
    assert any(i == 6 for i, _ in errs)
    S["tiers"] = S["tiers"] * 3
    assert any("at most" in m for lvl, _i, m in C.check(S) if lvl == "ERROR")


def test_more_tiers_uneven_xp_reads_back():
    S = copy.deepcopy(season())
    S["tiers"] += copy.deepcopy(S["tiers"][:10])
    x = 0
    for i, t in enumerate(S["tiers"], 1):
        x += 4000 + 50 * i
        t["xp"] = x
    back = C.extract(C.lua_from_season(S), C.patch_gsc(C.read(C.GSC), S))
    assert [t["xp"] for t in back["tiers"]] == [t["xp"] for t in S["tiers"]]
    assert "level.bw_bp_tiers = 40;" in C.patch_gsc(C.read(C.GSC), S)


def test_page_mock_draws_no_new_globals():
    res = C.mock_page(C.lua_from_season(season()), sel=12)
    assert res["error"] is None and len(res["ops"]) > 50
    assert set(filter(None, res["new_globals"].split(","))) <= {"BLACKWING_PASS", "LASTANIM"}
    assert any(C.NO_LOCK_LINE == o.get("text") for o in res["ops"])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
