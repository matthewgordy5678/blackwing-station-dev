"""Blackwing Perk / Augment Maker - WaW (T4) and BO1 (T5) OUTPUT (Target: WaW / BO1). Run with py -3.12.

The same 215 perks and the same trigger x effect rows as the BO7 build (zm_blackwing_perks.gsc) and the BO3 output
(perk_bo3_gen.py), written as ONE old-style zombiemode script: maps\\_zm_bw_perks.gsc (no `function` keyword, no
#using / foreach, #include maps\\_utility etc., the stock _zombiemode_score / _laststand / _zombiemode_powerups calls).

    py -3.12 perk_oldcod_gen.py --game waw|bo1 [--perks <perks.json>] [--out <dir>] [--price-scale 1.0] [--check]

Output (<out> = D:\\zm_bo7_staging\\<game>_export\\perks):
    maps\\_zm_bw_perks.gsc       the engine + the generated rows
    zone_lines.txt             WaW: the mod.csv line / BO1: the zone_source\\<map>.csv line
    README.txt                 install steps + what the old engines cannot do
    perks_report.json          per perk: translated or why not
The last line printed is "RESULT <json>".

How it hooks in (no stock file is edited): maps\\<map>.gsc calls maps\\_zm_bw_perks::init(); after
maps\\_zombiemode::main(); . Kills / hits are read from each zombie's own "death" / "damage" notifies; hits you take from
the player's "damage" notify (a cut / ignore is HEALED BACK right after the hit: the old engines have no pre-damage hook
we can rely on without editing _zombiemode.gsc). Perks are bought at a BLACKWING FIZZ spot: a script_struct
targetname "bw_perk_machine" (the Map Maker's WaW / BO1 export writes one per custom perk spot), else beside the first
stock perk machine (trigger "zombie_vending").

UNVERIFIED: WaW / BO1 Mod Tools are not on this PC - the GSC passed our structure lint only (see oldcod_target.lint_gsc).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import oldcod_target as OT  # noqa: E402

PROTO = os.path.dirname(HERE)
DEFAULT_PERKS = os.path.join(PROTO, "data", "perks", "perks.json")
ROWS_PER_FUNC = 30
GSC_NAME = "_zm_bw_perks"

# what the T4 / T5 engine below handles (the BO3 sets minus what the old engines cannot see)
SITE_T = {"K": set(range(1, 22)), "D": set(range(31, 56)), "H": set(range(61, 82)),
          "P": {91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 107, 108, 109, 110, 111, 112, 113, 114, 115, 117}}
FX_DO_E = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 22, 23, 25, 26, 27, 30, 36, 43, 50, 53, 55}
SITE_E = {"K": FX_DO_E | {54, 56}, "D": FX_DO_E | {31, 32, 33, 34, 35, 36, 55}, "H": FX_DO_E | {41, 42},
          "P": FX_DO_E | {46, 47, 49, 51, 52}}
NO_T = {
    "waw": {102: "no slide in World at War", 115: "no jump-button query on WaW players (JumpButtonPressed is T5+)",
            75: "'a hit would down you' needs a pre-damage hook; the old engines only tell us after the hit"},
    "bo1": {102: "no slide in Black Ops 1",
            75: "'a hit would down you' needs a pre-damage hook; the old engines only tell us after the hit"},
}
NO_E = {
    "waw": {53: "no double jump (and no SetVelocity on players) in World at War",
            51: "no unlimited-sprint perk (specialty_unlimitedsprint) in World at War"},
    "bo1": {53: "no double jump in Black Ops 1 (no player SetVelocity we can rely on)"},
}
OLD_KINDS = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 16, 17}
APPROX = {  # translated, but works differently from BO7 / BO3 (README lists them)
    41: "damage cut = healed back right after the hit (a hit that downs you is not cut)",
    42: "ignored hit = healed back right after the hit (a hit that downs you is not ignored)",
    7: "damage-taken cut window = healed back after each hit",
    15: "shield charge = the next zombie hit is healed back",
    52: "armor = zombie damage healed back until the armor is used up",
    8: "slow = the zombie's moveplaybackrate 0.5 (UNVERIFIED field on T4 / T5 zombies)",
    9: "freeze = moveplaybackrate 0.05 (UNVERIFIED)", 25: "freeze = moveplaybackrate 0.05 (UNVERIFIED)",
    26: "slow = moveplaybackrate 0.5 (UNVERIFIED)",
    31: "more damage = an extra hit of the same size x % right after yours",
    55: "overkill spill = half of the killing hit (the old engines do not tell the zombie's health before the hit)",
}


def site_of(t):
    return "K" if t <= 30 else "D" if t <= 60 else "H" if t <= 90 else "P"


def translate(p, game):
    kind = int(p.get("kind", 0))
    fx = p.get("fx") or {}
    if kind == 20:
        t, e = int(fx.get("t", 0)), int(fx.get("e", 0))
        site = site_of(t)
        if t in NO_T[game]:
            return None, "trigger %d (%s): %s" % (t, fx.get("trigger", "?"), NO_T[game][t])
        if e in NO_E[game]:
            return None, "effect %d (%s): %s" % (e, fx.get("effect", "?"), NO_E[game][e])
        if t not in SITE_T[site]:
            return None, "trigger %d (%s) has no %s hook" % (t, fx.get("trigger", "?"), game)
        if e not in SITE_E[site]:
            return None, "effect %d (%s) cannot run at site %s" % (e, fx.get("effect", "?"), site)
        return dict(kind=20, val=0, t=t, e=e, a=fx.get("a", 0), b=fx.get("b", 0), c=fx.get("c", 0),
                    p=fx.get("p", 100), n=fx.get("n", 0)), None
    if kind in OLD_KINDS:
        return dict(kind=kind, val=p.get("value", 0), t=0, e=0, a=0, b=0, c=0, p=100, n=0), None
    return None, "old kind %d has no %s code" % (kind, game)


ENGINE = r"""// _zm_bw_perks.gsc - Blackwing perks for @@TITLE@@ zombies. Generated @@STAMP@@ by tools/perk_oldcod_gen.py
// (@@COUNT@@ perks). Install: README.txt next to this folder. Call maps\_zm_bw_perks::init(); after maps\_zombiemode::main();
// UNVERIFIED: written from the documented T4 / T5 zombiemode scripts, not compiled on this PC.
#include maps\_utility;
#include common_scripts\utility;
#include maps\_zombiemode_utility;

init()
{
    if(GetDvar("bw_perks") == "0")
        return;
    level.bw_rows = [];
    level.bw_by_id = [];
    level.bw_price_scale = @@PRICE_SCALE@@;
    bw_register_all();
    level.bw_round_seen = bw_round_no();
    level thread bw_connect_loop();
    level thread bw_zombie_loop();
    level thread bw_round_loop();
    level thread bw_machine();
    level thread bw_cmd_loop();
}

bw_reg(idx, id, name, cost, kind, val, t, e, a, b, c, p, n, words)
{
    s = SpawnStruct();
    s.idx = idx;
    s.id = id;
    s.name = name;
    s.cost = int(cost * level.bw_price_scale / 10) * 10;
    s.kind = kind;
    s.val = val;
    s.t = t;
    s.e = e;
    s.a = a;
    s.b = b;
    s.c = c;
    s.p = p;
    s.n = n;
    s.words = words;
    s.site = "";
    if(kind == 20)
    {
        if(t <= 30)
            s.site = "K";
        else if(t <= 60)
            s.site = "D";
        else if(t <= 90)
            s.site = "H";
        else
            s.site = "P";
    }
    level.bw_rows[level.bw_rows.size] = s;
    level.bw_by_id[id] = s;
}

@@ROWS@@

// ------------------------------------------------------------------------------------------------ small helpers
bw_val(v, d)
{
    if(isdefined(v))
        return v;
    return d;
}

bw_true(v)
{
    return isdefined(v) && v;
}

bw_min(a, b)
{
    if(a < b)
        return a;
    return b;
}

bw_max(a, b)
{
    if(a > b)
        return a;
    return b;
}

bw_round_no()
{
    return bw_val(level.round_number, 0);
}

bw_zombies()
{
    now = GetTime();
    if(!isdefined(level.bw_ai_list) || bw_val(level.bw_ai_at, -1) != now)
    {
        level.bw_ai_list = GetAiSpeciesArray("axis", "all");
        level.bw_ai_at = now;
    }
    return level.bw_ai_list;
}

bw_near(at, r)
{
    out = [];
    r2 = r * r;
    zs = bw_zombies();
    for(i = 0; i < zs.size; i++)
    {
        z = zs[i];
        if(isdefined(z) && isalive(z) && DistanceSquared(z.origin, at) <= r2)
            out[out.size] = z;
    }
    return out;
}

// a dog / boss / any AI whose animname is not the plain "zombie"
bw_special(z)
{
    if(!isdefined(z))
        return false;
    if(bw_true(z.is_boss) || bw_true(z.bw_boss))
        return true;
    return isdefined(z.animname) && z.animname != "zombie";
}

bw_exp(mod)
{
    if(!isdefined(mod))
        return false;
    return mod == "MOD_GRENADE" || mod == "MOD_GRENADE_SPLASH" || mod == "MOD_EXPLOSIVE" || mod == "MOD_PROJECTILE"
        || mod == "MOD_PROJECTILE_SPLASH";
}

bw_head(mod, loc)
{
    return (isdefined(mod) && mod == "MOD_HEAD_SHOT") || (isdefined(loc) && (loc == "head" || loc == "helmet" || loc == "neck"));
}

bw_in_ls()
{
    return self maps\_laststand::player_is_in_laststand();
}

bw_owner(e)
{
    if(!isdefined(e))
        return undefined;
    if(IsPlayer(e))
        return e;
    if(isdefined(e.owner) && IsPlayer(e.owner))
        return e.owner;
    return undefined;
}

bw_lvm(id)
{
    return 1 + 0.25 * (bw_val(self.bw_perks[id], 1) - 1);
}

bw_has(id)
{
    return isdefined(self.bw_perks) && isdefined(self.bw_perks[id]);
}

bw_say(text)
{
    if(isdefined(self.bw_said) && self.bw_said == text && GetTime() < bw_val(self.bw_said_next, 0))
        return;
    self.bw_said = text;
    self.bw_said_next = GetTime() + 3000;
    self IPrintLnBold(text);
}

// chance + cooldown (c s) + once a round (c < 0)
bw_ready(r)
{
    if(r.p < 100 && RandomInt(100) >= r.p)
        return false;
    now = GetTime();
    if(r.c < 0)
    {
        rnd = bw_round_no();
        if(bw_val(self.bw_rnd[r.id], -1) == rnd)
            return false;
        self.bw_rnd[r.id] = rnd;
        return true;
    }
    if(now < bw_val(self.bw_cd[r.id], 0))
        return false;
    if(r.c >= 1)
        self.bw_cd[r.id] = now + int(r.c * 1000 * self bw_cd_mult());
    return true;
}

bw_cd_mult()
{
    cut = 0;
    for(i = 0; i < self.bw_old.size; i++)
    {
        r = self.bw_old[i];
        if(r.kind == 16)
            cut = cut + r.val * self bw_lvm(r.id);
    }
    return bw_max(0.2, 1 - cut);
}

bw_score_add(n)
{
    if(n >= 1)
        self maps\_zombiemode_score::add_to_player_score(int(n));
}

// ------------------------------------------------------------------------------------------------ buy / give
bw_power_ok()
{
    if(GetDvar("bw_perks_power") != "1")
        return true;
    if(!isdefined(level.flag) || !isdefined(level.flag["electricity_on"]))
        return true;
    return flag("electricity_on");
}

bw_buy(id)
{
    r = level.bw_by_id[id];
    if(!isdefined(r) || !isalive(self) || self bw_in_ls())
        return false;
    if(!bw_power_ok())
    {
        self bw_say("Turn on the power first");
        return false;
    }
    if(self bw_has(id))
    {
        cur = self.bw_perks[id];
        if(cur >= 6)
        {
            self bw_say(r.name + " is at level 6 already");
            return false;
        }
        up = int(r.cost * 0.5 * (cur + 1) / 50) * 50;
        if(self.score < up)
        {
            self bw_say("Level " + (cur + 1) + " of " + r.name + " costs " + up);
            return false;
        }
        self maps\_zombiemode_score::minus_to_player_score(up);
        self.bw_perks[id] = cur + 1;
        self bw_rebuild();
        self bw_say("^2" + r.name + "^7 level " + (cur + 1));
        return true;
    }
    if(self.score < r.cost)
    {
        self bw_say("Not enough points (" + r.cost + ")");
        return false;
    }
    self maps\_zombiemode_score::minus_to_player_score(r.cost);
    self bw_give(id);
    self bw_say("^2" + r.name + "^7: " + r.words);
    return true;
}

bw_give(id)
{
    r = level.bw_by_id[id];
    if(!isdefined(r))
        return;
    if(!isdefined(self.bw_perks))
        self.bw_perks = [];
    if(self bw_has(id))
        return;
    if(r.kind == 15)
    {
        self bw_give_random();
        return;
    }
    self.bw_perks[id] = 1;
    if(r.kind == 5)
    {
        w = self GetCurrentWeapon();
        if(isdefined(w) && w != "none")
            self GiveMaxAmmo(w);
    }
    self bw_rebuild();
    if(r.kind == 20 && r.t == 109)
        self thread bw_fx(r, r.e, r.a, r.b, self.origin, undefined);
}

bw_give_random()
{
    pool = [];
    for(i = 0; i < level.bw_rows.size; i++)
    {
        r = level.bw_rows[i];
        if(r.kind != 15 && !self bw_has(r.id))
            pool[pool.size] = r;
    }
    if(!pool.size)
        return;
    r = pool[RandomInt(pool.size)];
    self bw_give(r.id);
    self bw_say("^2FREE PERK^7: " + r.name);
}

bw_clear()
{
    self.bw_perks = [];
    self.bw_grow = [];
    self bw_rebuild();
}

bw_rebuild()
{
    self.bw_K = [];
    self.bw_D = [];
    self.bw_H = [];
    self.bw_P = [];
    self.bw_old = [];
    hp = 0;
    if(isdefined(self.bw_perks))
    {
        ids = GetArrayKeys(self.bw_perks);
        for(i = 0; i < ids.size; i++)
        {
            id = ids[i];
            r = level.bw_by_id[id];
            if(!isdefined(r))
                continue;
            if(r.kind != 20)
            {
                self.bw_old[self.bw_old.size] = r;
                if(r.kind == 7)
                    hp = hp + int(r.val * self bw_lvm(id));
                continue;
            }
            if(r.site == "K")
                self.bw_K[self.bw_K.size] = r;
            else if(r.site == "D")
                self.bw_D[self.bw_D.size] = r;
            else if(r.site == "H")
                self.bw_H[self.bw_H.size] = r;
            else
                self.bw_P[self.bw_P.size] = r;
            if(r.e == 50)
                hp = hp + bw_val(self.bw_grow[id], 0);
        }
    }
    self.bw_hp_bonus = hp;
    self bw_hp_apply();
    self bw_hud_update();
}

// max health = whatever the stock scripts set (Juggernog etc.) + our bonus; re-applied when they change it
bw_hp_apply()
{
    if(!isdefined(self.maxhealth))
        return;
    bonus = bw_val(self.bw_hp_bonus, 0);
    applied = bw_val(self.bw_hp_applied, 0);
    // the stock scripts set a new max health (Juggernog, a respawn): that value is the new base
    if(isdefined(self.bw_hp_target) && self.maxhealth != self.bw_hp_target)
        applied = 0;
    want = self.maxhealth - applied + bonus;
    self.bw_hp_target = want;
    self.bw_hp_applied = bonus;
    if(want == self.maxhealth)
        return;
    self.maxhealth = want;
    if(bonus > applied && isalive(self) && !self bw_in_ls())
        self.health = int(bw_min(self.maxhealth, self.health + (bonus - applied)));
}

// ------------------------------------------------------------------------------------------------ players
bw_connect_loop()
{
    while(true)
    {
        level waittill("connected", player);
        player thread bw_player();
    }
}

bw_player()
{
    self endon("disconnect");
    while(true)
    {
        self waittill("spawned_player");
        self bw_spawned();
    }
}

bw_spawned()
{
    self notify("bw_perks_respawn");
    if(!isdefined(self.bw_perks) || GetDvar("bw_perks_keep") != "1")
        self.bw_perks = [];
    self.bw_cd = [];
    self.bw_rnd = [];
    self.bw_cnt = [];
    self.bw_sf = [];
    self.bw_grow = bw_val(self.bw_grow, []);
    self.bw_shield = 0;
    self.bw_armor = 0;
    self.bw_stack = 0;
    self.bw_spd_until = 0;
    self.bw_spd_pct = 0;
    self.bw_dw_until = 0;
    self.bw_dw_pct = 0;
    self.bw_aw_until = 0;
    self.bw_aw_pct = 0;
    self.bw_rg_until = 0;
    self.bw_rg_amt = 0;
    self.bw_ck_until = 0;
    self.bw_god_until = 0;
    self.bw_regacc = 0;
    self.bw_lastkill = 0;
    self.bw_lasthit = GetTime();
    self.bw_swap_t = 0;
    self.bw_kround = -1;
    self.bw_hround = -1;
    self.bw_hits_rnd = 0;
    self.bw_rseen = bw_round_no();
    self.bw_round_t = GetTime();
    self.bw_wlast = "";
    self.bw_cliplast = -1;
    self.bw_stocklast = -1;
    self.bw_lastpos = self.origin;
    self.bw_ticks = 0;
    self.bw_cloaked = false;
    self.bw_sprint_on = false;
    self.bw_speed_set = false;
    self.bw_threads = 0;
    self.bw_kills5 = 0;
    self.bw_wind_cd = 0;
    self.bw_dying_cd = 0;
    self.bw_supply_at = GetTime() + 90000;
    self.bw_wisp_at = GetTime() + 6000;
    self.bw_was_ls = false;
    self.fs_still_ms = 0;
    self.fs_crouch_ms = 0;
    self.fs_air_ms = 0;
    self.fs_mates = 0;
    self.fs_alone = true;
    self.fs_sur = false;
    self.fs_contact = false;
    self.fs_still = false;
    self.fs_crouch = false;
    self.fs_air = false;
    self.fs_sprint = false;
    self.fs_moving = false;
    self.fs_low = false;
    self.fs_full = false;
    self bw_hud_make();
    self bw_rebuild();
    self thread bw_player_loop();
    self thread bw_player_damage();
}

bw_down()
{
    self bw_cloak(false);
    if(GetDvar("bw_perks_keep") == "1")
        return;
    self.bw_perks = [];
    self.bw_grow = [];
    self bw_rebuild();
}

bw_player_loop()
{
    self endon("disconnect");
    self endon("bw_perks_respawn");
    while(true)
    {
        wait(0.25);
        if(!isalive(self))
            continue;
        ls = self bw_in_ls();
        if(ls && !self.bw_was_ls)
            self bw_down();
        self.bw_was_ls = ls;
        self bw_hp_apply();
        self bw_tick();
    }
}

// P: the player's state every 0.25 s (speed from the position change: no GetVelocity on T4 players)
bw_state()
{
    now = GetTime();
    self.bw_ticks++;
    flat = (self.origin[0], self.origin[1], 0);
    lastflat = (self.bw_lastpos[0], self.bw_lastpos[1], 0);
    moved = Distance(self.origin, self.bw_lastpos);
    spd = Distance(flat, lastflat) * 4;
    self.bw_lastpos = self.origin;
    stance = self GetStance();
    gnd = self IsOnGround();
    self.fs_air = !gnd;
    self.fs_crouch = stance == "crouch" || stance == "prone";
    self.ev_tele = moved > 400 && self.bw_ticks > 8;
    if(moved < 4)
        self.fs_still_ms += 250;
    else
        self.fs_still_ms = 0;
    self.fs_still = self.fs_still_ms >= 1000;
    if(self.fs_crouch)
        self.fs_crouch_ms += 250;
    else
        self.fs_crouch_ms = 0;
    self.fs_sprint = gnd && stance == "stand" && spd > 220;
    self.fs_moving = spd > 60;
    self.ev_land = false;
    if(self.fs_air)
        self.fs_air_ms += 250;
    else
    {
        self.ev_land = self.fs_air_ms >= 750;
        self.fs_air_ms = 0;
    }
    self.ev_jump = self.fs_air && self.fs_air_ms >= 250 && @@JUMP@@;
    self.fs_low = self.health * 100 <= self.maxhealth * 40;
    self.fs_full = self.health >= self.maxhealth;
    self.ev_swap = false;
    self.ev_reload = false;
    self.ev_empty = false;
    w = self GetCurrentWeapon();
    if(isdefined(w) && w != "none")
    {
        clip = self GetWeaponAmmoClip(w);
        stock = self GetWeaponAmmoStock(w);
        if(self.bw_wlast != "" && w != self.bw_wlast)
        {
            self.ev_swap = true;
            self.bw_swap_t = now;
        }
        else if(self.bw_wlast != "")
        {
            if(clip >= self.bw_cliplast + 2 && stock < self.bw_stocklast)
                self.ev_reload = true;
            if(clip < 1 && self.bw_cliplast >= 1)
                self.ev_empty = true;
        }
        self.bw_cliplast = clip;
        self.bw_stocklast = stock;
        self.bw_wlast = w;
    }
    self.ev_rstart = false;
    r = bw_round_no();
    if(r != self.bw_rseen)
    {
        self.bw_rseen = r;
        self.bw_round_t = now;
        self.ev_rstart = true;
    }
    if(self.bw_ticks % 2 == 0)
    {
        self.fs_mates = 0;
        self.fs_alone = true;
        ps = get_players();
        for(i = 0; i < ps.size; i++)
        {
            q = ps[i];
            if(!isdefined(q) || q == self || !isalive(q))
                continue;
            d2 = DistanceSquared(q.origin, self.origin);
            if(d2 <= 640000)
                self.fs_alone = false;
            if(d2 <= 160000 && !(q bw_in_ls()))
                self.fs_mates++;
        }
        zs = bw_near(self.origin, 250);
        self.fs_contact = false;
        for(i = 0; i < zs.size; i++)
        {
            if(DistanceSquared(zs[i].origin, self.origin) <= 8100)
                self.fs_contact = true;
        }
        self.fs_sur = zs.size >= 4;
    }
}

bw_tick()
{
    if(!isdefined(self.bw_perks) || !self.bw_perks.size)
    {
        if(self.bw_cloaked || self.bw_sprint_on || self.bw_speed_set)
        {
            self bw_cloak(false);
            self bw_sprint(false);
            self bw_speed(0);
        }
        return;
    }
    now = GetTime();
    self bw_state();
    ls = self bw_in_ls();
    cspd = 0;
    creg = 0;
    cck = false;
    csprint = false;
    if(self.bw_stack > 0.01 && now - self.bw_lastkill > 3000)
        self.bw_stack = 0;
    if(!self.fs_still)
        self.bw_sf = [];
    for(i = 0; i < self.bw_P.size; i++)
    {
        r = self.bw_P[i];
        ok = false;
        switch(r.t)
        {
            case 91: case 113: ok = true; break;
            case 92: ok = self.fs_still; break;
            case 93: ok = self.fs_crouch; break;
            case 94: ok = self.fs_sprint; break;
            case 95: ok = self.fs_air; break;
            case 96: ok = self.fs_low; break;
            case 97: ok = self.fs_full; break;
            case 98: ok = self.fs_mates >= 1; break;
            case 99: ok = self.fs_sur; break;
            case 100: ok = self.ev_reload; break;
            case 101: ok = self.ev_swap; break;
            case 102: ok = false; break;
            case 103: ok = self.ev_rstart; break;
            case 104: ok = false; break;
            case 107: ok = self.ev_empty; break;
            case 108: ok = self.fs_contact; break;
            case 109: ok = false; break;
            case 110: ok = self.fs_alone; break;
            case 111:
                if(self.fs_still_ms >= r.n * 1000 && !isdefined(self.bw_sf[r.id]))
                {
                    self.bw_sf[r.id] = true;
                    ok = true;
                }
                break;
            case 112: ok = self.ev_tele; break;
            case 114: ok = self.bw_shield < 1 && now - self.bw_lasthit >= r.c * 1000; break;
            case 115: ok = self.ev_jump; break;
            case 117: ok = self.ev_land; break;
        }
        if(!ok)
            continue;
        a = r.a * self bw_lvm(r.id);
        if(r.e == 46)
            cspd += a / 100;
        else if(r.e == 47)
            creg += a;
        else if(r.e == 49)
        {
            if(self.fs_crouch_ms >= 2000)
                cck = true;
        }
        else if(r.e == 51)
            csprint = true;
        else if(r.e == 52)
            self.bw_armor = bw_min(a, self.bw_armor + a / 12);
        else if(self bw_ready(r))
            self thread bw_fx(r, r.e, a, r.b, self.origin, undefined);
    }
    for(i = 0; i < self.bw_old.size; i++)
    {
        r = self.bw_old[i];
        v = r.val * self bw_lvm(r.id);
        switch(r.kind)
        {
            case 1: cspd += v; break;
            case 17: creg += v * 4; break;
            case 8:
                if(!ls && self.health * 100 <= self.maxhealth * 35 && now >= self.bw_wind_cd)
                {
                    self.bw_wind_cd = now + int(60000 * self bw_cd_mult());
                    self.health = self.maxhealth;
                    self.bw_spd_pct = bw_max(self.bw_spd_pct, 35);
                    self.bw_spd_until = now + 3000;
                    self bw_say("^2SECOND WIND");
                }
                break;
            case 9:
                if(!ls && self.health * 100 <= self.maxhealth * 20 && now >= self.bw_dying_cd)
                {
                    self.bw_dying_cd = now + int(120000 * self bw_cd_mult());
                    self.health = self.maxhealth;
                    self.bw_god_until = now + 8000;
                    self bw_say("^2DYING WISH");
                }
                break;
            case 10:
                if(self.fs_still_ms >= 3000)
                    cck = true;
                break;
            case 11:
                if(!ls && now >= self.bw_supply_at)
                {
                    self.bw_supply_at = now + int(90000 * self bw_cd_mult() / self bw_lvm(r.id));
                    self thread bw_powerup(self.origin + AnglesToForward((0, self GetPlayerAngles()[1], 0)) * 70);
                }
                break;
            case 12:
                if(!ls && now >= self.bw_wisp_at)
                {
                    self.bw_wisp_at = now + int(6000 * self bw_cd_mult());
                    self thread bw_wisp(0.5 * self bw_lvm(r.id));
                }
                break;
        }
    }
    spd = cspd;
    if(now < self.bw_spd_until)
        spd += self.bw_spd_pct / 100;
    self bw_speed(spd);
    reg = creg;
    if(now < self.bw_rg_until)
        reg += self.bw_rg_amt;
    if(reg > 0.01 && !ls && self.health >= 1 && self.health < self.maxhealth)
    {
        self.bw_regacc += reg / 4;
        if(self.bw_regacc >= 1)
        {
            self.health = int(bw_min(self.maxhealth, self.health + int(self.bw_regacc)));
            self.bw_regacc -= int(self.bw_regacc);
        }
    }
    else
        self.bw_regacc = 0;
    self bw_cloak(!ls && (cck || now < self.bw_ck_until));
    self bw_sprint(csprint);
}

bw_speed(add)
{
    if(add < 0.001 && !self.bw_speed_set)
        return;
    if(add < 0.001)
    {
        self.bw_speed_set = false;
        self SetMoveSpeedScale(1);
        return;
    }
    v = 1 + bw_min(add, 1.5);
    if(self.bw_speed_set && isdefined(self.bw_speed_v) && abs(self.bw_speed_v - v) < 0.001)
        return;
    self.bw_speed_set = true;
    self.bw_speed_v = v;
    self SetMoveSpeedScale(v);
}

bw_cloak(on)
{
    if(on && !self.bw_cloaked)
    {
        self.bw_cloaked = true;
        self.ignoreme = true;
    }
    else if(!on && bw_true(self.bw_cloaked))
    {
        self.bw_cloaked = false;
        self.ignoreme = false;
    }
}

bw_sprint(on)
{
    if(on && !self.bw_sprint_on)
    {
        self.bw_sprint_on = true;
@@SPRINT_ON@@
    }
    else if(!on && bw_true(self.bw_sprint_on))
    {
        self.bw_sprint_on = false;
@@SPRINT_OFF@@
    }
}

bw_powerup(at)
{
    level thread maps\_zombiemode_powerups::powerup_drop(at);
}

bw_wisp(share)
{
    best = undefined;
    best_d = 320 * 320;
    zs = bw_zombies();
    for(i = 0; i < zs.size; i++)
    {
        z = zs[i];
        if(!isdefined(z) || !isalive(z) || bw_special(z))
            continue;
        d = DistanceSquared(z.origin, self.origin);
        if(d <= best_d)
        {
            best = z;
            best_d = d;
        }
    }
    if(isdefined(best))
        self bw_hurt(best, int(bw_val(best.maxhealth, best.health) * bw_min(0.9, share)) + 1);
}

// ------------------------------------------------------------------------------------------------ effects
// perk damage (self = player); the zombie's own damage watcher skips it (no perks on perk damage)
bw_hurt(z, amt)
{
    if(!isdefined(z) || !isalive(z) || amt < 1)
        return;
    z.bw_perk_hit = true;
    z DoDamage(int(amt), z.origin, self);
    if(isdefined(z))
        z.bw_perk_hit = undefined;
}

// self = zombie: slower (0.5) / held (0.05) for s seconds (moveplaybackrate; UNVERIFIED on T4 / T5 zombies)
bw_slow(s, rate)
{
    if(!isdefined(self) || !isalive(self))
        return;
    if(bw_true(self.is_boss) && rate < 0.1)
        rate = 0.5;
    self endon("death");
    self notify("bw_perk_slow");
    self endon("bw_perk_slow");
    self.bw_mk = GetTime() + int(s * 1000);
    old = bw_val(self.bw_rate_old, bw_val(self.moveplaybackrate, 1));
    self.bw_rate_old = old;
    self.moveplaybackrate = rate;
    wait(s);
    self.moveplaybackrate = old;
    self.bw_rate_old = undefined;
}

bw_burn_start(z, pct, secs)
{
    if(!isdefined(z) || !isalive(z))
        return;
    z.bw_bn_pct = pct;
    z.bw_bn_left = int(bw_max(1, secs));
    z.bw_bn_by = self;
    z.bw_mk = GetTime() + int(secs * 1000);
    if(!bw_true(z.bw_bn_on))
        z thread bw_burn();
}

bw_burn()
{
    self endon("death");
    self.bw_bn_on = true;
    while(isalive(self) && self.bw_bn_left >= 1)
    {
        wait(1);
        self.bw_bn_left--;
        hp = bw_max(self.health, bw_val(self.maxhealth, self.health));
        if(isdefined(self.bw_bn_by) && IsPlayer(self.bw_bn_by))
            self.bw_bn_by bw_hurt(self, int(hp * self.bw_bn_pct / 100) + 15);
    }
    self.bw_bn_on = false;
}

bw_fx(r, e, a, b, pos, tg)
{
    self endon("disconnect");
    if(self.bw_threads > 48)
        return;
    self.bw_threads++;
    wait(0.05);
    self.bw_threads--;
    if(!isdefined(pos))
        pos = self.origin;
    now = GetTime();
    if(e == 22)
    {
        k = RandomInt(4);
        if(k == 0)
        {
            e = 14;
            a = 10;
            b = 3;
            tg = undefined;
        }
        else if(k == 1)
        {
            e = 8;
            a = 200;
            b = 3;
        }
        else if(k == 2)
        {
            e = 9;
            a = 200;
            b = 2;
        }
        else
        {
            e = 10;
            a = 40;
        }
    }
    ls = self bw_in_ls();
    switch(e)
    {
        case 1:
            self bw_score_add(a);
            break;
        case 2:
            if(!ls && self.health >= 1 && self.health < self.maxhealth)
                self.health = int(bw_min(self.maxhealth, self.health + int(a)));
            break;
        case 3: case 4: case 16: case 18:
            w = self GetCurrentWeapon();
            if(!isdefined(w) || w == "none")
                break;
            cs = WeaponClipSize(w);
            if(e == 3)
            {
                cl = self GetWeaponAmmoClip(w) + int(a);
                if(cs >= 1 && cl > cs)
                    cl = cs;
                self SetWeaponAmmoClip(w, cl);
            }
            else if(e == 4)
                self SetWeaponAmmoStock(w, self GetWeaponAmmoStock(w) + int(bw_max(1, cs * a / 100)));
            else if(e == 16)
                self SetWeaponAmmoClip(w, cs);
            else
                self GiveMaxAmmo(w);
            break;
        case 5:
            if(now >= self.bw_spd_until || a > self.bw_spd_pct)
                self.bw_spd_pct = a;
            self.bw_spd_until = now + int(b * 1000);
            break;
        case 6:
            if(now >= self.bw_dw_until || a > self.bw_dw_pct)
                self.bw_dw_pct = a;
            self.bw_dw_until = now + int(b * 1000);
            break;
        case 7:
            if(now >= self.bw_aw_until || a > self.bw_aw_pct)
                self.bw_aw_pct = bw_min(80, a);
            self.bw_aw_until = now + int(b * 1000);
            break;
        case 8: case 9: case 10: case 11: case 27:
            rad = 200;
            if(e == 8 || e == 9)
                rad = bw_min(600, a);
            else if(e == 11)
                rad = 400;
            else if(e == 27)
                rad = 600;
            most = 24;
            if(e == 11)
                most = int(bw_max(1, bw_min(6, a)));
            zs = bw_near(pos, rad);
            for(i = 0; i < zs.size && i < most; i++)
            {
                z = zs[i];
                if(e == 8)
                    z thread bw_slow(b, 0.5);
                else if(e == 9)
                    z thread bw_slow(b, 0.05);
                else if(e == 10)
                {
                    pct = a;
                    if(bw_special(z))
                        pct = pct / 3;
                    self bw_hurt(z, int(z.health * pct / 100) + 50);
                }
                else if(e == 11)
                {
                    z.bw_ele_hit = true;
                    self bw_hurt(z, int(z.health * 0.4) + 30);
                }
                else
                {
                    z.bw_mku = now + int(b * 1000);
                    z.bw_mkp = a;
                }
            }
            break;
        case 14:
            if(isdefined(tg) && isalive(tg))
                self bw_burn_start(tg, a, b);
            else
            {
                zs = bw_near(pos, 150);
                for(i = 0; i < zs.size; i++)
                    self bw_burn_start(zs[i], a, b);
            }
            break;
        case 25:
            if(isdefined(tg) && isalive(tg) && !IsPlayer(tg))
                tg thread bw_slow(b, 0.05);
            break;
        case 26:
            if(isdefined(tg) && isalive(tg) && !IsPlayer(tg))
                tg thread bw_slow(b, 0.5);
            break;
        case 43:
            if(isdefined(tg) && isalive(tg) && !IsPlayer(tg))
            {
                tg.bw_ele_hit = true;
                self bw_hurt(tg, int(tg.health * a / 100) + 20);
            }
            break;
        case 12:
            self bw_powerup(pos + (0, 0, 10));
            break;
        case 13:
            self.bw_ck_until = bw_max(self.bw_ck_until, now + int(b * 1000));
            break;
        case 15:
            self.bw_shield = int(bw_min(3, self.bw_shield + bw_max(1, int(a))));
            break;
        case 17:
            self.bw_rg_amt = a;
            self.bw_rg_until = now + int(b * 1000);
            break;
        case 19: case 20:
            ps = get_players();
            for(i = 0; i < ps.size; i++)
            {
                q = ps[i];
                if(!isdefined(q) || !isalive(q))
                    continue;
                if(e == 19)
                    q bw_score_add(a);
                else if(DistanceSquared(q.origin, self.origin) <= 160000 && !(q bw_in_ls()))
                    q.health = int(bw_min(q.maxhealth, q.health + int(a)));
            }
            break;
        case 23:
            self bw_give_random();
            break;
        case 30:
            ws = self GetWeaponsListPrimaries();
            for(i = 0; i < ws.size; i++)
                self GiveMaxAmmo(ws[i]);
            break;
        case 36: case 55:
            rad = 120;
            if(e == 55)
                rad = 250;
            hits = 0;
            zs = bw_near(pos, rad);
            for(i = 0; i < zs.size; i++)
            {
                z = zs[i];
                if(isdefined(tg) && z == tg)
                    continue;
                self bw_hurt(z, a);
                hits++;
                if(e == 55 || hits >= 8)
                    break;
            }
            break;
        case 50:
            if(isdefined(r))
            {
                self.bw_grow[r.id] = int(bw_min(b, bw_val(self.bw_grow[r.id], 0) + int(a)));
                self bw_rebuild();
            }
            break;
    }
}

// ------------------------------------------------------------------------------------------------ K + D: zombies
bw_zombie_loop()
{
    while(true)
    {
        zs = GetAiSpeciesArray("axis", "all");
        for(i = 0; i < zs.size; i++)
        {
            z = zs[i];
            if(!isdefined(z) || bw_true(z.bw_seen))
                continue;
            z.bw_seen = true;
            z thread bw_z_damage();
            z thread bw_z_death();
        }
        wait(0.2);
    }
}

bw_z_death()
{
    self waittill("death", attacker);
    if(!isdefined(attacker))
        attacker = self.attacker;
    p = bw_owner(attacker);
    if(!isdefined(p) || !isdefined(p.bw_perks) || !p.bw_perks.size || !isalive(p))
        return;
    p bw_kill_site(self);
}

bw_z_damage()
{
    self endon("death");
    while(true)
    {
        self waittill("damage", amount, attacker, dir, point, mod);
        if(bw_true(self.bw_perk_hit))
            continue;
        self.bw_lastmod = mod;
        p = bw_owner(attacker);
        if(isdefined(p) && isdefined(p.bw_D))
            self bw_dealt(p, amount, mod);
    }
}

bw_kill_site(z)
{
    now = GetTime();
    pos = z.origin;
    mod = bw_val(z.damagemod, bw_val(z.bw_lastmod, ""));
    multi = now - self.bw_lastkill <= 2000;
    r_now = bw_round_no();
    first = self.bw_kround != r_now;
    self.bw_kround = r_now;
    self.bw_lastkill = now;
    ls = self bw_in_ls();
    for(i = 0; i < self.bw_old.size; i++)
    {
        r = self.bw_old[i];
        v = r.val * self bw_lvm(r.id);
        switch(r.kind)
        {
            case 2: self bw_score_add(v); break;
            case 3:
                self.bw_kills5++;
                if(self.bw_kills5 >= 5)
                {
                    self.bw_kills5 = 0;
                    self bw_score_add(v);
                }
                break;
            case 4:
                if(!ls)
                    self.health = int(bw_min(self.maxhealth, self.health + int(v)));
                break;
            case 5:
                self thread bw_fx(undefined, 3, v, 0, pos, undefined);
                break;
            case 11:
                if(RandomInt(100) < 2)
                    self thread bw_powerup(pos);
                break;
        }
    }
    if(!self.bw_K.size)
        return;
    hs = bw_head(mod, z.damagelocation);
    mel = IsSubStr(mod, "MELEE");
    exp = bw_exp(mod);
    ele = IsSubStr(mod, "BURN") || IsSubStr(mod, "FIRE") || IsSubStr(mod, "ELEC") || bw_true(z.bw_ele_hit) || bw_true(z.bw_bn_on);
    spec = bw_special(z);
    d2 = DistanceSquared(self.origin, pos);
    clip0 = false;
    w = self GetCurrentWeapon();
    if(isdefined(w) && w != "none" && !mel)
        clip0 = self GetWeaponAmmoClip(w) < 1;
    for(i = 0; i < self.bw_K.size; i++)
    {
        r = self.bw_K[i];
        ok = false;
        switch(r.t)
        {
            case 1: ok = true; break;
            case 2: ok = hs; break;
            case 3: ok = mel; break;
            case 4: ok = exp; break;
            case 5: ok = spec; break;
            case 6: ok = self.fs_crouch; break;
            case 7: ok = self.fs_air; break;
            case 8: ok = self.fs_sprint; break;
            case 9: ok = self.health * 2 <= self.maxhealth; break;
            case 10: ok = multi; break;
            case 11:
                self.bw_cnt[r.id] = bw_val(self.bw_cnt[r.id], 0) + 1;
                if(self.bw_cnt[r.id] >= r.n)
                {
                    self.bw_cnt[r.id] = 0;
                    ok = true;
                }
                break;
            case 12: ok = clip0; break;
            case 13: ok = d2 <= 22500; break;
            case 14: ok = d2 >= 810000; break;
            case 15: ok = self.fs_still; break;
            case 16: ok = first; break;
            case 17: ok = ele; break;
            case 18: ok = now - self.bw_swap_t <= 1000; break;
            case 19: ok = self.fs_mates >= 1; break;
            case 20: ok = self.fs_sur; break;
            case 21: ok = self.fs_full; break;
        }
        if(!ok || !self bw_ready(r))
            continue;
        a = r.a * self bw_lvm(r.id);
        if(r.e == 56)
            self.bw_stack = bw_min(50, self.bw_stack + a);
        else if(r.e == 54)
        {
            cut = int(a * 1000);
            ks = GetArrayKeys(self.bw_cd);
            for(j = 0; j < ks.size; j++)
                self.bw_cd[ks[j]] = self.bw_cd[ks[j]] - cut;
            self.bw_wind_cd -= cut;
            self.bw_dying_cd -= cut;
        }
        else
            self thread bw_fx(r, r.e, a, r.b, pos, undefined);
    }
}

// self = the zombie just hit (AFTER the hit), p = the player: extra damage / kill / effects
bw_dealt(p, dmg, mod)
{
    now = GetTime();
    add = 0;
    kill = false;
    if(isdefined(self.bw_mku) && now < self.bw_mku)
        add += bw_val(self.bw_mkp, 0);
    if(now < p.bw_dw_until)
        add += p.bw_dw_pct;
    if(p.bw_stack > 0.01)
        add += p.bw_stack;
    alive = isalive(self);
    if(p.bw_D.size)
    {
        mod = bw_val(mod, "");
        hs = bw_head(mod, self.damagelocation);
        mel = IsSubStr(mod, "MELEE");
        exp = bw_exp(mod);
        spec = bw_special(self);
        tfull = alive && isdefined(self.maxhealth) && self.health + dmg >= self.maxhealth;
        d2 = DistanceSquared(p.origin, self.origin);
        clip = -1;
        cs = -1;
        w = p GetCurrentWeapon();
        if(isdefined(w) && w != "none" && !mel)
        {
            clip = p GetWeaponAmmoClip(w);
            cs = WeaponClipSize(w);
        }
        for(i = 0; i < p.bw_D.size; i++)
        {
            r = p.bw_D[i];
            ok = false;
            switch(r.t)
            {
                case 31: ok = true; break;
                case 32: ok = hs; break;
                case 33: ok = mel; break;
                case 34: ok = exp; break;
                case 35: ok = spec; break;
                case 36: ok = tfull; break;
                case 37: ok = p.fs_crouch; break;
                case 38: ok = p.fs_air; break;
                case 39: ok = d2 <= 22500; break;
                case 40: ok = d2 >= 810000; break;
                case 41: ok = clip >= 0 && clip < 1; break;
                case 42: ok = now - p.bw_swap_t <= 1000; break;
                case 43: ok = p.fs_still; break;
                case 44: ok = p.fs_low; break;
                case 45: ok = p.fs_full; break;
                case 46: ok = p.origin[2] - self.origin[2] > 60; break;
                case 47: ok = now - p.bw_lastkill <= 3000; break;
                case 48: ok = p.fs_sur; break;
                case 49: ok = p.fs_alone; break;
                case 50: ok = now - p.bw_round_t <= 30000; break;
                case 51: ok = (isdefined(self.bw_mk) && now < self.bw_mk) || (isdefined(self.bw_mku) && now < self.bw_mku); break;
                case 52: ok = cs >= 2 && clip >= cs - 1; break;
                case 53: ok = p.fs_moving; break;
                case 54: ok = p.fs_mates >= 1; break;
                case 55:
                    if(isdefined(self.angles))
                        ok = VectorDot(AnglesToForward(self.angles), VectorNormalize(p.origin - self.origin)) < -0.3;
                    break;
            }
            if(!ok || !p bw_ready(r))
                continue;
            a = r.a * p bw_lvm(r.id);
            switch(r.e)
            {
                case 31: add += a; break;
                case 32: if(!spec && RandomInt(100) < a) kill = true; break;
                case 33:
                    if(!spec && alive && isdefined(self.maxhealth) && self.health * 100 <= self.maxhealth * a)
                        kill = true;
                    break;
                case 34:
                    heal = int(bw_min(25, dmg * a / 100));
                    if(heal >= 1)
                        p thread bw_fx(r, 2, heal, 0, self.origin, undefined);
                    break;
                case 35: p thread bw_fx(r, 1, a, 0, self.origin, undefined); break;
                case 36: p thread bw_fx(r, 36, dmg * a / 100, 0, self.origin, self); break;
                case 55:
                    if(!alive)
                        p thread bw_fx(r, 55, int(dmg / 2), 0, self.origin, self);
                    break;
                default: p thread bw_fx(r, r.e, a, r.b, self.origin, self); break;
            }
        }
    }
    if(!alive)
        return;
    if(kill)
        p bw_hurt(self, self.health + 10);
    else if(add > 0.5)
        p bw_hurt(self, int(dmg * add / 100));
}

// ------------------------------------------------------------------------------------------------ H: hits you take
bw_player_damage()
{
    self endon("disconnect");
    self endon("bw_perks_respawn");
    while(true)
    {
        self waittill("damage", amount, attacker, dir, point, mod);
        if(!isdefined(self.bw_perks) || amount < 1)
            continue;
        kept = amount;
        if(GetTime() < self.bw_god_until)
            kept = 0;
        else if(self.bw_perks.size)
            kept = self bw_taken(attacker, amount, bw_val(mod, ""));
        back = amount - kept;
        if(back >= 1 && isalive(self) && !self bw_in_ls())
            self.health = int(bw_min(self.maxhealth, self.health + back));
    }
}

// -> the damage the hit should have done (the rest is healed back)
bw_taken(atk, n, mod)
{
    now = GetTime();
    ai = isdefined(atk) && !IsPlayer(atk) && isdefined(atk.team) && atk.team == "axis";
    fall = mod == "MOD_FALLING";
    exp = bw_exp(mod);
    fire = IsSubStr(mod, "BURN") || IsSubStr(mod, "FIRE");
    spec = ai && bw_special(atk);
    before = self.health + n;
    full = before >= self.maxhealth;
    low = self.health * 100 <= self.maxhealth * 40;
    if(ai)
    {
        self.bw_lasthit = now;
        r_now = bw_round_no();
        if(self.bw_hround != r_now)
        {
            self.bw_hround = r_now;
            self.bw_hits_rnd = 0;
        }
        self.bw_hits_rnd++;
    }
    red = 0;
    ign = false;
    for(i = 0; i < self.bw_H.size; i++)
    {
        r = self.bw_H[i];
        ok = false;
        switch(r.t)
        {
            case 61: case 68: ok = ai; break;
            case 62: ok = exp; break;
            case 63: ok = fall; break;
            case 64: ok = fire; break;
            case 65: ok = ai && self.fs_still; break;
            case 66: ok = ai && self.fs_crouch; break;
            case 67: ok = ai && low; break;
            case 69: ok = ai && self.bw_hits_rnd <= r.n; break;
            case 70: ok = ai && self.fs_mates >= 1; break;
            case 71: ok = ai && self.fs_sur; break;
            case 72: ok = ai && self.fs_sprint; break;
            case 73: ok = self.fs_air; break;
            case 74: ok = spec; break;
            case 75: ok = false; break;
            case 76: ok = ai && full; break;
            case 77: ok = ai && now - self.bw_lastkill <= 3000; break;
            case 78:
                if(ai && isdefined(atk.origin))
                    ok = VectorDot(AnglesToForward(self GetPlayerAngles()), VectorNormalize(atk.origin - self.origin)) < -0.3;
                break;
            case 79: ok = ai && self.fs_moving && !self.fs_sprint; break;
            case 80: ok = !ai && !fall && !(isdefined(atk) && IsPlayer(atk)); break;
            case 81:
                if(ai && isdefined(atk.origin))
                    ok = self.origin[2] - atk.origin[2] > 50;
                break;
        }
        if(!ok || !self bw_ready(r))
            continue;
        a = r.a * self bw_lvm(r.id);
        if(r.e == 41)
        {
            if(r.t == 70)
                a = a * bw_min(4, self.fs_mates);
            red += a;
        }
        else if(r.e == 42)
            ign = true;
        else
            self thread bw_fx(r, r.e, a, r.b, self.origin, atk);
    }
    if(ign)
        return 0;
    red = bw_min(80, red);
    if(red > 0.5)
        n = int(n * (100 - red) / 100);
    if(now < self.bw_aw_until)
        n = int(n * (100 - self.bw_aw_pct) / 100);
    if(ai && self.bw_shield >= 1 && n >= 1)
    {
        self.bw_shield--;
        return 0;
    }
    if(ai && self.bw_armor >= 1 && n >= 1)
    {
        absorb = int(bw_min(self.bw_armor, n));
        self.bw_armor -= absorb;
        n -= absorb;
    }
    return n;
}

// ------------------------------------------------------------------------------------------------ rounds (polled)
bw_round_loop()
{
    while(true)
    {
        wait(0.25);
        r = bw_round_no();
        if(r == level.bw_round_seen)
            continue;
        level.bw_round_seen = r;
        ps = get_players();
        for(i = 0; i < ps.size; i++)
        {
            p = ps[i];
            if(!isalive(p) || !isdefined(p.bw_perks) || !p.bw_perks.size || p bw_in_ls())
                continue;
            for(j = 0; j < p.bw_P.size; j++)
            {
                q = p.bw_P[j];
                if(q.t == 104)
                    p thread bw_fx(q, q.e, q.a * p bw_lvm(q.id), q.b, p.origin, undefined);
            }
            for(j = 0; j < p.bw_old.size; j++)
            {
                q = p.bw_old[j];
                if(q.kind == 6)
                {
                    ws = p GetWeaponsListPrimaries();
                    for(k = 0; k < ws.size; k++)
                        p GiveMaxAmmo(ws[k]);
                    p thread bw_fx(q, 16, 0, 0, p.origin, undefined);
                    p.health = p.maxhealth;
                    p bw_score_add(250 * p bw_lvm(q.id));
                }
                else if(q.kind == 14 && isdefined(p.score))
                    p bw_score_add(bw_min(400 * p bw_lvm(q.id), p.score * q.val * p bw_lvm(q.id) / 100));
            }
        }
    }
}

// ------------------------------------------------------------------------------------------------ BLACKWING FIZZ
bw_machine_spot()
{
    s = getstruct("bw_perk_machine", "targetname");
    if(isdefined(s))
        return s.origin;
    vs = GetEntArray("zombie_vending", "targetname");
    if(vs.size)
        return vs[0].origin + AnglesToForward(vs[0].angles + (0, 90, 0)) * 70;
    return undefined;
}

bw_machine()
{
    if(GetDvar("bw_perks_machine") == "0" || bw_true(level.bw_perks_shop_external))
        return;
    flag_wait("all_players_connected");
    wait(1);
    at = bw_machine_spot();
    if(!isdefined(at))
    {
        ps = get_players();
        if(!ps.size)
            return;
        at = ps[0].origin;
    }
    level.bw_machine_at = at;
    pick = RandomInt(level.bw_rows.size);
    next = 0;
    while(true)
    {
        wait(0.1);
        now = GetTime();
        if(now >= next)
        {
            pick = (pick + 1 + RandomInt(3)) % level.bw_rows.size;
            next = now + 8000;
            r = level.bw_rows[pick];
            ps = get_players();
            for(i = 0; i < ps.size; i++)
            {
                if(DistanceSquared(ps[i].origin, at) <= 250000)
                    ps[i] IPrintLn("BLACKWING FIZZ: ^3" + r.name + "^7 (" + r.cost + ") - " + r.words);
            }
        }
        r = level.bw_rows[pick];
        ps = get_players();
        for(i = 0; i < ps.size; i++)
        {
            p = ps[i];
            near = DistanceSquared(p.origin, at) <= 4900;
            if(isdefined(p.bw_hint))
            {
                if(near)
                    p.bw_hint.alpha = 1;
                else
                    p.bw_hint.alpha = 0;
            }
            if(!near || !p UseButtonPressed())
            {
                p.bw_use_ms = 0;
                continue;
            }
            p.bw_use_ms = bw_val(p.bw_use_ms, 0) + 100;
            if(p.bw_use_ms == 500)
                p bw_buy(r.id);
        }
    }
}

// ------------------------------------------------------------------------------------------------ HUD (2 fixed strings only)
bw_hud_make()
{
    if(isdefined(self.bw_hud))
        return;
    self.bw_hud_t = NewClientHudElem(self);
    self.bw_hud_t.alignX = "left";
    self.bw_hud_t.alignY = "top";
    self.bw_hud_t.horzAlign = "left";
    self.bw_hud_t.vertAlign = "top";
    self.bw_hud_t.x = 8;
    self.bw_hud_t.y = 110;
    self.bw_hud_t.fontscale = 1.2;
    self.bw_hud_t SetText("BLACKWING PERKS");
    self.bw_hud = NewClientHudElem(self);
    self.bw_hud.alignX = "left";
    self.bw_hud.alignY = "top";
    self.bw_hud.horzAlign = "left";
    self.bw_hud.vertAlign = "top";
    self.bw_hud.x = 130;
    self.bw_hud.y = 110;
    self.bw_hud.fontscale = 1.2;
    self.bw_hint = NewClientHudElem(self);
    self.bw_hint.alignX = "center";
    self.bw_hint.alignY = "middle";
    self.bw_hint.horzAlign = "center";
    self.bw_hint.vertAlign = "middle";
    self.bw_hint.y = 60;
    self.bw_hint.fontscale = 1.4;
    self.bw_hint.alpha = 0;
    self.bw_hint SetText("Hold USE for the Blackwing perk on offer");
}

bw_hud_update()
{
    if(!isdefined(self.bw_hud))
        return;
    n = 0;
    if(isdefined(self.bw_perks))
        n = self.bw_perks.size;
    self.bw_hud SetValue(n);
    if(n)
        a = 0.9;
    else
        a = 0;
    self.bw_hud.alpha = a;
    self.bw_hud_t.alpha = a;
}

// ------------------------------------------------------------------------------------------------ console
bw_cmd_loop()
{
    SetDvar("bw_perk_cmd", "");
    while(true)
    {
        wait(0.5);
        c = GetDvar("bw_perk_cmd");
        if(c == "")
            continue;
        SetDvar("bw_perk_cmd", "");
        w = StrTok(c, " ");
        ps = get_players();
        if(!ps.size)
            continue;
        p = ps[0];
        if(w[0] == "give" && w.size > 1)
            p bw_give(w[1]);
        else if(w[0] == "giveall")
        {
            for(i = 0; i < level.bw_rows.size; i++)
                p bw_give(level.bw_rows[i].id);
        }
        else if(w[0] == "clear")
            p bw_clear();
        else if(w[0] == "list")
        {
            for(i = 0; i < level.bw_rows.size; i++)
                p IPrintLn(level.bw_rows[i].id + " " + level.bw_rows[i].cost);
        }
    }
}
"""

GAME_SUBST = {
    "waw": {"@@JUMP@@": "false", "@@SPRINT_ON@@": "        // no unlimited sprint perk in WaW",
            "@@SPRINT_OFF@@": "        // no unlimited sprint perk in WaW"},
    "bo1": {"@@JUMP@@": "self JumpButtonPressed()", "@@SPRINT_ON@@": '        self SetPerk("specialty_unlimitedsprint");',
            "@@SPRINT_OFF@@": '        self UnsetPerk("specialty_unlimitedsprint");'},
}

README = r"""BLACKWING PERKS FOR {title} ZOMBIES - manual install (generated {stamp}, {n} of {total} perks)
{bar}
STATUS: {verified}

Files
   maps\_zm_bw_perks.gsc    the whole engine + the perk rows (one file, no CSC, no menus, no new assets)

Install into YOUR map (<root> = the {short} folder that holds the Mod Tools: bin\, raw\, mods\{zone_dir})
1. copy maps\_zm_bw_perks.gsc to {copy_to}
2. in your map script (raw\maps\<map>.gsc or mods\<map>\maps\<map>.gsc), right AFTER the line
        maps\_zombiemode::main();
   add
        maps\_zm_bw_perks::init();
3. zone: {zone_step}
4. optional: in Radiant place a script_struct with "targetname" "bw_perk_machine" where the perk spot should be
   (the Map Maker's {short} export writes one at every custom perk spot). Without it the spot is 70 units beside the
   first stock perk machine (trigger "zombie_vending"), else where player 1 starts.
5. compile the map / build the mod as usual ({build_step}).

In game
   - BLACKWING FIZZ: stand at the spot and hold USE for 0.5 s to buy the perk on offer. The offer changes every 8 s and
     is printed to the players within 500 units. Buying a perk you hold raises its level (6 levels, +25 % a level, the
     price x0.5 x the new level).
   - Console (host):  /bw_perk_cmd "give headhunter"   /bw_perk_cmd giveall   /bw_perk_cmd clear   /bw_perk_cmd list
   - Dvars: bw_perks 0 = all off, bw_perks_machine 0 = no machine (or level.bw_perks_shop_external = true), bw_perks_keep 1
     = perks stay after a down, bw_perks_power 1 = sold only once flag "electricity_on" is set.
   - HUD: "BLACKWING PERKS <count>" top left (fixed strings only - WaW / BO1 have a small configstring budget).

How it differs from the BO7 / BO3 build (the old engines have no pre-damage hook without editing _zombiemode.gsc)
{approx}

Not translated for {short} ({nu}): see perks_report.json "untranslated"
{untranslated}

Limits / UNVERIFIED
   - Nothing here was compiled or played: {short} and its Mod Tools are not installed on this PC. The script passed the
     Blackwing structure lint only (balanced braces, no T7-only syntax, every call resolves). Names it relies on:
     maps\_zombiemode_score::add_to_player_score / minus_to_player_score, maps\_laststand::player_is_in_laststand,
     maps\_zombiemode_powerups::powerup_drop, getstruct, flag_wait("all_players_connected"), zombie fields
     animname / damagemod / damagelocation / moveplaybackrate, player "damage" / "spawned_player" / level "connected"
     notifies. If the compiler names one as unknown, fix it in this file (the rows are not affected).
   - Zombies alive at once: WaW / BO1 keep 24 (zombie_max_ai); perks that hit many zombies are capped at 24 a use.
"""


def rows_block(perks, game):
    lines, funcs, report, good = [], [], [], []
    for p in sorted(perks, key=lambda q: q["idx"]):
        row, why = translate(p, game)
        rep = {"idx": p["idx"], "id": p["id"], "name": p["name"], "kind": p.get("kind")}
        if p.get("fx"):
            rep.update(trigger=p["fx"].get("trigger"), effect=p["fx"].get("effect"), site=site_of(int(p["fx"].get("t", 0))))
        if row is None:
            rep[game] = "NOT TRANSLATED: " + why
        else:
            note = APPROX.get(int((p.get("fx") or {}).get("e", 0))) if row["kind"] == 20 else None
            rep[game] = "ok" + (" (approx: %s)" % note if note else "")
            good.append((p, row))
        report.append(rep)
    for i in range(0, len(good), ROWS_PER_FUNC):
        fn = "bw_rows_%d" % (i // ROWS_PER_FUNC)
        funcs.append(fn)
        lines += [fn + "()", "{"]
        for p, r in good[i:i + ROWS_PER_FUNC]:
            lines.append("    bw_reg(%d, %s, %s, %s, %d, %s, %d, %d, %s, %s, %s, %s, %s, %s);" % (
                p["idx"], OT.gsc_str(OT.safe_id(p["id"])), OT.gsc_str(p["name"]), OT.gsc_num(p.get("cost", 2000)), r["kind"],
                OT.gsc_num(r["val"]), r["t"], r["e"], OT.gsc_num(r["a"]), OT.gsc_num(r["b"]), OT.gsc_num(r["c"]),
                OT.gsc_num(r["p"]), OT.gsc_num(r["n"]), OT.gsc_str(p.get("desc", ""))))
        lines += ["}", ""]
    head = ["// ===== BEGIN GENERATED rows by perk_oldcod_gen.py =====", "bw_register_all()", "{"]
    head += ["    %s();" % f for f in funcs] + ["}", ""]
    return "\n".join(head + lines) + "// ===== END GENERATED rows =====", good, report


def make_gsc(perks, game, price_scale=1.0):
    block, good, report = rows_block(perks, game)
    gsc = ENGINE
    for k, v in GAME_SUBST[game].items():
        gsc = gsc.replace(k, v)
    gsc = (gsc.replace("@@ROWS@@", block).replace("@@COUNT@@", str(len(good))).replace("@@STAMP@@", OT.stamp())
           .replace("@@TITLE@@", OT.GAME_TITLE[game]).replace("@@PRICE_SCALE@@", OT.gsc_num(price_scale)))
    return gsc, good, report


def check_engine(gsc):
    """every trigger / effect code we claim appears as a case in the function of its site"""
    import re
    probs = []

    def cases(fn):
        m = re.search(r"\n%s\(.*?\n\}\n" % fn, gsc, re.S)
        return set(int(x) for x in re.findall(r"case (\d+):", m.group(0))) if m else set()
    for site, fn in (("K", "bw_kill_site"), ("D", "bw_dealt"), ("H", "bw_taken"), ("P", "bw_tick")):
        miss = sorted(SITE_T[site] - cases(fn))
        if miss:
            probs.append("site %s misses triggers %s" % (site, miss))
    fxd = cases("bw_fx") | {22, 53}   # 22 = remapped before the switch; 53 is never translated (NO_E)
    miss = sorted(FX_DO_E - fxd)
    if miss:
        probs.append("bw_fx misses effects %s" % miss)
    for e, needle in ((41, "r.e == 41"), (42, "r.e == 42"), (46, "r.e == 46"), (47, "r.e == 47"), (49, "r.e == 49"),
                      (51, "r.e == 51"), (52, "r.e == 52"), (54, "r.e == 54"), (56, "r.e == 56")):
        if needle not in gsc:
            probs.append("effect %d not handled" % e)
    return probs


ZONE = {
    "waw": ("rawfile,maps/_zm_bw_perks.gsc", "add the line of zone_lines.txt to mods\\<map>\\mod.csv (mod build) or to "
            "zone_source\\<map>.csv (map build), then tick the file in Launcher > Mod Builder",
            "<root>\\raw\\maps\\ (map build) or <root>\\mods\\<map>\\maps\\ (mod build)",
            "Launcher: Compile BSP / Build Fast Files / Build mod", ""),
    "bo1": ("rawfile,maps/_zm_bw_perks.gsc", "add the line of zone_lines.txt to zone_source\\<map>.csv (and to "
            "zone_source\\<map>_patch.csv if your map has one)",
            "<root>\\raw\\maps\\ (or mods\\<map>\\maps\\)", "Launcher: Compile Map + Build Fast File", ", zone_source\\"),
}


def run(game, perks_path=DEFAULT_PERKS, out=None, price_scale=1.0, do_check=True):
    game = OT.norm_game(game)
    res = {"ok": False, "game": game, "out": None, "perks": 0, "translated": 0, "untranslated": [], "approx": [],
           "checks": [], "errors": [], "verified": OT.verified_label(game)}
    data = json.load(open(perks_path, encoding="utf-8"))
    perks = [p for p in data["perks"] if not p.get("hidden")]
    res["perks"] = len(perks)
    out = os.path.abspath(out or OT.out_dir(game, "perks"))
    os.makedirs(out, exist_ok=True)
    res["out"] = out
    gsc, good, report = make_gsc(perks, game, price_scale)
    res["translated"] = len(good)
    res["untranslated"] = [{"id": r["id"], "why": r[game][len("NOT TRANSLATED: "):]} for r in report
                           if r[game].startswith("NOT")]
    res["approx"] = [{"id": r["id"], "how": r[game][len("ok (approx: "):-1]} for r in report if r[game].startswith("ok (")]
    OT.write_text(os.path.join(out, "maps", GSC_NAME + ".gsc"), gsc)
    z = ZONE[game]
    OT.write_text(os.path.join(out, "zone_lines.txt"), z[0] + "\n")
    approx_txt = "\n".join("   - effect %d: %s" % (e, t) for e, t in sorted(APPROX.items()))
    un = "\n".join("   - %s: %s" % (u["id"], u["why"]) for u in res["untranslated"]) or "   (none)"
    OT.write_text(os.path.join(out, "README.txt"), README.format(
        title=OT.GAME_TITLE[game].upper(), stamp=OT.stamp(), n=len(good), total=len(perks), bar="=" * 100,
        verified=res["verified"], short=OT.TARGET_NAMES[game], zone_dir=z[4], copy_to=z[2], zone_step=z[1],
        build_step=z[3], approx=approx_txt, nu=len(res["untranslated"]), untranslated=un))
    if do_check:
        for pr in check_engine(gsc):
            res["errors"].append("engine: " + pr)
        lint = OT.lint_gsc(gsc, game, extra_known={"maps"})
        for pr in lint:
            res["errors"].append("lint: " + pr)
        res["checks"].append({"check": "engine handles every claimed trigger / effect", "ok": not check_engine(gsc)})
        res["checks"].append({"check": "T4/T5 structure lint", "ok": not lint, "detail": "; ".join(lint)})
        n = gsc.count("    bw_reg(")
        res["checks"].append({"check": "rows written", "ok": n == len(good), "detail": "%d rows" % n})
        if n != len(good):
            res["errors"].append("rows written %d != %d" % (n, len(good)))
    OT.write_json(os.path.join(out, "perks_report.json"), {"result": res, "perks": report})
    res["ok"] = not res["errors"]
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Blackwing perks -> WaW (T4) / BO1 (T5) zombiemode GSC")
    ap.add_argument("--game", required=True, help="waw or bo1")
    ap.add_argument("--perks", default=DEFAULT_PERKS)
    ap.add_argument("--out", default=None)
    ap.add_argument("--price-scale", type=float, default=1.0)
    ap.add_argument("--check", action="store_true", help="(always on; kept for the Perk Maker's command line)")
    a = ap.parse_args(argv)
    res = run(a.game, a.perks, a.out, a.price_scale)
    print("wrote %s (%d of %d perks, %d not translated) - %s" % (res["out"], res["translated"], res["perks"],
                                                               len(res["untranslated"]), res["verified"]))
    for e in res["errors"]:
        print("FAIL " + e)
    print("RESULT " + json.dumps(res), flush=True)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
