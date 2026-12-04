#!/usr/bin/env python3
r"""bo3_model_map.py - which BO3 xmodel stands in for a Map Maker prop (12-01, BO3 target of the Map Maker).

A prop in a Map Maker project carries
    bo3_model   imported projects: "<xmodel>" or "model_<xmodel>_<entity no>" (the importer's id form)
    bo7_model   props placed in the Map Maker / look-alike picks: a BO7 model name
BO3 Radiant needs a real BO3 xmodel name: the owner's own models (his GDTs / maps) or stock T7 names (p7_*, ...).

data\bo3_export\model_map.json (made by `build`, hand edits in "manual" are kept):
    bo7_to_bo3  {bo7 name: bo3 name}      learned: imported props that carry both names + look-alike matched_props
    manual      {bo7 name: bo3 name}      hand-set, wins over everything
    keywords    [[word, bo3 name], ...]   a BO7 name containing the word (whole "_" token) -> that BO3 model
    known       [bo3 names]               names seen in the owner's GDTs / .map files / prop catalogs (verification)

resolve(prop) -> (bo3 name or "", how)   how: "bo3_model" | "bo3_model?" (not in known) | "manual" | "learned" |
                                              "keyword:<word>" | "none"
CLI:
    py -3.12 tools\bo3_model_map.py build            (re)learn the map from data\maps + the owner's BO3 project (read only)
    py -3.12 tools\bo3_model_map.py lookup <bo7 or bo3 name> [...]
Standard library only. Reads the owner's BO3 project read-only; writes only data\bo3_export\model_map.json.
"""
import collections
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
MAP_FILE = os.path.join(REPO, "data", "bo3_export", "model_map.json")
BO3_PROJECT = os.environ.get("BW_BO3_PROJECT", os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak",
                                                            "zm_battlefront_outbreak"))

# word in a BO7 model name -> the BO3 model to use (first match wins; checked against "known" at build time)
KEYWORDS = [
    ("crate", "p7_crate_plastic_tech_01"), ("ammo", "p7_crate_plastic_tech_01"), ("chest", "zm_mus_prop_crate"),
    ("box", "p7_box_wood_01_long"), ("cardboard", "p7_box_wood_01_long"), ("container", "custom_container_02_sw"),
    ("cargo", "custom_cargo_sw"), ("barrel", "zm_outbreak_autumn_barrel"), ("drum", "zm_outbreak_autumn_barrel"),
    ("table", "zm_mus_prop_holotable"), ("desk", "zm_mus_prop_holotable"), ("chair", "custom_chair_sw"),
    ("stool", "zm_outbreak_autumn_stool"), ("bench", "zm_outbreak_autumn_bench"), ("console", "custom_console4_sw"),
    ("server", "custom_console4_sw"), ("computer", "p7_computer_mobile_military_open"),
    ("laptop", "p7_computer_mobile_military_open"), ("monitor", "p7_computer_mobile_military_open"),
    ("radio", "p7_zm_der_handheld_radio"), ("kiosk", "p7_cai_sign_inteactive_kiosk"), ("panel", "zm_mus_dea1_prop_panel"),
    ("generator", "custom_littlereactor_sw"), ("reactor", "custom_littlereactor_sw"), ("antenna", "zm_mus_bldg_antenna"),
    ("beam", "zm_mus_prop_beam"), ("girder", "zm_mus_prop_beam"), ("sack", "zm_outbreak_autumn_sacks"),
    ("sandbag", "zm_outbreak_autumn_sacks"), ("hay", "zm_outbreak_autumn_haystack"), ("cart", "zm_outbreak_autumn_cart"),
    ("fence", "zm_outbreak_autumn_fence"), ("bucket", "zm_outbreak_autumn_bucket"), ("basket", "p7_cai_basket_reed_a"),
    ("shovel", "p7_tools_shovel"), ("pumpkin", "zm_outbreak_autumn_pumpkin"), ("corn", "zm_outbreak_autumn_corn"),
    ("log", "zm_outbreak_autumn_woodpile"), ("firewood", "zm_outbreak_autumn_woodpile"), ("well", "zm_outbreak_autumn_well"),
    ("vent", "p7_cai_hallway_vent_ceiling"), ("window", "zm_mus_bldg_hallway_window"),
]


def norm(name, known=None):
    """the importer's id forms -> the xmodel name:
    'model_zm_mus_prop_crate_248' -> 'zm_mus_prop_crate' (prefab-part id), 'p7_crate_wood_01__4' -> 'p7_crate_wood_01'
    (Radiant duplicate). Plain names keep their own numbers (p7_crate_plastic_tech_01 is a real name)."""
    n = re.sub(r"__\d+$", "", (name or "").strip())
    if n.startswith("model_"):
        n = re.sub(r"_\d+$", "", n[len("model_"):])
    elif known and n not in known and re.sub(r"_\d+$", "", n) in known:
        n = re.sub(r"_\d+$", "", n)
    return n


def _load_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def known_models(bo3_project=BO3_PROJECT):
    """bo3 xmodel names we can vouch for: prop catalogs + the owner's GDTs + misc_model names in his .map files"""
    out = set()
    for f in glob.glob(os.path.join(REPO, "data", "prop_match", "bo3_catalog_*.json")):
        d = _load_json(f)
        if isinstance(d, dict):
            out.update((d.get("models") or {}).keys())
    if os.path.isdir(bo3_project):
        gdt_re = re.compile(r'^\s*"([A-Za-z0-9_]+)"\s*\(\s*"xmodel\.gdf"')
        for f in glob.glob(os.path.join(bo3_project, "source_data", "*.gdt")):
            try:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    for ln in fh:
                        m = gdt_re.match(ln)
                        if m:
                            out.add(m.group(1))
            except OSError:
                pass
        mm_re = re.compile(r'^"model" "([A-Za-z0-9_]+)"$')
        maps = glob.glob(os.path.join(bo3_project, "map*", "*.map")) + glob.glob(os.path.join(bo3_project, "map_source", "zm", "*.map"))
        for f in maps:
            try:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    for ln in fh:
                        m = mm_re.match(ln.strip())
                        if m:
                            out.add(m.group(1))
            except OSError:
                pass
    return out


def build(path=MAP_FILE, log=print):
    known = known_models()
    pairs = collections.defaultdict(collections.Counter)
    for f in glob.glob(os.path.join(REPO, "data", "maps", "*.json")):
        d = _load_json(f)
        if not isinstance(d, dict):
            continue
        if f.endswith("_lookalike_plan.json"):
            for b3, b7 in (d.get("matched_props") or {}).items():
                if b3 and b7:
                    pairs[b7][norm(b3, known)] += 1
            continue
        if d.get("format") != "blackwing_map_maker":
            continue
        for pr in d.get("props") or []:
            if pr.get("bo3_model") and pr.get("bo7_model"):
                pairs[pr["bo7_model"]][norm(pr["bo3_model"], known)] += 1
    learned = {}
    for b7, c in sorted(pairs.items()):
        ranked = sorted(c.items(), key=lambda kv: (kv[0] not in known, -kv[1], len(kv[0]), kv[0]))
        learned[b7] = ranked[0][0]
    old = _load_json(path) or {}
    kw = [[w, m] for w, m in KEYWORDS if not known or m in known]
    data = {"about": "BO7 / look-alike model -> BO3 xmodel for the Map Maker's BO3 export (tools/bo3_model_map.py build). "
                     "'manual' is hand-edited and kept on rebuild; 'bo7_to_bo3' is learned; 'keywords' match a whole "
                     "'_' word of the BO7 name; 'known' = names found in the owner's BO3 project and prop catalogs.",
            "manual": old.get("manual") or {}, "bo7_to_bo3": learned, "keywords": kw, "known": sorted(known)}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    log("model_map: %d learned, %d manual, %d keywords (%d dropped: not known), %d known BO3 models -> %s" % (
        len(learned), len(data["manual"]), len(kw), len(KEYWORDS) - len(kw), len(known), path))
    return data


_CACHE = {}


def load(path=MAP_FILE):
    if path not in _CACHE:
        d = _load_json(path)
        if not isinstance(d, dict):
            d = {"manual": {}, "bo7_to_bo3": {}, "keywords": [list(k) for k in KEYWORDS], "known": []}
        d["_known"] = set(d.get("known") or [])
        _CACHE[path] = d
    return _CACHE[path]


def lookup_bo7(name, mm=None):
    mm = mm or load()
    if not name:
        return "", "none"
    if name in (mm.get("manual") or {}):
        return mm["manual"][name], "manual"
    if name in (mm.get("bo7_to_bo3") or {}):
        return mm["bo7_to_bo3"][name], "learned"
    toks = set(name.lower().split("_"))
    for w, m in mm.get("keywords") or []:
        if w in toks:
            return m, "keyword:" + w
    return "", "none"


def resolve(prop, mm=None):
    """a project prop -> (bo3 xmodel name or '', how)"""
    mm = mm or load()
    b3 = norm(prop.get("bo3_model") or "", mm["_known"])
    if b3:
        return b3, ("bo3_model" if (not mm["_known"] or b3 in mm["_known"]) else "bo3_model?")
    return lookup_bo7(prop.get("bo7_model") or "", mm)


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] not in ("build", "lookup"):
        print(__doc__)
        return 2
    if a[0] == "build":
        build()
        return 0
    mm = load()
    for n in a[1:]:
        r = resolve({"bo3_model": n}) if (n.startswith("model_") or n in mm["_known"]) else lookup_bo7(n, mm)
        print("%-50s -> %-40s (%s)" % (n, r[0] or "-", r[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
