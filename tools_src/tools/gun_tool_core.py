r"""Blackwing Gun Tool engine: WALL GUNS, PACK-A-PUNCH, RARITY, ARMORY (12-01, claude-box-maker) + the one Save & Build
that the Gun Tool (tools\weapon_maker.pyw tabs), the Workbench Maker and the Economy Maker share.

data\gun_tool.json:
  rarity:     tiers [5 x {name, color, dmg_pct, salvage, rare}] (0 Common .. 4 Legendary), box_odds {map id: [5 per 1000]},
              guns {gun key: {max_tier}}
  pap:        default {levels 1..3, cost [3], dmg_pct [3], ammo_mod [3]}, guns {gun key: {levels, cost, dmg_pct, name, ammo_mod}}
  wall:       {map id: [{gun, price, pos [x,y,z], yaw, glow}]}       WORLD coordinates (BO7 map), rows WB
  armory:     {map id: [{pos, yaw, max_tier, glow}]}                 rows AR (rarity up for salvage, data\economy.json)
  armor_wall: {map id: [{pos, yaw, price, plates, glow}]}            rows AW
  Mustafar start room wall buys (layout frame) stay in data\maps\startroom_bo3_mustafar.json wall_buys.list: the Wall tab
  edits them there (map_import builds them into the start-room pack: rebuild that pack after a save).
In game: zm_blackwing_weapons.gsc bw_gt_* (template tools\bo3_weapons_to_bo7_template.gsc). Game-side limits: see LIMITS.

Shared build: build(parts, install) -> box_maker_core.stage_build / install with the unsaved data of every tool.
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import box_maker_core as B  # noqa: E402
import economy_core as E  # noqa: E402
import workbench_core as WK  # noqa: E402

GT_JSON = os.path.join(B.WORKBENCH, "data", "gun_tool.json")
STARTROOM_JSON = os.path.join(B.WORKBENCH, "data", "maps", "startroom_bo3_mustafar.json")
GLOWS = ("yellow", "green", "none")
TIER_COLORS = ["#FFFFFF", "#4ADE80", "#38BDF8", "#B36BFF", "#FF9A3D"]
LIMITS = [
    "PaP cost / levels: BO7's own Pack-a-Punch machine keeps its own prices; ours are published as level.bw_pap_costs + dvar "
    "bw_pap_costs for the map packs' PaP code (map_import gp_ip_pap, owner claude-perk-machines) to read - not wired there yet",
    "PaP ammo mod and PaP name per level: data only (ammo mods live in zm_blackwing_fieldup.gsc; no call across files)",
    "rarity 'mag size' boost: no proven call raises a clip size; rarity extra = damage % on top of BO7's own rarity bonus",
    "BO7's native Arsenal machine is not called (no proven call); our Armory is a use spot with the proven rarity set",
]


def default_gt():
    return {"version": 1,
            "rarity": {"tiers": [{"name": "Common", "color": TIER_COLORS[0], "dmg_pct": 0, "salvage": 0, "rare": 0},
                                 {"name": "Uncommon", "color": TIER_COLORS[1], "dmg_pct": 0, "salvage": 250, "rare": 0},
                                 {"name": "Rare", "color": TIER_COLORS[2], "dmg_pct": 0, "salvage": 500, "rare": 0},
                                 {"name": "Epic", "color": TIER_COLORS[3], "dmg_pct": 0, "salvage": 1000, "rare": 1},
                                 {"name": "Legendary", "color": TIER_COLORS[4], "dmg_pct": 0, "salvage": 1500, "rare": 2}],
                       "box_odds": {}, "guns": {}},
            "pap": {"default": {"levels": 3, "cost": [5000, 15000, 30000], "dmg_pct": [0, 0, 0], "ammo_mod": ["", "", ""]}, "guns": {}},
            "wall": {}, "armory": {}, "armor_wall": {}}


def _int(v, d=0, lo=None, hi=None):
    try:
        v = int(round(float(v)))
    except (TypeError, ValueError):
        v = d
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def _pos(p):
    try:
        p = [float(x) for x in p][:3]
    except (TypeError, ValueError):
        return None
    return p if len(p) == 3 else None


def _three(lst, d, lo, hi):
    lst = list(lst or [])
    return [_int(lst[i] if i < len(lst) else d[i], d[i], lo, hi) for i in range(3)]


def normalize(d):
    out = default_gt()
    d = d or {}
    r = d.get("rarity") or {}
    for i, t in enumerate((r.get("tiers") or [])[:5]):
        o = out["rarity"]["tiers"][i]
        o.update({"name": str(t.get("name") or o["name"]).replace("|", "/")[:24], "color": str(t.get("color") or o["color"])[:7],
                  "dmg_pct": _int(t.get("dmg_pct"), 0, 0, 500), "salvage": _int(t.get("salvage"), o["salvage"], 0, 100000),
                  "rare": _int(t.get("rare"), o["rare"], 0, 1000)})
    for mid, odds in (r.get("box_odds") or {}).items():
        mid = B.clean_id(mid)
        if mid in B.MAP_TITLE and isinstance(odds, list) and len(odds) == 5:
            out["rarity"]["box_odds"][mid] = [_int(x, 0, 0, 1000) for x in odds]
    for k, g in (r.get("guns") or {}).items():
        out["rarity"]["guns"][B.clean_id(k) if not str(k).startswith("bo7:") else k] = {"max_tier": _int((g or {}).get("max_tier"), 4, 0, 4)}
    p = d.get("pap") or {}
    dd = p.get("default") or {}
    out["pap"]["default"] = {"levels": _int(dd.get("levels"), 3, 1, 3), "cost": _three(dd.get("cost"), [5000, 15000, 30000], 0, 1000000),
                             "dmg_pct": _three(dd.get("dmg_pct"), [0, 0, 0], 0, 1000),
                             "ammo_mod": [str(x or "") for x in (list(dd.get("ammo_mod") or []) + ["", "", ""])[:3]]}
    for k, g in (p.get("guns") or {}).items():
        g = g or {}
        base = out["pap"]["default"]
        out["pap"]["guns"][B.clean_id(k)] = {"levels": _int(g.get("levels"), base["levels"], 1, 3),
                                            "cost": _three(g.get("cost"), base["cost"], 0, 1000000),
                                            "dmg_pct": _three(g.get("dmg_pct"), base["dmg_pct"], 0, 1000),
                                            "name": str(g.get("name") or "").replace("|", "/")[:40],
                                            "ammo_mod": [str(x or "") for x in (list(g.get("ammo_mod") or []) + ["", "", ""])[:3]]}
    for sec in ("wall", "armory", "armor_wall"):
        for mid, spots in (d.get(sec) or {}).items():
            mid = B.clean_id(mid)
            if mid not in B.MAP_TITLE:
                continue
            lst = []
            for s in spots or []:
                pos = _pos(s.get("pos"))
                if not pos:
                    continue
                o = {"pos": pos, "yaw": float(s.get("yaw", 0) or 0), "glow": s.get("glow") if s.get("glow") in GLOWS else "yellow"}
                if sec == "wall":
                    o.update({"gun": str(s.get("gun") or ""), "price": _int(s.get("price"), 1200, 0, 1000000)})
                elif sec == "armory":
                    o["max_tier"] = _int(s.get("max_tier"), 4, 1, 4)
                else:
                    o.update({"price": _int(s.get("price"), 2500, 0, 1000000), "plates": _int(s.get("plates"), 3, 1, 3)})
                lst.append(o)
            if lst:
                out[sec][mid] = lst
    return out


def load(path=None):
    d = B.load_json(path or GT_JSON, None)
    return normalize(d) if d is not None else default_gt()


def save_json(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def _m(mid):
    return "/".join(B.MAP_MATCH[mid]), B.MAP_SCOPE[mid]


def gt_rows(gt):
    gt = normalize(gt)
    out = []
    tiers = gt["rarity"]["tiers"]
    if any(t["dmg_pct"] for t in tiers) or gt["rarity"]["box_odds"] or gt["armory"]:
        for i, t in enumerate(tiers):
            out.append("RT|%d|%s|%d|%d|%d" % (i, t["name"], t["dmg_pct"], t["salvage"], t["rare"]))
    for mid in [m for m in B.MAP_IDS if m in gt["rarity"]["box_odds"]]:
        out.append("RO|%s|%s|%s" % (_m(mid) + (",".join(str(x) for x in gt["rarity"]["box_odds"][mid]),)))
    for k, g in sorted(gt["rarity"]["guns"].items()):
        if g["max_tier"] < 4:
            out.append("RG|%s|%d" % (k, g["max_tier"]))
    pd = gt["pap"]["default"]
    out.append("PD|%d|%s|%s" % (pd["levels"], ",".join(map(str, pd["cost"])), ",".join(map(str, pd["dmg_pct"]))))
    for k, g in sorted(gt["pap"]["guns"].items()):
        out.append("PG|%s|%d|%s|%s|%s" % (k, g["levels"], ",".join(map(str, g["cost"])), ",".join(map(str, g["dmg_pct"])), g["name"] or "-"))
    for mid in B.MAP_IDS:
        m, sc = _m(mid)
        for s in gt["wall"].get(mid, []):
            out.append("WB|%s|%s|%s|%d|%g|%g|%g|%g|%s" % (m, sc, s["gun"], s["price"], s["pos"][0], s["pos"][1], s["pos"][2], s["yaw"], s["glow"]))
        for s in gt["armory"].get(mid, []):
            out.append("AR|%s|%s|%g|%g|%g|%g|%d|%s" % (m, sc, s["pos"][0], s["pos"][1], s["pos"][2], s["yaw"], s["max_tier"], s["glow"]))
        for s in gt["armor_wall"].get(mid, []):
            out.append("AW|%s|%s|%g|%g|%g|%g|%d|%d|%s" % (m, sc, s["pos"][0], s["pos"][1], s["pos"][2], s["yaw"], s["price"], s["plates"], s["glow"]))
    # only the default PaP row and default tiers: nothing for the game to do -> no rows
    if out == ["PD|3|5000,15000,30000|0,0,0"]:
        return []
    return out


def all_rows(parts=None):
    """every bw_gt row: parts = {"gun_tool", "economy", "workbench"} (unsaved data) or None = the saved files.
    A tool whose data file does not exist adds no rows (so the game is unchanged until a tool saves)."""
    parts = parts or {}
    out = []
    gt = parts.get("gun_tool") if "gun_tool" in parts else B.load_json(GT_JSON, None)
    if gt is not None:
        out += gt_rows(gt)
    ec = parts.get("economy") if "economy" in parts else B.load_json(E.ECON_JSON, None)
    if ec is not None:
        out += E.rows(ec)
    wb = parts.get("workbench") if "workbench" in parts else B.load_json(WK.WB_JSON, None)
    if wb is not None:
        out += WK.rows(wb)
    return out


def check(gt, cat=None):
    gt = normalize(gt)
    cat = cat if cat is not None else B.catalog()
    out = []
    for mid, odds in gt["rarity"]["box_odds"].items():
        if sum(odds) != 1000:
            out.append(("ERROR", mid, "%s: box rarity odds add up to %d, not 1000" % (B.MAP_TITLE[mid], sum(odds))))
    for mid, spots in gt["wall"].items():
        for s in spots:
            g = cat.get(s["gun"])
            if g is None:
                out.append(("ERROR", mid, "%s: wall gun '%s' unknown" % (B.MAP_TITLE[mid], s["gun"])))
                continue
            if mid in B.NO_STAR_WARS and g["star_wars"]:
                out.append(("ERROR", mid, "%s: %s is a Star Wars gun (no Star Wars on Harvest)" % (B.MAP_TITLE[mid], g["name"])))
            if g["verified"] in ("unverified", "fallback"):
                out.append(("WARN", mid, "%s wall: %s - %s" % (B.MAP_TITLE[mid], g["name"], g["note"])))
            if B.MAP_SCOPE[mid] == "all":
                out.append(("WARN", mid, "All maps wall gun at %s: world positions differ per map" % s["pos"]))
    for sec in ("armory", "armor_wall"):
        for mid in gt[sec]:
            if B.MAP_SCOPE[mid] == "all":
                out.append(("WARN", mid, "All maps %s: world positions differ per map" % sec))
    for k in list(gt["pap"]["guns"]) + list(gt["rarity"]["guns"]):
        if k not in cat:
            out.append(("ERROR", "all", "unknown gun '%s' in the PaP / rarity overrides" % k))
    pd = gt["pap"]["default"]
    if pd["cost"] != sorted(pd["cost"]):
        out.append(("NOTE", "all", "Pack-a-Punch costs do not go up level by level"))
    out.append(("NOTE", "all", "PaP costs / levels reach the game as bw_pap_costs only (BO7's own machine keeps its prices)"))
    return out


# ------------------------------------------------------------------------------------------------ Mustafar start room
def startroom_walls():
    d = B.load_json(STARTROOM_JSON, {}) or {}
    return copy.deepcopy(((d.get("wall_buys") or {}).get("list")) or [])


def save_startroom_walls(lst):
    d = B.load_json(STARTROOM_JSON, None)
    if d is None:
        raise SystemExit("cannot read " + STARTROOM_JSON)
    d.setdefault("wall_buys", {})["list"] = lst
    save_json(d, STARTROOM_JSON)


# ------------------------------------------------------------------------------------------------ build (all tools)
def build(lists=None, gun_tool=None, economy=None, workbench=None, install=False, startroom=None, log=None, pool=True, st=None):
    """the one Save & Build: stage zm_blackwing_weapons.gsc with every tool's (unsaved) data, compile, pool check;
    install = BO7 closed -> backup, save each given data file, the GSC into the mod, gsc_bundle install.
    None for a part = that tool's saved file stays as it is."""
    parts = {}
    if gun_tool is not None:
        parts["gun_tool"] = normalize(gun_tool)
    if economy is not None:
        parts["economy"] = E.normalize(economy)
    if workbench is not None:
        parts["workbench"] = WK.normalize(workbench)
    extra_checks = []
    cat = B.catalog()
    if "gun_tool" in parts:
        extra_checks += check(parts["gun_tool"], cat)
    if "economy" in parts:
        extra_checks += E.check(parts["economy"])
    if "workbench" in parts:
        extra_checks += WK.check(parts["workbench"], cat)
    use_lists = lists if lists is not None else B.load_lists(default_if_missing=False) or {"maps": {}}
    r = B.stage_build(use_lists, st=st, log=log, pool=pool, gt_parts=parts, extra_checks=extra_checks)
    if install and r.get("ok"):
        files = {}
        if lists is not None:
            files[B.LISTS_JSON] = B.normalize(lists)
        if "gun_tool" in parts:
            files[GT_JSON] = parts["gun_tool"]
        if "economy" in parts:
            files[E.ECON_JSON] = parts["economy"]
        if "workbench" in parts:
            files[WK.WB_JSON] = parts["workbench"]
        if startroom is not None:
            d = B.load_json(STARTROOM_JSON, None)
            if d is not None:
                d.setdefault("wall_buys", {})["list"] = startroom
                files[STARTROOM_JSON] = d
        r = B.install(None, log=log, files=files)
        if startroom is not None and r.get("ok"):
            r["warnings"].append("Mustafar start-room wall buys saved: rebuild the Mustafar start-room pack (Map Maker / "
                                 "make_startroom) so the pack carries them")
    return r


# ------------------------------------------------------------------------------------------------ BO3
def bo3_export(gt, out, log=None):
    """BO3: wall buys per map (weapon_upgrade struct lines for Radiant), PaP settings + a rarity damage-tier script
    (BO3 has no rarity: tiers = damage % + the tier colour on the gun name hint)"""
    gt = normalize(gt)
    os.makedirs(out, exist_ok=True)
    names, _have = B.bo3_names()
    cat = B.catalog()
    files = []
    for mid, spots in gt["wall"].items():
        lines = ["// %s wall buys (Gun Tool, Target BO3; BO7 world positions - move them in Radiant). One weapon_upgrade "
                 "struct + the owner's chalk prefab each:" % B.MAP_TITLE[mid]]
        for s in spots:
            g = cat.get(s["gun"], {})
            n = names.get(s["gun"]) or (g.get("bo3_id") if g.get("kind") == "ours" else "") or "?"
            lines.append('{ "classname" "script_struct" "targetname" "weapon_upgrade" "zombie_weapon_upgrade" "%s" '
                         '"origin" "%g %g %g" "angles" "0 %g 0" "cost" "%d" }' % (n, s["pos"][0], s["pos"][1], s["pos"][2], s["yaw"], s["price"]))
        p = os.path.join(out, "wallbuys_%s.txt" % mid)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
        files.append(p)
    t = gt["rarity"]["tiers"]
    gsc = """// Blackwing rarity + PaP tiers (Gun Tool, Target BO3) - offline, not linked or tested in BO3. BO3 has no weapon
// rarity: each gun a player gets is given a tier (box odds), shown as the tier colour on the hint, and deals +dmg %%.
#using scripts\\zm\\_zm_spawner;
#namespace bw_rarity;

function bw_rarity_init()
{
    level.bw_tier_name = array(%s);
    level.bw_tier_dmg = array(%s);
    level.bw_tier_col = array(%s);
    level.bw_pap_cost = array(%s);
    zm_spawner::register_zombie_damage_callback(&bw_rarity_damage);
}

function bw_rarity_damage(mod, hit_location, hit_origin, player, amount, weapon, direction_vec, tagname, modelname, partname, dflags, inflictor, chargelevel)
{
    if (!isplayer(player) || !isdefined(player.bw_tier) || !isdefined(player.bw_tier[weapon.name])) { return false; }
    extra = int(amount * level.bw_tier_dmg[player.bw_tier[weapon.name]] / 100);
    if (extra > 0) { self dodamage(extra, hit_origin, player, player, hit_location, mod, 0, weapon); }
    return false;
}
""" % (", ".join('"%s"' % x["name"] for x in t), ", ".join(str(x["dmg_pct"]) for x in t),
       ", ".join('"%s"' % x["color"] for x in t), ", ".join(str(c) for c in gt["pap"]["default"]["cost"][:gt["pap"]["default"]["levels"]]))
    p = os.path.join(out, "zm_blackwing_rarity.gsc")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(gsc)
    files.append(p)
    with open(os.path.join(out, "gun_tool.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(gt, fh, indent=1)
    return files


if __name__ == "__main__":
    print("\n".join(all_rows()))
