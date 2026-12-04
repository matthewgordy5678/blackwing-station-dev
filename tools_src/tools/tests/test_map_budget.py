"""map_budget tests (12-01). Synthetic kronos folder + size db + live json; the real-data smoke test is read only.

Run:  py -3.12 tools\tests\test_map_budget.py
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
tmp = tempfile.mkdtemp(prefix="bw_mapbudget_test_")
os.environ["BW_GSCPOOL_DB"] = os.path.join(tmp, "sizes.json")      # never touch data\gsc_pool_sizes.json
import gsc_pool_check as GP  # noqa: E402
GP.SIZE_DB = os.environ["BW_GSCPOOL_DB"]
import map_budget as MB  # noqa: E402

PASS = []


def check(name, cond, extra=""):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


def mod(k, name, files):
    d = os.path.join(k, "mods", name, "scripts")
    os.makedirs(d, exist_ok=True)
    for fn, n in files.items():
        with open(os.path.join(d, fn), "wb") as f:
            f.write(b"x" * n)


def main():
    k = os.path.join(tmp, "kronos")
    os.makedirs(os.path.join(k, "custom_scripts"))
    mod(k, "blackwing_menu", {"a.gscc": 1000000})
    mod(k, "blackwing_startroom", {"s.gscc": 300000})
    mod(k, "forge_tool", {"f.gscc": 700000})
    json.dump({"enabled": {}}, open(os.path.join(k, "mods.json"), "w"))
    opts = {"kronos": k, "bundle": os.path.join(tmp, "nobundle"), "bo3_root": os.path.join(tmp, "nobo3")}
    MB.PARKED_BUNDLE = os.path.join(tmp, "nobundle")
    real_staged = MB.staged_mods
    MB.staged_mods = lambda: []                      # isolate from D:\zm_bo7_staging

    # map packs of OTHER maps are parked (one map at a time); always-loaded mods stay
    stock = next(m for m in MB.MAPS if m["id"] == "stock_mantis")
    s = MB.scripts_for(stock, opts)
    check("stock map parks the start room pack", "blackwing_startroom" in s["parked"] and s["used"] == 1700000, s)
    check("slots counted", s["slots"] == 2, s["slots"])
    start = next(m for m in MB.MAPS if m["id"] == "mustafar_start")
    s2 = MB.scripts_for(start, opts)
    check("start room keeps its own pack", s2["used"] == 2000000 and s2["map_bytes"] == 300000, s2)
    check("missing own mod is a note", any("not found" in n for n in s2["notes"]), s2["notes"])
    s3 = MB.scripts_for(stock, dict(opts, as_installed=True))
    check("--as-installed parks nothing", s3["used"] == 2000000 and not s3["parked"], s3)

    # what if: a staged mod that does not fit is reported refused
    big = os.path.join(tmp, "staged", "huge_mod")
    os.makedirs(os.path.join(big, "scripts"))
    open(os.path.join(big, "scripts", "h.gscc"), "wb").write(b"x" * 2600000)
    s4 = MB.scripts_for(stock, opts, add=[big])
    check("what-if add over 4 MB -> refused", s4["refused"] and s4["status"] == "REFUSED", s4)
    s5 = MB.scripts_for(stock, opts, add=[big], park=["forge_tool"])
    check("what-if park makes it fit", not s5["refused"], s5)

    # stage_pack: a pack text whose sha is unknown but whose file name was compiled before -> sidecar size
    json.dump({"deadbeef": {"bytes": 123456, "file": "zm_blackwing_import_kx.gsc"}}, open(GP.SIZE_DB, "w"))
    d, how = MB.stage_pack("kx", "// some text\n" * 1000, tmp)
    sz, src = GP.compiled_size(os.path.join(d, "scripts", "zm_blackwing_import_kx.gsc"))
    check("db by name -> pack.json sidecar used", how == "earlier compile" and sz == 123456 and src == "pack.json", (how, sz, src))
    d2, how2 = MB.stage_pack("ky", "// other\n", tmp, name="blackwing_import_pick_ky")
    check("unknown pack -> estimate", how2 == "estimate")

    # live measurements: max 'map entities' per key + look-alike live/cap
    g = os.path.join(k, "geo_port_dbg")
    os.makedirs(g)
    json.dump({"values": {"imp_x.room.r1": "spawned; live tiles 3, map entities 610",
                          "imp_x.room.r2": "live tiles 9, map entities 655",
                          "look_x.st": "props live 30 of cap 110, map entities 640"}}, open(os.path.join(g, "a.json"), "w"))
    live = MB.live_measurements(k)
    check("live max entities", live["imp_x"]["ents"] == 655, live)
    check("look-alike live/cap", live["look_x"]["look"] == (30, 110), live)
    e = MB.entities_for({"id": "t", "host": "zm_sat_locust", "live": ["imp_x"], "older": []}, live)
    check("stock host base + live wins when higher", e["base"] >= 393 and e["used"] == 655 and e["room"] == 85, e)

    # can_add line + level
    row = {"scripts": {"free": 512000, "slots": 62, "refused": [], "status": "OK", "used": 0},
           "entities": {"used": 600, "typical": 550}, "bo3": None}
    t, feats, props = MB.can_add(row)
    check("can_add: 512 KB -> 2 features (slot-limited)", feats == 2 and props == 100 and "~500 KB" in t, t)
    check("level yellow at 62 slots", MB.level_of(row) == "yellow")
    row["entities"]["used"] = 800
    check("level red over 740", MB.level_of(row) == "red")
    check("over line mentions typical spot", "typical spot needs 550" in MB.can_add(row)[0])

    # BO3 material count (unique names, map dir included)
    b3 = os.path.join(tmp, "bo3")
    os.makedirs(os.path.join(b3, "scripts", "zm"))
    os.makedirs(os.path.join(b3, "map2", "scripts"))
    open(os.path.join(b3, "scripts", "zm", "a.gsc"), "w").write('#precache( "material", "m1" );\n#precache("material","m2");\n')
    open(os.path.join(b3, "map2", "scripts", "b.gsc"), "w").write('#precache( "material", "m1" );\n#precache( "material", "m3" );\n')
    check("bo3 blackwing 2 materials", MB.bo3_for("blackwing", b3)["materials"] == 2)
    check("bo3 mustafar 3 materials (map2 added)", MB.bo3_for("mustafar", b3)["materials"] == 3)

    # nothing written under the fake kronos\mods
    before = sorted(os.listdir(os.path.join(k, "mods")))
    MB.scripts_for(stock, opts, add=[big])
    check("kronos\\mods untouched", sorted(os.listdir(os.path.join(k, "mods"))) == before)

    # real data smoke (read only): every map yields a row with numbers
    MB.staged_mods = real_staged
    if os.path.isdir(GP.KRONOS) and "--no-real" not in sys.argv:
        GP.SIZE_DB = os.path.join(os.path.dirname(os.path.dirname(HERE)), "data", "gsc_pool_sizes.json")
        mods_before = sorted(os.listdir(os.path.join(GP.KRONOS, "mods")))
        rows = MB.budget_all({})
        check("real: one row per map", len(rows) == len(MB.MAPS))
        check("real: all rows have script + entity numbers",
              all(r["scripts"]["used"] > 0 and r["entities"]["used"] > 0 and r["level"] in ("green", "yellow", "red")
                  for r in rows), [r["id"] for r in rows if not r["scripts"]["used"]])
        check("real: table renders", "Mustafar start room" in MB.format_table(rows))
        check("real: kronos\\mods unchanged", sorted(os.listdir(os.path.join(GP.KRONOS, "mods"))) == mods_before)

    shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, ok in PASS if not ok]
    print("%d/%d passed" % (len(PASS) - len(bad), len(PASS)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
