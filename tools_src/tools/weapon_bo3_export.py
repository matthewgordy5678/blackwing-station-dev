r"""weapon_bo3_export.py - the Weapon Maker's "Target: BO3" output (12-01, claude-bo3-hud-snd-wpn).

data\weapons_map.json (the Weapon Maker's source of truth: our names, box weights, wall costs) -> Black Ops III:
  gamedata\weapons\zm\<map>_weapons.csv   the level weapon table in the owner's format (his
                                          gamedata\weapons\zm\zm_battlefront_outbreak_weapons.csv header). His own rows
                                          are kept as they are (VO, class, limits); in_box follows OUR box list for the
                                          map's theme, cost our wall cost; our guns missing from his table are added.
  map_source\_prefabs\blackwing\bw_wallbuys.map  one wall-buy per wall gun in a row (stock spawnable_weapon_<x>
                                          prefab when BO3 has one, else the weapon_upgrade struct pair the owner's
                                          gen_map.py writes, world model from his wall_weapons sheets) - open with
                                          Radiant File > Import Prefab and move each to its wall.
  box_list.txt  wall_list.txt  unmapped.txt  zone_lines.txt  README.txt
BO7 -> BO3 names: data\bo3_export\weapon_map.json (made / refreshed here, "overrides" kept): per Weapon Maker gun the
BO3 weapon it is (its bo3_id unless overridden) and per BO7 stem the BO3 names. A name the BO3 side does not have
(not in the owner's weapon table / GDTs / the stock list) is UNMAPPED and left out of the outputs (listed).

Out: D:\zm_bo7_staging\bo3_export\weapons\  (BW_BO3_EXPORT_OUT moves it). Offline only: never runs the BO3 linker
or Radiant, never writes the owner's BO3 project, never touches Kronos.

  py -3.12 tools\weapon_bo3_export.py [--map zm_battlefront_outbreak] [--box sw|hv|both] [--out DIR] [--no-gdt-scan]
"""
import argparse
import csv
import glob
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo3_target as T  # noqa: E402

WEAPONS_JSON = os.path.join(T.REPO, "data", "weapons_map.json")
MAP_JSON = os.path.join(T.DATA, "weapon_map.json")
OWNER_CSV_REL = os.path.join("gamedata", "weapons", "zm", "zm_battlefront_outbreak_weapons.csv")
HEADER = ("weapon_name,upgrade_name,hint,cost,weaponVO,weaponVOresp,ammo_cost,create_vox,obsolete_false,in_box,"
          "upgrade_in_box,is_limited,limit,upgrade_limit,obsolete2_false,wallbuy_autospawn,class,is_aat_exempt,"
          "is_wonder_weapon,force_attachments").split(",")
# stock T7 zombies weapons a usermap names without its own files (base game; the owner's table has the rest)
STOCK = {
    "pistol_standard", "pistol_burst", "pistol_fullauto", "pistol_revolver38", "pistol_energy", "ar_standard",
    "ar_accurate", "ar_cqb", "ar_damage", "ar_longburst", "ar_marksman", "ar_famas", "ar_garand", "ar_peacekeeper",
    "smg_standard", "smg_burst", "smg_capacity", "smg_fastfire", "smg_versatile", "smg_longrange", "smg_mp40",
    "smg_ppsh", "smg_sten", "smg_thompson", "lmg_cqb", "lmg_heavy", "lmg_light", "lmg_slowfire", "shotgun_fullauto",
    "shotgun_precision", "shotgun_pump", "shotgun_semiauto", "shotgun_energy", "sniper_fastbolt", "sniper_fastsemi",
    "sniper_powerbolt", "launcher_standard", "launcher_multi", "special_crossbow_dw", "ray_gun", "raygun_mark3",
    "tesla_gun", "thundergun", "knife", "bowie_knife", "frag_grenade", "cymbal_monkey", "bouncingbetty", "octobomb",
    "zod_riotshield", "hero_gravityspikes_melee"}
# a near BO3 weapon for some unmapped BO7 / BO6 guns: only SHOWN in unmapped.txt, never applied (put it in overrides)
SUGGEST = {"bo7_raygun": "ray_gun", "bo7_crossbow": "special_crossbow_dw", "bo6_dg2": "tesla_gun",
           "bo7_sundergat": "t6_blundergat", "bo7_stoat": "smg_ppsh", "bo7_kite": "ar_standard", "bo7_orion": "pistol_burst",
           "bo7_shepherd": "shotgun_pump", "bo7_typhon": "lmg_cqb", "bo7_drake": "sniper_fastbolt", "bo7_komodo": "smg_standard"}
STOCK_WALLBUY = {"ar_cqb", "ar_longburst", "ar_marksman", "ar_standard", "bouncingbetty", "bowie", "frag_grenade",
                 "pistol_burst", "pistol_fullauto", "shotgun_pump", "smg_fastfire", "smg_standard", "smg_versatile"}
# the classes / weaponVO words the owner's table uses (12-01)
BO3_CLASSES = {"pistol", "grenade", "special", "rifle", "lmg", "shotgun", "smg", "sniper", "melee"}
CLASS_FIX = {"ww": "special", "equipment": "grenade", "box": "rifle"}
VO_OF = {"pistol": "pistol", "grenade": "grenade", "special": "wpck_ray", "rifle": "rifle", "lmg": "lmg",
         "shotgun": "shotgun", "smg": "smg", "sniper": "sniper", "melee": ""}


def _class_from_name(name):
    n = name.lower()
    for word, cls in (("pistol", "pistol"), ("_pi_", "pistol"), ("smg", "smg"), ("lmg", "lmg"), ("shotgun", "shotgun"),
                      ("sniper", "sniper"), ("launcher", "special"), ("saber", "melee"), ("knife", "melee")):
        if word in n:
            return cls
    return "rifle"


MAP_THEME = {"zm_harvest_feast": ("hv", "harvest"), "zm_yule_market": ("hv", "yule"),
             "zm_battlefront_mustafar": ("sw", "mustafar"), "zm_battlefront_outbreak": ("sw", "map 1")}


# ------------------------------------------------------------------------------------------------ BO3 names
def owner_rows(root=None):
    """{weapon_name: row dict} from the owner's level weapon table (read only); ({}, None) when not there"""
    p = os.path.join(root or T.bo3_project(), OWNER_CSV_REL)
    out = {}
    if not os.path.isfile(p):
        return out, None
    with open(p, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            n = (r.get("weapon_name") or "").strip()
            if n and not n.startswith("#"):
                out[n] = r
    return out, p


def gdt_weapons(root=None):
    """weapon asset names in the owner's GDTs (source_data\\*.gdt, '"name" ( "<x>weapon.gdf" )'), read only"""
    names = set()
    pat = re.compile(r'^\s*"([^"]+)"\s*\(\s*"\w*weapon\.gdf"\s*\)')
    for g in glob.glob(os.path.join(root or T.bo3_project(), "source_data", "*.gdt")):
        try:
            with open(g, encoding="utf-8-sig", errors="replace") as fh:
                for line in fh:
                    if "weapon.gdf" in line:
                        m = pat.match(line)
                        if m:
                            names.add(m.group(1))
        except OSError:
            pass
    return names


def known_bo3(root=None, scan_gdt=True):
    rows, _p = owner_rows(root)
    known = set(STOCK) | set(rows)
    if scan_gdt:
        known |= gdt_weapons(root)
    return known, rows


def load_weapons(path=WEAPONS_JSON):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def build_map(data, known, old=None):
    """-> weapon_map.json dict. overrides (gun key -> BO3 name) from the old file are kept and win."""
    old = old or {}
    over = dict(old.get("overrides") or {})
    guns, stems, unmapped = {}, {}, []
    for g in data.get("guns", []):
        key = g["key"]
        want = over.get(key) or (g.get("bo3_id") or "").split(":")[0]
        src = "override" if key in over else "bo3_id"
        ok = bool(want) and want in known
        rec = {"bo3": want if ok else "", "from": src, "our_name": g.get("our_name", ""), "bo7_name": g.get("bo7_name", ""),
               "bo7_stems": list(g.get("bo7_stems") or ([g["bo7_stem"]] if g.get("bo7_stem") else []))}
        if not ok:
            rec["wanted"] = want
            rec["why"] = "no BO3 weapon named '%s' in the owner's table / GDTs / stock list" % want if want else "no bo3_id"
            unmapped.append({"key": key, "our_name": g.get("our_name", ""), "wanted": want, "why": rec["why"],
                             "suggest": SUGGEST.get(key, "") if SUGGEST.get(key, "") in known else ""})
        guns[key] = rec
        for st in rec["bo7_stems"]:
            if ok:
                lst = stems.setdefault(st, [])
                if want not in lst:
                    lst.append(want)
    return {
        "_about": "BO7 -> BO3 weapon names for the Target BO3 switch (tools\\weapon_bo3_export.py, 12-01). guns: Weapon Maker "
                  "key -> BO3 weapon (bo3 '' = unmapped). by_bo7_stem: BO7 gun stem -> BO3 weapons using it. overrides: "
                  "edit by hand (gun key -> BO3 weapon name); kept on every refresh.",
        "overrides": over, "guns": guns, "by_bo7_stem": dict(sorted(stems.items())),
        "unmapped": unmapped, "counts": {"guns": len(guns), "mapped": len(guns) - len(unmapped), "unmapped": len(unmapped)},
    }


def refresh_map(data=None, known=None, path=None, scan_gdt=True):
    path = path or MAP_JSON
    data = data or load_weapons()
    if known is None:
        known, _rows = known_bo3(scan_gdt=scan_gdt)
    old = {}
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as fh:
                old = json.load(fh)
        except (OSError, ValueError):
            old = {}
    m = build_map(data, known, old)
    T.write_json(path, m)
    return m


# ------------------------------------------------------------------------------------------------ outputs
def is_wall(g):
    return any(str(w).startswith("wall") for w in g.get("where") or [])


def on_map(g, tag):
    m = str(g.get("map") or "all").lower()
    return m.startswith("all") or (tag and tag in m)


def box_weight(g, box):
    if box == "sw":
        return g.get("box_sw", 0) or 0
    if box == "hv":
        return g.get("box_hv", 0) or 0
    return max(g.get("box_sw", 0) or 0, g.get("box_hv", 0) or 0)


def table_csv(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        w.writerow([r.get(h, "") for h in header])
    return buf.getvalue()


def wallbuy_prefab(walls, models, key="bw_wallbuys"):
    """walls [(bo3 name, cost)] -> Radiant prefab text: a row along +x, 96 units apart, all facing -y"""
    import export_to_bo3 as E   # the Map Maker's BO3 writer (owner's .map conventions); read only use
    W = E.Writer("weapon_maker/" + key)
    stock = None
    try:
        stock, _d = E.stock_prefabs()
    except Exception:
        stock = None
    placed = []
    for i, (name, cost) in enumerate(walls):
        x, y, z, yaw = i * 96.0, 0.0, 0.0, 270.0
        pref = "spawnable_weapon_" + name
        if name in STOCK_WALLBUY and (stock is None or pref in stock):
            W.prefab(pref, (x, y, z), yaw)
            placed.append((name, "prefab " + pref, cost))
            continue
        tgt = "bw_wallbuy_%s" % name
        model = models.get(name, "")
        W.struct([("angles", "0 %s 0" % E.fmt(yaw)), ("origin", E.fvec((x, y, z + 56))), ("target", tgt),
                  ("targetname", "weapon_upgrade"), ("zombie_weapon_upgrade", name)])
        mk = [("angles", "0 %s 0" % E.fmt(yaw))] + ([("model", model)] if model else []) + [
            ("origin", E.fvec((x - 2, y, z + 54))), ("targetname", tgt)]
        if not model:
            mk.append(("_bw_note", "set the 'model' key to the gun's world model"))
        W.struct(mk)
        placed.append((name, "weapon_upgrade struct + model " + (model or "(MISSING)"), cost))
    return W.text(), placed


def export(map_name="zm_battlefront_outbreak", box=None, out=None, scan_gdt=True, data=None, root=None, say=print):
    if out:
        os.environ["BW_BO3_EXPORT_OUT"] = out
    theme, tag = MAP_THEME.get(map_name, ("sw", map_name.replace("zm_", "")))
    box = box or theme
    data = data or load_weapons()
    known, rows = known_bo3(root, scan_gdt)
    wm = refresh_map(data, known)
    d = T.out_dir("weapons")
    guns = [g for g in data.get("guns", []) if on_map(g, tag)]
    in_box, walls, dup = {}, {}, []
    for g in guns:
        b3 = wm["guns"].get(g["key"], {}).get("bo3")
        if not b3:
            continue
        if box_weight(g, box) > 0:
            if b3 in in_box:
                dup.append("%s (%s) -> %s already in the box as %s" % (g["key"], g.get("our_name"), b3, in_box[b3]["our_name"]))
            else:
                in_box[b3] = {"our_name": g.get("our_name", ""), "key": g["key"], "weight": box_weight(g, box)}
        if is_wall(g) and b3 not in walls:
            walls[b3] = {"our_name": g.get("our_name", ""), "key": g["key"], "cost": g.get("wall_cost") or 0}
    by_b3 = {}
    for g in guns:
        b3 = wm["guns"].get(g["key"], {}).get("bo3")
        if b3:
            by_b3.setdefault(b3, g)
    header = list(HEADER)
    if rows:
        first = next(iter(rows.values()))
        header = [h for h in first.keys() if h is not None] or header
    out_rows, seen = [], set()
    for name, r in rows.items():            # the owner's table, his order, his values
        r = {h: (r.get(h) or "") for h in header}
        if name in by_b3:
            r["in_box"] = "TRUE" if name in in_box else "FALSE"
            if name in walls and walls[name]["cost"]:
                r["cost"] = str(walls[name]["cost"])
        out_rows.append(r)
        seen.add(name)
    for name, g in by_b3.items():           # ours the table does not have yet
        if name in seen:
            continue
        ww = g.get("group") == "ww" or g.get("bo3_class") == "ww"
        cls = CLASS_FIX.get(g.get("bo3_class") or "", g.get("bo3_class") or "")
        if cls not in BO3_CLASSES:
            cls = "special" if ww else _class_from_name(name)
        up = name + "_upgraded"
        r = {h: "" for h in header}
        r.update({"weapon_name": name, "upgrade_name": up if up in known else "",
                  "cost": str(g.get("wall_cost") or (10000 if ww else 1000)), "weaponVO": VO_OF.get(cls, "rifle"),
                  "in_box": "TRUE" if name in in_box else "FALSE", "upgrade_in_box": "FALSE",
                  "is_limited": "TRUE" if ww else "FALSE", "limit": "1" if ww else "", "obsolete2_false": "FALSE",
                  "wallbuy_autospawn": "TRUE" if name in walls else "FALSE", "class": cls or "rifle",
                  "is_aat_exempt": "TRUE" if ww else "", "is_wonder_weapon": "TRUE" if ww else ""})
        out_rows.append(r)
    table = "%s_weapons.csv" % map_name
    T.write_text(os.path.join(d, "gamedata", "weapons", "zm", table), table_csv(header, out_rows))
    try:
        import export_to_bo3 as E
        models = E.gun_models()
    except Exception:
        models = {}
    prefab, placed = wallbuy_prefab(sorted((n, w["cost"]) for n, w in walls.items()), models)
    T.write_text(os.path.join(d, "map_source", "_prefabs", "blackwing", "bw_wallbuys.map"), prefab)
    T.write_text(os.path.join(d, "box_list.txt"), "\n".join(
        ["# BO3 Mystery Box list for %s (box theme %s): BO3 weapon <tab> our name <tab> weight" % (map_name, box)]
        + ["%s\t%s\t%s" % (n, v["our_name"], v["weight"]) for n, v in sorted(in_box.items())]) + "\n")
    T.write_text(os.path.join(d, "wall_list.txt"), "\n".join(
        ["# BO3 wall-buys: BO3 weapon <tab> cost <tab> how it is placed in bw_wallbuys.map"]
        + ["%s\t%s\t%s" % (n, c, how) for n, how, c in placed]) + "\n")
    un = [u for u in wm["unmapped"] if any(g["key"] == u["key"] for g in guns)]
    T.write_text(os.path.join(d, "unmapped.txt"), "\n".join(
        ["# Weapon Maker guns with no BO3 weapon (set data\\bo3_export\\weapon_map.json overrides: key -> BO3 name)"]
        + ["%s\t%s\twanted %s\t%s%s" % (u["key"], u["our_name"], u["wanted"] or "-", u["why"],
                                         ("\tnear BO3 weapon: " + u["suggest"]) if u.get("suggest") else "") for u in un]
        + ["", "# same BO3 weapon twice in the box (kept the first)"] + dup) + "\n")
    T.write_text(os.path.join(d, "zone_lines.txt"), "stringtable,gamedata/weapons/zm/%s\n" % table)
    T.write_text(os.path.join(d, "README.txt"), T.readme("Blackwing weapons for Black Ops III (%s)" % map_name, [
        "The Weapon Maker's saved guns (data\\weapons_map.json) as a BO3 level weapon table + wall-buys. Nothing was",
        "copied into the BO3 project by the tool. Unsaved Weapon Maker edits are not in it: Save & Build first.",
        "",
        "1. gamedata\\weapons\\zm\\%s -> the mod's gamedata\\weapons\\zm\\ (the owner's own table is the base:" % table,
        "   his rows are kept, in_box = our box list, cost = our wall cost; our guns he lacks are added at the end).",
        "2. zone_lines.txt -> zone_source\\<map>.zone (skip if the map already lists this table).",
        "3. The map's GSC reads the table as usual (zm_weapons::load_weapon_spec_from_table / the map's _weapons.csv).",
        "4. Wall-buys: Radiant > File > Import Prefab > map_source\\_prefabs\\blackwing\\bw_wallbuys.map; move each wall-buy",
        "   to its wall (they come in a row, 96 units apart, facing -y). Stock guns use the stock spawnable_weapon_ prefab,",
        "   the rest the weapon_upgrade struct pair (model from the owner's wall_weapons sheets).",
        "",
        "Box (%s theme): %d weapons; wall-buys: %d; unmapped guns on this map: %d (unmapped.txt);" % (box, len(in_box), len(walls), len(un)),
        "rows in the table: %d (owner rows %d, added %d)." % (len(out_rows), len(seen), len(out_rows) - len(seen)),
        "BO7 -> BO3 names: data\\bo3_export\\weapon_map.json (%d mapped, %d unmapped overall)." % (
            wm["counts"]["mapped"], wm["counts"]["unmapped"]),
    ]))
    say("BO3 weapon export -> %s (box %d, wall %d, unmapped %d)" % (d, len(in_box), len(walls), len(un)))
    return {"out": d, "table": table, "rows": len(out_rows), "box": sorted(in_box), "walls": [p[0] for p in placed],
            "unmapped": [u["key"] for u in un], "duplicates": dup, "map_counts": wm["counts"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--map", default="zm_battlefront_outbreak", help="BO3 map name (the table is <map>_weapons.csv)")
    ap.add_argument("--box", choices=("sw", "hv", "both"), help="box theme (default from the map)")
    ap.add_argument("--out", help="export root (default D:\\zm_bo7_staging\\bo3_export)")
    ap.add_argument("--no-gdt-scan", action="store_true", help="do not read the owner's GDTs for weapon names (faster)")
    ap.add_argument("--map-only", action="store_true", help="only refresh data\\bo3_export\\weapon_map.json")
    a = ap.parse_args(argv)
    if a.map_only:
        m = refresh_map(scan_gdt=not a.no_gdt_scan)
        print("RESULT " + json.dumps(m["counts"]))
        return 0
    r = export(a.map, a.box, a.out, not a.no_gdt_scan)
    print("RESULT " + json.dumps({k: v for k, v in r.items() if k not in ("box", "walls")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
