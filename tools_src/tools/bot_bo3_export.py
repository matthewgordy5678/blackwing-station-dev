r"""bot_bo3_export.py - the Bot Brain Maker's BO3 target (Target: BO3), 12-01. Run with py -3.12.

BO3 Zombies has no ready-made bot TEAMMATES, but the engine's test clients (AddTestClient) work in Zombies: the owner's
BO3 map fills the squad with them (scripts\zm\outbreak_computers.gsc: "computers" that walk, aim and shoot through the
stock bot code once they have a BotSetGoal, buy doors / perks / wall guns with their own points, revive, wander).
So the Bot Brain profiles map onto those COMPUTERS (dvar bw_bb_kind computers, the default) - and, where a map cannot
take more players, onto an AI COMPANION that floats beside each player like the owner's Droid / Grogu Companion perk
(outbreak_perk_effects.gsc droid_think: zaps the nearest zombie, hands over ammo) - dvar bw_bb_kind companion.
BO7 output (bot_brain_core.write_to_mod) is not changed by this file.

    py -3.12 tools\bot_bo3_export.py [--out D:\zm_bo7_staging\bo3_export\bots] [--count 3] [--no-compile]

Output (<out>): scripts\zm\zm_bw_botbrain.gsc, zone\zm_bw_botbrain.zone, README.md, bo3_bots_report.json.
Last line printed: "RESULT <json>".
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

KIND = "bots"
GSC_NAME = "zm_bw_botbrain"
# BO7 perk id -> BO3 perk specialty (given only if the map has that perk: level._custom_perks)
PERK_MAP = {"juggernog": "specialty_armorvest", "quick_revive": "specialty_quickrevive",
            "double_tap": "specialty_doubletap2", "stamin_up": "specialty_staminup", "deadshot": "specialty_deadshot",
            "phd_flopper": "specialty_phdflopper", "widows_wine": "specialty_widowswine",
            "speed_cola": "specialty_fastreload", "mule_kick": "specialty_additionalprimaryweapon",
            "electric_cherry": "specialty_electriccherry"}
# wall tiers -> stock BO3 guns (a wall row's optional "bo3_weapon" wins)
WALL_GUNS = ["smg_standard", "ar_standard", "lmg_light", "shotgun_pump", "ar_accurate", "smg_capacity"]

# Bot Brain field -> (status, how in BO3)
FIELD_MAP = {
    "fol_on": ("full", "BotSetGoal next to the leader when further than the follow distance; catch-up SetOrigin after 4 s far"),
    "fol_d": ("full", "same units; humanness adds 0..2x looseness"),
    "rev_on": ("full", "walks to a downed player (BotSetGoal), then downed zm_laststand::auto_revive(bot) - owner's rescue()"),
    "rev_pri": ("full", "1 = 5 s, 2 = 3 s, 3 = 1.5 s at the downed player before the revive"),
    "rev_max": ("full", "downed players further than this are left to others (BO7 does not read it yet)"),
    "tgt": ("partial", "the stock bot code aims and shoots by itself; we pick the zombie (closest / highest max health / "
                       "nearest the host) and walk the bot to it when it is out of sight range"),
    "sight": ("full", "range our target pick looks in (hotheads x1.2)"),
    "dmg": ("full", "actor damage callback: a computer's hits x this %"),
    "react": ("partial", "delay before a new target changes the bot's walk goal (the stock aim has its own reaction)"),
    "miss": ("full", "actor damage callback: this % of hits only graze (1 damage), x humanness/50"),
    "hum": ("full", "random spreads on follow, reaction, misses, revive look-around, exploring"),
    "buy_on": ("full", "computers are real players with real points (self.score): they pay like players"),
    "b_door": ("partial", "the nearest zombie_door / zombie_debris trigger within 400 gets notify('trigger', bot) - the stock "
                          "door script charges the bot (owner's computers do this); needs an in-game test on your map"),
    "b_wall": ("full", "REAL guns (BO7 only simulates them): the wall tier's BO3 gun via zm_weapons::weapon_give, points paid"),
    "b_perk": ("full", "REAL perks: zm_perks::give_perk(specialty) for the profile's perk order, points paid (map must have the perk)"),
    "b_pap": ("full", "REAL: zm_weapons::get_upgrade_weapon of the held gun given, points paid (owner's computers)"),
    "b_box": ("partial", "simulated like BO7 (+5 % damage, box price paid) - the box needs a player's hands"),
    "lim": ("full", "most points spent in one round"),
    "keep": ("full", "never spends below this"),
    "ret_on": ("full", "BotSetGoal behind its leader (careful ones 15 % earlier)"),
    "ret_hp": ("full", "health % that counts as hurt"),
    "ret_n": ("full", "zombies within 300"),
    "kite_on": ("full", "a crowd around it -> BotSetGoal out to the leader's side"),
    "kite_n": ("full", "train size (hotheads +2)"),
    "kite_r": ("full", "train radius"),
    "pu_on": ("full", "walks over power-ups in reach (touching one picks it up, as for any player)"),
    "pu_r": ("full", "units"),
    "ee_on": ("partial", "while dvar bw_ee_state is set (an Easter egg step runs) it keeps ee_r away from the players; "
                         "only scripts that set bw_ee_state trigger it"),
    "ee_r": ("partial", "units"),
    "chat_on": ("full", "IPrintLn '<bot>: <line>' on events (chatty x2, quiet x0.5)"),
    "chat_pct": ("full", "chance per event + cool-downs chat_cd / chat_gcd"),
    "uns_on": ("full", "hardly moved for N s while away from its leader -> SetOrigin next to the leader"),
    "uns_s": ("full", "seconds"),
    "exp_on": ("full", "REAL walking in BO3 (BO7 only writes the goal): BotSetGoal to a random navmesh point near the leader"),
    "exp_pct": ("full", "chance per calm think (x humanness)"),
    "strafe": ("full", "REAL in BO3: a side-step BotSetGoal next to its target while fighting"),
}
GLOBAL_MAP = {
    "tick_ms": ("full", "brain loop tick"), "max_tick": ("full", "thinks per tick"), "near_ms": ("full", ""),
    "far_ms": ("full", ""), "far_u": ("full", ""), "full_cap": ("full", "slots above get the lite brain (follow + unstuck)"),
    "start_pts": ("full", "a computer's starting points (real score)"), "kill_pts": ("partial", "the stock kill points "
                  "already pay real bots; this is added on top only when > 0"),
    "round_pts": ("full", "points at each new round"), "door_from": ("full", ""), "max_perks": ("full", ""),
    "pbot_rev_s": ("full", "a downed computer revives itself after this many seconds (auto_revive)"),
    "ee_help_default": ("full", ""), "comp_regen": ("full", "health a second"),
    "comp_hp": ("full", "maxhealth of a computer"), "pap_cost": ("full", ""), "pap_mult": ("partial",
                "the upgraded gun is real; this extra % is added in the damage callback"), "pap_from": ("full", ""),
    "box_cost": ("partial", "simulated"), "box_rich": ("partial", "simulated"), "chat_cd": ("full", ""),
    "chat_gcd": ("full", ""), "chat_screen": ("full", "1 = IPrintLn, 0 = nothing on screen"),
    "stall_s": ("full", "watchdog restarts the brain loop"), "out_s": ("partial", "no file writes in BO3 GSC: stats go "
                "to level.bw_bb_stats and /bw_bb_cmd stats"),
}


def gs(v):
    return K.gsc_str(v)


def profile_lines(i, p, fields):
    L = ["    p = prof(%s, %d, %s);" % (gs(p["name"]), K.gint(p.get("mix"), 0), gs(p.get("pers") or "deal"))]
    vals = ["p.%s = %d;" % (k, K.gint(p.get(k), 0)) for k in fields]
    for j in range(0, len(vals), 8):
        L.append("    " + " ".join(vals[j:j + 8]))
    perks = [PERK_MAP[x] for x in p.get("perks", []) if x in PERK_MAP]
    L.append("    p.perks = %s;" % gs(",".join(perks)))
    return L


def data_lines(d, fields, globals_keys):
    L = []
    g = d["globals"]
    gl = ["level.bw_bb_g[%s] = %d;" % (gs(k), K.gint(g.get(k), 0)) for k in globals_keys]
    for j in range(0, len(gl), 6):
        L.append(["    " + " ".join(gl[j:j + 6])])
    for i, p in enumerate(d["profiles"], 1):
        L.append(profile_lines(i, p, fields))
    names = [p["name"] for p in d["profiles"]]
    a = d["assign"]
    L.append(["    level.bw_bb_assign = %s;" % gs(a.get("mode", "all")),
              "    level.bw_bb_as_all = %d;" % (names.index(a["all"]) if a.get("all") in names else 0),
              "    level.bw_bb_as_role = %s;" % gs(",".join(str(names.index(x)) if x in names else "0" for x in (a.get("role") or [])[:4])),
              "    level.bw_bb_pers_order = %s;" % gs(",".join(d.get("personality_order") or ["chatty", "hothead", "careful", "quiet"]))])
    for s, pn in sorted((a.get("slots") or {}).items(), key=lambda kv: K.gint(kv[0])):
        if pn in names:
            L.append(["    level.bw_bb_as_slot[%d] = %d;" % (K.gint(s), names.index(pn))])
    for x in d.get("perks", []):
        L.append(["    perk(%s, %s, %d);" % (gs(x["id"]), gs(PERK_MAP.get(x["id"], "")), K.gint(x.get("cost"), 0))])
    for i, w in enumerate(d.get("walls", [])):
        gun = w.get("bo3_weapon") or WALL_GUNS[min(i, len(WALL_GUNS) - 1)]
        L.append(["    wall(%s, %s, %d, %d, %d);" % (gs(w.get("name", "")), gs(gun), K.gint(w.get("cost")), K.gint(w.get("dmg")),
                                                  K.gint(w.get("from"), 1))])
    for ev, lines in (d.get("chat") or {}).items():
        lines = [str(x) for x in lines if str(x).strip()]
        if lines:
            L.append(["    level.bw_bb_chat[%s] = %s;" % (gs(ev), gs("~".join(lines)[:900]))])
    return L


GSC = r'''// Blackwing Bot Brain for Black Ops III (T7). GENERATED by blackwing_bo7_prototype\tools\bot_bo3_export.py from
// data\bots\brain.json (the Bot Brain Maker's data, Target: BO3) on @STAMP@ - edit the profiles there, not here.
// BO3 Zombies has no bot teammates of its own; the engine's TEST CLIENTS work in Zombies (the owner's BO3 map fills the
// squad with them: scripts\zm\outbreak_computers.gsc). Two kinds (dvar bw_bb_kind):
//   computers (default)  AddTestClient players with a Bot Brain profile: the stock bot code aims and shoots, this brain
//                        gives them goals (BotSetGoal), revives, retreats, kites, buys REAL perks / wall guns / Pack-a-Punch
//                        with their own points, opens doors, picks up power-ups, chats.
//   companion            no extra players (a full lobby, or a map that cannot take more): an AI companion floats beside
//                        each player like the owner's Droid / Grogu Companion perk - zaps zombies, hands over ammo,
//                        revives its player (profile: dmg, sight, rev_on / rev_pri, chat)
// dvars: bw_botbrain 0 = off; bw_bb_count N computers (default @COUNT@); bw_bb_kind computers | companion;
//        bw_bb_companion_model <xmodel> (default tag_origin = only the glow); bw_ee_state (EE helper)
// Host console: /bw_bb_cmd "add 2", "remove 1", "stats", "profile <n>" (every computer uses profile n)
// No #insert / macros, no [] literals, no foreach: the file also compiles with acts gscc -g bo3 (the offline check).
// Do not run it together with the owner's own computers (outbreak_computers.gsc): use one of the two.
#using scripts\codescripts\struct;
#using scripts\shared\array_shared;
#using scripts\shared\callbacks_shared;
#using scripts\shared\flag_shared;
#using scripts\shared\laststand_shared;
#using scripts\shared\system_shared;
#using scripts\shared\util_shared;
#using scripts\zm\_zm;
#using scripts\zm\_zm_laststand;
#using scripts\zm\_zm_perks;
#using scripts\zm\_zm_score;
#using scripts\zm\_zm_spawner;
#using scripts\zm\_zm_utility;
#using scripts\zm\_zm_weapons;

#precache( "fx", "electric/fx_elec_sparks_burst_sm_circuit_os" );
#precache( "fx", "electric/fx_elec_sparks_burst_xlg_os" );

#namespace zm_bw_botbrain;

function autoexec __init__sytem__()
{
    system::register("zm_bw_botbrain", &__init__, &__main__, undefined);
}

function __init__()
{
    level.bw_bb_g = array();
    level.bw_bb_profiles = array();
    level.bw_bb_as_slot = array();
    level.bw_bb_perks = array();
    level.bw_bb_walls = array();
    level.bw_bb_chat = array();
    level.bw_bb_bots = array();
    level.bw_bb_companions = array();
    level.bw_bb_stats = SpawnStruct();
    level.bw_bb_stats.revives = 0;
    level.bw_bb_stats.spent = 0;
    level.bw_bb_stats.deaths = 0;
    level.bw_bb_stats.teleports = 0;
    level.bw_bb_stats.retreats = 0;
    level.bw_bb_stats.perks = 0;
    level.bw_bb_stats.doors = 0;
    level.bw_bb_stats.zaps = 0;
    level.bw_bb_next_chat = 0;
    level.bw_bb_fx = "electric/fx_elec_sparks_burst_sm_circuit_os";
    rows();
    callback::on_spawned(&on_player_spawned);
    callback::on_laststand(&on_down);
    zm::register_actor_damage_callback(&actor_damage);
}

function __main__()
{
    if(GetDvarString("bw_botbrain") == "0")
        return;
    level flag::wait_till("initial_blackscreen_passed");
    kind = GetDvarString("bw_bb_kind");
    if(kind == "")
        kind = "@KIND@";
    level.bw_bb_kind = kind;
    level thread cmd_think();
    level thread round_watch();
    if(kind == "companion")
    {
        level thread companions_think();
        return;
    }
    n = GetDvarInt("bw_bb_count", @COUNT@);
    for(i = 0; i < n; i++)
    {
        add_computer();
        wait(0.5);
    }
    level thread brain_loop();
}

// ---------------------------------------------------------------- the data (generated)
function prof(name, mix, pers)
{
    p = SpawnStruct();
    p.name = name;
    p.mix = mix;
    p.pers = pers;
    level.bw_bb_profiles[level.bw_bb_profiles.size] = p;
    return p;
}

function perk(id, spec, cost)
{
    k = SpawnStruct();
    k.id = id;
    k.spec = spec;
    k.cost = cost;
    level.bw_bb_perks[level.bw_bb_perks.size] = k;
}

function wall(name, gun, cost, dmg, from)
{
    w = SpawnStruct();
    w.name = name;
    w.gun = gun;
    w.cost = cost;
    w.dmg = dmg;
    w.from = from;
    level.bw_bb_walls[level.bw_bb_walls.size] = w;
}

function rows()
{
@ROW_CALLS@
}

@ROW_FUNCS@
function g(key)
{
    if(IsDefined(level.bw_bb_g[key]))
        return level.bw_bb_g[key];
    return 0;
}

function perk_cost(spec)
{
    for(i = 0; i < level.bw_bb_perks.size; i++)
    {
        if(level.bw_bb_perks[i].spec == spec)
            return level.bw_bb_perks[i].cost;
    }
    return 2500;
}

// ---------------------------------------------------------------- profiles + personality
function profile_for(slot)
{
    np = level.bw_bb_profiles.size;
    idx = level.bw_bb_as_all;
    if(level.bw_bb_assign == "random")
    {
        total = 0;
        for(i = 0; i < np; i++)
            total += level.bw_bb_profiles[i].mix;
        if(total > 0)
        {
            roll = RandomInt(total);
            for(i = 0; i < np; i++)
            {
                roll -= level.bw_bb_profiles[i].mix;
                if(roll < 0)
                {
                    idx = i;
                    break;
                }
            }
        }
    }
    else if(level.bw_bb_assign == "role")
    {
        roles = StrTok(level.bw_bb_as_role, ",");
        if(roles.size > 0)
            idx = Int(roles[(slot - 1) % roles.size]);
    }
    else if(level.bw_bb_assign == "slots" && IsDefined(level.bw_bb_as_slot[slot]))
        idx = level.bw_bb_as_slot[slot];
    if(idx < 0 || idx >= np)
        idx = 0;
    return level.bw_bb_profiles[idx];
}

function personality_for(p, slot)
{
    if(p.pers != "deal")
        return p.pers;
    order = StrTok(level.bw_bb_pers_order, ",");
    if(order.size < 1)
        return "chatty";
    return order[(slot - 1) % order.size];
}

// ---------------------------------------------------------------- computers (test clients)
function add_computer()
{
    bot = AddTestClient();
    if(!IsDefined(bot))
    {
        IPrintLn("^3Bot Brain:^7 no free player slot for a computer (bw_bb_kind companion works without one)");
        return undefined;
    }
    bot.pers["isBot"] = true;
    bot.bw_bb = true;
    slot = level.bw_bb_bots.size + 1;
    bot.bw_bb_slot = slot;
    bot.bw_bb_p = profile_for(slot);
    bot.bw_bb_pers = personality_for(bot.bw_bb_p, slot);
    bot.bw_bb_loose = RandomFloat(2.0) * bot.bw_bb_p.hum / 100;
    bot.bw_bb_spent_round = 0;
    bot.bw_bb_box = 0;
    bot.bw_bb_pap = false;
    bot.bw_bb_next_think = 0;
    bot.bw_bb_next_chat = 0;
    bot.bw_bb_far_since = 0;
    bot.bw_bb_last_pos = (0, 0, 0);
    bot.bw_bb_still_since = 0;
    bot.bw_bb_down_since = 0;
    level.bw_bb_bots[level.bw_bb_bots.size] = bot;
    return bot;
}

function remove_computer()
{
    if(level.bw_bb_bots.size < 1)
        return;
    bot = level.bw_bb_bots[level.bw_bb_bots.size - 1];
    ArrayRemoveValue(level.bw_bb_bots, bot);
    if(IsDefined(bot))
    {
        bot TakeAllWeapons();
        Kick(bot GetEntityNumber(), "EXE_PLAYERKICKED");
    }
}

function on_player_spawned()
{
    if(!(IsDefined(self.bw_bb) && self.bw_bb))
        return;
    self.bw_bb_down_since = 0;
    if(g("comp_hp") > 0)
    {
        self.maxhealth = g("comp_hp");
        self.health = self.maxhealth;
    }
    if(!(IsDefined(self.bw_bb_joined) && self.bw_bb_joined))
    {
        self.bw_bb_joined = true;
        if(g("start_pts") > self.score)
            self zm_score::add_to_player_score(g("start_pts") - self.score);
        self chat("joined");
    }
}

function is_bot(p)
{
    return IsDefined(p) && IsDefined(p.bw_bb) && p.bw_bb;
}

function humans()
{
    out = array();
    p = GetPlayers();
    for(i = 0; i < p.size; i++)
    {
        if(!is_bot(p[i]) && !p[i] IsTestClient())
            out[out.size] = p[i];
    }
    return out;
}

function is_down(p)
{
    return p laststand::player_is_in_laststand();
}

function leader_of(bot)
{
    h = humans();
    best = undefined;
    bd = 0;
    for(i = 0; i < h.size; i++)
    {
        if(h[i].sessionstate != "playing")
            continue;
        if(bot.bw_bb_p.tgt == 3 && h[i] IsHost())
            return h[i];
        d = DistanceSquared(bot.origin, h[i].origin);
        if(!IsDefined(best) || d < bd)
        {
            best = h[i];
            bd = d;
        }
    }
    return best;
}

function zombies_near(origin, radius)
{
    out = array();
    z = GetAITeamArray(level.zombie_team);
    for(i = 0; i < z.size; i++)
    {
        if(IsAlive(z[i]) && DistanceSquared(origin, z[i].origin) <= radius * radius)
            out[out.size] = z[i];
    }
    return out;
}

function go_to(spot, radius)
{
    pos = GetClosestPointOnNavMesh(spot, 256);
    if(!IsDefined(pos))
        pos = spot;
    self BotSetGoal(pos, radius);
}

function teleport_near(p)
{
    yaw = RandomInt(360);
    pos = GetClosestPointOnNavMesh(p.origin + (Cos(yaw) * 80, Sin(yaw) * 80, 0), 200);
    if(!IsDefined(pos))
        return;
    self SetOrigin(pos);
    level.bw_bb_stats.teleports++;
}

// one level loop for every computer (the BO7 brain's budget: max_tick thinks per tick, near / far timing)
function brain_loop()
{
    level endon("end_game");
    level notify("bw_bb_brain");
    level endon("bw_bb_brain");
    level thread watchdog();
    tick = g("tick_ms");
    if(tick < 100)
        tick = 250;
    while(true)
    {
        level.bw_bb_beat = GetTime();
        done = 0;
        for(i = 0; i < level.bw_bb_bots.size && done < g("max_tick"); i++)
        {
            bot = level.bw_bb_bots[i];
            if(!IsDefined(bot) || GetTime() < bot.bw_bb_next_think)
                continue;
            bot think();
            done++;
        }
        wait(tick / 1000);
    }
}

function watchdog()
{
    level endon("end_game");
    level endon("bw_bb_brain");
    stall = g("stall_s");
    if(stall < 3)
        stall = 10;
    while(true)
    {
        wait(stall);
        if(IsDefined(level.bw_bb_beat) && GetTime() - level.bw_bb_beat > stall * 1000)
        {
            level thread brain_loop();
            return;
        }
    }
}

// self = a computer
function think()
{
    p = self.bw_bb_p;
    leader = leader_of(self);
    far = IsDefined(leader) && Distance(self.origin, leader.origin) > g("far_u");
    if(far)
        self.bw_bb_next_think = GetTime() + g("far_ms");
    else
        self.bw_bb_next_think = GetTime() + g("near_ms");
    if(self.sessionstate != "playing")
        return;
    if(is_down(self))
    {
        if(self.bw_bb_down_since == 0)
            self.bw_bb_down_since = GetTime();
        if(g("pbot_rev_s") > 0 && GetTime() - self.bw_bb_down_since > g("pbot_rev_s") * 1000)
        {
            self.bw_bb_down_since = 0;
            self zm_laststand::auto_revive(self);
        }
        return;
    }
    self.bw_bb_down_since = 0;
    if(g("comp_regen") > 0 && self.health < self.maxhealth)
        self.health = Int(Min(self.maxhealth, self.health + g("comp_regen") * (g("near_ms") / 1000)));
    if(!IsDefined(leader))
        return;
    lite = self.bw_bb_slot > g("full_cap") && g("full_cap") > 0;
    if(!lite && p.rev_on && self revive_step(p))
        return;
    near = zombies_near(self.origin, 300);
    hp_pct = Int(100 * self.health / Max(1, self.maxhealth));
    ret_hp = p.ret_hp;
    if(self.bw_bb_pers == "careful")
        ret_hp = Int(ret_hp * 1.15);
    if(!lite && p.ret_on && hp_pct < ret_hp && near.size >= p.ret_n)
    {
        back = AnglesToForward(leader GetPlayerAngles()) * -120;
        self go_to(leader.origin + back, 64);
        level.bw_bb_stats.retreats++;
        self chat("retreat");
        return;
    }
    kite_n = p.kite_n;
    if(self.bw_bb_pers == "hothead")
        kite_n += 2;
    if(!lite && p.kite_on && zombies_near(self.origin, p.kite_r).size >= kite_n)
    {
        side = AnglesToRight(leader GetPlayerAngles()) * 160;
        self go_to(leader.origin + side, 64);
        return;
    }
    if(!lite)
    {
        if(p.buy_on)
            self buy_step(p);
        if(p.pu_on)
            self powerup_step(p);
        if(p.ee_on && self ee_step(p, leader))
            return;
        target = self pick_target(p, leader);
        if(IsDefined(target))
        {
            self fight_step(p, target);
            return;
        }
    }
    self follow_step(p, leader);
    if(p.uns_on)
        self unstuck_step(p, leader);
    if(!lite && p.exp_on && RandomInt(100) < Int(p.exp_pct * p.hum / 50))
        self go_to(leader.origin + (RandomIntRange(-400, 400), RandomIntRange(-400, 400), 0), 96);
}

function revive_step(p)
{
    h = humans();
    for(i = 0; i < h.size; i++)
    {
        downed = h[i];
        if(!is_down(downed) || Distance(self.origin, downed.origin) > p.rev_max)
            continue;
        if(Distance(self.origin, downed.origin) > 72)
        {
            self go_to(downed.origin, 32);
            self.bw_bb_rev_at = 0;
            return true;
        }
        wait_ms = 3000;
        if(p.rev_pri == 1)
            wait_ms = 5000;
        else if(p.rev_pri == 3)
            wait_ms = 1500;
        wait_ms += RandomInt(Int(10 * p.hum) + 1);
        if(!IsDefined(self.bw_bb_rev_at) || self.bw_bb_rev_at == 0)
            self.bw_bb_rev_at = GetTime() + wait_ms;
        if(GetTime() >= self.bw_bb_rev_at)
        {
            self.bw_bb_rev_at = 0;
            downed zm_laststand::auto_revive(self);
            level.bw_bb_stats.revives++;
            self chat("player_revived");
        }
        return true;
    }
    return false;
}

function pick_target(p, leader)
{
    sight = p.sight;
    if(self.bw_bb_pers == "hothead")
        sight = Int(sight * 1.2);
    z = zombies_near(self.origin, sight);
    if(z.size < 1)
        return undefined;
    best = z[0];
    for(i = 1; i < z.size; i++)
    {
        if(p.tgt == 2)
        {
            if(z[i].maxhealth > best.maxhealth)
                best = z[i];
        }
        else if(p.tgt == 3)
        {
            if(DistanceSquared(z[i].origin, leader.origin) < DistanceSquared(best.origin, leader.origin))
                best = z[i];
        }
        else if(DistanceSquared(z[i].origin, self.origin) < DistanceSquared(best.origin, self.origin))
            best = z[i];
    }
    return best;
}

function fight_step(p, target)
{
    if(!IsDefined(self.bw_bb_target) || self.bw_bb_target != target)
    {
        self.bw_bb_target = target;
        self.bw_bb_target_at = GetTime() + p.react + RandomInt(Int(p.react * p.hum / 100) + 1);
    }
    if(GetTime() < self.bw_bb_target_at)
        return;
    if(p.strafe)
    {
        side = AnglesToRight(VectorToAngles(target.origin - self.origin)) * RandomIntRange(-120, 120);
        self go_to(self.origin + side, 48);
    }
    else if(Distance(self.origin, target.origin) > 400)
        self go_to(target.origin, 300);
}

function follow_step(p, leader)
{
    d = Distance(self.origin, leader.origin);
    want = Int(p.fol_d * (1 + self.bw_bb_loose));
    if(!p.fol_on || d <= want)
    {
        self.bw_bb_far_since = 0;
        return;
    }
    self go_to(leader.origin, 128);
    if(self.bw_bb_far_since == 0)
        self.bw_bb_far_since = GetTime();
    if(GetTime() - self.bw_bb_far_since > 4000 && zombies_near(self.origin, 400).size == 0)
    {
        self teleport_near(leader);
        self.bw_bb_far_since = 0;
    }
}

function unstuck_step(p, leader)
{
    if(Distance(self.origin, self.bw_bb_last_pos) > 32 || Distance(self.origin, leader.origin) < 300)
    {
        self.bw_bb_last_pos = self.origin;
        self.bw_bb_still_since = GetTime();
        return;
    }
    if(GetTime() - self.bw_bb_still_since > p.uns_s * 1000)
    {
        self teleport_near(leader);
        self.bw_bb_still_since = GetTime();
    }
}

function ee_step(p, leader)
{
    st = GetDvarString("bw_ee_state");
    if(st == "" || st == "0")
        return false;
    h = humans();
    for(i = 0; i < h.size; i++)
    {
        if(Distance(self.origin, h[i].origin) < p.ee_r)
        {
            away = VectorNormalize(self.origin - h[i].origin) * (p.ee_r + 60);
            self go_to(h[i].origin + away, 48);
            return true;
        }
    }
    return false;
}

function powerup_step(p)
{
    if(!IsDefined(level.active_powerups))
        return;
    for(i = 0; i < level.active_powerups.size; i++)
    {
        pu = level.active_powerups[i];
        if(IsDefined(pu) && Distance(self.origin, pu.origin) <= p.pu_r)
        {
            self go_to(pu.origin, 16);
            self chat("powerup");
            return;
        }
    }
}

// ---------------------------------------------------------------- buying (real points)
function can_spend(p, cost)
{
    return self.score - cost >= p.keep && self.bw_bb_spent_round + cost <= p.lim;
}

function pay(cost)
{
    self zm_score::minus_to_player_score(cost);
    self.bw_bb_spent_round += cost;
    level.bw_bb_stats.spent += cost;
}

function buy_step(p)
{
    rn = 1;
    if(IsDefined(level.round_number))
        rn = level.round_number;
    if(zombies_near(self.origin, 250).size > 0)
        return;
    held = 0;
    if(IsDefined(self.num_perks))
        held = self.num_perks;
    if(p.b_perk && held < g("max_perks"))
    {
        list = StrTok(p.perks, ",");
        for(i = 0; i < list.size; i++)
        {
            spec = list[i];
            if(self HasPerk(spec) || !IsDefined(level._custom_perks) || !IsDefined(level._custom_perks[spec]))
                continue;
            cost = perk_cost(spec);
            if(self can_spend(p, cost))
            {
                self pay(cost);
                self zm_perks::give_perk(spec, false);
                level.bw_bb_stats.perks++;
                self chat("perk_bought");
            }
            return;
        }
    }
    if(p.b_wall)
    {
        for(i = level.bw_bb_walls.size - 1; i >= 0; i--)
        {
            w = level.bw_bb_walls[i];
            if(rn < w.from)
                continue;
            gun = GetWeapon(w.gun);
            if(!IsDefined(gun) || gun == level.weaponNone || self HasWeapon(gun))
                break;
            if(self can_spend(p, w.cost))
            {
                self pay(w.cost);
                self zm_weapons::weapon_give(gun);
                self SwitchToWeapon(gun);
            }
            break;
        }
    }
    if(p.b_pap && !self.bw_bb_pap && rn >= g("pap_from") && self can_spend(p, g("pap_cost")))
    {
        w = self GetCurrentWeapon();
        up = zm_weapons::get_upgrade_weapon(w, false);
        if(IsDefined(up) && up != level.weaponNone && up != w)
        {
            self pay(g("pap_cost"));
            self TakeWeapon(w);
            self zm_weapons::weapon_give(up);
            self SwitchToWeapon(up);
            self.bw_bb_pap = true;
            self chat("pap");
        }
    }
    if(p.b_box && self.score >= g("box_rich") && self can_spend(p, g("box_cost")) && RandomInt(100) < 10)
    {
        self pay(g("box_cost"));
        self.bw_bb_box += 5;
    }
    if(p.b_door && rn >= g("door_from"))
        self door_step(p);
}

function door_step(p)
{
    names = array("zombie_door", "zombie_debris");
    for(n = 0; n < names.size; n++)
    {
        doors = GetEntArray(names[n], "targetname");
        for(i = 0; i < doors.size; i++)
        {
            d = doors[i];
            if(!IsDefined(d) || Distance(self.origin, d.origin) > 400)
                continue;
            cost = 1000;
            if(IsDefined(d.zombie_cost))
                cost = d.zombie_cost;
            if(!self can_spend(p, cost))
                return;
            self.bw_bb_spent_round += cost;
            d notify("trigger", self);
            level.bw_bb_stats.doors++;
            self chat("door");
            return;
        }
    }
}

// ---------------------------------------------------------------- damage (a computer's or a companion's hits)
function actor_damage(inflictor, attacker, damage, flags, meansofdeath, weapon, vpoint, vdir, sHitLoc, psOffsetTime, boneIndex, surfaceType)
{
    if(!is_bot(attacker) || !IsDefined(attacker.bw_bb_p))
        return -1;
    p = attacker.bw_bb_p;
    if(RandomInt(100) < Int(p.miss * p.hum / 50))
        return 1;
    pct = p.dmg + attacker.bw_bb_box;
    if(attacker.bw_bb_pap)
        pct = Int(pct * g("pap_mult") / 100);
    if(pct == 100)
        return -1;
    return Int(Max(1, damage * pct / 100));
}

// ---------------------------------------------------------------- chat + events
function chat(ev)
{
    if(!IsDefined(self.bw_bb_p) || !self.bw_bb_p.chat_on || !IsDefined(level.bw_bb_chat[ev]) || g("chat_screen") < 1)
        return;
    pct = self.bw_bb_p.chat_pct;
    if(self.bw_bb_pers == "chatty")
        pct = pct * 2;
    else if(self.bw_bb_pers == "quiet")
        pct = Int(pct / 2);
    if(RandomInt(100) >= pct || GetTime() < level.bw_bb_next_chat || GetTime() < self.bw_bb_next_chat)
        return;
    lines = StrTok(level.bw_bb_chat[ev], "~");
    if(lines.size < 1)
        return;
    level.bw_bb_next_chat = GetTime() + g("chat_gcd") * 1000;
    self.bw_bb_next_chat = GetTime() + g("chat_cd") * 1000;
    who = "Companion";
    if(IsDefined(self.name))
        who = self.name;
    IPrintLn("^5" + who + "^7: " + lines[RandomInt(lines.size)]);
}

// callback::on_laststand, self = the player who went down
function on_down()
{
    if(is_bot(self))
    {
        level.bw_bb_stats.deaths++;
        self chat("computer_down");
        return;
    }
    for(i = 0; i < level.bw_bb_bots.size; i++)
    {
        if(IsDefined(level.bw_bb_bots[i]))
        {
            level.bw_bb_bots[i] chat("player_down");
            return;
        }
    }
}

function round_watch()
{
    level endon("end_game");
    seen = 0;
    while(true)
    {
        wait(1);
        if(!IsDefined(level.round_number) || level.round_number == seen)
            continue;
        seen = level.round_number;
        for(i = 0; i < level.bw_bb_bots.size; i++)
        {
            bot = level.bw_bb_bots[i];
            if(!IsDefined(bot))
                continue;
            bot.bw_bb_spent_round = 0;
            if(seen > 1 && g("round_pts") > 0)
                bot zm_score::add_to_player_score(g("round_pts"));
            if(i == 0)
                bot chat("round_start");
        }
    }
}

// ---------------------------------------------------------------- companions (bw_bb_kind companion)
function companions_think()
{
    level endon("end_game");
    while(true)
    {
        h = humans();
        for(i = 0; i < h.size; i++)
        {
            if(!IsDefined(h[i].bw_bb_companion))
                h[i] thread companion_start(level.bw_bb_profiles[level.bw_bb_as_all], i + 1);
        }
        wait(2);
    }
}

// self = a human player: the owner's droid_think (outbreak_perk_effects.gsc), with a Bot Brain profile
function companion_start(p, slot)
{
    self endon("disconnect");
    model = GetDvarString("bw_bb_companion_model");
    if(model == "")
        model = "tag_origin";
    c = Spawn("script_model", self.origin + (0, 0, 62));
    c SetModel(model);
    c.bw_bb = true;
    c.bw_bb_p = p;
    c.bw_bb_pers = personality_for(p, slot);
    c.bw_bb_box = 0;
    c.bw_bb_pap = false;
    c.bw_bb_next_chat = 0;
    c.name = "Companion";
    self.bw_bb_companion = c;
    level.bw_bb_companions[level.bw_bb_companions.size] = c;
    next_zap = GetTime() + 1500;
    next_ammo = GetTime() + 30000;
    down_at = 0;
    while(IsDefined(self) && IsDefined(c))
    {
        right = AnglesToRight((0, self GetPlayerAngles()[1], 0));
        c MoveTo(self.origin + (right * 34) + (0, 0, 48), 0.2);
        wait(0.2);
        if(self.sessionstate != "playing")
            continue;
        if(is_down(self))
        {
            if(!p.rev_on)
                continue;
            if(down_at == 0)
                down_at = GetTime();
            need = 3000;
            if(p.rev_pri == 1)
                need = 5000;
            else if(p.rev_pri == 3)
                need = 1500;
            if(GetTime() - down_at >= need)
            {
                down_at = 0;
                self zm_laststand::auto_revive(self);
                level.bw_bb_stats.revives++;
                c chat("player_revived");
            }
            continue;
        }
        down_at = 0;
        if(GetTime() >= next_zap)
        {
            next_zap = GetTime() + 1500 + RandomInt(Int(p.react) + 1);
            c companion_zap(self, p);
        }
        if(GetTime() >= next_ammo)
        {
            next_ammo = GetTime() + 30000;
            w = self GetCurrentWeapon();
            if(IsDefined(w) && w != level.weaponNone && w.clipSize > 0)
                self SetWeaponAmmoStock(w, self GetWeaponAmmoStock(w) + w.clipSize);
        }
    }
    if(IsDefined(c))
        c Delete();
}

// self = the companion
function companion_zap(owner, p)
{
    z = zombies_near(self.origin, p.sight);
    if(z.size < 1)
        return;
    t = z[0];
    for(i = 1; i < z.size; i++)
    {
        if(DistanceSquared(z[i].origin, self.origin) < DistanceSquared(t.origin, self.origin))
            t = z[i];
    }
    PlayFX(level.bw_bb_fx, self.origin);
    PlayFX(level.bw_bb_fx, t.origin + (0, 0, 40));
    if(RandomInt(100) < Int(p.miss * p.hum / 50))
        return;
    dmg = 150;
    if(IsDefined(level.round_number))
        dmg += 50 * level.round_number;
    dmg = Int(Max(1, dmg * p.dmg / 100));
    t DoDamage(dmg, self.origin, owner);    // the kill counts for its player (profile dmg % / miss applied here)
    level.bw_bb_stats.zaps++;
}

// ---------------------------------------------------------------- host console
function cmd_think()
{
    level endon("end_game");
    SetDvar("bw_bb_cmd", "");
    while(true)
    {
        wait(0.5);
        c = GetDvarString("bw_bb_cmd");
        if(c == "")
            continue;
        SetDvar("bw_bb_cmd", "");
        t = StrTok(c, " ");
        n = 1;
        if(t.size > 1)
            n = Int(t[1]);
        if(t[0] == "add")
        {
            for(i = 0; i < n; i++)
            {
                add_computer();
                wait(0.5);
            }
            level thread brain_loop();
        }
        else if(t[0] == "remove")
        {
            for(i = 0; i < n; i++)
                remove_computer();
        }
        else if(t[0] == "profile" && n >= 1 && n <= level.bw_bb_profiles.size)
        {
            for(i = 0; i < level.bw_bb_bots.size; i++)
            {
                if(IsDefined(level.bw_bb_bots[i]))
                    level.bw_bb_bots[i].bw_bb_p = level.bw_bb_profiles[n - 1];
            }
        }
        else if(t[0] == "stats")
        {
            s = level.bw_bb_stats;
            IPrintLn("Bot Brain: " + level.bw_bb_bots.size + " computers, " + level.bw_bb_companions.size + " companions, revives "
                + s.revives + ", spent " + s.spent + ", perks " + s.perks + ", doors " + s.doors + ", downs " + s.deaths
                + ", teleports " + s.teleports + ", retreats " + s.retreats + ", zaps " + s.zaps);
        }
    }
}
'''


def make_gsc(d, count=3, kind="computers", fields=None, globals_keys=None):
    calls, funcs = K.chunk_funcs("rows_brain", data_lines(d, fields, globals_keys), per_func=20)
    rep = {"@STAMP@": K.stamp(), "@COUNT@": str(int(count)), "@KIND@": kind, "@ROW_CALLS@": calls, "@ROW_FUNCS@": funcs}
    t = GSC
    for k, v in rep.items():
        t = t.replace(k, v)
    return t


def mapping(rep, d, fields, globals_keys):
    rep.map("bot players", "partial", "BO3 Zombies has no bot teammates of its own; the engine's test clients "
            "(AddTestClient) are used as computers, exactly as the owner's BO3 map does (outbreak_computers.gsc). "
            "A full lobby / a map without free slots: bw_bb_kind companion (owner's Droid Companion style)")
    for k in fields:
        st, how = FIELD_MAP.get(k, ("none", "no BO3 code for this field"))
        rep.map("profile field %s (%s)" % (k, k), st, how)
    for k in globals_keys:
        st, how = GLOBAL_MAP.get(k, ("none", "no BO3 code for this setting"))
        rep.map("global %s" % k, st, how)
    rep.map("assign modes all / random / role / slots", "full", "profile_for(slot)")
    rep.map("assign mode era + per-computer heroes (assign.heroes)", "none",
            "BO7 hero bodies / eras do not exist in BO3; era falls back to the 'all' profile. The owner's BO3 map "
            "dresses its computers itself (outbreak_heroes.gsc, dvar outbreak_bot_hero_<n>)")
    rep.map("personalities deal / chatty / hothead / careful / quiet", "full", "same rules")
    rep.map("perks (effect health / damage / regen / revive)", "full", "REAL BO3 perks instead of BO7's simulated buffs: "
            + ", ".join("%s -> %s" % (k, v) for k, v in PERK_MAP.items() if k in {x["id"] for x in d.get("perks", [])}))
    bad = [x["id"] for x in d.get("perks", []) if x["id"] not in PERK_MAP]
    if bad:
        rep.map("perks without a BO3 perk: " + ", ".join(bad), "none", "no BO3 specialty known; skipped")
    rep.map("wall guns tiers", "full", "REAL stock BO3 guns per tier (" + ", ".join(WALL_GUNS[:len(d.get("walls", []))])
            + "; a wall row's bo3_weapon field wins)")
    rep.map("chat lines", "full", "IPrintLn")
    rep.map("chat sounds / hero voice lines (chat_sounds, hero_voice)", "none",
            "BO7 sound aliases do not exist in BO3; the owner's map plays its own hero voices (outbreak_cvox.gsc)")
    rep.map("results file (kronos\\blackwing_botbrain_out\\results.json)", "none",
            "BO3 GSC cannot write files: level.bw_bb_stats + /bw_bb_cmd stats instead")
    rep.map("Test in BO7 switch file / Kronos store", "none", "BO3 reads the generated GSC (data baked in at export); "
            "dvars bw_botbrain / bw_bb_count / bw_bb_kind are the switches")
    rep.map("BO7 player-kind bots (switch --kind player / player_tc, rigs, looks)", "none",
            "BO7 Kronos only (agent / player rigs); in BO3 every computer is a real test-client player")
    rep.map("up to 250 computers", "partial", "BO3: only free player slots (4 stock, 18 in the owner's map with "
            "outbreak_extra_players); bw_bb_kind companion has no limit")


README = r"""# Blackwing Bot Brain for Black Ops III

Generated {stamp} by `tools\bot_bo3_export.py` (Bot Brain Maker, **Target: BO3**) from `data\bots\brain.json`:
**{np} profiles** ({names}), {nperk} perks, {nwall} wall tiers, {nchat} chat events. Nothing here was copied into any
BO3 map or mod.

**BO3 has no bot teammates of its own.** The engine's test clients (`AddTestClient`) do work in Zombies - the owner's
BO3 map fills its squad with them (`scripts\zm\outbreak_computers.gsc`) - so the profiles drive those **computers**.
Where no player slot is free, `bw_bb_kind companion` gives every player an **AI companion** like the owner's Droid /
Grogu Companion perk (zaps zombies, hands over ammo, revives its player).

{install}
## In game
- dvars: `bw_botbrain 0` off; `bw_bb_count {count}` computers at the start; `bw_bb_kind computers|companion`;
  `bw_bb_companion_model <xmodel>` (default `tag_origin` = just the spark glow).
- Host console: `/bw_bb_cmd "add 2"`, `"remove 1"`, `"stats"`, `"profile <n>"`.
- Computers buy REAL perks / wall guns / Pack-a-Punch with their own points (BO7 only simulates these).
- Do not run it together with the owner's own `outbreak_computers.gsc` - use one of the two.
- The 4-player stock limit: a 5th+ player needs the owner's `outbreak_extra_players.gsc` fix (stock scripts only know 4).

## Limits
- Compiled offline with `acts gscc -g bo3` only (see `bo3_bots_report.json`); the BO3 linker was **not** run and nothing
  was played in game. Door buying and the stock bot code's reaction to our goals need an in-game test.

## How each feature maps to BO3
{table}

## Cannot be ported
{unmappable}
"""


def export(out=None, count=3, kind="computers", compile_check=True, log=print, data=None):
    out = out or K.default_out(KIND)
    rep = K.Report(KIND, out, log)
    import bot_brain_core as BC   # read only: data, field list, checks
    d = data if data is not None else BC.load()
    d = BC.normalize(d)
    errs = [t for lv, t in BC.problems(d) if lv == "error"]
    if errs:
        rep.check("brain.json has no errors (Bot Brain checks)", False, "; ".join(errs[:6]))
        log("RESULT " + json.dumps(rep.result()))
        return 1
    fields, gkeys = list(BC.FIELD_KEYS), list(BC.GLOBAL_KEYS)
    K.prepare(out)
    gsc = make_gsc(d, count, kind, fields, gkeys)
    gsc_path = K.write(os.path.join(out, "scripts", "zm", GSC_NAME + ".gsc"), gsc)
    K.write(os.path.join(out, "zone", GSC_NAME + ".zone"), K.zone_text("Blackwing Bot Brain (bot_bo3_export.py)", [GSC_NAME]))
    mapping(rep, d, fields, gkeys)
    rep.check("one prof() row per profile", len(re.findall(r"^    p = prof\(", gsc, re.M)) == len(d["profiles"]))
    missing = [k for k in fields if not re.search(r"\bp\.%s = " % k, gsc)]
    rep.check("every profile field is written", not missing, ", ".join(missing))
    brain = gsc.split("function g(key)")[1]
    unread = [k for k in fields if not re.search(r"\.%s\b" % k, brain)]
    rep.check("every profile field is used by the brain", not unread, ", ".join(unread))
    rep.check("every Bot Brain field has a BO3 mapping", set(fields) <= set(FIELD_MAP), ", ".join(sorted(set(fields) - set(FIELD_MAP))))
    rep.check("every global has a BO3 mapping", set(gkeys) <= set(GLOBAL_MAP), ", ".join(sorted(set(gkeys) - set(GLOBAL_MAP))))
    rep.check("uses test clients (AddTestClient + BotSetGoal)", "AddTestClient()" in gsc and "BotSetGoal(" in gsc)
    K.common_checks(rep, gsc, gsc_path, out, compile_check)
    readme = README.format(stamp=K.stamp(), np=len(d["profiles"]), names=", ".join(p["name"] for p in d["profiles"]),
                           nperk=len(d.get("perks", [])), nwall=len(d.get("walls", [])),
                           nchat=sum(1 for v in d.get("chat", {}).values() if v), count=count,
                           install=K.INSTALL_COMMON.format(gsc=GSC_NAME), table=K.mapping_table(rep),
                           unmappable=K.unmappable_list(rep))
    return K.finish(rep, out, readme, "bo3_bots_report.json", {"profiles": len(d["profiles"])}, log)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing Bot Brain -> Black Ops III (T7) computers / companions")
    ap.add_argument("--out", default=None)
    ap.add_argument("--count", type=int, default=3)
    ap.add_argument("--kind", choices=("computers", "companion"), default="computers")
    ap.add_argument("--data", default=None, help="a brain.json to export (default: data/bots/brain.json)")
    ap.add_argument("--no-compile", action="store_true")
    a = ap.parse_args(argv)
    data = None
    if a.data:
        with open(a.data, encoding="utf-8-sig") as fh:
            data = json.load(fh)
    return export(a.out, a.count, a.kind, compile_check=not a.no_compile, data=data)


if __name__ == "__main__":
    sys.exit(main())
