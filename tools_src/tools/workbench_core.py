r"""Blackwing Workbench Maker engine (12-01, claude-box-maker). Window: tools\workbench_maker.pyw.

data\workbench.json: {"version": 1, "maps": {map id: [{"pos": [x, y, z], "yaw": 0, "glow": "yellow"|"green"|"none"}]},
                      "recipes": [{"id", "name", "kind", "give", "salvage", "rare", "points", "max_round"}]}
Costs use the ONE economy (data\economy.json via economy_core: salvage counter or Essence).
In game (zm_blackwing_weapons.gsc bw_gt_*): walk to a bench, tap [Use] = next recipe, hold [Use] = craft.
Kinds that run in BO7 (proven calls): armor (zm_armor::give_armor + full plates), plates (armor::external_setarmorplates
<give>), ammo (max ammo for the gun in hand), gun (give = our gun key or bo7:<stem>), points (give = amount).
Kinds ammomod / fieldup / equipment / other: the GSC sets dvar bw_gt_craft_<kind> = give for the scripts that own them
(zm_blackwing_fieldup.gsc does not read it yet: listed as NOT WIRED by check()).
Positions are WORLD coordinates of the BO7 map (in game: dvar bw_gt_now shows what runs; read your spot with the
Gun Tool's position helper / cg_drawViewpos).
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import box_maker_core as B  # noqa: E402

WB_JSON = os.path.join(B.WORKBENCH, "data", "workbench.json")
KINDS = {"armor": "Armor vest (full plates)", "plates": "Armor plates (give = count)", "ammo": "Max ammo, gun in hand",
         "gun": "A gun (give = our key or bo7:<stem>)", "points": "Essence (give = amount)",
         "ammomod": "Ammo mod (give = id) - NOT WIRED in BO7 yet", "fieldup": "Field upgrade (give = id) - NOT WIRED in BO7 yet",
         "equipment": "Equipment / grenade (give = BO7 stem) - NOT WIRED (stems unverified)"}
WIRED = ("armor", "plates", "ammo", "gun", "points")
GLOWS = ("yellow", "green", "none")


def _items(kind):
    d = B.load_json(os.path.join(B.WORKBENCH, "data", "perks", "items_%s.json" % kind), {}) or {}
    return [x for x in d.get("items", []) if isinstance(x, dict) and x.get("id")]


def default_recipes():
    r = [{"id": "armor_vest", "name": "Armor Vest", "kind": "armor", "give": "", "salvage": 500, "rare": 0, "points": 0, "max_round": 1},
         {"id": "armor_plates", "name": "Armor Plates (3)", "kind": "plates", "give": "3", "salvage": 250, "rare": 0, "points": 0, "max_round": 2},
         {"id": "max_ammo", "name": "Max Ammo (gun in hand)", "kind": "ammo", "give": "", "salvage": 300, "rare": 0, "points": 0, "max_round": 1}]
    for x in _items("ammo"):
        r.append({"id": "am_" + x["id"], "name": "Ammo mod: " + x["name"], "kind": "ammomod", "give": x["id"], "salvage": 500,
                  "rare": 0, "points": 0, "max_round": 1})
    for x in _items("field"):
        r.append({"id": "fu_" + x["id"], "name": "Field upgrade: " + x["name"], "kind": "fieldup", "give": x["id"], "salvage": 750,
                  "rare": 1, "points": 0, "max_round": 1})
    return r


def defaults():
    return {"version": 1, "maps": {}, "recipes": default_recipes()}


def clean_spot(s):
    try:
        pos = [float(v) for v in (s.get("pos") or [])][:3]
    except (TypeError, ValueError):
        pos = []
    if len(pos) != 3:
        return None
    g = s.get("glow", "yellow")
    return {"pos": pos, "yaw": float(s.get("yaw", 0) or 0), "glow": g if g in GLOWS else "yellow"}


def normalize(d):
    d = d or {}
    out = {"version": 1, "maps": {}, "recipes": []}
    for mid, spots in (d.get("maps") or {}).items():
        mid = B.clean_id(mid)
        if mid in B.MAP_TITLE:
            sp = [x for x in (clean_spot(s) for s in spots or []) if x]
            if sp:
                out["maps"][mid] = sp
    seen = set()
    for r in d.get("recipes") if d.get("recipes") is not None else default_recipes():
        rid = B.clean_id(r.get("id") or r.get("name"))
        if not rid or rid in seen:
            continue
        seen.add(rid)
        out["recipes"].append({"id": rid, "name": str(r.get("name") or rid).replace("|", "/")[:60],
                               "kind": r.get("kind") if r.get("kind") in KINDS else "ammo",
                               "give": re.sub(r"[^A-Za-z0-9_:]", "", str(r.get("give", ""))),
                               "salvage": max(0, int(r.get("salvage", 0) or 0)), "rare": max(0, int(r.get("rare", 0) or 0)),
                               "points": max(0, int(r.get("points", 0) or 0)), "max_round": max(0, int(r.get("max_round", 0) or 0))})
    return out


def load(path=None):
    d = B.load_json(path or WB_JSON, None)
    return normalize(d) if d is not None else defaults()


def rows(wb):
    wb = normalize(wb)
    out = []
    for mid in B.MAP_IDS:
        for s in wb["maps"].get(mid, []):
            out.append("WS|%s|%s|%g|%g|%g|%g|%s" % ("/".join(B.MAP_MATCH[mid]), B.MAP_SCOPE[mid], s["pos"][0], s["pos"][1], s["pos"][2],
                                                   s["yaw"], s["glow"]))
    if not out:
        return []          # no bench anywhere: no recipe rows either
    for r in wb["recipes"]:
        out.append("WR|%s|%s|%s|%s|%d|%d|%d|%d" % (r["id"], r["name"], r["kind"], r["give"] or "-", r["salvage"], r["rare"],
                                                  r["points"], r["max_round"]))
    return out


def check(wb, cat=None):
    wb = normalize(wb)
    out = []
    if not wb["maps"]:
        out.append(("NOTE", "all", "no workbench placed: nothing runs in game"))
    for r in wb["recipes"]:
        if r["kind"] not in WIRED:
            out.append(("WARN", "all", "%s: kind '%s' is not wired in BO7 yet (sets dvar bw_gt_craft_%s only)" % (r["name"], r["kind"], r["kind"])))
        if r["kind"] == "gun":
            cat = cat if cat is not None else B.catalog()
            if r["give"] not in cat:
                out.append(("ERROR", "all", "%s: unknown gun '%s'" % (r["name"], r["give"])))
        if r["kind"] in ("plates", "points") and not r["give"].isdigit():
            out.append(("ERROR", "all", "%s: give must be a number" % r["name"]))
        if not (r["salvage"] or r["rare"] or r["points"]):
            out.append(("WARN", "all", "%s is free" % r["name"]))
    return out


def bo3_export(wb, out):
    """BO3: a crafting-table prefab note + T7 script (trigger_use per bench, recipes as a cycle like the BO7 one)"""
    wb = normalize(wb)
    os.makedirs(out, exist_ok=True)
    rec = "\n".join('    bw_wb_add("%s", "%s", "%s", "%s", %d);' % (r["id"], r["name"], r["kind"], r["give"], r["salvage"] * 10 + r["points"])
                    for r in wb["recipes"])
    gsc = """// Blackwing Workbench (Workbench Maker, Target BO3) - offline, not linked or tested in BO3.
// Place a script_struct "bw_workbench" (or the prefab workbench_bw.map: the owner's crafting table model + a
// trigger_use targetname "bw_workbench") per bench; call bw_wb_init() from the map's main().
// BO3 has no salvage: the cost here is points (salvage x 10 + points), as the Economy Maker's 'paid as Essence' mode.
#using scripts\\codescripts\\struct;
#using scripts\\shared\\util_shared;
#using scripts\\zm\\_zm_score;
#using scripts\\zm\\_zm_weapons;
#namespace bw_wb;

function bw_wb_init()
{
    level.bw_wb_r = [];
%s
    foreach (t in getentarray("bw_workbench", "targetname")) { t thread bw_wb_think(); }
}

function bw_wb_add(id, name, kind, give, cost)
{
    s = spawnstruct(); s.id = id; s.name = name; s.kind = kind; s.give = give; s.cost = cost;
    level.bw_wb_r[level.bw_wb_r.size] = s;
}

function bw_wb_think()
{
    self.pick = 0;
    for (;;)
    {
        r = level.bw_wb_r[self.pick];
        self sethintstring("Hold ^3&&1^7 to craft " + r.name + " [Cost: " + r.cost + "]");
        self waittill("trigger", player);
        if (player.score < r.cost) { self.pick = (self.pick + 1) %% level.bw_wb_r.size; continue; }
        player zm_score::minus_to_player_score(r.cost);
        if (r.kind == "ammo") { player givemaxammo(player getcurrentweapon()); }
        else if (r.kind == "gun") { player zm_weapons::weapon_give(getweapon(r.give)); }
        else if (r.kind == "points") { player zm_score::add_to_player_score(int(r.give)); }
        else { player notify("bw_craft_" + r.kind, r.give); }
    }
}
""" % rec
    p = os.path.join(out, "zm_blackwing_workbench.gsc")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(gsc)
    prefab = ["// workbench_bw.map spots (BO7 world coordinates; move them in Radiant for the BO3 map)"]
    for mid, spots in wb["maps"].items():
        for s in spots:
            prefab.append("%s: origin %g %g %g angles 0 %g 0" % (mid, s["pos"][0], s["pos"][1], s["pos"][2], s["yaw"]))
    with open(os.path.join(out, "workbench_spots.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(prefab) + "\n")
    with open(os.path.join(out, "workbench.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(wb, fh, indent=1)
    return [p]


if __name__ == "__main__":
    print("\n".join(rows(load())))
