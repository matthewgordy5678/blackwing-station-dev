r"""mode_bo3_export.py - the Mode Maker's BO3 target (Target: BO3), 12-01. Run with py -3.12.

Writes a self-contained Black Ops III (T7) game-mode pack from the Mode Maker's data:
    data\modes\modes.json       the Select Match modes (each = a set of bw_* rule dvars)
    data\modes\rulesets.json    the rule-set modes made of blocks (economy / shop / waves / pick3 / meta)
In the owner's BO3 map a mode is a dvar the host's menu sets (outbreak_session / outbreak_rules: rule_on(dvar) +
outbreak_* dvars); here: dvar bw_mode <id> picks a mode at match start, our GSC applies every rule it can by itself
and also sets the owner's matching outbreak_* dvar so his own scripts follow on his map. BO7 output unchanged.

    py -3.12 tools\mode_bo3_export.py [--out D:\zm_bo7_staging\bo3_export\modes] [--data modes.json]
                                      [--rulesets rulesets.json] [--input 4] [--no-compile]

Output (<out>): scripts\zm\zm_bw_modes.gsc, zone\zm_bw_modes.zone, README.md, bo3_modes_report.json.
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

KIND = "modes"
GSC_NAME = "zm_bw_modes"

# BO7 rule dvar -> (status, how in BO3, owner's outbreak_* dvar to mirror or "")
RULE_MAP = {
    "bw_game_mode": ("full", "shown at match start (IPrintLnBold)", ""),
    "bw_start_points": ("full", "added at each player's first spawn", "outbreak_start_points"),
    "bw_speed": ("full", "SetMoveSpeedScale at every spawn", ""),
    "bw_godmode": ("full", "EnableInvulnerability at every spawn", ""),
    "bw_inf_ammo": ("full", "held gun's magazine kept full every 0.1 s", ""),
    "bw_round_ammo": ("full", "GiveMaxAmmo on every gun at each new round", ""),
    "bw_knife_only": ("partial", "guns do no damage (actor damage callback); the guns stay in the hands", ""),
    "bw_fast_regen": ("partial", "+10 health a second after 1.5 s without a hit (on top of the stock regen)", ""),
    "bw_force_jump": ("partial", "SetDvar jump_height 120 (a server dvar: every player; may be cheat-protected)", ""),
    "bw_rule_start_round": ("partial", "sets the owner's outbreak_start_round (his map reads it); stock maps ignore it", "outbreak_start_round"),
    "bw_rule_hardcore": ("partial", "max health 100; the stock regen cannot be switched off from GSC", ""),
    "bw_rule_headshots": ("full", "non-head bullet hits do no damage (actor damage callback, melee still works)", ""),
    "bw_rule_zspeed": ("full", "every new zombie: zombie_utility::set_zombie_run_cycle walk / run / sprint / super_sprint",
                       "outbreak_zombie_speed"),
    "bw_rule_difficulty": ("partial", "sets the owner's outbreak_difficulty (his outbreak_difficulty.gsc); stock maps: "
                                      "easy x0.75 / hard x1.25 / extreme x1.5 / expert x2 zombie health", "outbreak_difficulty"),
    "bw_p2_maxz": ("full", "level.zombie_ai_limit", ""),
    "bw_p2_spawn": ("full", "level.zombie_vars zombie_spawn_delay x0.5 fast / 0.05 none / x2 slow at each round "
                            "(owner's outbreak_difficulty way)", ""),
    "bw_rule_vampire": ("full", "-1 health a second (never below 25), +10 per kill", ""),
    "bw_relic_broke": ("full", "points set to 0 at the first spawn", ""),
    "bw_relic_lowhp": ("full", "max health 75", ""),
    "bw_relic_slow": ("full", "move speed x0.9", ""),
    "bw_par_pu_round": ("full", "N random power-ups beside the host at each round start (zm_powerups::specific_powerup_drop)", ""),
    "bw_rule_drops": ("full", "zombie_powerup_drop_max_per_round x2 (more) / x4 (lots)", ""),
    "bw_p2_goal": ("full", "TEAM GOAL: team points total or round reached -> announced", ""),
    "bw_p2_ending": ("full", "the match ends 15 s after the goal (level notify end_game)", ""),
    "bw_bf_lockdown": ("full", "every zombie_door / zombie_debris trigger is switched off (TriggerEnable false)", ""),
    "bw_bf_teams": ("partial", "sets the owner's outbreak_lockdown_teams (his outbreak_lockdown.gsc); no teams on stock maps",
                    "outbreak_lockdown_teams"),
    "bw_p2_prices": ("partial", "sets the owner's outbreak_prices (his map's prices); stock maps keep their prices", "outbreak_prices"),
    "bw_xp_mult": ("none", "stock BO3 Zombies has no XP our script can scale (the owner's map: outbreak_ranks.gsc). "
                           "level.bw_xp_mult is set for a rank script to read", ""),
    "bw_gungame": ("none", "BO7 Gun Gauntlet script; the owner's BO3 map has its own (outbreak_gungame.gsc, his MODE menu)", ""),
    "bw_sw_gauntlet": ("none", "the owner's BO3 map has its own gun game (outbreak_gungame.gsc)", ""),
    "bw_bf_holocron": ("none", "Capture the Holocron is a BO7 Blackwing script; no BO3 port", ""),
    "bw_bf_hunt": ("none", "BO7 Hunter script (AI type spawns); no BO3 port - use the Enemy Maker's BO3 export", ""),
    "bw_bf_hunt_scale": ("none", "BO7 only", ""),
    "bw_bf_purge": ("none", "planned in BO7; the owner's BO3 map has its own purge round (outbreak_droid_round.gsc)", ""),
    "bw_bf_purge_every": ("none", "see bw_bf_purge", ""),
    "bw_bf_purge_droid": ("none", "see bw_bf_purge", ""),
    "bw_hero_assault": ("none", "the owner's BO3 map has its own Hero Assault (outbreak_hero_assault.gsc)", ""),
    "bw_ha_villain_from": ("none", "see bw_hero_assault", ""), "bw_ha_villain_hp": ("none", "see bw_hero_assault", ""),
    "bw_ha_villain_pts": ("none", "see bw_hero_assault", ""), "bw_ha_ult_kill": ("none", "see bw_hero_assault", ""),
    "bw_p2_checkpoints": ("none", "the owner's BO3 map has its own (outbreak_checkpoints.gsc)", ""),
    "bw_p2_nuke": ("none", "BO7 power-up script hook; no BO3 port", ""),
    "bw_par_mutators": ("none", "the owner's BO3 map has its own mutators / CHAOS (outbreak_mutators.gsc)", ""),
    "bw_par_roundmods": ("none", "the owner's BO3 map has its own round modifiers (outbreak_roundmods.gsc)", ""),
    "bw_par_chaos_s": ("none", "see bw_par_mutators", ""),
    "bw_p2_timebomb": ("none", "the owner's BO3 map has its own (outbreak_time_bomb.gsc)", ""),
    "bw_p2_turned": ("none", "the owner's BO3 map has its own TURNED infection (player_infection.gsc)", ""),
    "bw_par_gumgame": ("none", "BO7 gum script; use the GobbleGum Maker's BO3 export (zm_bw_gums) + its give command", ""),
    "bw_p2_lucky": ("none", "the owner's BO3 map has its own (outbreak_lucky_doors.gsc)", ""),
    "bw_p2_gamble": ("none", "BO7 power-up script; no BO3 port", ""),
    "bw_p2_maxclip": ("none", "needs a hook in the stock Max Ammo power-up; no BO3 port", ""),
    "bw_p2_puset": ("none", "the owner's BO3 map has its own power-up sets (outbreak_powerup_sets.gsc)", ""),
}
# rule-set stats -> (status, how)
STAT_MAP = {
    "damage_pct": ("full", "actor damage callback"), "headshot_pct": ("full", "actor damage callback, head / helmet / neck"),
    "boss_damage_pct": ("full", "actor damage callback against wave bosses"), "kill_bonus": ("full", "added to each kill"),
    "mag_topup": ("full", "SetWeaponAmmoClip after a kill, up to the clip size"),
    "currency_cap": ("full", "raises the cap"), "max_health": ("full", "maxhealth + N"),
    "reload_perk": ("full", "zm_perks::give_perk specialty_fastreload (Speed Cola)"),
    "start_bonus": ("full", "added to the starting currency"), "wave_refund": ("full", "paid at each boss-wave start"),
    "fire_rate": ("partial", "BO3 has a perk for it: Double Tap (specialty_doubletap2) at level 1 (BO7 cannot do it at all)"),
    "extra_slot": ("full", "BO3 can: Mule Kick (specialty_additionalprimaryweapon) at level 1 (BO7 cannot)"),
}
BLOCK_MAP = {
    "economy": ("full", "points = the real score; ammo = the start weapon's reserve; counter = a per-player number on "
                        "the HUD. Stock points keep / off (held) / convert"),
    "shop": ("partial", "no F7 menu in BO3: tap [{+actionslot N}] = next item, hold it 0.5 s = buy (HUD line shows "
                        "item, level, price); host console /bw_rs_cmd \"buy <item> <player#>\""),
    "waves": ("full", "bosses = promoted round zombies (Enemy Maker health), round held, no power-ups, points frozen, "
                      "Mystery Box hidden (zm_magicbox::hide_chest, the owner's way), down_if_broke, win reward"),
    "pick3": ("partial", "3 offers on the HUD; tap = next, hold = pick; random after the timeout"),
    "meta": ("partial", "tokens + pre-match upgrades work, but BO3 GSC cannot write files: they live in session dvars "
                        "(bw_rs_tok_<id>_<slot>, bw_rs_mlv_<id>_<slot>) - kept through restarts, lost when the game "
                        "closes. Real saving needs a Lua save like the owner's rank record (outbreak_startmenu.lua)"),
}


def gs(v):
    return K.gsc_str(v)


def mode_rule_lines(data):
    import mode_build as MB
    out = []
    for m in data.get("modes", []):
        eff = MB.effective(data, m)
        kv = ";".join("%s=%s" % (k, str(v).replace(";", ",").replace("=", ":")) for k, v in eff.items() if k != "bw_enabled")
        out.append(["    mode(%s, %s, %s);" % (gs(m["id"]), gs(m.get("name", m["id"])), gs(kv))])
    return out


def boss_lines(rulesets, enemies):
    ids = sorted({b for rs in rulesets for b in ((rs.get("blocks") or {}).get("waves") or {}).get("bosses") or []})
    out = []
    for b in ids:
        e = enemies.get(b) or {}
        h = e.get("health") or {}
        out.append(["    boss(%s, %s, %s, %d, %d, %d, %d);" % (gs(b), gs(e.get("name", b)), gs(h.get("mode") or "stock"),
                                                           K.gint(h.get("pct"), 100), K.gint(h.get("base"), 150),
                                                           K.gint(h.get("per_round"), 0), K.gint(h.get("max"), 0))])
    return out


def ruleset_lines(rs):
    b = rs.get("blocks") or {}
    ec, sh, wv, pk, mt = (b.get(k) or {} for k in ("economy", "shop", "waves", "pick3", "meta"))
    L = ["    r = rs(%s, %s);" % (gs(rs["id"]), gs(rs.get("name", rs["id"])))]
    if ec.get("on"):
        L.append("    r.eco = true; r.cur = %s; r.weapon = %s; r.take_spawn = %s; r.label = %s;" % (
            gs(ec.get("currency", "points")), gs(ec.get("weapon") or "spawn"), K.gbool(ec.get("take_spawn")), gs(ec.get("label") or "points")))
        L.append("    r.start = %d; r.per_kill = %d; r.per_kill_round = %d; r.per_headshot = %d; r.per_round = %d;" % tuple(
            K.gint(ec.get(k)) for k in ("start", "per_kill", "per_kill_round", "per_headshot", "per_round")))
        L.append("    r.round_grow = %d; r.per_boss = %d; r.cap = %d; r.stock = %s; r.hold = %d; r.convert_per = %d;" % (
            K.gint(ec.get("round_grow")), K.gint(ec.get("per_boss")), K.gint(ec.get("cap")), gs(ec.get("stock_points") or "keep"),
            K.gint(ec.get("points_hold")), max(1, K.gint(ec.get("convert_per"), 10))))
    if sh.get("on"):
        for it in sh.get("items") or []:
            L.append("    item(r, \"shop\", %s, %s, %s, %d, %d, %d, %s, %d);" % (
                gs(it["id"]), gs(it.get("name", it["id"])), gs(it.get("stat")), K.gint(it.get("step"), 1), K.gint(it.get("max"), 1),
                K.gint(it.get("price"), 1), gs(it.get("curve") or "linear"), K.gint(it.get("grow"))))
    if wv.get("on"):
        L.append("    r.waves = true; r.w_every = %d; r.w_first = %d; r.w_bosses = %s; r.w_count = %d; r.w_grow = %d; r.w_hp = %d;" % (
            max(1, K.gint(wv.get("every"), 5)), max(1, K.gint(wv.get("first"), 5)), gs(",".join(wv.get("bosses") or [])),
            max(1, K.gint(wv.get("boss_count"), 1)), K.gint(wv.get("boss_grow")), max(10, K.gint(wv.get("hp_pct"), 100))))
        L.append("    r.w_no_pickups = %s; r.w_freeze = %s; r.w_no_box = %s; r.w_hold = %s; r.w_lose = %s; r.w_reward = %d; r.w_text = %s;" % (
            K.gbool(wv.get("no_pickups")), K.gbool(wv.get("no_wall_buys")), K.gbool(wv.get("no_box")),
            K.gbool(wv.get("hold_round", True)), gs(wv.get("lose") or "none"), K.gint(wv.get("reward")), gs(wv.get("text") or "BOSS WAVE")))
    if pk.get("on"):
        L.append("    r.pick3 = true; r.p_every = %d; r.p_first = %d; r.p_timeout = %d;" % (
            max(1, K.gint(pk.get("every"), 5)), max(1, K.gint(pk.get("first"), 3)), max(5, K.gint(pk.get("timeout"), 30))))
        for it in pk.get("pool") or []:
            L.append("    item(r, \"pool\", %s, %s, %s, %d, %d, %d, \"linear\", 0);" % (
                gs(it["id"]), gs(it.get("name", it["id"])), gs(it.get("stat")), K.gint(it.get("value"), 1), 1, max(1, K.gint(it.get("weight"), 1))))
    if mt.get("on"):
        L.append("    r.meta = true; r.m_boss = %d; r.m_wave = %d; r.m_every = %d; r.m_per = %d; r.m_reset = %s;" % (
            K.gint(mt.get("per_boss")), K.gint(mt.get("per_wave")), K.gint(mt.get("every_rounds")), K.gint(mt.get("per_rounds")),
            K.gbool(mt.get("reset_allowed", True))))
        for it in mt.get("upgrades") or []:
            L.append("    item(r, \"meta\", %s, %s, %s, %d, %d, %d, \"linear\", %d);" % (
                gs(it["id"]), gs(it.get("name", it["id"])), gs(it.get("stat")), K.gint(it.get("step"), 1), K.gint(it.get("max"), 1),
                K.gint(it.get("price"), 1), K.gint(it.get("grow"))))
    return L


GSC = r'''// Blackwing game modes for Black Ops III (T7). GENERATED by blackwing_bo7_prototype\tools\mode_bo3_export.py from
// data\modes\modes.json + data\modes\rulesets.json (the Mode Maker's data, Target: BO3) on @STAMP@ - edit them there.
// A mode is picked by dvar bw_mode <id> before the match (the host's menu / console; the owner's map picks its modes
// the same way: outbreak_session / outbreak_rules dvars). Then:
//   rule modes      every bw_* rule our script can do is applied here; the rules the owner's map does with its own
//                   scripts are also copied to his outbreak_* dvars (start points, start round, zombie speed, prices...)
//   rule-set modes  economy (points / ammo / counter), MODE SHOP, boss waves, pick 1 of 3, meta tokens
//                   shop + picks: tap [{+actionslot @INPUT@}] = next, hold it 0.5 s = buy / pick (dvar bw_rs_input 1-4)
// Host console: /bw_rs_cmd "buy <item> <player#>", "cash <n> <player#>", "list", "wave" (start a boss wave now)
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
#using scripts\zm\_zm_powerups;
#using scripts\zm\_zm_score;
#using scripts\zm\_zm_spawner;
#using scripts\zm\_zm_utility;
#using scripts\zm\_zm_weapons;

#namespace zm_bw_modes;

function autoexec __init__sytem__()
{
    system::register("zm_bw_modes", &__init__, &__main__, undefined);
}

function __init__()
{
    level.bw_modes = array();
    level.bw_rsets = array();
    level.bw_rs_bosses = array();
    level.bw_rule = array();
    level.bw_rs_wave_bosses = array();
    level.bw_rs_in_wave = false;
    level.bw_rs_wave_n = 0;
    level.bw_rs_hold_ms = 500;
    rows();
    level.bw_mode_id = GetDvarString("bw_mode");
    level.bw_rs = undefined;
    if(level.bw_mode_id == "")
        return;
    if(IsDefined(level.bw_rsets[level.bw_mode_id]))
        level.bw_rs = level.bw_rsets[level.bw_mode_id];
    else if(IsDefined(level.bw_modes[level.bw_mode_id]))
        apply_rules(level.bw_modes[level.bw_mode_id]);
    else
        return;
    callback::on_spawned(&on_player_spawned);
    zm::register_actor_damage_callback(&actor_damage);
    zm_spawner::register_zombie_death_event_callback(&zombie_died);
}

function __main__()
{
    if(!IsDefined(level.bw_rs) && !IsDefined(level.bw_modes[level.bw_mode_id]))
        return;
    level flag::wait_till("initial_blackscreen_passed");
    if(IsDefined(level.bw_modes[level.bw_mode_id]))
        IPrintLnBold("^3" + level.bw_modes[level.bw_mode_id].name);
    else
        IPrintLnBold("^3" + level.bw_rs.name);
    if(rule_int("bw_p2_maxz") > 0 && IsDefined(level.zombie_ai_limit))
        level.zombie_ai_limit = rule_int("bw_p2_maxz");
    if(rule_int("bw_bf_lockdown") > 0)
        lockdown();
    if(rule_int("bw_force_jump") > 0)
        SetDvar("jump_height", "120");
    level thread round_think();
    level thread zombie_think();
    level thread cmd_think();
    if(rule_int("bw_p2_goal") > 0)
        level thread goal_think();
}

// ---------------------------------------------------------------- the data (generated)
function mode(id, name, rules)
{
    m = SpawnStruct();
    m.id = id;
    m.name = name;
    m.rules = rules;
    level.bw_modes[id] = m;
}

function boss(id, name, hmode, pct, base, per, mx)
{
    b = SpawnStruct();
    b.id = id;
    b.name = name;
    b.hmode = hmode;
    b.pct = pct;
    b.base = base;
    b.per = per;
    b.mx = mx;
    level.bw_rs_bosses[id] = b;
}

function rs(id, name)
{
    r = SpawnStruct();
    r.id = id;
    r.name = name;
    r.eco = false;
    r.cur = "points";
    r.label = "points";
    r.cap = 0;
    r.start = 0;
    r.waves = false;
    r.pick3 = false;
    r.meta = false;
    r.items = array();
    r.pool = array();
    r.metas = array();
    level.bw_rsets[id] = r;
    return r;
}

function item(r, kind, id, name, stat, step, mx, price, curve, grow)
{
    it = SpawnStruct();
    it.kind = kind;
    it.id = id;
    it.name = name;
    it.stat = stat;
    it.step = step;
    it.mx = mx;
    it.price = price;
    it.curve = curve;
    it.grow = grow;
    if(kind == "shop")
        r.items[r.items.size] = it;
    else if(kind == "pool")
        r.pool[r.pool.size] = it;
    else
        r.metas[r.metas.size] = it;
}

function rows()
{
@ROW_CALLS@
}

@ROW_FUNCS@
// ---------------------------------------------------------------- rule modes
// "k=v;k=v" -> level.bw_rule + SetDvar (the owner's matching outbreak_* dvar too)
function apply_rules(m)
{
    pairs = StrTok(m.rules, ";");
    for(i = 0; i < pairs.size; i++)
    {
        kv = StrTok(pairs[i], "=");
        if(kv.size < 2)
            continue;
        level.bw_rule[kv[0]] = kv[1];
        SetDvar(kv[0], kv[1]);
        own = owner_dvar(kv[0]);
        if(own != "")
            SetDvar(own, kv[1]);
    }
    level.bw_xp_mult = rule_float("bw_xp_mult");
}

function owner_dvar(k)
{
    switch(k)
    {
@OWNER_CASES@
    }
    return "";
}

function rule_int(k)
{
    if(!IsDefined(level.bw_rule[k]))
        return 0;
    return Int(level.bw_rule[k]);
}

function rule_float(k)
{
    if(!IsDefined(level.bw_rule[k]))
        return 0;
    return Float(level.bw_rule[k]);
}

function lockdown()
{
    names = array("zombie_door", "zombie_debris");
    for(n = 0; n < names.size; n++)
    {
        t = GetEntArray(names[n], "targetname");
        for(i = 0; i < t.size; i++)
            t[i] TriggerEnable(false);
    }
}

function on_player_spawned()
{
    self notify("bw_modes_spawned");
    if(IsDefined(level.bw_rs))
    {
        self rs_spawned();
        return;
    }
    speed = 1.0;
    if(rule_float("bw_speed") > 0)
        speed = rule_float("bw_speed");
    if(rule_int("bw_relic_slow") > 0)
        speed = speed * 0.9;
    if(speed != 1.0)
        self SetMoveSpeedScale(speed);
    if(rule_int("bw_godmode") > 0)
        self EnableInvulnerability();
    mx = 0;
    if(rule_int("bw_rule_hardcore") > 0)
        mx = 100;
    if(rule_int("bw_relic_lowhp") > 0)
        mx = 75;
    if(mx > 0)
    {
        self.maxhealth = mx;
        self.health = mx;
    }
    if(!(IsDefined(self.bw_modes_once) && self.bw_modes_once))
    {
        self.bw_modes_once = true;
        if(rule_int("bw_relic_broke") > 0 && self.score > 0)
            self zm_score::minus_to_player_score(self.score);
        if(rule_int("bw_start_points") > 0)
            self zm_score::add_to_player_score(rule_int("bw_start_points"));
    }
    if(rule_int("bw_inf_ammo") > 0)
        self thread inf_ammo();
    if(rule_int("bw_fast_regen") > 0 || rule_int("bw_rule_vampire") > 0)
        self thread health_think();
}

function inf_ammo()
{
    self endon("disconnect");
    self endon("bw_modes_spawned");
    while(true)
    {
        wait(0.1);
        w = self GetCurrentWeapon();
        if(IsDefined(w) && w != level.weaponNone && w.clipSize > 0)
            self SetWeaponAmmoClip(w, w.clipSize);
    }
}

function health_think()
{
    self endon("disconnect");
    self endon("bw_modes_spawned");
    last = self.health;
    calm = 0;
    while(true)
    {
        wait(0.5);
        if(self.sessionstate != "playing" || self laststand::player_is_in_laststand())
            continue;
        if(self.health < last)
            calm = 0;
        else
            calm += 0.5;
        if(rule_int("bw_fast_regen") > 0 && calm >= 1.5 && self.health < self.maxhealth)
            self.health = Int(Min(self.maxhealth, self.health + 5));
        if(rule_int("bw_rule_vampire") > 0 && self.health > 25)
            self.health = self.health - 1;
        last = self.health;
    }
}

function zombie_think()
{
    level endon("end_game");
    sp = rule_int("bw_rule_zspeed");
    hpm = 1.0;
    d = rule_int("bw_rule_difficulty");
    if(d == 1)
        hpm = 0.75;
    else if(d == 2)
        hpm = 1.25;
    else if(d == 3)
        hpm = 1.5;
    else if(d == 4)
        hpm = 2.0;
    if(sp < 1 && hpm == 1.0)
        return;
    while(true)
    {
        wait(0.5);
        z = GetAITeamArray(level.zombie_team);
        for(i = 0; i < z.size; i++)
        {
            if(!IsAlive(z[i]) || IsDefined(z[i].bw_modes_seen))
                continue;
            z[i].bw_modes_seen = true;
            if(sp == 1)
                z[i] zombie_utility::set_zombie_run_cycle("walk");
            else if(sp == 2)
                z[i] zombie_utility::set_zombie_run_cycle("run");
            else if(sp == 3)
                z[i] zombie_utility::set_zombie_run_cycle("sprint");
            else if(sp == 4)
                z[i] zombie_utility::set_zombie_run_cycle("super_sprint");
            if(hpm != 1.0 && GetDvarString("outbreak_difficulty") == "")
            {
                z[i].maxhealth = Int(z[i].health * hpm);
                z[i].health = z[i].maxhealth;
            }
        }
    }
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
        level notify("bw_modes_round");
        if(IsDefined(level.bw_rs))
        {
            rs_round(seen);
            continue;
        }
        sp = rule_int("bw_p2_spawn");
        if(sp > 0 && IsDefined(level.zombie_vars) && IsDefined(level.zombie_vars["zombie_spawn_delay"]))
        {
            if(sp == 1)
                level.zombie_vars["zombie_spawn_delay"] = level.zombie_vars["zombie_spawn_delay"] * 0.5;
            else if(sp == 2)
                level.zombie_vars["zombie_spawn_delay"] = 0.05;
            else if(sp == 3)
                level.zombie_vars["zombie_spawn_delay"] = level.zombie_vars["zombie_spawn_delay"] * 2;
        }
        dr = rule_int("bw_rule_drops");
        if(dr > 0 && seen == 1 && IsDefined(level.zombie_vars) && IsDefined(level.zombie_vars["zombie_powerup_drop_max_per_round"]))
        {
            mult = 2;
            if(dr == 2)
                mult = 4;
            level.zombie_vars["zombie_powerup_drop_max_per_round"] = level.zombie_vars["zombie_powerup_drop_max_per_round"] * mult;
        }
        p = GetPlayers();
        if(rule_int("bw_round_ammo") > 0 && seen > 1)
        {
            for(i = 0; i < p.size; i++)
                p[i] max_ammo();
        }
        n = rule_int("bw_par_pu_round");
        if(n > 0 && p.size > 0 && IsDefined(level.zombie_powerup_array) && level.zombie_powerup_array.size > 0)
        {
            for(i = 0; i < n; i++)
            {
                spot = p[0].origin + AnglesToForward(p[0].angles) * 80 + (RandomIntRange(-60, 60), RandomIntRange(-60, 60), 0);
                zm_powerups::specific_powerup_drop(level.zombie_powerup_array[RandomInt(level.zombie_powerup_array.size)], spot);
            }
        }
    }
}

function max_ammo()
{
    w = self GetWeaponsListPrimaries();
    for(i = 0; i < w.size; i++)
        self GiveMaxAmmo(w[i]);
}

// TEAM GOAL: 1-3 = team points total 50k / 100k / 250k, 4-6 = round 20 / 30 / 50
function goal_think()
{
    level endon("end_game");
    g = rule_int("bw_p2_goal");
    while(true)
    {
        wait(2);
        done = false;
        if(g <= 3)
        {
            need = 50000;
            if(g == 2)
                need = 100000;
            else if(g == 3)
                need = 250000;
            total = 0;
            p = GetPlayers();
            for(i = 0; i < p.size; i++)
                total += p[i].score_total;
            done = total >= need;
        }
        else
        {
            need = 20;
            if(g == 5)
                need = 30;
            else if(g == 6)
                need = 50;
            done = IsDefined(level.round_number) && level.round_number >= need;
        }
        if(!done)
            continue;
        IPrintLnBold("^2TEAM GOAL REACHED");
        if(rule_int("bw_p2_ending") > 0)
        {
            wait(15);
            level notify("end_game");
        }
        return;
    }
}

// ---------------------------------------------------------------- rule sets: currency
function rs_spawned()
{
    r = level.bw_rs;
    if(!IsDefined(self.bw_rs_st))
    {
        self.bw_rs_st = array();
        self.bw_rs_lv = array();
        self.bw_rs_cash = 0;
        self.bw_rs_cursor = 0;
        self.bw_rs_offer = undefined;
        self meta_load();
    }
    self thread rs_first_spawn();
    self thread input_think();
    self thread hud_think();
}

function rs_first_spawn()
{
    self endon("disconnect");
    if(IsDefined(self.bw_rs_started) && self.bw_rs_started)
        return;
    self.bw_rs_started = true;
    wait(1);
    r = level.bw_rs;
    if(!r.eco)
        return;
    if(r.weapon != "spawn")
    {
        w = GetWeapon(r.weapon);
        if(IsDefined(w) && w != level.weaponNone)
        {
            if(r.take_spawn && IsDefined(level.start_weapon))
                self TakeWeapon(level.start_weapon);
            self zm_weapons::weapon_give(w);
            self SwitchToWeapon(w);
        }
    }
    if(r.cur == "points" && self.score > 0)
        self zm_score::minus_to_player_score(self.score);
    if(r.cur == "ammo")
        self SetWeaponAmmoStock(cash_weapon(), 0);
    self cash_add(r.start + stat(self, "start_bonus"));
    if(r.cur != "points" && r.stock != "keep")
        self thread stock_points_think();
}

function cash_weapon()
{
    r = level.bw_rs;
    if(r.weapon != "spawn")
        return GetWeapon(r.weapon);
    if(IsDefined(level.start_weapon))
        return level.start_weapon;
    return self GetCurrentWeapon();
}

function cash_cap()
{
    r = level.bw_rs;
    if(r.cap < 1)
        return 0;
    return r.cap + stat(self, "currency_cap");
}

function cash()
{
    r = level.bw_rs;
    if(!r.eco || r.cur == "points")
        return self.score;
    if(r.cur == "ammo")
        return self GetWeaponAmmoStock(cash_weapon());
    return self.bw_rs_cash;
}

function cash_add(n)
{
    r = level.bw_rs;
    if(n == 0)
        return;
    if(!r.eco || r.cur == "points")
    {
        if(n > 0)
            self zm_score::add_to_player_score(n);
        else
            self zm_score::minus_to_player_score(Int(Min(self.score, 0 - n)));
        return;
    }
    v = cash() + n;
    if(v < 0)
        v = 0;
    cap = cash_cap();
    if(cap > 0 && v > cap)
        v = cap;
    if(r.cur == "ammo")
        self SetWeaponAmmoStock(cash_weapon(), v);
    else
        self.bw_rs_cash = v;
}

// stock points off (held at points_hold) / convert (every gain above the hold becomes currency)
function stock_points_think()
{
    self endon("disconnect");
    r = level.bw_rs;
    while(true)
    {
        wait(0.25);
        if(self.score <= r.hold)
            continue;
        extra = self.score - r.hold;
        self zm_score::minus_to_player_score(extra);
        if(r.stock == "convert")
            self cash_add(Int(extra / r.convert_per));
    }
}

function stat(p, key)
{
    if(!IsDefined(p.bw_rs_st) || !IsDefined(p.bw_rs_st[key]))
        return 0;
    return p.bw_rs_st[key];
}

function add_stat(key, v)
{
    if(!IsDefined(self.bw_rs_st[key]))
        self.bw_rs_st[key] = 0;
    self.bw_rs_st[key] += v;
    switch(key)
    {
        case "max_health":
            self.maxhealth = self.maxhealth + v;
            self.health = self.maxhealth;
            break;
        case "reload_perk":
            self give_perk_safe("specialty_fastreload");
            break;
        case "fire_rate":
            self give_perk_safe("specialty_doubletap2");
            break;
        case "extra_slot":
            self give_perk_safe("specialty_additionalprimaryweapon");
            break;
    }
}

function give_perk_safe(spec)
{
    if(!self HasPerk(spec) && IsDefined(level._custom_perks) && IsDefined(level._custom_perks[spec]))
        self zm_perks::give_perk(spec, false);
}

// ---------------------------------------------------------------- rule sets: kills, rounds, waves
function zombie_died(attacker)
{
    if(!IsDefined(level.bw_rs) || !IsDefined(attacker) || !IsPlayer(attacker))
        return;
    r = level.bw_rs;
    rn = 1;
    if(IsDefined(level.round_number))
        rn = level.round_number;
    if(r.eco)
    {
        n = r.per_kill + r.per_kill_round * rn + stat(attacker, "kill_bonus");
        if(IsDefined(self.damagelocation) && (self.damagelocation == "head" || self.damagelocation == "helmet"))
            n += r.per_headshot;
        if(IsDefined(self.bw_rs_boss))
            n += r.per_boss;
        attacker cash_add(n);
    }
    top = stat(attacker, "mag_topup");
    if(top > 0)
    {
        w = attacker GetCurrentWeapon();
        if(IsDefined(w) && w != level.weaponNone && w.clipSize > 0)
            attacker SetWeaponAmmoClip(w, Int(Min(w.clipSize, attacker GetWeaponAmmoClip(w) + top)));
    }
    if(IsDefined(self.bw_rs_boss) && r.meta && r.m_boss > 0)
    {
        p = GetPlayers();
        for(i = 0; i < p.size; i++)
            p[i] meta_tokens(r.m_boss);
    }
}

function rs_round(rn)
{
    r = level.bw_rs;
    p = GetPlayers();
    if(r.eco && rn > 1)
    {
        for(i = 0; i < p.size; i++)
            p[i] cash_add(r.per_round + r.round_grow * rn);
    }
    if(r.meta && r.m_every > 0 && rn > 1 && rn % r.m_every == 0)
    {
        for(i = 0; i < p.size; i++)
            p[i] meta_tokens(r.m_per);
    }
    if(r.waves && rn >= r.w_first && (rn - r.w_first) % r.w_every == 0)
        level thread wave(rn);
    if(r.pick3 && rn >= r.p_first && (rn - r.p_first) % r.p_every == 0 && r.pool.size > 0)
    {
        for(i = 0; i < p.size; i++)
            p[i] thread offer_pick3();
    }
}

function boss_health(b, own, rn)
{
    if(b.hmode == "bo3")
    {
        h = 150;
        for(x = 2; x <= rn && x <= 200; x++)
        {
            if(x < 10)
                h += 100;
            else
                h = Int(h * 1.1);
        }
    }
    else if(b.hmode == "linear")
        h = b.base + b.per * (rn - 1);
    else
        h = own * 4;        // a BO7 "stock" special is far tougher than a round zombie: 4 round zombies' health
    h = Int(h * b.pct / 100 * level.bw_rs.w_hp / 100);
    if(b.mx > 0 && h > b.mx)
        h = b.mx;
    return Int(Max(1, h));
}

function wave(rn)
{
    level endon("end_game");
    r = level.bw_rs;
    level.bw_rs_wave_n++;
    level.bw_rs_in_wave = true;
    IPrintLnBold(r.w_text);
    p = GetPlayers();
    for(i = 0; i < p.size; i++)
        p[i] cash_add(stat(p[i], "wave_refund"));
    saved_drops = undefined;
    if(r.w_no_pickups && IsDefined(level.zombie_vars) && IsDefined(level.zombie_vars["zombie_powerup_drop_max_per_round"]))
    {
        saved_drops = level.zombie_vars["zombie_powerup_drop_max_per_round"];
        level.zombie_vars["zombie_powerup_drop_max_per_round"] = 0;
    }
    if(r.w_no_box && IsDefined(level.chests))
    {
        for(i = 0; i < level.chests.size; i++)
            level.chests[i] thread zm_magicbox::hide_chest();
    }
    frozen = r.w_freeze && !(r.eco && r.cur == "points");
    if(frozen)
    {
        for(i = 0; i < p.size; i++)
        {
            p[i].bw_rs_frozen = p[i].score;
            if(p[i].score > 0)
                p[i] zm_score::minus_to_player_score(p[i].score);
        }
    }
    names = StrTok(r.w_bosses, ",");
    count = r.w_count + r.w_grow * (level.bw_rs_wave_n - 1);
    level.bw_rs_wave_bosses = array();
    for(i = 0; i < count && names.size > 0; i++)
    {
        z = free_zombie();
        if(!IsDefined(z))
            continue;
        b = level.bw_rs_bosses[names[i % names.size]];
        z.bw_rs_boss = true;
        if(IsDefined(b))
        {
            z.maxhealth = boss_health(b, z.health, rn);
            z.health = z.maxhealth;
            IPrintLn("^1" + b.name);
        }
        level.bw_rs_wave_bosses[level.bw_rs_wave_bosses.size] = z;
    }
    while(wave_bosses_alive() > 0)
    {
        if(r.w_hold && IsDefined(level.zombie_total) && level.zombie_total < 1)
            level.zombie_total = 1;
        if(r.w_lose == "down_if_broke")
        {
            p = GetPlayers();
            for(i = 0; i < p.size; i++)
            {
                if(p[i].sessionstate == "playing" && !p[i] laststand::player_is_in_laststand() && p[i] cash() <= 0)
                    p[i] DoDamage(p[i].health + 100, p[i].origin);
            }
        }
        wait(0.5);
    }
    level.bw_rs_in_wave = false;
    if(IsDefined(saved_drops))
        level.zombie_vars["zombie_powerup_drop_max_per_round"] = saved_drops;
    if(r.w_no_box && IsDefined(level.chests) && IsDefined(level.chest_index) && IsDefined(level.chests[level.chest_index]))
        level.chests[level.chest_index] thread zm_magicbox::show_chest();
    p = GetPlayers();
    for(i = 0; i < p.size; i++)
    {
        if(frozen && IsDefined(p[i].bw_rs_frozen) && p[i].bw_rs_frozen > 0)
            p[i] zm_score::add_to_player_score(p[i].bw_rs_frozen);
        p[i].bw_rs_frozen = undefined;
        p[i] cash_add(r.w_reward);
        if(r.meta)
            p[i] meta_tokens(r.m_wave);
    }
    IPrintLnBold("^2Boss wave cleared");
}

function wave_bosses_alive()
{
    n = 0;
    for(i = 0; i < level.bw_rs_wave_bosses.size; i++)
    {
        if(IsDefined(level.bw_rs_wave_bosses[i]) && IsAlive(level.bw_rs_wave_bosses[i]))
            n++;
    }
    return n;
}

function free_zombie()
{
    for(t = 0; t < 30; t++)
    {
        z = GetAITeamArray(level.zombie_team);
        for(i = 0; i < z.size; i++)
        {
            if(IsAlive(z[i]) && !IsDefined(z[i].bw_rs_boss) && !IsDefined(z[i].bw_en_id))
                return z[i];
        }
        if(t % 5 == 4 && IsDefined(level.zombie_total))
            level.zombie_total++;
        wait(1);
    }
    return undefined;
}

// ---------------------------------------------------------------- rule sets: damage
// level.actor_damage_callbacks: first one that does not return -1 wins; also the rule modes' knife only / headshots
function actor_damage(inflictor, attacker, damage, flags, meansofdeath, weapon, vpoint, vdir, sHitLoc, psOffsetTime, boneIndex, surfaceType)
{
    if(!IsDefined(attacker) || !IsPlayer(attacker))
        return -1;
    head = IsDefined(sHitLoc) && (sHitLoc == "head" || sHitLoc == "helmet" || sHitLoc == "neck");
    melee = IsDefined(meansofdeath) && meansofdeath == "MOD_MELEE";
    if(!IsDefined(level.bw_rs))
    {
        if(rule_int("bw_knife_only") > 0 && !melee)
            return 0;
        if(rule_int("bw_rule_headshots") > 0 && !melee && !head)
            return 0;
        return -1;
    }
    pct = 100 + stat(attacker, "damage_pct");
    if(head)
        pct += stat(attacker, "headshot_pct");
    if(IsDefined(self.bw_rs_boss))
        pct += stat(attacker, "boss_damage_pct");
    if(pct == 100)
        return -1;
    return Int(Max(1, damage * pct / 100));
}

// ---------------------------------------------------------------- rule sets: shop + pick 1 of 3 + meta
function price_of(it, lv)
{
    if(it.curve == "exp")
    {
        v = it.price;
        for(i = 0; i < lv; i++)
            v = Int(v * (100 + it.grow) / 100);
        return v;
    }
    return it.price + it.grow * lv;
}

function level_of(it)
{
    key = it.kind + ":" + it.id;
    if(!IsDefined(self.bw_rs_lv[key]))
        return 0;
    return self.bw_rs_lv[key];
}

// the cursor list: shop items, then meta upgrades (tokens), then the meta reset row
function menu_size()
{
    r = level.bw_rs;
    n = r.items.size;
    if(r.meta)
    {
        n += r.metas.size;
        if(r.m_reset)
            n++;
    }
    return n;
}

function menu_item(k)
{
    r = level.bw_rs;
    if(k < r.items.size)
        return r.items[k];
    k -= r.items.size;
    if(r.meta && k < r.metas.size)
        return r.metas[k];
    return undefined;       // the reset row
}

function buy(k)
{
    r = level.bw_rs;
    it = menu_item(k);
    if(!IsDefined(it))
    {
        if(r.meta && r.m_reset)
            self meta_reset();
        return false;
    }
    lv = self level_of(it);
    if(lv >= it.mx)
    {
        self IPrintLn(it.name + ": max level");
        return false;
    }
    cost = price_of(it, lv);
    if(it.kind == "meta")
    {
        if(self.bw_rs_tokens < cost)
        {
            self IPrintLn("Not enough tokens (" + cost + ")");
            return false;
        }
        self.bw_rs_tokens -= cost;
    }
    else
    {
        if(self cash() < cost)
        {
            self IPrintLn("Not enough " + r.label + " (" + cost + ")");
            return false;
        }
        self cash_add(0 - cost);
    }
    self.bw_rs_lv[it.kind + ":" + it.id] = lv + 1;
    self add_stat(it.stat, it.step);
    self IPrintLn("^2" + it.name + "^7 level " + (lv + 1));
    if(it.kind == "meta")
        self meta_save();
    return true;
}

function offer_pick3()
{
    self endon("disconnect");
    r = level.bw_rs;
    offer = array();
    for(tries = 0; tries < 30 && offer.size < 3 && offer.size < r.pool.size; tries++)
    {
        total = 0;
        for(i = 0; i < r.pool.size; i++)
            total += r.pool[i].price;
        roll = RandomInt(Int(Max(1, total)));
        pick = r.pool[0];
        for(i = 0; i < r.pool.size; i++)
        {
            roll -= r.pool[i].price;
            if(roll < 0)
            {
                pick = r.pool[i];
                break;
            }
        }
        if(!IsInArray(offer, pick))
            offer[offer.size] = pick;
    }
    self.bw_rs_offer = offer;
    self.bw_rs_cursor = 0;
    self IPrintLnBold("PICK 1 OF 3 - tap to look, hold to take");
    wait(r.p_timeout);
    if(IsDefined(self.bw_rs_offer) && self.bw_rs_offer.size > 0)
        self take_offer(RandomInt(self.bw_rs_offer.size));
}

function take_offer(k)
{
    it = self.bw_rs_offer[k];
    self.bw_rs_offer = undefined;
    self.bw_rs_cursor = 0;
    self add_stat(it.stat, it.step);
    self IPrintLn("^2" + it.name);
}

function slot_key()
{
    return level.bw_rs.id + "_" + self GetEntityNumber();
}

function meta_load()
{
    self.bw_rs_tokens = GetDvarInt("bw_rs_tok_" + self slot_key(), 0);
    if(!level.bw_rs.meta)
        return;
    lv = StrTok(GetDvarString("bw_rs_mlv_" + self slot_key()), ",");
    for(i = 0; i < lv.size; i++)
    {
        kv = StrTok(lv[i], ":");
        if(kv.size != 2)
            continue;
        for(j = 0; j < level.bw_rs.metas.size; j++)
        {
            it = level.bw_rs.metas[j];
            if(it.id == kv[0])
            {
                self.bw_rs_lv["meta:" + it.id] = Int(kv[1]);
                self add_stat(it.stat, it.step * Int(kv[1]));
            }
        }
    }
}

function meta_save()
{
    s = "";
    for(j = 0; j < level.bw_rs.metas.size; j++)
    {
        it = level.bw_rs.metas[j];
        lv = self level_of(it);
        if(lv > 0)
            s = s + it.id + ":" + lv + ",";
    }
    SetDvar("bw_rs_mlv_" + self slot_key(), s);
    SetDvar("bw_rs_tok_" + self slot_key(), "" + self.bw_rs_tokens);
}

function meta_tokens(n)
{
    if(n <= 0)
        return;
    self.bw_rs_tokens += n;
    self meta_save();
}

function meta_reset()
{
    back = 0;
    for(j = 0; j < level.bw_rs.metas.size; j++)
    {
        it = level.bw_rs.metas[j];
        lv = self level_of(it);
        for(x = 0; x < lv; x++)
            back += price_of(it, x);
        self.bw_rs_lv["meta:" + it.id] = 0;
    }
    self.bw_rs_tokens += back;
    self meta_save();
    self IPrintLn("Meta upgrades reset: " + back + " tokens back (from the next match)");
}

// tap = next row (an open pick-1-of-3 offer first), hold = buy / take
function input_pressed()
{
    n = GetDvarInt("bw_rs_input", @INPUT@);
    switch(n)
    {
        case 1: return self ActionSlotOneButtonPressed();
        case 2: return self ActionSlotTwoButtonPressed();
        case 3: return self ActionSlotThreeButtonPressed();
    }
    return self ActionSlotFourButtonPressed();
}

function input_think()
{
    self endon("disconnect");
    self endon("bw_modes_spawned");
    while(true)
    {
        wait(0.05);
        if(!self input_pressed())
            continue;
        t0 = GetTime();
        while(self input_pressed() && GetTime() - t0 < level.bw_rs_hold_ms)
            wait(0.05);
        held = GetTime() - t0 >= level.bw_rs_hold_ms;
        if(IsDefined(self.bw_rs_offer) && self.bw_rs_offer.size > 0)
        {
            if(held)
                self take_offer(self.bw_rs_cursor % self.bw_rs_offer.size);
            else
                self.bw_rs_cursor = (self.bw_rs_cursor + 1) % self.bw_rs_offer.size;
        }
        else if(menu_size() > 0)
        {
            if(held)
                self buy(self.bw_rs_cursor % menu_size());
            else
                self.bw_rs_cursor = (self.bw_rs_cursor + 1) % menu_size();
        }
        while(self input_pressed())
            wait(0.05);
    }
}

function hud_think()
{
    self endon("disconnect");
    self endon("bw_modes_spawned");
    if(IsDefined(self.bw_rs_hud))
        self.bw_rs_hud Destroy();
    h = NewClientHudElem(self);
    h.alignX = "left";
    h.alignY = "bottom";
    h.horzAlign = "user_left";
    h.vertAlign = "user_bottom";
    h.x = 12;
    h.y = -140;
    h.fontscale = 1.2;
    h.hidewheninmenu = true;
    self.bw_rs_hud = h;
    r = level.bw_rs;
    last = "";
    while(true)
    {
        wait(0.25);
        s = "";
        if(r.eco && r.cur != "points")
            s = r.label + ": " + self cash();
        if(IsDefined(self.bw_rs_offer) && self.bw_rs_offer.size > 0)
            s = s + "   PICK: " + self.bw_rs_offer[self.bw_rs_cursor % self.bw_rs_offer.size].name;
        else if(menu_size() > 0)
        {
            k = self.bw_rs_cursor % menu_size();
            it = menu_item(k);
            if(!IsDefined(it))
                s = s + "   SHOP: reset meta upgrades";
            else
            {
                lv = self level_of(it);
                cost = "MAX";
                if(lv < it.mx)
                    cost = "" + price_of(it, lv);
                unit = r.label;
                if(it.kind == "meta")
                    unit = "tokens (" + self.bw_rs_tokens + ")";
                s = s + "   SHOP: " + it.name + " " + lv + "/" + it.mx + " - " + cost + " " + unit;
            }
        }
        if(level.bw_rs_in_wave)
            s = s + "   ^1BOSS WAVE";
        if(s != last)
        {
            h SetText(s);
            last = s;
        }
    }
}

// ---------------------------------------------------------------- host console
function player_n(t, k)
{
    p = GetPlayers();
    n = 0;
    if(t.size > k)
        n = Int(t[k]) - 1;
    if(n < 0 || n >= p.size)
        n = 0;
    return p[n];
}

function cmd_think()
{
    level endon("end_game");
    SetDvar("bw_rs_cmd", "");
    while(true)
    {
        wait(0.5);
        c = GetDvarString("bw_rs_cmd");
        if(c == "")
            continue;
        SetDvar("bw_rs_cmd", "");
        t = StrTok(c, " ");
        if(t[0] == "list")
        {
            IPrintLn("mode " + level.bw_mode_id);
            if(IsDefined(level.bw_rs))
            {
                for(i = 0; i < menu_size(); i++)
                {
                    it = menu_item(i);
                    if(IsDefined(it))
                        IPrintLn(i + ": " + it.id + " " + it.name + " (" + it.kind + ")");
                }
            }
        }
        else if(!IsDefined(level.bw_rs))
            continue;
        else if(t[0] == "buy" && t.size > 1)
        {
            p = player_n(t, 2);
            for(i = 0; i < menu_size(); i++)
            {
                it = menu_item(i);
                if(IsDefined(it) && it.id == t[1])
                    p buy(i);
            }
        }
        else if(t[0] == "cash" && t.size > 1)
            player_n(t, 2) cash_add(Int(t[1]));
        else if(t[0] == "wave" && level.bw_rs.waves && !level.bw_rs_in_wave)
            level thread wave(level.round_number);
    }
}
'''


def make_gsc(data, rulesets, enemies, inp=4):
    rows = mode_rule_lines(data) + boss_lines(rulesets, enemies) + [ruleset_lines(rs) for rs in rulesets]
    calls, funcs = K.chunk_funcs("rows_modes", rows, per_func=6)
    cases = "\n".join('        case "%s": return "%s";' % (k, v[2]) for k, v in RULE_MAP.items() if v[2])
    rep = {"@STAMP@": K.stamp(), "@ROW_CALLS@": calls, "@ROW_FUNCS@": funcs, "@OWNER_CASES@": cases, "@INPUT@": str(int(inp))}
    t = GSC
    for k, v in rep.items():
        t = t.replace(k, v)
    return t


def mapping(rep, data, rulesets):
    used = {}
    import mode_build as MB
    for m in data.get("modes", []):
        for k, v in MB.effective(data, m).items():
            if k != "bw_enabled" and str(v).strip() not in ("", "0"):
                used.setdefault(k, []).append(m["id"])
    for c in data.get("rules_catalogue", []):
        k = c["dvar"]
        st, how, own = RULE_MAP.get(k, ("none", "no BO3 code for this rule", ""))
        tail = (" (used by: %s)" % ", ".join(used[k])) if k in used else ""
        rep.map("rule %s - %s%s" % (k, c.get("label", ""), tail), st, how + ((" + owner dvar " + own) if own and st != "full" else ""))
    for b, (st, how) in BLOCK_MAP.items():
        n = sum(1 for rs in rulesets if ((rs.get("blocks") or {}).get(b) or {}).get("on"))
        rep.map("rule-set block %s (%d rule set(s))" % (b, n), st, how)
    import mode_blocks as MBL
    for s in MBL.STATS:
        st, how = STAT_MAP.get(s, ("none", "no BO3 code"))
        rep.map("rule-set stat %s" % s, st, how)
    rep.map("Select Match card (image, template, index)", "none", "BO3 has no Select Match screen: the mode is picked by "
            "dvar bw_mode <id> (the host's menu - e.g. the owner's MODE row in outbreak_startmenu.lua - or the console)")
    rep.map("F7 MODE SHOP Lua page", "none", "BO7 F7 menu Lua; BO3 uses the action-slot HUD row (a LUI page would be "
            "added to the owner's menu mod)")


README = r"""# Blackwing game modes for Black Ops III

Generated {stamp} by `tools\mode_bo3_export.py` (Mode Maker, **Target: BO3**) from `data\modes\modes.json` +
`data\modes\rulesets.json`: **{nm} rule modes** ({mids}) and **{nr} rule-set modes** ({rids}).
Nothing here was copied into any BO3 map or mod.

{install}
## Pick a mode
Set dvar `bw_mode` to a mode id **before the match loads** (the host's menu or `/bw_mode <id>` then `/map_restart`).
Empty = no mode (the script does nothing). The owner's map picks its own modes with outbreak_* dvars; for the rules it
already does itself our script also sets his dvar (start points, start round, zombie speed, difficulty, prices, teams).

## Rule-set modes in game
- Currency on the bottom-left HUD line with the MODE SHOP row: **tap** `[{{+actionslot {inp}}}]` = next item,
  **hold** it 0.5 s = buy (dvar `bw_rs_input 1-4`). An open **Pick 1 of 3** offer takes the row first (random pick after
  the timeout). Meta upgrades are in the same row (paid with tokens).
- Host console: `/bw_rs_cmd "list"`, `"buy <item> <player#>"`, `"cash <n> <player#>"`, `"wave"`.

## Limits
- Compiled offline with `acts gscc -g bo3` only (see `bo3_modes_report.json`); the BO3 linker was **not** run and
  nothing was played in game.
- Meta tokens / upgrades live in session dvars: kept through restarts, lost when the game closes (BO3 GSC cannot write
  files; a Lua save like the owner's rank record would be needed).

## How each feature maps to BO3
{table}

## Cannot be ported
{unmappable}
"""


def export(data_json=None, rulesets_json=None, out=None, inp=4, compile_check=True, log=print, enemies_json=None):
    out = out or K.default_out(KIND)
    rep = K.Report(KIND, out, log)
    import mode_build as MB
    import mode_blocks as MBL
    data = MB.load_data(data_json)
    rsd = MBL.load_rulesets(rulesets_json)
    enemies = MBL.load_enemies(enemies_json)
    import mode_checks as MC
    held = MC.release_problems("release", MB.KRONOS)   # 12-25: nothing is given out while the BO7 test switch is on
    if held:
        rep.check("the BO7 test switch is off", False, held[0].why + ". " + held[0].fix)
        log("RESULT " + json.dumps(rep.result()))
        return 1
    rulesets = list(rsd.get("rulesets") or [])
    # 12-25: Extinction has no Black Ops III script yet: it stays out and the report says so
    left_out = [r for r in rulesets if MBL.ext_on(r)]
    rulesets = [r for r in rulesets if not MBL.ext_on(r)]
    gone = {r["id"] for r in left_out}
    data = dict(data, modes=[m for m in data.get("modes", []) if (m.get("rules") or {}).get("bw_rs_mode") not in gone])
    for r in left_out:
        log("LEFT OUT: '%s' - Extinction has no Black Ops III script yet" % r.get("name"))
    m_errs = [p for p in MB.validate(data, rulesets={r["id"]: True for r in rulesets}) if p[0] == "ERROR"]
    if m_errs:
        rep.check("modes have no errors (Mode Maker checks)", False, "; ".join("%s: %s" % (p[1], p[2]) for p in m_errs[:6]))
        log("RESULT " + json.dumps(rep.result()))
        return 1
    errs = [x for x in MBL.validate_all(rsd, enemies) if x[0] == "ERROR"]
    if errs:
        rep.check("rule sets have no errors (Mode Maker checks)", False, "; ".join("%s: %s" % (w, m) for _l, w, m in errs[:6]))
        log("RESULT " + json.dumps(rep.result()))
        return 1
    # a mode with the id of a rule set is fine when it is that rule set's own card
    clash = {m["id"] for m in data.get("modes", []) if (m.get("rules") or {}).get("bw_rs_mode") != m["id"]} & {r["id"] for r in rulesets}
    rep.check("mode ids and rule-set ids do not clash", not clash, ", ".join(sorted(clash)))
    K.prepare(out)
    gsc = make_gsc(data, rulesets, enemies, inp)
    gsc_path = K.write(os.path.join(out, "scripts", "zm", GSC_NAME + ".gsc"), gsc)
    K.write(os.path.join(out, "zone", GSC_NAME + ".zone"), K.zone_text("Blackwing game modes (mode_bo3_export.py)", [GSC_NAME]))
    mapping(rep, data, rulesets)
    rep.check("one mode() row per rule mode", len(re.findall(r"^    mode\(", gsc, re.M)) == len(data.get("modes", [])))
    rep.check("one rs() row per rule set", len(re.findall(r"^    r = rs\(", gsc, re.M)) == len(rulesets))
    cat = {c["dvar"] for c in data.get("rules_catalogue", [])}
    rep.check("every catalogue rule has a BO3 mapping", cat <= set(RULE_MAP), ", ".join(sorted(cat - set(RULE_MAP))))
    rep.check("every rule-set stat has a BO3 mapping", set(MBL.STATS) <= set(STAT_MAP), ", ".join(sorted(set(MBL.STATS) - set(STAT_MAP))))
    rep.check("every block has a BO3 mapping", set(MBL.BLOCKS) <= set(BLOCK_MAP))
    full_rules = [k for k, v in RULE_MAP.items() if v[0] in ("full", "partial") and not v[2]]
    missing = [k for k in full_rules if k != "bw_game_mode" and k != "bw_speed" and '"%s"' % k not in gsc]
    rep.check("every rule marked full / partial is read by the GSC", not missing, ", ".join(missing))
    K.common_checks(rep, gsc, gsc_path, out, compile_check)
    readme = README.format(stamp=K.stamp(), nm=len(data.get("modes", [])), mids=", ".join(m["id"] for m in data.get("modes", [])),
                           nr=len(rulesets), rids=", ".join(r["id"] for r in rulesets) or "none", inp=inp,
                           install=K.INSTALL_COMMON.format(gsc=GSC_NAME), table=K.mapping_table(rep),
                           unmappable=K.unmappable_list(rep))
    return K.finish(rep, out, readme, "bo3_modes_report.json", {"modes": len(data.get("modes", [])), "rulesets": len(rulesets)}, log)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing Mode Maker modes + rule sets -> Black Ops III (T7)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--data", default=None)
    ap.add_argument("--rulesets", default=None)
    ap.add_argument("--input", type=int, default=4)
    ap.add_argument("--no-compile", action="store_true")
    a = ap.parse_args(argv)
    return export(a.data, a.rulesets, a.out, a.input, compile_check=not a.no_compile)


if __name__ == "__main__":
    sys.exit(main())
