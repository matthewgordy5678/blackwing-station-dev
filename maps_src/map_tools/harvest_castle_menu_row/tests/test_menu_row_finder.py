"""test_menu_row_finder.py - verify every grounded claim in HARVEST_CASTLE_MENU_ROW.md
against the fetched public-repo evidence in ../evidence/ (read-only checks, no writes,
no network, no BO7). Run:  python3 tests/test_menu_row_finder.py
Exit 0 = all checks pass. Each check prints PASS/FAIL with the file+line it verified.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EV = os.path.join(HERE, "..", "evidence")

passed, failed, skipped = [], [], []


def check(name, ok, detail=""):
    (passed if ok else failed).append(name)
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, (" -- " + detail) if detail else ""))


def read(name):
    with open(os.path.join(EV, name), encoding="utf-8", errors="ignore") as f:
        return f.read()


# --- 1. map_pick.py KNOWN: 9 maps, Harvest Castle entry exact ---------------------------
mp = read("map_pick.py")
m = re.search(r"KNOWN = \[(.*?)\n\]", mp, re.S)
entries = re.findall(r'\("([^"]+)", "([^"]+)", "([^"]+)"\)', m.group(1)) if m else []
check("map_pick KNOWN has 9 entries", len(entries) == 9, "found %d" % len(entries))
hc = [e for e in entries if e[0] == "imp_harvest_castle"]
check("imp_harvest_castle in KNOWN", len(hc) == 1)
if hc:
    check("imp_harvest_castle title", hc[0][1] == "Harvest Feast Castle (Survival)", hc[0][1])
    check("imp_harvest_castle path", hc[0][2] == "Survival > Solo > Kowakujo (Tenshu / Castle)", hc[0][2])
surv = [e for e in entries if e[2].startswith("Survival")]
check("exactly 2 Survival packs in KNOWN", len(surv) == 2,
      ", ".join(e[0] for e in surv))
check("KNOWN line 40 is the castle entry",
      '("imp_harvest_castle", "Harvest Feast Castle (Survival)", "Survival > Solo > Kowakujo (Tenshu / Castle)")' in mp)

# --- 2. overnight_all_maps.json: survival_rows has farm only, no castle -----------------
oa = json.loads(read("overnight_all_maps.json"))
rows = oa.get("survival_rows", {})
check("survival_rows has zm_sat_firefly/farm = 3", rows.get("zm_sat_firefly/farm") == 3)
check("survival_rows has NO castle/hornet key",
      not any("castle" in k or "hornet" in k for k in rows),
      "keys: %s" % sorted(rows))
check("survival_rows _about says missing = SKIPPED",
      "Missing = that pack is SKIPPED" in rows.get("_about", ""))

# --- 3. overnight_tester.py: arena packs skip without a survival_rows entry -------------
ot = read("overnight_tester.py")
check("map_entries reads survival_rows by bo7map/arena",
      'cfg["survival_rows"].get("%s/%s" % (e["bo7map"], arena))' in ot)
check("missing row -> skip message present",
      'has no row in survival_rows' in ot)
check("SOLO_ROWS: hornet = 5 (Kowakujo)",
      '"zm_sat_hornet": 5' in ot)

# --- 4. bo7_test_runner.py: Survival rows are clicked by number -------------------------
bt = read("bo7_test_runner.py")
check("survival click math row_y = 167 + 52.5*(row-1)",
      "167 + int(52.5 * (row - 1))" in bt)
check("survival list top LIST_Y = 270", '"survival": 270' in bt)
check("solo rows documented 1 Astra..5 Kowakujo",
      "1 Astra, 2 Ashes, 3 Paradox, 4 Totenreich, 5 Kowakujo" in bt)
check("docstring: Survival rows differ, give --row",
      "Survival rows differ" in bt)

# --- 5. F7 menu OUR_MAPS: 3 maps only, no Harvest Castle --------------------------------
bm = read("blackwing_menu_post.lua")
m2 = re.search(r"local OUR_MAPS = \{(.*?)\n  \}", bm, re.S)
ours = re.findall(r'"([^"]+)"', m2.group(1)) if m2 else []
check("F7 OUR_MAPS has exactly 3 entries", len(ours) == 3, str(ours))
check("F7 OUR_MAPS has no Castle entry",
      not any("castle" in o.lower() for o in ours))
check("F7 OUR_MAPS label is 'Our Maps (L/R Pick, Enter Launch)'",
      '"Our Maps (L/R Pick, Enter Launch)"' in bm)

# --- 6. Host is Kowakujo = zm_sat_hornet --------------------------------------------------
mi = read("map_import.py")
check("HOST_TITLES: zm_sat_hornet = Kowakujo",
      '"zm_sat_hornet": "Kowakujo"' in mi)
check("map_import --arena help names farm, castle",
      "farm, castle" in mi)
lf = json.loads(read("imp_harvest_lf.json"))
check("imp_harvest_lf bo7map is zm_sat_hornet", lf.get("bo7map") == "zm_sat_hornet")
check("imp_harvest_lf project has no import.arena (castle build is PC-only)",
      not (lf.get("import") or {}).get("arena"))

# --- 7. Repo tree: no harvest_castle pack, no kino/origins, no host_arenas.json ----------
paths = read("paths.txt").splitlines()
check("no harvest_castle path in repo tree",
      not any("harvest_castle" in p for p in paths))
check("no kino/origins path in repo tree",
      not any("kino" in p.lower() or "origin" in p.lower() for p in paths))
check("host_arenas.json NOT in repo tree",
      "tools_src/data/maps/host_arenas.json" not in paths)
check("repo tree has 2547 entries (fetched 2026-12-01)",
      len(json.loads(read("repo_tree_main.json"))["tree"]) == 2547)

# --- 8. Survival tile mods: what extra rows the screenshot may show ---------------------
hf = read("zm_harvest_feast_post.lua")
check("harvest_feast_survival TITLE is 'Harvest Feast'",
      'local TITLE = "Harvest Feast"' in hf)
check("harvest_feast_survival rows 1000000308..311",
      "1000000308" in hf and "1000000311" in hf)
check("harvest_feast_survival clones Vandorn Farm (zm_sat_firefly)",
      'local MAP = "zm_sat_firefly"' in hf)
mu = read("zm_mustafar_survival_post.lua")
check("mustafar_survival TITLE is 'Battlefront: Mustafar'",
      'local TITLE = "Battlefront: Mustafar"' in mu)

print("\n%d PASS, %d FAIL, %d SKIP" % (len(passed), len(failed), len(skipped)))
if failed:
    print("FAILED:", ", ".join(failed))
    sys.exit(1)
