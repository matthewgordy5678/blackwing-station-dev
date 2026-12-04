r"""enemy_bo3_export.py - the Enemy Maker's BO3 target (Target: BO3), 12-01. Run with py -3.12.

Writes a self-contained Black Ops III (T7) enemy pack from data\enemies\enemies.json - the same variants, specials,
bosses, round plan and special rounds as the BO7 build (enemy_build.py -> zm_blackwing_enemies.gsc), written the way
the owner's BO3 map does its special enemies (scripts\zm\outbreak_enemies.gsc + outbreak_boss_waves.gsc): every enemy
is a ROUND ZOMBIE PROMOTED BY SCRIPT (own health, speed, ability, points, drop, glow), bosses are promoted round
zombies, a "hold" round keeps level.zombie_total up while a boss lives. BO7 output (enemy_build.py) is not changed.

    py -3.12 tools\enemy_bo3_export.py [--out D:\zm_bo7_staging\bo3_export\enemies] [--data <enemies.json>] [--no-compile]

Output (<out>): scripts\zm\zm_bw_enemies.gsc, zone\zm_bw_enemies.zone, README.md, bo3_enemies_report.json.
Optional per-enemy fields the BO3 export reads (ignored by BO7): "bo3_model" (an xmodel your BO3 map loads, the owner's
look_model), "bo3_fx" (a BO3 fx name, precached). Last line printed: "RESULT <json>".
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

KIND = "enemies"
GSC_NAME = "zm_bw_enemies"
HARVEST_MAP = "zm_harvest_feast"
ABILITY_CODES = {"none": 0, "explode": 1, "burn_trail": 2, "shoot": 3, "shield": 4, "heal_others": 5, "teleport": 6}
ABILITY_MAP = {
    "none": ("full", "-"),
    "explode": ("full", "on death: spark FX + damage to players in the radius, falling off to a quarter at the edge"),
    "burn_trail": ("full", "fire FX pools (fire/fx_fire_ground_rubble_50x50, the owner's Lava Fiend fx) that hurt players "
                           "standing in them; a bigger pool where it dies unless headshot (owner's lava_death)"),
    "shoot": ("partial", "scripted like BO7 and the owner's outbreak_enemy_shots: BulletTracePassed line of sight + spark "
                         "FX at both ends + DoDamage. No real projectile / gun animation"),
    "shield": ("full", "actor damage callback takes the share of each hit until the shield points are gone; FX pulse"),
    "heal_others": ("full", "heals zombies in the radius by % of their max health, spark FX"),
    "teleport": ("partial", "ForceTeleport to GetClosestPointOnNavMesh beside the target (needs an in-game test)"),
}
# BO7 power-up -> BO3 power-up name (zm_powerups::specific_powerup_drop); "" = a random one of the map's
POWERUP_MAP = {"": "", "full_ammo": "full_ammo", "insta_kill": "insta_kill", "double_points": "double_points",
               "nuke": "nuke", "carpenter": "carpenter", "fire_sale": "fire_sale", "bonus_points_team": "bonus_points_team",
               "full_armor": "*random"}
SPEED_BO3 = {"walk": "walk", "run": "run", "sprint": "sprint", "super": "super_sprint"}


def group_of(e):
    """BO7 subclass -> the BO3 round-zombie group a variant promotes from (BO3 maps spawn plain zombies + dogs)"""
    sub = (e.get("subclass") or "any").strip()
    if sub in ("", "any"):
        return "any"
    if sub == "zombie_hellhound":
        return "zombie_dog"
    return "zombie"


def fx_key(e):
    if e.get("bo3_fx"):
        return e["bo3_fx"]
    ab = e.get("ability", "none")
    if ab == "burn_trail":
        return "fire"
    if ab in ("shoot", "shield", "explode"):
        return "shock"
    return "spark" if e.get("fx") else ""


def theme_code(t):
    return {"star_wars": 1, "harvest": 2}.get(t or "any", 0)


def mix_text(m):
    return ",".join("%s:%d" % (k, K.gint(v)) for k, v in (m or {}).items() if K.gint(v) > 0)


def enemy_lines(e):
    h = e.get("health") or {}
    args = [K.gint(a) for a in (e.get("ability_args") or [])] + [0, 0, 0, 0]
    drop = POWERUP_MAP.get(e.get("drop") or "", "*random")
    L = ["    e = en(%s, %s, %s, %s);" % (K.gsc_str(e["id"]), K.gsc_str(e.get("name", "")), K.gsc_str(e.get("kind", "variant")),
                                       K.gsc_str(group_of(e))),
         "    e.hmode = %s; e.hpct = %d; e.hbase = %d; e.hper = %d; e.hplayer = %d; e.hmax = %d;" % (
             K.gsc_str((h.get("mode") or "stock")), K.gint(h.get("pct"), 100), K.gint(h.get("base"), 150),
             K.gint(h.get("per_round"), 0), K.gint(h.get("per_player_pct"), 0), K.gint(h.get("max"), 0)),
         "    e.dmg = %d; e.ab = %d; e.a1 = %d; e.a2 = %d; e.a3 = %d; e.a4 = %d;" % (
             K.gint(e.get("damage_pct"), 100), ABILITY_CODES.get(e.get("ability", "none"), 0), args[0], args[1], args[2], args[3]),
         "    e.first = %d; e.last = %d; e.weight = %d; e.max_alive = %d; e.points = %d;" % (
             K.gint(e.get("first_round"), 1), K.gint(e.get("last_round"), 0), K.gint(e.get("weight"), 0),
             K.gint(e.get("max_alive"), 0), K.gint(e.get("points"), 0)),
         "    e.drop = %s; e.drop_pct = %d; e.fx = %s; e.fx_tag = %s; e.fx_every = %d; e.theme = %d; e.model = %s;" % (
             K.gsc_str(drop), K.gint(e.get("drop_pct"), 0), K.gsc_str(fx_key(e)), K.gsc_str(e.get("fx_tag") or "j_spine4"),
             K.gint(e.get("fx_every"), 0), theme_code(e.get("theme")), K.gsc_str(e.get("bo3_model") or ""))]
    for r in sorted(e.get("speed") or [], key=lambda r: K.gint(r.get("from"), 1)):
        L.append("    spd(e, %d, %d, %d, %d, %d);" % (K.gint(r.get("from"), 1), K.gint(r.get("walk")), K.gint(r.get("run")),
                                                    K.gint(r.get("sprint")), K.gint(r.get("super"))))
    return L


def plan_lines(data):
    L = []
    for r in sorted(data.get("round_plan", []), key=lambda r: K.gint(r.get("from"), 1)):
        L.append(["    plan(%d, %d, %d, %s);" % (K.gint(r.get("from"), 1), K.gint(r.get("to"), 0), K.gint(r.get("specials"), 0),
                                              K.gsc_str(mix_text(r.get("mix"))))])
    for s in data.get("special_rounds", []):
        if not s.get("enabled", True):
            continue
        L.append(["    s = sr(%s, %s, %d, %d, %d, %d);" % (K.gsc_str(s["id"]), K.gsc_str(s.get("name", "")), K.gint(s.get("every"), 5),
                                                      K.gint(s.get("first"), 5), K.gint(s.get("last"), 0), theme_code(s.get("theme"))),
                  "    s.mix = %s; s.boss = %s; s.boss_count = %d; s.hold = %s; s.reinforce_s = %d; s.text = %s; s.specials = %d;" % (
                      K.gsc_str(mix_text(s.get("mix"))), K.gsc_str(s.get("boss") or ""),
                      K.gint(s.get("boss_count"), 1 if s.get("boss") else 0), K.gbool(s.get("hold")),
                      K.gint(s.get("reinforce_s"), 0), K.gsc_str(s.get("text", "")), K.gint(s.get("specials"), 0))])
    return L


GSC = r'''// Blackwing enemies for Black Ops III (T7). GENERATED by blackwing_bo7_prototype\tools\enemy_bo3_export.py from
// data\enemies\enemies.json (the Enemy Maker's data, Target: BO3) on @STAMP@ - edit the enemies there, not here.
// The same variants, specials, bosses, round plan and special rounds as the BO7 build (zm_blackwing_enemies.gsc),
// done the way the Outbreak map's special enemies work (scripts\zm\outbreak_enemies.gsc, outbreak_boss_waves.gsc):
// every enemy is a ROUND ZOMBIE PROMOTED BY SCRIPT - its own health, speed, ability, points, power-up drop and glow.
//   variant   a share of the new round zombies of its group (by spawn weight) becomes it
//   special   a free round zombie is promoted N times a round (round plan / special round "specials")
//   boss      a special round's boss: promoted round zombies; "hold" keeps the round going while one lives
// Switch: dvar bw_enemies 0 = off (default on). bw_en_cap 1 = also raise level.zombie_ai_limit to the data's cap.
// Host console: /bw_en_cmd "promote <id>" (the nearest free zombie to the host), "list", "round" (what this round does)
// Other scripts: zombie zm_bw_enemies::promote("<id>"), zm_bw_enemies::alive_count("<id>")
// No #insert / macros, no [] literals, no foreach: the file also compiles with acts gscc -g bo3 (the offline check).
#using scripts\codescripts\struct;
#using scripts\shared\array_shared;
#using scripts\shared\flag_shared;
#using scripts\shared\system_shared;
#using scripts\shared\util_shared;
#using scripts\shared\ai\zombie_utility;
#using scripts\zm\_zm;
#using scripts\zm\_zm_powerups;
#using scripts\zm\_zm_score;
#using scripts\zm\_zm_spawner;
#using scripts\zm\_zm_utility;

#precache( "fx", "fire/fx_fire_ground_rubble_50x50" );
#precache( "fx", "electric/fx_elec_sparks_burst_xlg_os" );
#precache( "fx", "electric/fx_elec_sparks_burst_sm_circuit_os" );
@PRECACHE@
#namespace zm_bw_enemies;

function autoexec __init__sytem__()
{
    system::register("zm_bw_enemies", &__init__, &__main__, undefined);
}

function __init__()
{
    level.bw_en = array();
    level.bw_en_list = array();
    level.bw_en_plans = array();
    level.bw_en_srs = array();
    level.bw_en_w = array();
    level.bw_en_bosses = array();
    level.bw_en_fx = array();
    level.bw_en_fx["fire"] = "fire/fx_fire_ground_rubble_50x50";
    level.bw_en_fx["shock"] = "electric/fx_elec_sparks_burst_xlg_os";
    level.bw_en_fx["spark"] = "electric/fx_elec_sparks_burst_sm_circuit_os";
    level.bw_en_cap = @CAP@;
    level.bw_en_gap = @GAP@;
    level.bw_en_harvest = (GetDvarString("mapname") == "@HARVEST@");
    level.bw_en_promoted = 0;       // a test reads it
    rows();
    zm::register_actor_damage_callback(&actor_damage);
    zm::register_player_damage_callback(&player_damage);
    zm_spawner::register_zombie_death_event_callback(&zombie_died);
}

function __main__()
{
    if(GetDvarString("bw_enemies") == "0")
        return;
    if(GetDvarString("bw_en_cap") == "1" && IsDefined(level.zombie_ai_limit))
    {
        level.zombie_ai_limit = level.bw_en_cap;
        if(IsDefined(level.zombie_actor_limit) && level.zombie_actor_limit < level.bw_en_cap + 8)
            level.zombie_actor_limit = level.bw_en_cap + 8;
    }
    level flag::wait_till("initial_blackscreen_passed");
    level thread round_think();
    level thread spawn_think();
    level thread cmd_think();
}

// ---------------------------------------------------------------- the data (generated)
function en(id, name, kind, grp)
{
    e = SpawnStruct();
    e.id = id;
    e.name = name;
    e.kind = kind;
    e.grp = grp;
    e.spd = array();
    level.bw_en[id] = e;
    level.bw_en_list[level.bw_en_list.size] = e;
    level.bw_en_w[id] = 0;
    return e;
}

function spd(e, from, walk, run, sprint, sup)
{
    r = SpawnStruct();
    r.from = from;
    r.walk = walk;
    r.run = run;
    r.sprint = sprint;
    r.sup = sup;
    e.spd[e.spd.size] = r;
}

function plan(from, to, specials, mix)
{
    p = SpawnStruct();
    p.from = from;
    p.to = to;
    p.specials = specials;
    p.mix = mix;
    level.bw_en_plans[level.bw_en_plans.size] = p;
}

function sr(id, name, every, first, last, theme)
{
    s = SpawnStruct();
    s.id = id;
    s.name = name;
    s.every = every;
    s.first = first;
    s.last = last;
    s.theme = theme;
    level.bw_en_srs[level.bw_en_srs.size] = s;
    return s;
}

function rows()
{
@ROW_CALLS@
}

@ROW_FUNCS@
// ---------------------------------------------------------------- lookups
function theme_ok(theme)
{
    if(theme == 1 && level.bw_en_harvest)
        return false;       // Star Wars enemies never on the Thanksgiving map
    if(theme == 2 && !level.bw_en_harvest)
        return false;
    return true;
}

function row(id)
{
    if(!IsDefined(id) || !IsDefined(level.bw_en[id]))
        return undefined;
    return level.bw_en[id];
}

function alive_count(id)
{
    n = 0;
    z = GetAITeamArray(level.zombie_team);
    for(i = 0; i < z.size; i++)
    {
        if(IsAlive(z[i]) && IsDefined(z[i].bw_en_id) && z[i].bw_en_id == id)
            n++;
    }
    return n;
}

function alive_total()
{
    return GetAITeamArray(level.zombie_team).size;
}

function group_of(zombie)
{
    if(IsDefined(zombie.archetype) && zombie.archetype == "zombie_dog")
        return "zombie_dog";
    return "zombie";
}

// "id:w,id:w" -> level.bw_en_w (only ids that exist and suit the map)
function apply_mix(mix)
{
    if(!IsDefined(mix) || mix == "")
        return;
    parts = StrTok(mix, ",");
    for(i = 0; i < parts.size; i++)
    {
        kv = StrTok(parts[i], ":");
        if(kv.size == 2 && IsDefined(level.bw_en[kv[0]]) && theme_ok(level.bw_en[kv[0]].theme))
            level.bw_en_w[kv[0]] = Int(kv[1]);
    }
}

// ---------------------------------------------------------------- rounds
function special_round_for(rn)
{
    for(i = 0; i < level.bw_en_srs.size; i++)
    {
        s = level.bw_en_srs[i];
        if(!theme_ok(s.theme) || s.every < 1 || rn < s.first || (s.last > 0 && rn > s.last))
            continue;
        if((rn - s.first) % s.every == 0)
            return s;
    }
    return undefined;
}

function plan_for(rn)
{
    p = undefined;
    for(i = 0; i < level.bw_en_plans.size; i++)
    {
        q = level.bw_en_plans[i];
        if(rn >= q.from && (q.to < 1 || rn <= q.to))
            p = q;
    }
    return p;
}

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
        level notify("bw_en_new_round");
        start_round(seen);
    }
}

function start_round(rn)
{
    for(i = 0; i < level.bw_en_list.size; i++)
    {
        e = level.bw_en_list[i];
        w = 0;
        if(rn >= e.first && (e.last < 1 || rn <= e.last) && theme_ok(e.theme))
            w = e.weight;
        level.bw_en_w[e.id] = w;
    }
    p = plan_for(rn);
    s = special_round_for(rn);
    specials = 0;
    if(IsDefined(p))
    {
        specials = p.specials;
        if(!IsDefined(s))
            apply_mix(p.mix);
    }
    level.bw_en_sr = s;
    if(IsDefined(s))
    {
        for(i = 0; i < level.bw_en_list.size; i++)
            level.bw_en_w[level.bw_en_list[i].id] = 0;
        apply_mix(s.mix);
        specials = s.specials;
        if(s.text != "")
            IPrintLnBold(s.text);
        if(s.boss != "" && IsDefined(row(s.boss)))
            level thread boss_round(s);
    }
    level.bw_en_specials_left = specials;
    if(specials > 0)
        level thread specials_think();
}

// a weighted pick among the enemies of one kind (and group, for variants); undefined = none
function pick(kind, grp)
{
    total = 0;
    for(i = 0; i < level.bw_en_list.size; i++)
    {
        e = level.bw_en_list[i];
        if(e.kind == kind && level.bw_en_w[e.id] > 0 && (kind != "variant" || e.grp == "any" || e.grp == grp)
            && (e.max_alive < 1 || alive_count(e.id) < e.max_alive))
            total += level.bw_en_w[e.id];
    }
    if(total < 1)
        return undefined;
    roll = RandomInt(total);
    for(i = 0; i < level.bw_en_list.size; i++)
    {
        e = level.bw_en_list[i];
        if(e.kind == kind && level.bw_en_w[e.id] > 0 && (kind != "variant" || e.grp == "any" || e.grp == grp)
            && (e.max_alive < 1 || alive_count(e.id) < e.max_alive))
        {
            roll -= level.bw_en_w[e.id];
            if(roll < 0)
                return e;
        }
    }
    return undefined;
}

// every new round zombie is looked at once: a weighted variant of its group, or stays a plain zombie
function spawn_think()
{
    level endon("end_game");
    while(true)
    {
        wait(0.5);
        z = GetAITeamArray(level.zombie_team);
        for(i = 0; i < z.size; i++)
        {
            if(!IsAlive(z[i]) || IsDefined(z[i].bw_en_seen))
                continue;
            z[i].bw_en_seen = true;
            if(IsDefined(z[i].bw_en_id))
                continue;
            e = pick("variant", group_of(z[i]));
            if(IsDefined(e))
                z[i] promote(e.id);
        }
    }
}

// the round's specials, one every level.bw_en_gap seconds, never past the zombie cap
function specials_think()
{
    level endon("end_game");
    level endon("bw_en_new_round");
    while(level.bw_en_specials_left > 0)
    {
        wait(level.bw_en_gap);
        if(alive_total() >= level.bw_en_cap)
            continue;
        e = pick("special", "any");
        if(!IsDefined(e))
            return;
        z = free_zombie(true);
        if(!IsDefined(z))
            continue;
        z promote(e.id);
        level.bw_en_specials_left--;
    }
}

// a live round zombie that is nobody special yet (owner's outbreak_enemies free_zombie). With wait_for_one it keeps
// looking for up to 30 s and adds one to the round's count every 5 s so the stock spawner sends one more.
function free_zombie(wait_for_one)
{
    waited = 0;
    while(true)
    {
        z = GetAITeamArray(level.zombie_team);
        for(i = 0; i < z.size; i++)
        {
            if(IsAlive(z[i]) && !IsDefined(z[i].bw_en_id) && !(IsDefined(z[i].missingLegs) && z[i].missingLegs))
                return z[i];
        }
        if(!wait_for_one || waited >= 30)
            return undefined;
        wait(1);
        waited++;
        if(waited % 5 == 0 && IsDefined(level.zombie_total))
            level.zombie_total++;
    }
}

function boss_round(s)
{
    level endon("end_game");
    level.bw_en_bosses = array();
    for(i = 0; i < s.boss_count; i++)
    {
        z = free_zombie(true);
        if(!IsDefined(z))
            continue;
        z promote(s.boss);
        z.bw_en_boss = true;
        level.bw_en_bosses[level.bw_en_bosses.size] = z;
    }
    if(!s.hold)
        return;
    gap = s.reinforce_s;
    if(gap < 1)
        gap = 1;
    // the round cannot end while a boss lives (owner's boss waves: the round count is kept above 0)
    while(bosses_alive() > 0)
    {
        if(IsDefined(level.zombie_total) && level.zombie_total < 1)
            level.zombie_total = 1;
        wait(gap);
    }
    IPrintLnBold("^2" + s.name + "^7 cleared");
}

function bosses_alive()
{
    n = 0;
    for(i = 0; i < level.bw_en_bosses.size; i++)
    {
        if(IsDefined(level.bw_en_bosses[i]) && IsAlive(level.bw_en_bosses[i]))
            n++;
    }
    return n;
}

// ---------------------------------------------------------------- promote (self = a live round zombie)
function promote(id)
{
    e = row(id);
    if(!IsDefined(e) || !IsAlive(self))
        return;
    self.bw_en_id = id;
    self.bw_en_row = e;
    self.bw_en_seen = true;
    if(e.model != "")
        self SetModel(e.model);
    hp = health_for(e, self.health);
    self.maxhealth = hp;
    self.health = hp;
    speed = speed_for(e);
    if(speed != "")
        self zombie_utility::set_zombie_run_cycle(speed);
    if(e.ab == 4)
        self.bw_en_shield = e.a1;
    if(e.ab == 2 || e.ab == 3 || e.ab == 5 || e.ab == 6 || e.ab == 4)
        self thread ability_think(e);
    if(e.fx != "")
        self thread glow_think(e);
    level.bw_en_promoted++;
}

function players_count()
{
    return GetPlayers().size;
}

// BO7 health modes: stock (the zombie's own BO3 health x pct), bo3 (150, +100 a round to 9, then x1.1), linear
function health_for(e, own)
{
    rn = 1;
    if(IsDefined(level.round_number))
        rn = level.round_number;
    if(e.hmode == "bo3")
    {
        b = 150;
        for(r = 2; r <= rn && r <= 200; r++)
        {
            if(r < 10)
                b += 100;
            else
                b = Int(b * 1.1);
        }
        hp = b;
    }
    else if(e.hmode == "linear")
        hp = e.hbase + e.hper * (rn - 1);
    else
        hp = own;
    hp = Int(hp * e.hpct / 100);
    n = players_count();
    if(n > 1 && e.hplayer > 0)
        hp = Int(hp * (100 + e.hplayer * (n - 1)) / 100);
    if(e.hmax > 0 && hp > e.hmax)
        hp = e.hmax;
    if(hp < 1)
        hp = 1;
    return hp;
}

// the speed mix row of this round -> one of walk / run / sprint / super_sprint ("" = leave the stock speed)
function speed_for(e)
{
    rn = 1;
    if(IsDefined(level.round_number))
        rn = level.round_number;
    r = undefined;
    for(i = 0; i < e.spd.size; i++)
    {
        if(e.spd[i].from <= rn)
            r = e.spd[i];
    }
    if(!IsDefined(r))
        return "";
    total = r.walk + r.run + r.sprint + r.sup;
    if(total < 1)
        return "";
    roll = RandomInt(total);
    if(roll < r.walk)
        return "walk";
    if(roll < r.walk + r.run)
        return "run";
    if(roll < r.walk + r.run + r.sprint)
        return "sprint";
    return "super_sprint";
}

function fx_name(key)
{
    if(IsDefined(level.bw_en_fx[key]))
        return level.bw_en_fx[key];
    return key;
}

function glow_think(e)
{
    self endon("death");
    wait(0.2);
    while(IsAlive(self))
    {
        PlayFXOnTag(fx_name(e.fx), self, e.fx_tag);
        if(e.fx_every < 1)
            return;
        wait(e.fx_every);
    }
}

// ---------------------------------------------------------------- abilities (self = the enemy)
function nearest_player(origin, range)
{
    best = undefined;
    bd = range * range;
    p = GetPlayers();
    for(i = 0; i < p.size; i++)
    {
        if(!IsAlive(p[i]) || p[i].sessionstate != "playing")
            continue;
        d = DistanceSquared(origin, p[i].origin);
        if(d <= bd)
        {
            bd = d;
            best = p[i];
        }
    }
    return best;
}

function ability_think(e)
{
    self endon("death");
    every = e.a1;
    if(e.ab == 4)
        every = e.a3;
    if(every < 1)
        every = 1;
    while(IsAlive(self))
    {
        wait(every);
        switch(e.ab)
        {
            case 2:
                level thread fire_pool(self.origin, e.a2, e.a3, e.a4);
                break;
            case 3:
                self shoot(e);
                break;
            case 4:
                if(self.bw_en_shield > 0)
                    PlayFXOnTag(fx_name("shock"), self, "j_spine4");
                break;
            case 5:
                self heal_others(e);
                break;
            case 6:
                self teleport(e);
                break;
        }
    }
}

function fire_pool(origin, lasts, radius, dps)
{
    PlayFX(fx_name("fire"), origin);
    if(lasts < 1)
        lasts = 1;
    for(t = 0; t < lasts; t++)
    {
        p = GetPlayers();
        for(i = 0; i < p.size; i++)
        {
            if(IsAlive(p[i]) && p[i].sessionstate == "playing" && Distance2DSquared(origin, p[i].origin) <= radius * radius)
                p[i] DoDamage(dps, origin);
        }
        wait(1);
    }
}

function shoot(e)
{
    target = nearest_player(self.origin, e.a2);
    if(!IsDefined(target))
        return;
    eye = self.origin + (0, 0, 56);
    aim = target GetEye();
    if(!BulletTracePassed(eye, aim, false, self))
        return;
    PlayFX(fx_name("spark"), eye);
    if(RandomInt(100) < e.a4)
    {
        PlayFX(fx_name("spark"), aim);
        target DoDamage(e.a3, eye, self);
    }
}

function heal_others(e)
{
    z = GetAITeamArray(level.zombie_team);
    healed = 0;
    for(i = 0; i < z.size; i++)
    {
        if(!IsAlive(z[i]) || z[i] == self || DistanceSquared(z[i].origin, self.origin) > e.a2 * e.a2)
            continue;
        mx = z[i].maxhealth;
        if(!IsDefined(mx) || mx < 1)
            continue;
        z[i].health = Int(Min(mx, z[i].health + mx * e.a3 / 100));
        healed++;
    }
    if(healed > 0)
        PlayFX(fx_name("spark"), self.origin + (0, 0, 40));
}

function teleport(e)
{
    target = nearest_player(self.origin, 100000);
    if(!IsDefined(target) || Distance(self.origin, target.origin) <= e.a2)
        return;
    yaw = RandomInt(360);
    spot = target.origin + (Cos(yaw) * e.a3, Sin(yaw) * e.a3, 0);
    pos = GetClosestPointOnNavMesh(spot, 256);
    if(!IsDefined(pos))
        return;
    PlayFX(fx_name("shock"), self.origin);
    self ForceTeleport(pos, self.angles);
    PlayFX(fx_name("shock"), pos);
}

// ---------------------------------------------------------------- damage + death
// level.actor_damage_callbacks: the first one that does not return -1 wins
function actor_damage(inflictor, attacker, damage, flags, meansofdeath, weapon, vpoint, vdir, sHitLoc, psOffsetTime, boneIndex, surfaceType)
{
    if(!IsDefined(self.bw_en_shield) || self.bw_en_shield <= 0 || damage <= 0)
        return -1;
    e = self.bw_en_row;
    take = Int(damage * e.a2 / 100);
    if(take > self.bw_en_shield)
        take = self.bw_en_shield;
    self.bw_en_shield -= take;
    if(self.bw_en_shield <= 0)
        PlayFX(fx_name("shock"), self.origin + (0, 0, 40));
    return Int(Max(1, damage - take));
}

// level.player_damage_callbacks: an enemy's own damage % (-1 = not ours)
function player_damage(eInflictor, eAttacker, iDamage, iDFlags, sMeansOfDeath, weapon, vPoint, vDir, sHitLoc, psOffsetTime)
{
    if(!IsDefined(eAttacker) || !IsDefined(eAttacker.bw_en_row) || eAttacker.bw_en_row.dmg == 100)
        return -1;
    return Int(iDamage * eAttacker.bw_en_row.dmg / 100);
}

// self = the zombie that died
function zombie_died(attacker)
{
    if(!IsDefined(self.bw_en_row))
        return;
    e = self.bw_en_row;
    if(e.points > 0 && IsDefined(attacker) && IsPlayer(attacker))
        attacker zm_score::add_to_player_score(e.points);
    if(e.drop_pct > 0 && RandomInt(100) < e.drop_pct)
        level thread drop(e.drop, self.origin);
    if(e.ab == 1)
        level thread explode(self.origin, e.a1, e.a2);
    if(e.ab == 2 && !(IsDefined(self.damagelocation) && (self.damagelocation == "head" || self.damagelocation == "helmet")))
        level thread fire_pool(self.origin, e.a2 * 2, Int(e.a3 * 1.5), e.a4);
}

function drop(name, origin)
{
    if(name == "*random" || name == "")
    {
        if(!IsDefined(level.zombie_powerup_array) || level.zombie_powerup_array.size < 1)
            return;
        name = level.zombie_powerup_array[RandomInt(level.zombie_powerup_array.size)];
    }
    zm_powerups::specific_powerup_drop(name, origin);
}

function explode(origin, radius, damage)
{
    PlayFX(fx_name("shock"), origin + (0, 0, 30));
    if(radius < 1)
        return;
    p = GetPlayers();
    for(i = 0; i < p.size; i++)
    {
        if(!IsAlive(p[i]) || p[i].sessionstate != "playing")
            continue;
        d = Distance(origin, p[i].origin);
        if(d <= radius)
            p[i] DoDamage(Int(damage * (1 - 0.75 * d / radius)), origin);
    }
}

// ---------------------------------------------------------------- host console
function cmd_think()
{
    level endon("end_game");
    SetDvar("bw_en_cmd", "");
    while(true)
    {
        wait(0.5);
        c = GetDvarString("bw_en_cmd");
        if(c == "")
            continue;
        SetDvar("bw_en_cmd", "");
        t = StrTok(c, " ");
        if(t[0] == "list")
        {
            for(i = 0; i < level.bw_en_list.size; i++)
            {
                e = level.bw_en_list[i];
                IPrintLn(e.id + " (" + e.kind + ") weight " + level.bw_en_w[e.id] + ", alive " + alive_count(e.id));
            }
        }
        else if(t[0] == "round")
        {
            s = "plain round";
            if(IsDefined(level.bw_en_sr))
                s = level.bw_en_sr.name;
            IPrintLn("round " + level.round_number + ": " + s + ", specials left " + level.bw_en_specials_left);
        }
        else if(t[0] == "promote" && t.size > 1 && IsDefined(row(t[1])))
        {
            z = free_zombie(false);
            if(IsDefined(z))
                z promote(t[1]);
        }
    }
}
'''


def make_gsc(data):
    ens = data.get("enemies", [])
    calls, funcs = K.chunk_funcs("rows_enemies", [enemy_lines(e) for e in ens], per_func=12)
    pcalls, pfuncs = K.chunk_funcs("rows_rounds", plan_lines(data), per_func=25)
    extra = sorted({e["bo3_fx"] for e in ens if e.get("bo3_fx")})
    models = sorted({e["bo3_model"] for e in ens if e.get("bo3_model")})
    pre = ['#precache( "fx", "%s" );' % f for f in extra] + ['#precache( "model", "%s" );' % m for m in models]
    st = data.get("settings", {})
    rep = {"@STAMP@": K.stamp(), "@PRECACHE@": "\n".join(pre) or "// (no extra fx / models)",
           "@CAP@": str(max(8, min(64, K.gint(st.get("zombie_cap"), 56)))),
           "@GAP@": str(max(1, K.gint(st.get("special_gap_s"), 8))), "@HARVEST@": HARVEST_MAP,
           "@ROW_CALLS@": calls + "\n" + pcalls, "@ROW_FUNCS@": funcs + "\n" + pfuncs}
    t = GSC
    for k, v in rep.items():
        t = t.replace(k, v)
    # the row functions need their locals declared: "e = en(...)" / "s = sr(...)" are first assignments - fine in GSC
    return t


def mapping(rep, data):
    ens = data.get("enemies", [])
    rep.map("variants (round zombies of a subclass become it)", "partial",
            "a share of the new round zombies (spawn weight) is promoted. BO3 maps spawn plain zombies (+ dogs): every "
            "BO7 subclass but zombie_hellhound (-> archetype zombie_dog) promotes from plain zombies")
    rep.map("specials (extra enemies by the round plan)", "partial",
            "a free round zombie is promoted every special gap (owner's free_zombie); no new AI type is spawned")
    rep.map("bosses + special rounds (hold the round while the boss lives)", "full",
            "promoted round zombies; level.zombie_total kept above 0 while one lives (owner's boss waves)")
    rep.map("health modes stock / bo3 / linear + per player + cap", "full", "maxhealth / health at promote")
    rep.map("speed mix by round (walk / run / sprint / super)", "full",
            "zombie_utility::set_zombie_run_cycle (super_sprint needs the map's super-sprint anims)")
    rep.map("damage dealt to players %", "full", "zm::register_player_damage_callback")
    rep.map("points + power-up drop on kill", "full", "zm_score::add_to_player_score + zm_powerups::specific_powerup_drop "
            "(full_armor has no BO3 power-up: a random one of the map's)")
    rep.map("zombie cap", "partial", "limits our specials; dvar bw_en_cap 1 also raises level.zombie_ai_limit")
    rep.map("glow FX", "partial", "BO7 fx names do not exist in BO3: a BO3 stock fx by ability (fire / sparks), or the "
            "enemy's optional bo3_fx field")
    rep.map("theme (any / star_wars / harvest)", "full", "mapname zm_harvest_feast = harvest; others = Star Wars")
    for ab, (st, how) in ABILITY_MAP.items():
        if ab != "none" and any(e.get("ability") == ab for e in ens):
            rep.map("ability: " + ab, st, how)
    rep.map("BO7 AI types / fallback AI type (aitype, fallback)", "none",
            "BO3 has no BO7 AI types: every enemy is a promoted BO3 round zombie")
    rep.map("BO7 body model (body)", "none", "BO7 models do not exist in BO3; set the optional bo3_model field to an "
            "xmodel your BO3 map loads (the owner's sheets/enemies.json look_model)")
    rep.map("frost weakness (weak_to)", "none", "not done in BO7 either; the owner's Lava Fiends have it in his map")
    rep.map("Star Wars zombies look switch (star_wars_zombies)", "none",
            "BO3 only: the owner's map already dresses its zombies with the real BO3 Star Wars models "
            "(outbreak_zombie_look.gsc) - nothing to port back")


README = r"""# Blackwing enemies for Black Ops III

Generated {stamp} by `tools\enemy_bo3_export.py` (Enemy Maker, **Target: BO3**) from `data\enemies\enemies.json`:
**{n} enemies** ({nv} variants, {ns} specials), **{np} round-plan rows**, **{nsr} special rounds**.
Nothing here was copied into any BO3 map or mod.

{install}
## In game
- On by default; dvar `bw_enemies 0` turns it off. Every enemy is a round zombie promoted by script (the owner's
  `outbreak_enemies.gsc` way): own health, speed, ability, points, power-up drop and glow.
- Special rounds announce themselves; a boss round with "hold" does not end while a boss lives.
- Host console: `/bw_en_cmd "list"`, `"round"`, `"promote <id>"`.
- Other scripts: `zombie zm_bw_enemies::promote("<id>")`, `zm_bw_enemies::alive_count("<id>")`.
- Optional BO3-only fields in enemies.json (BO7 ignores them): `bo3_model` (an xmodel your map loads), `bo3_fx`.
- With the owner's map: his own `outbreak_enemies.gsc` also promotes round zombies; ours skips zombies he already made
  special only if they carry `bw_en_id` - keep one of the two on (or give his specials weight 0 here).

## Limits
- Compiled offline with `acts gscc -g bo3` only (see `bo3_enemies_report.json`); the BO3 linker was **not** run and
  nothing was played in game.
- Damage callbacks: BO3 takes the first callback that does not return -1; ours return -1 when they change nothing.

## How each feature maps to BO3
{table}

## Cannot be ported
{unmappable}
"""


def export(data_json=None, out=None, compile_check=True, log=print):
    out = out or K.default_out(KIND)
    rep = K.Report(KIND, out, log)
    import enemy_build as EB  # read only: data path, load + validate
    data = EB.load(data_json) if data_json else EB.load()
    try:
        errs = [v for v in EB.validate(data) if v[0] == "error"]
    except Exception as ex:  # noqa: BLE001 - validate reads the asset index; never block the BO3 export on it
        errs = []
        rep.warn("Enemy Maker checks could not run: %s" % ex)
    errs = [v for v in errs if "AI type" not in v[2] and "aitype" not in v[2]]   # BO7 asset checks do not apply to BO3
    if errs:
        rep.check("enemies have no errors (Enemy Maker checks)", False, "; ".join("%s: %s" % (w, m) for _l, w, m in errs[:6]))
        log("RESULT " + json.dumps(rep.result()))
        return 1
    K.prepare(out)
    gsc = make_gsc(data)
    gsc_path = K.write(os.path.join(out, "scripts", "zm", GSC_NAME + ".gsc"), gsc)
    K.write(os.path.join(out, "zone", GSC_NAME + ".zone"), K.zone_text("Blackwing enemies (enemy_bo3_export.py)", [GSC_NAME]))
    mapping(rep, data)
    ens = data.get("enemies", [])
    srs = [s for s in data.get("special_rounds", []) if s.get("enabled", True)]
    rep.check("one en() row per enemy", len(re.findall(r"^    e = en\(", gsc, re.M)) == len(ens))
    rep.check("one sr() row per enabled special round", len(re.findall(r"^    s = sr\(", gsc, re.M)) == len(srs))
    rep.check("one plan() row per round-plan row", len(re.findall(r"^    plan\(", gsc, re.M)) == len(data.get("round_plan", [])))
    used = {e.get("ability", "none") for e in ens}
    rep.check("every ability the enemies use is mapped", used <= set(ABILITY_MAP), ", ".join(sorted(used - set(ABILITY_MAP))))
    import enemy_build as EB2
    rep.check("every Enemy Maker ability has a BO3 mapping", set(EB2.ABILITY_NAMES) <= set(ABILITY_MAP))
    bosses = {s.get("boss") for s in srs if s.get("boss")}
    rep.check("every boss is an enemy", bosses <= {e["id"] for e in ens})
    K.common_checks(rep, gsc, gsc_path, out, compile_check)
    readme = README.format(stamp=K.stamp(), n=len(ens), nv=sum(1 for e in ens if e.get("kind") == "variant"),
                           ns=sum(1 for e in ens if e.get("kind") == "special"), np=len(data.get("round_plan", [])),
                           nsr=len(srs), install=K.INSTALL_COMMON.format(gsc=GSC_NAME), table=K.mapping_table(rep),
                           unmappable=K.unmappable_list(rep))
    return K.finish(rep, out, readme, "bo3_enemies_report.json", {"enemies": len(ens)}, log)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing enemies -> Black Ops III (T7) GSC + zone + README")
    ap.add_argument("--out", default=None)
    ap.add_argument("--data", default=None)
    ap.add_argument("--no-compile", action="store_true")
    a = ap.parse_args(argv)
    return export(a.data, a.out, compile_check=not a.no_compile)


if __name__ == "__main__":
    sys.exit(main())
