r"""relic_bo3_export.py - the Relic Maker's BO3 target (Target: BO3), 12-01. Run with py -3.12.

The owner's relics COME FROM HIS BO3 MAP: the 39 Cursed Holocrons (Relic Maker owner "holocrons") are his own BO3
relics, already applied by his scripts\zm\outbreak_cursed.gsc (dvar outbreak_relic_<id> 1, points Grim 1 / Sinister 2 /
Wicked 3, tier rewards). They are NOT generated again: the export lists them with the dvar his map reads.
What IS generated: the Relic Maker's own relics (owner "relic_maker", plus the 3 F7 "modes" relics) as a T7 GSC in the
same style as outbreak_cursed.gsc: dvar bw_rm_<id> 1 = equipped (BO7 uses the same dvar names), one damage callback,
the score override, per-player threads. BO7 output (relic_maker_core.build) is not changed.

    py -3.12 tools\relic_bo3_export.py [--out D:\zm_bo7_staging\bo3_export\relics] [--relics relics.json] [--no-compile]

12-01 CUSTOM CURSE TIERS (claude-relic-tiers): the Relic Maker's own tiers after Wicked (relics.json "tiers") go along:
tr() rows (points, zombie health / hits / speed, points reward); a relic in one counts the tier's points, and while one
is equipped the tier's effects run once. XP and salvage rewards have no BO3 equivalent (listed as not ported).
Output (<out>): scripts\zm\zm_bw_relics.gsc, zone\zm_bw_relics.zone, holocrons_in_your_bo3_map.txt, README.md,
bo3_relics_report.json. Last line printed: "RESULT <json>".
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bo3_ebm_common as K  # noqa: E402

KIND = "relics"
GSC_NAME = "zm_bw_relics"
EFFECT_MAP = {
    "zombie_damage_mult": ("full", "actor damage callback x value (owner's Tusken / Darksaber / Executor way)"),
    "headshot_only": ("full", "non-head bullet hits do 0 (melee still works: owner's Kyber Fracture)"),
    "melee_no_damage": ("full", "melee hits do 0 (owner's Rancor Hide)"),
    "explosive_damage_mult": ("full", "fire / explosive means of death x value (owner's Burnt Pie)"),
    "points_mult": ("full", "level.player_score_override x value, chained to any override already set (owner's Jawa Tax)"),
    "start_no_points": ("full", "points set to 0 at the first spawn (owner's Mouse Droid)"),
    "bonus_start_points": ("full", "added at the first spawn"),
    "max_health_cap": ("full", "maxhealth held at the value every second (owner's Sith Wound / Vader's Grip)"),
    "player_damage_mult": ("full", "zm::register_player_damage_callback x value (exact: BO7 measures health drops)"),
    "zombies_sprint": ("full", "every new zombie: set_zombie_run_cycle sprint (owner's Sith Eternal)"),
    "no_powerups": ("full", "zombie_powerup_drop_max_per_round = 0 every round (owner's Krayt Dragon Wings)"),
    "no_jump": ("full", "AllowJump(false) at every spawn (owner's Full Belly)"),
    "no_mystery_box": ("full", "zm_magicbox::hide_chest on every chest at the first round (owner's Imperial Blockade)"),
    "extra_ammo_per_shot": ("full", "each shot (weapon_fired) takes n more rounds from the magazine (owner's Power Cell)"),
    "round_points_tax": ("full", "n % of every player's points taken at each new round (owner's Hutt Debt)"),
    "max_ammo_each_round": ("full", "GiveMaxAmmo on every gun at each new round"),
    "free_perk_at_start": ("full", "zm_perks::give_random_perk at the first spawn"),
    "still_health_drain": ("full", "after 2 s standing still, n health every 0.5 s (never below 10; owner's Frostbitten Harvest)"),
    "move_speed_mult": ("full", "SetMoveSpeedScale x value at every spawn"),
    "perk_cap": ("full", "level.perk_purchase_limit = value (the stock perk limit; owner's Restraining Bolt)"),
    "zombie_spawn_rate": ("full", "zombie_spawn_delay / value at each round start (owner's Uninvited Guests)"),
    "custom": ("none", "another script does it (no effect data to port)"),
}


def owner_holocron_ids(bo3_root):
    """the relic ids in the owner's outbreak_cursed.gsc relics() (READ ONLY); None if the file is not there"""
    p = os.path.join(bo3_root, "scripts", "zm", "outbreak_cursed.gsc")
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8", errors="replace") as fh:
        t = fh.read()
    m = re.search(r"function relics\(\)\s*\{(.*?)\n\}", t, re.S)
    return re.findall(r'array\("([a-z0-9_]+)"', m.group(1) if m else t)


def relic_line(r, D=None):
    import relic_maker_core as RC
    e = r.get("effect") or {}
    pts = RC.relic_points(D, r) if D is not None else r.get("points")
    tier = (r.get("tier") or "") if D is not None and RC.relic_tier(D, r) is not None else ""
    return ['    rl(%s, %s, %d, %s, %s, %s);' % (K.gsc_str(r["id"]), K.gsc_str(r.get("name", r["id"])), K.gint(pts),
                                                K.gsc_str(e.get("type") or "custom"), K.gsc_num(K.gflt(e.get("value"), 0)),
                                                K.gsc_str(tier))]


def tier_line(t):
    d, w = t.get("difficulty") or {}, t.get("reward") or {}
    return '    tr(%s, %s, %d, %s, %s, %s, %s);' % (
        K.gsc_str(t["id"]), K.gsc_str(t.get("name", t["id"])), K.gint(t.get("points")),
        K.gsc_num(K.gflt(d.get("zombie_health"), 1)), K.gsc_num(K.gflt(d.get("zombie_damage"), 1)),
        K.gsc_str(d.get("zombie_speed") or ""), K.gsc_num(K.gflt(w.get("points"), 1)))


GSC = r'''// Blackwing relics for Black Ops III (T7). GENERATED by blackwing_bo7_prototype\tools\relic_bo3_export.py from
// data\relics\relics.json (the Relic Maker's data, Target: BO3) on @STAMP@ - edit the relics there, not here.
// The owner's 39 Cursed Holocrons are NOT here: they are his own BO3 relics (scripts\zm\outbreak_cursed.gsc, dvar
// outbreak_relic_<id>). This file adds the Relic Maker's relics in the same style:
//   dvar bw_rm_<id> 1 = equipped (BO7 uses the same names), or dvar bw_relics "id,id,..." ; bw_relics_all 1 = every one
//   points: Blessing 0 / Grim 1 / Sinister 2 / Wicked 3 - the total is shown at the start (level.bw_rm_points)
//   custom curse tiers (tr rows): a relic in one counts the tier's points; while one is equipped the tier runs once:
//   zombie health x (damage taken / x), zombie hits x, zombie speed (sprint / super_sprint), points x
// Host console: /bw_rm_cmd "list" (equipped relics), "points"
// No #insert / macros, no [] literals, no foreach: the file also compiles with acts gscc -g bo3 (the offline check).
#using scripts\codescripts\struct;
#using scripts\shared\array_shared;
#using scripts\shared\callbacks_shared;
#using scripts\shared\flag_shared;
#using scripts\shared\laststand_shared;
#using scripts\shared\system_shared;
#using scripts\shared\util_shared;
#using scripts\shared\ai\zombie_utility;
#using scripts\zm\_zm;
#using scripts\zm\_zm_magicbox;
#using scripts\zm\_zm_perks;
#using scripts\zm\_zm_score;
#using scripts\zm\_zm_utility;

#namespace zm_bw_relics;

function autoexec __init__sytem__()
{
    system::register("zm_bw_relics", &__init__, &__main__, undefined);
}

function __init__()
{
    level.bw_rm = array();          // every relic: id -> struct
    level.bw_rm_on = array();       // equipped relics
    level.bw_rm_fx = array();       // effect type -> combined value (mult: product, int / pct: sum, flag: 1)
    level.bw_rm_points = 0;
    level.bw_rm_tiers = array();    // custom curse tiers: id -> struct
    level.bw_rm_tier_on = array();  // tiers with an equipped relic
    tier_rows();
    rows();
    picked = "," + GetDvarString("bw_relics") + ",";
    all = GetDvarString("bw_relics_all") == "1";
    keys = GetArrayKeys(level.bw_rm);
    for(i = 0; i < keys.size; i++)
    {
        r = level.bw_rm[keys[i]];
        if(all || GetDvarString("bw_rm_" + r.id) == "1" || IsSubStr(picked, "," + r.id + ","))
            equip(r);
    }
    tiers_apply();
    if(level.bw_rm_on.size < 1)
        return;
    callback::on_spawned(&on_player_spawned);
    zm::register_actor_damage_callback(&actor_damage);
    zm::register_player_damage_callback(&player_damage);
    if(fx("points_mult") != 1)
    {
        level.bw_rm_prev_score = level.player_score_override;
        level.player_score_override = &score_override;
    }
    if(fx("perk_cap") > 0)
        level.perk_purchase_limit = Int(fx("perk_cap"));
}

function __main__()
{
    if(level.bw_rm_on.size < 1)
        return;
    level flag::wait_till("initial_blackscreen_passed");
    IPrintLnBold("^1RELICS^7: " + level.bw_rm_on.size + " equipped, " + level.bw_rm_points + " points");
    level thread round_think();
    level thread zombie_think();
    level thread cmd_think();
    if(fx("no_mystery_box") > 0 && IsDefined(level.chests))
    {
        for(i = 0; i < level.chests.size; i++)
            level.chests[i] thread zm_magicbox::hide_chest();
    }
}

// ---------------------------------------------------------------- the data (generated)
function rl(id, name, points, type, value, tier)
{
    r = SpawnStruct();
    r.id = id;
    r.name = name;
    r.points = points;
    r.type = type;
    r.value = value;
    r.tier = tier;
    level.bw_rm[id] = r;
}

function tr(id, name, points, health, hits, speed, pointsx)
{
    t = SpawnStruct();
    t.id = id;
    t.name = name;
    t.points = points;
    t.health = health;
    t.hits = hits;
    t.speed = speed;
    t.pointsx = pointsx;
    level.bw_rm_tiers[id] = t;
}

function tier_rows()
{
@TIER_CALLS@
}

function rows()
{
@ROW_CALLS@
}

// every custom tier with an equipped relic: its effects once (folded into the effect totals)
function tiers_apply()
{
    keys = GetArrayKeys(level.bw_rm_tier_on);
    for(i = 0; i < keys.size; i++)
    {
        t = level.bw_rm_tiers[keys[i]];
        if(!IsDefined(t))
            continue;
        if(t.health > 0)
            fold("zombie_damage_mult", 1.0 / t.health);
        fold("player_damage_mult", t.hits);
        fold("points_mult", t.pointsx);
        if(t.speed == "super_sprint" || (t.speed == "sprint" && !IsDefined(level.bw_rm_speed)))
            level.bw_rm_speed = t.speed;
        IPrintLn("^1CURSE TIER^7 " + t.name + " is on");
    }
}

function fold(t, m)
{
    if(m == 1)
        return;
    if(!IsDefined(level.bw_rm_fx[t]))
        level.bw_rm_fx[t] = 1.0;
    level.bw_rm_fx[t] = level.bw_rm_fx[t] * m;
}

@ROW_FUNCS@
function is_mult(type)
{
    return type == "zombie_damage_mult" || type == "explosive_damage_mult" || type == "points_mult"
        || type == "player_damage_mult" || type == "move_speed_mult" || type == "zombie_spawn_rate";
}

function equip(r)
{
    level.bw_rm_on[level.bw_rm_on.size] = r;
    level.bw_rm_points += r.points;
    if(IsDefined(r.tier) && r.tier != "" && IsDefined(level.bw_rm_tiers[r.tier]))
        level.bw_rm_tier_on[r.tier] = true;
    t = r.type;
    if(is_mult(t))
    {
        if(!IsDefined(level.bw_rm_fx[t]))
            level.bw_rm_fx[t] = 1.0;
        level.bw_rm_fx[t] = level.bw_rm_fx[t] * r.value;
    }
    else if(t == "max_health_cap" || t == "perk_cap")
    {
        // the strictest cap wins
        if(!IsDefined(level.bw_rm_fx[t]) || r.value < level.bw_rm_fx[t])
            level.bw_rm_fx[t] = r.value;
    }
    else if(t != "custom")
    {
        if(!IsDefined(level.bw_rm_fx[t]))
            level.bw_rm_fx[t] = 0;
        if(r.value == 0)
            level.bw_rm_fx[t] = level.bw_rm_fx[t] + 1;      // a flag
        else
            level.bw_rm_fx[t] = level.bw_rm_fx[t] + r.value;
    }
}

// the combined value of an effect type: 1 for a mult no relic sets, 0 otherwise
function fx(t)
{
    if(IsDefined(level.bw_rm_fx[t]))
        return level.bw_rm_fx[t];
    if(is_mult(t))
        return 1;
    return 0;
}

// ---------------------------------------------------------------- players
function on_player_spawned()
{
    self notify("bw_rm_spawned");
    self endon("disconnect");
    if(fx("move_speed_mult") != 1)
        self SetMoveSpeedScale(fx("move_speed_mult"));
    if(fx("no_jump") > 0)
        self AllowJump(false);
    if(!(IsDefined(self.bw_rm_once) && self.bw_rm_once))
    {
        self.bw_rm_once = true;
        self thread first_spawn();
    }
    if(fx("max_health_cap") > 0)
        self thread health_cap_think();
    if(fx("still_health_drain") > 0)
        self thread still_drain_think();
    if(fx("extra_ammo_per_shot") > 0)
        self thread extra_ammo_think();
}

function first_spawn()
{
    self endon("disconnect");
    wait(1);
    if(fx("start_no_points") > 0 && self.score > 0)
        self zm_score::minus_to_player_score(self.score);
    if(fx("bonus_start_points") > 0)
        self zm_score::add_to_player_score(Int(fx("bonus_start_points")));
    if(fx("free_perk_at_start") > 0)
        self zm_perks::give_random_perk();
}

function health_cap_think()
{
    self endon("disconnect");
    self endon("bw_rm_spawned");
    cap = Int(fx("max_health_cap"));
    while(true)
    {
        if(self.maxhealth > cap)
            self.maxhealth = cap;
        if(self.health > cap)
            self.health = cap;
        wait(1);
    }
}

function still_drain_think()
{
    self endon("disconnect");
    self endon("bw_rm_spawned");
    n = Int(fx("still_health_drain"));
    last = self.origin;
    still = 0;
    while(true)
    {
        wait(0.5);
        if(self.sessionstate != "playing" || self laststand::player_is_in_laststand())
            continue;
        if(Distance(self.origin, last) < 8)
            still += 0.5;
        else
            still = 0;
        last = self.origin;
        if(still > 2 && self.health > 10)
            self.health = Int(Max(10, self.health - n));
    }
}

function extra_ammo_think()
{
    self endon("disconnect");
    self endon("bw_rm_spawned");
    n = Int(fx("extra_ammo_per_shot"));
    while(true)
    {
        self waittill("weapon_fired", w);
        if(!IsDefined(w) || w == level.weaponNone)
            continue;
        clip = self GetWeaponAmmoClip(w);
        self SetWeaponAmmoClip(w, Int(Max(0, clip - n)));
    }
}

// ---------------------------------------------------------------- damage + points
// level.actor_damage_callbacks: the first that does not return -1 wins
function actor_damage(inflictor, attacker, damage, flags, meansofdeath, weapon, vpoint, vdir, sHitLoc, psOffsetTime, boneIndex, surfaceType)
{
    if(!IsDefined(attacker) || !IsPlayer(attacker))
        return -1;
    melee = IsDefined(meansofdeath) && meansofdeath == "MOD_MELEE";
    if(fx("melee_no_damage") > 0 && melee)
        return 0;
    if(fx("headshot_only") > 0 && !melee && !zm_utility::is_headshot(weapon, sHitLoc, meansofdeath))
        return 0;
    d = damage * fx("zombie_damage_mult");
    if(fire_or_blast(meansofdeath))
        d = d * fx("explosive_damage_mult");
    if(d == damage)
        return -1;
    return Int(Max(1, d));
}

function fire_or_blast(means)
{
    return IsDefined(means) && (means == "MOD_BURNED" || means == "MOD_EXPLOSIVE" || means == "MOD_EXPLOSIVE_SPLASH"
        || means == "MOD_GRENADE" || means == "MOD_GRENADE_SPLASH" || means == "MOD_PROJECTILE" || means == "MOD_PROJECTILE_SPLASH");
}

function player_damage(eInflictor, eAttacker, iDamage, iDFlags, sMeansOfDeath, weapon, vPoint, vDir, sHitLoc, psOffsetTime)
{
    m = fx("player_damage_mult");
    if(m == 1 || !IsDefined(eAttacker) || IsPlayer(eAttacker))
        return -1;
    return Int(Max(1, iDamage * m));
}

// self = player; chained to the override that was set before ours (e.g. the owner's CURSED score_override)
function score_override(weapon, points)
{
    if(IsDefined(level.bw_rm_prev_score))
        points = self [[level.bw_rm_prev_score]](weapon, points);
    return Int(points * fx("points_mult"));
}

// ---------------------------------------------------------------- rounds + zombies
function round_think()
{
    level endon("end_game");
    seen = 0;
    while(true)
    {
        wait(1);
        if(!IsDefined(level.round_number) || level.round_number == seen)
            continue;
        seen = level.round_number;
        if(fx("no_powerups") > 0 && IsDefined(level.zombie_vars))
            level.zombie_vars["zombie_powerup_drop_max_per_round"] = 0;
        if(fx("zombie_spawn_rate") != 1 && IsDefined(level.zombie_vars) && IsDefined(level.zombie_vars["zombie_spawn_delay"]))
            level.zombie_vars["zombie_spawn_delay"] = level.zombie_vars["zombie_spawn_delay"] / fx("zombie_spawn_rate");
        if(seen < 2)
            continue;
        p = GetPlayers();
        for(i = 0; i < p.size; i++)
        {
            if(fx("round_points_tax") > 0 && p[i].score > 0)
                p[i] zm_score::minus_to_player_score(Int(p[i].score * Min(90, fx("round_points_tax")) / 100));
            if(fx("max_ammo_each_round") > 0)
            {
                w = p[i] GetWeaponsListPrimaries();
                for(j = 0; j < w.size; j++)
                    p[i] GiveMaxAmmo(w[j]);
            }
        }
    }
}

function zombie_think()
{
    level endon("end_game");
    if(fx("zombies_sprint") < 1 && !IsDefined(level.bw_rm_speed))
        return;
    speed = "sprint";
    if(IsDefined(level.bw_rm_speed))
        speed = level.bw_rm_speed;
    while(true)
    {
        wait(0.5);
        z = GetAITeamArray(level.zombie_team);
        for(i = 0; i < z.size; i++)
        {
            if(IsAlive(z[i]) && !IsDefined(z[i].bw_rm_sprint))
            {
                z[i].bw_rm_sprint = true;
                z[i] zombie_utility::set_zombie_run_cycle(speed);
            }
        }
    }
}

function cmd_think()
{
    level endon("end_game");
    SetDvar("bw_rm_cmd", "");
    while(true)
    {
        wait(0.5);
        c = GetDvarString("bw_rm_cmd");
        if(c == "")
            continue;
        SetDvar("bw_rm_cmd", "");
        if(c == "list")
        {
            for(i = 0; i < level.bw_rm_on.size; i++)
                IPrintLn(level.bw_rm_on[i].id + " - " + level.bw_rm_on[i].name + " (" + level.bw_rm_on[i].points + ")");
        }
        IPrintLn("Relics: " + level.bw_rm_on.size + " equipped, " + level.bw_rm_points + " points");
    }
}
'''


def make_gsc(relics, D=None, tiers=()):
    calls, funcs = K.chunk_funcs("rows_relics", [relic_line(r, D) for r in relics], per_func=40)
    t = GSC
    tcalls = "\n".join(tier_line(x) for x in tiers) or "    // no custom curse tiers"
    for k, v in {"@STAMP@": K.stamp(), "@ROW_CALLS@": calls, "@ROW_FUNCS@": funcs, "@TIER_CALLS@": tcalls}.items():
        t = t.replace(k, v)
    return t


README = r"""# Blackwing relics for Black Ops III

Generated {stamp} by `tools\relic_bo3_export.py` (Relic Maker, **Target: BO3**) from `data\relics\relics.json`:
**{n} relics** generated ({nrm} Relic Maker relics + {nmodes} F7 mode relics). Nothing here was copied into any BO3
map or mod.

**Your 39 Cursed Holocrons are your own BO3 relics** - they come from your BO3 map (`scripts\zm\outbreak_cursed.gsc`,
dvar `outbreak_relic_<id> 1`) and are NOT generated again. `holocrons_in_your_bo3_map.txt` lists them with that dvar
({found}).

{install}
## In game
- Equip: dvar `bw_rm_<id> 1` (the same names as BO7), or `bw_relics "id,id,..."`, or `bw_relics_all 1`; set it before
  the match loads. No relic equipped = the script does nothing.
- Effects of the same kind stack (mults multiply, caps take the strictest, counts add). Points total at the start.
- Host console: `/bw_rm_cmd "list"`.
- With the owner's CURSED mode: our score override chains his (`level.player_score_override`); damage callbacks: BO3
  takes the first that does not return -1 - ours return -1 when they change nothing.

## Limits
- Compiled offline with `acts gscc -g bo3` only (see `bo3_relics_report.json`); the BO3 linker was **not** run and
  nothing was played in game. Unlocks ("how to unlock" text, EE steps) are text only: nothing is locked (owner 11-28).

## Custom curse tiers ({ntiers})
{tiers}

## How each feature maps to BO3
{table}

## Cannot be ported
{unmappable}
"""


def export(relics_json=None, out=None, compile_check=True, log=print, bo3_root=None):
    out = out or K.default_out(KIND)
    rep = K.Report(KIND, out, log)
    import relic_maker_core as RC   # read only: data + effect list
    if relics_json:
        with open(relics_json, encoding="utf-8-sig") as fh:
            D = json.load(fh)
    else:
        D = RC.load()
    try:
        errs, _w = RC.validate(D)
    except Exception as ex:  # noqa: BLE001 - validate reads BO7 images / EE data; never block the BO3 export on it
        errs = []
        rep.warn("Relic Maker checks could not run: %s" % ex)
    errs = [e for e in errs if "icon" not in e and "image" not in e]
    if errs:
        rep.check("relics have no errors (Relic Maker checks)", False, "; ".join(errs[:6]))
        log("RESULT " + json.dumps(rep.result()))
        return 1
    rel = [r for r in D["relics"] if r.get("enabled", True)]
    gen = [r for r in rel if r.get("owner") in ("relic_maker", "modes")]
    only = {t for t, s in RC.EFFECTS.items() if s.get("bo7_only")}
    left = [r for r in gen if (r.get("effect") or {}).get("type") in only]   # 12-03: the relics of BO7's own maps
    gen = [r for r in gen if r not in left]
    holo = [r for r in rel if r.get("owner") == "holocrons"]
    K.prepare(out)
    used = {r.get("tier") for r in gen if r.get("tier")}
    tiers = [t for t in RC.custom_tiers(D) if t.get("id") in used] if hasattr(RC, "custom_tiers") else []
    gsc = make_gsc(gen, D, tiers)
    gsc_path = K.write(os.path.join(out, "scripts", "zm", GSC_NAME + ".gsc"), gsc)
    K.write(os.path.join(out, "zone", GSC_NAME + ".zone"), K.zone_text("Blackwing relics (relic_bo3_export.py)", [GSC_NAME]))
    import bo3_target as T
    own = owner_holocron_ids(bo3_root or T.bo3_project())
    lines = ["Your Cursed Holocrons (Relic Maker owner 'holocrons'): your own BO3 relics, applied by your BO3 map's",
             "scripts\\zm\\outbreak_cursed.gsc. Equip one with dvar outbreak_relic_<id> 1 (your main menu mod's relic rows).", ""]
    missing = []
    for r in holo:
        there = own is None or r["id"] in own
        if not there:
            missing.append(r["id"])
        lines.append("%-18s %-28s points %d  dvar outbreak_relic_%s%s" % (r["id"], r.get("name", ""), K.gint(r.get("points")),
                                                                          r["id"], "" if there else "   (NOT in outbreak_cursed.gsc relics())"))
    K.write(os.path.join(out, "holocrons_in_your_bo3_map.txt"), "\n".join(lines) + "\n")
    types = sorted({(r.get("effect") or {}).get("type") or "custom" for r in gen})
    if left:
        rep.map("%d relics of BO7's own maps (hunt.json)" % len(left), "none", "their effects are BO7 scripts only; their maps are not in BO3")
    for t in sorted(set(RC.EFFECTS) - only):
        st, how = EFFECT_MAP.get(t, ("none", "no BO3 code for this effect"))
        n = sum(1 for r in gen if ((r.get("effect") or {}).get("type") or "custom") == t)
        rep.map("effect %s (%d relics)" % (t, n), st, how)
    rep.map("Cursed Holocrons (%d, owner 'holocrons')" % len(holo), "full",
            "already in the owner's BO3 map (outbreak_cursed.gsc, dvar outbreak_relic_<id>) - listed, not regenerated")
    if hasattr(RC, "custom_tiers"):
        for t in RC.custom_tiers(D):
            n = sum(1 for r in gen if r.get("tier") == t.get("id"))
            rep.map("custom tier %d %s (%d relics): points, zombie health / hits / speed, points reward"
                    % (t.get("num", 0), t.get("name", "?"), n), "full" if n else "partial",
                    "tr() row + tiers_apply()" if n else "no relic in it yet: not written")
            w = t.get("reward") or {}
            if w.get("xp", 1) != 1 or w.get("salvage", 1) != 1:
                rep.map("custom tier %s XP / salvage reward" % t.get("name", "?"), "none",
                        "BO3 custom maps have no rank XP hook and no salvage currency")
    rep.map("relic icons (bw_holo_* images)", "none", "BO7 menu pictures; the owner's BO3 menu mod has its own relic rows")
    rep.map("BO7 picker Lua (blackwing_relicmaker_post.lua) + Test in BO7 switch", "none",
            "BO7 F7 / native pages; in BO3 relics are equipped by dvar (the owner's menu mod sets dvars the same way)")
    rep.map("unlock text / EE step / owner-voice video", "partial", "text only (nothing is locked); not shown in game")
    if own is None:
        rep.warn("the owner's BO3 project was not found: holocrons listed without the outbreak_cursed.gsc cross-check")
    rep.check("one rl() row per generated relic", len(re.findall(r"^    rl\(", gsc, re.M)) == len(gen))
    rep.check("every effect the relics use has BO3 code", all(EFFECT_MAP.get(t, ("none",))[0] != "none" or t == "custom" for t in types),
              ", ".join(t for t in types if EFFECT_MAP.get(t, ("none",))[0] == "none" and t != "custom"))
    rep.check("every Relic Maker effect has a BO3 mapping", set(RC.EFFECTS) - only <= set(EFFECT_MAP),
              ", ".join(sorted(set(RC.EFFECTS) - only - set(EFFECT_MAP))))
    handled = [t for t in EFFECT_MAP if t != "custom" and '"%s"' % t not in gsc]
    rep.check("every mapped effect is read by the GSC", not handled, ", ".join(handled))
    rep.check("one tr() row per custom tier in use", len(re.findall(r"^    tr\(", gsc, re.M)) == len(tiers))
    rep.check("every custom-tier relic names a written tier",
              all((r.get("tier") or "") in {t["id"] for t in tiers} for r in gen if r.get("tier")))
    rep.check("holocrons are not generated again", not any(re.search(r'^    rl\("%s",' % re.escape(r["id"]), gsc, re.M) for r in holo))
    if own is not None:
        rep.check("every holocron row is in the owner's outbreak_cursed.gsc", not missing, ", ".join(missing))
    K.common_checks(rep, gsc, gsc_path, out, compile_check)
    readme = README.format(stamp=K.stamp(), n=len(gen), nrm=sum(1 for r in gen if r.get("owner") == "relic_maker"),
                           nmodes=sum(1 for r in gen if r.get("owner") == "modes"),
                           found=("%d of %d found in outbreak_cursed.gsc" % (len(holo) - len(missing), len(holo)))
                           if own is not None else "BO3 project not found: not cross-checked",
                           install=K.INSTALL_COMMON.format(gsc=GSC_NAME), table=K.mapping_table(rep),
                           ntiers=len(tiers),
                           tiers="\n".join("- Tier %d **%s** (%s, %d points): %s" % (
                               t.get("num", 0), t.get("name"), t.get("color"), t.get("points", 0), RC.tier_effect_text(t))
                               for t in tiers) or "- none in use (a tier is written once a relic is in it)",
                           unmappable=K.unmappable_list(rep))
    return K.finish(rep, out, readme, "bo3_relics_report.json", {"relics": len(gen), "holocrons": len(holo),
                                                                   "custom_tiers": len(tiers)}, log)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing relics -> Black Ops III (T7) GSC + zone + README")
    ap.add_argument("--out", default=None)
    ap.add_argument("--relics", default=None)
    ap.add_argument("--no-compile", action="store_true")
    a = ap.parse_args(argv)
    return export(a.relics, a.out, compile_check=not a.no_compile)


if __name__ == "__main__":
    sys.exit(main())
