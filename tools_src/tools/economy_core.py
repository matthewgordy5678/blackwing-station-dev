r"""Blackwing Economy Maker engine - POINTS + SALVAGE (12-01, claude-box-maker). Window: tools\economy_maker.pyw.

ONE economy for every tool: data\economy.json. The Gun Tool (Armory / rarity costs) and the Workbench Maker read the
salvage settings from here; the Economy Maker is the single owner of STARTING POINTS (the Round Maker's start_points is
only read as the first default; see data\rounds\economy_owner_note.json).

    {"version": 1, "values": {key: number}, "maps": {map id: {key: number}}}     (map ids = box_maker_core.MAPS)

In game (zm_blackwing_weapons.gsc bw_gt_*, rows EC|match|scope|key|value): what runs is marked wired=True in FIELDS.
BO7 gives its own Essence for hits / kills / rounds; ours are BONUSES on top (no proven call to change BO7's own).
Salvage: our own counter per player (iprintln + dvars bw_salvage / bw_salvage_rare), or salv_essence 1 = paid in
Essence instead (BO7's own Salvage currency id is not proven, see UNVERIFIED).

    py -3.12 economy_core.py preview        points + salvage by round 5 / 10 / 20 against the prices
    py -3.12 economy_core.py rows           the GSC rows
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import box_maker_core as B  # noqa: E402

ECON_JSON = os.path.join(B.WORKBENCH, "data", "economy.json")
ROUNDS_JSON = os.path.join(B.WORKBENCH, "data", "rounds", "rounds.json")

# (key, label, section, default, min, max, wired in BO7)
FIELDS = [
    ("start_points", "Starting points (-1 = leave BO7's)", "Points", 500, -1, 100000, True),
    ("kill_points", "Bonus points per kill (on top of BO7's)", "Points", 0, 0, 1000, True),
    ("head_points", "Extra bonus for a headshot kill", "Points", 0, 0, 1000, True),
    ("melee_points", "Extra bonus for a melee / knife kill", "Points", 0, 0, 1000, True),
    ("round_points", "Bonus points each new round", "Points", 0, 0, 10000, True),
    ("points_share", "Team sharing of the bonus points (1 = everyone gets it)", "Points", 0, 0, 1, True),
    ("hit_points", "Points per hit (BO7's own; for the preview / BO3 only)", "Points", 10, 0, 100, False),
    ("door_points", "Points for opening a door (BO3 only)", "Points", 0, 0, 5000, False),
    ("repair_points", "Points per barricade repair (BO3 only)", "Points", 10, 0, 100, False),
    ("double_secs", "Double points length, seconds (BO3 only)", "Points", 30, 5, 120, False),
    ("base_kill_points", "BO7's own Essence per kill (preview only)", "Points", 90, 0, 500, False),
    ("salv_chance", "Salvage drop chance per kill, per 1000", "Salvage", 80, 0, 1000, True),
    ("salv_min", "Salvage per drop: least", "Salvage", 5, 0, 500, True),
    ("salv_max", "Salvage per drop: most", "Salvage", 15, 0, 500, True),
    ("rare_chance", "Rare salvage chance per kill, per 1000", "Salvage", 5, 0, 1000, True),
    ("rare_amount", "Rare salvage per rare drop", "Salvage", 1, 0, 50, True),
    ("elite_hp", "Elite = a zombie with at least this max health", "Salvage", 3000, 0, 1000000, True),
    ("elite_salv", "Salvage from an elite", "Salvage", 50, 0, 2000, True),
    ("elite_rare", "Rare salvage from an elite", "Salvage", 0, 0, 50, True),
    ("boss_hp", "Boss = a zombie with at least this max health", "Salvage", 20000, 0, 10000000, True),
    ("boss_salv", "Salvage from a boss", "Salvage", 150, 0, 5000, True),
    ("boss_rare", "Rare salvage from a boss", "Salvage", 2, 0, 50, True),
    ("salv_round", "Salvage each new round", "Salvage", 25, 0, 5000, True),
    ("salv_start", "Starting salvage", "Salvage", 0, 0, 10000, True),
    ("salv_cap", "Most salvage you can carry", "Salvage", 2000, 10, 100000, True),
    ("rare_cap", "Most rare salvage you can carry", "Salvage", 20, 1, 1000, True),
    ("salv_share", "Team sharing of salvage (1 = everyone gets each drop)", "Salvage", 0, 0, 1, True),
    ("salv_essence", "Salvage is paid as Essence instead (1 = no own counter)", "Salvage", 0, 0, 1, True),
    ("salv_essence_rate", "Essence per 1 salvage when salv_essence is 1", "Salvage", 10, 1, 1000, True),
    ("crate_salv", "Salvage per crate / chest (BO3 only; no BO7 crate call proven)", "Salvage", 0, 0, 1000, False),
]
FIELD = {f[0]: f for f in FIELDS}
UNVERIFIED = ["BO7's own Salvage currency (currency::add_currency_amount(#\"salvage\") is not proven; ours is a counter)",
              "changing BO7's own Essence per hit / kill / door / repair (only bonuses on top are proven)",
              "double points length, salvage crates/chests (no proven call)"]


def defaults():
    v = {f[0]: f[3] for f in FIELDS}
    r = B.load_json(ROUNDS_JSON, {}) or {}
    sp = (r.get("all") or {}).get("start_points")
    if isinstance(sp, (int, float)):
        v["start_points"] = int(sp)
    return {"version": 1, "values": v, "maps": {}}


def normalize(d):
    out = defaults()
    d = d or {}
    for k, val in (d.get("values") or {}).items():
        if k in FIELD:
            out["values"][k] = clamp(k, val)
    for mid, ov in (d.get("maps") or {}).items():
        mid = B.clean_id(mid)
        if mid in B.MAP_TITLE and mid != "all" and isinstance(ov, dict):
            o = {k: clamp(k, v) for k, v in ov.items() if k in FIELD}
            if o:
                out["maps"][mid] = o
    return out


def clamp(k, v):
    f = FIELD[k]
    try:
        v = int(round(float(v)))
    except (TypeError, ValueError):
        v = f[3]
    return max(f[4], min(f[5], v))


def load(path=None):
    d = B.load_json(path or ECON_JSON, None)
    return normalize(d) if d is not None else defaults()


def value(econ, k, mid=None):
    if mid and k in (econ.get("maps") or {}).get(mid, {}):
        return econ["maps"][mid][k]
    return econ["values"].get(k, FIELD[k][3])


def rows(econ):
    """EC|match|scope|key|value - every wired value for all maps, then the map overrides"""
    econ = normalize(econ)
    out = ["EC|all|all|%s|%d" % (k, econ["values"][k]) for k, *_r in FIELDS if FIELD[k][6]]
    for mid in B.MAP_IDS:
        for k, v in sorted((econ["maps"].get(mid) or {}).items()):
            if FIELD[k][6]:
                out.append("EC|%s|%s|%s|%d" % ("/".join(B.MAP_MATCH[mid]), B.MAP_SCOPE[mid], k, v))
    return out


def check(econ):
    econ = normalize(econ)
    out = []
    for mid in [None] + list(econ["maps"]):
        t = "All maps" if mid is None else B.MAP_TITLE[mid]
        if value(econ, "salv_min", mid) > value(econ, "salv_max", mid):
            out.append(("ERROR", mid or "all", "%s: salvage per drop least > most" % t))
        if value(econ, "salv_start", mid) > value(econ, "salv_cap", mid):
            out.append(("WARN", mid or "all", "%s: starting salvage is above the carry cap" % t))
        if value(econ, "elite_hp", mid) and value(econ, "boss_hp", mid) and value(econ, "elite_hp", mid) >= value(econ, "boss_hp", mid):
            out.append(("WARN", mid or "all", "%s: elite health >= boss health (every elite counts as a boss)" % t))
    for k, v in econ["values"].items():
        if not FIELD[k][6] and v != FIELD[k][3]:
            out.append(("NOTE", "all", "%s: BO3 / preview only - BO7 does not use it (no proven call)" % FIELD[k][1]))
    return out


# ------------------------------------------------------------------------------------------------ preview
def zombies_in_round(r, players=1):
    """BO3-style count (the Round Maker's 'bo3' mode: 24 base + 6 a player, early rounds scaled)"""
    rd = B.load_json(ROUNDS_JSON, {}) or {}
    c = (rd.get("all") or {}).get("count") or {}
    base, per = int(c.get("base", 24)), int(c.get("per_player", 6))
    early = c.get("early_pct") or [25, 30, 50, 70, 90]
    n = base + per * max(0, players - 1)
    if r <= len(early):
        return max(1, int(n * early[r - 1] / 100.0))
    return int(n * max(1.0, r * 0.15))


def preview(econ, mid=None, players=1, rounds=(5, 10, 20)):
    """{round: {"points", "salvage", "rare", "kills"}} totals by the end of that round (one player's share)"""
    econ = normalize(econ)
    v = lambda k: value(econ, k, mid)  # noqa: E731
    pts = v("start_points") if v("start_points") >= 0 else 500
    sal, rare, kills = v("salv_start"), 0.0, 0
    out = {}
    for r in range(1, max(rounds) + 1):
        z = zombies_in_round(r, players) / float(players)
        kills += z
        pts += z * (v("base_kill_points") + v("kill_points") + 0.3 * v("head_points")) + (v("round_points") if r > 1 else 0)
        sal += z * v("salv_chance") / 1000.0 * (v("salv_min") + v("salv_max")) / 2.0 + (v("salv_round") if r > 1 else 0)
        rare += z * v("rare_chance") / 1000.0 * v("rare_amount")
        if r >= 10 and r % 5 == 0:     # about one elite every 5 rounds from round 10
            sal += v("elite_salv")
            rare += v("elite_rare")
        sal = min(sal, v("salv_cap"))
        rare = min(rare, v("rare_cap"))
        if r in rounds:
            out[r] = {"points": int(pts), "salvage": int(sal), "rare": round(rare, 1), "kills": int(kills)}
    return out


def prices(mid=None):
    """[(what, essence, salvage, rare)] from the Gun Tool, Workbench, perks, box and door data"""
    out = []
    try:
        import gun_tool_core as G
        gt = G.load()
        for i, t in enumerate(gt["rarity"]["tiers"]):
            if i:
                out.append(("Rarity -> %s (Armory)" % t["name"], 0, t["salvage"], t["rare"]))
        for i, c in enumerate(gt["pap"]["default"]["cost"][:gt["pap"]["default"]["levels"]]):
            out.append(("Pack-a-Punch level %d" % (i + 1), c, 0, 0))
        for a in (gt.get("armor_wall") or {}).get(mid or "all", [])[:1]:
            out.append(("Armor wall", a.get("price", 0), 0, 0))
    except Exception:  # noqa: BLE001
        pass
    try:
        import workbench_core as WK
        for r in WK.load()["recipes"]:
            out.append(("Craft: " + r["name"], r.get("points", 0), r.get("salvage", 0), r.get("rare", 0)))
    except Exception:  # noqa: BLE001
        pass
    out.append(("Mystery Box spin", 950, 0, 0))
    perks = B.load_json(os.path.join(B.WORKBENCH, "data", "perks", "perks.json"), {}) or {}
    pl = perks.get("perks", []) if isinstance(perks, dict) else perks
    costs = sorted(int(p.get("cost", 0)) for p in pl if isinstance(p, dict) and p.get("cost"))
    if costs:
        out.append(("Perk (cheapest)", costs[0], 0, 0))
        out.append(("Perk (middle)", costs[len(costs) // 2], 0, 0))
        out.append(("Perk (dearest)", costs[-1], 0, 0))
    sr = B.load_json(os.path.join(B.WORKBENCH, "data", "maps", "startroom_bo3_mustafar.json"), {}) or {}
    dp = sr.get("door_prices")
    vals = []
    if isinstance(dp, dict):
        vals = [int(x) for x in dp.values() if isinstance(x, (int, float))] or \
            [int(x.get("price", 0)) for x in (dp.get("list") or []) if isinstance(x, dict)]
    if vals:
        out.append(("Door (Mustafar, cheapest)", min(vals), 0, 0))
        out.append(("Door (Mustafar, dearest)", max(vals), 0, 0))
    return out


def preview_text(econ, mid=None, players=1):
    pv = preview(econ, mid, players)
    lines = ["Economy preview (%s, %d player%s; one player's share; estimates):" % (
        B.MAP_TITLE.get(mid, "All maps") if mid else "All maps", players, "" if players == 1 else "s")]
    for r, x in pv.items():
        lines.append("  by round %2d: ~%d kills, %s Essence earned, %d Salvage, %.1f Rare" % (r, x["kills"], "{:,}".format(x["points"]), x["salvage"], x["rare"]))
    lines.append("Prices (what you could afford by round 5 / 10 / 20):")
    for what, e, s, rr in prices(mid):
        ok = []
        for r, x in pv.items():
            ok.append("yes" if x["points"] >= e and x["salvage"] >= s and x["rare"] >= rr else " - ")
        cost = ", ".join(p for p in (("%s Essence" % "{:,}".format(e)) if e else "", ("%d Salvage" % s) if s else "",
                                       ("%d Rare" % rr) if rr else "") if p) or "free"
        lines.append("  %-38s %-28s %s" % (what[:38], cost, " / ".join(ok)))
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------------ BO3
def bo3_export(econ, out):
    """BO3 has no salvage: a custom currency script (T7 GSC) + HUD counter notes, or salvage mapped to points"""
    econ = normalize(econ)
    v = econ["values"]
    os.makedirs(out, exist_ok=True)
    as_points = v["salv_essence"] == 1
    gsc = """// Blackwing Economy (Economy Maker, Target BO3) - offline, not linked or tested in BO3.
// zm_blackwing_economy.gsc: bonus points + %s. Add to the map's zone + call bw_econ_init() from the map's main().
#using scripts\\codescripts\\struct;
#using scripts\\shared\\callbacks_shared;
#using scripts\\zm\\_zm_score;
#using scripts\\zm\\_zm_spawner;
#namespace bw_econ;

function bw_econ_init()
{
    level.bw_econ = [];
%s
    zm_spawner::register_zombie_death_event_callback(&bw_econ_on_death);
    callback::on_spawned(&bw_econ_on_spawn);
}

function bw_econ_on_spawn()
{
    if (level.bw_econ["start_points"] >= 0) { self.score = level.bw_econ["start_points"]; }
    self.bw_salv = level.bw_econ["salv_start"];
}

function bw_econ_on_death(attacker)
{
    if (!isplayer(attacker)) { return; }
    attacker zm_score::add_to_player_score(level.bw_econ["kill_points"]);
    if (randomint(1000) < level.bw_econ["salv_chance"])
    {
        n = level.bw_econ["salv_min"] + randomint(level.bw_econ["salv_max"] - level.bw_econ["salv_min"] + 1);
%s
    }
}
""" % ("salvage paid as points" if as_points else "a salvage counter (attacker.bw_salv; show it with a LUI text widget bound to a clientfield)",
       "\n".join('    level.bw_econ["%s"] = %d;' % (k, v[k]) for k, *_r in FIELDS),
       '        attacker zm_score::add_to_player_score(n * level.bw_econ["salv_essence_rate"]);' if as_points else
       '        attacker.bw_salv = min(attacker.bw_salv + n, level.bw_econ["salv_cap"]);\n        attacker iprintln("+" + n + " Salvage (" + attacker.bw_salv + ")");')
    p = os.path.join(out, "zm_blackwing_economy.gsc")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(gsc)
    with open(os.path.join(out, "economy.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(econ, fh, indent=1)
    return [p]


if __name__ == "__main__":
    e = load()
    if len(sys.argv) > 1 and sys.argv[1] == "rows":
        print("\n".join(rows(e)))
    else:
        print(preview_text(e))
