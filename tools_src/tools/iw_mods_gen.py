r"""iw_mods_gen.py - small game-agnostic mods for MW2 (2009) on IW4x and MW3 (2011) on Plutonium IW5 (multiplayer,
private match / own server only; 12-01, claude-plutonium-iw4x). Run with py -3.12.

    py -3.12 tools\iw_mods_gen.py --game iw4x|iw5|both [--perks data\perks\perks.json] [--out <dir>]

Writes <out> = D:\zm_bo7_staging\iw4x_export\mods  /  D:\zm_bo7_staging\plutonium_iw5_export\mods :
  scripts\bw_buffs.gsc  PERKS AS BUFFS: the Perk / Augment Maker perks whose trigger and effect mean something in
                        multiplayer (kills, hits you take, passive states x heal / ammo / speed / regen / damage cut /
                        credits...) - the rest are listed as not translated. Credits: +300 a kill (dvar
                        bw_buffs_kill_credit); buy with the Menu Maker menu ("perk" items) or the console
                        (bw_buff_cmd "give <id>" / "list" / "clear"). Up to 6 buffs at once (dvar bw_buffs_max).
  scripts\bw_waves.gsc  WAVE SURVIVAL (simple): dvar bw_waves 1 starts it. Wave n = kill (8 + 4n) enemies as a team;
                        a cleared wave heals, refills ammo and pays credits; enemy health +10 % a wave. Enemies are the
                        other team's players / bots (IW4x: spawnBot, Plutonium IW5: private-match bots; optional
                        bw_waves_bots N adds test clients - UNVERIFIED team pick).
  README.txt, report.json
No foreach (IW4 / IW5 GSC has none). UNVERIFIED: IW4x / Plutonium IW5 are not on this PC; T6/IW structure lint only.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import t6iw_target as TT  # noqa: E402

REPO = os.path.dirname(HERE)
DEFAULT_PERKS = os.path.join(REPO, "data", "perks", "perks.json")
IW_GAMES = ("iw4x", "iw5")
# what the MP buff engine below handles
K_T = {1, 2, 3, 6, 10, 11, 15, 21}                    # kills
H_T = {61, 62, 63, 65, 66, 67, 76}                     # hits you take ("zombie hits you" = an enemy hits you)
P_T = {91, 92, 93, 96, 97, 113}                        # passive / timed
INSTANT_E = {1, 2, 3, 4, 5, 16, 18, 30}
H_E = INSTANT_E | {41, 42}
P_E = INSTANT_E | {46, 47, 51}
SPRINT = {"iw4x": "specialty_marathon", "iw5": "specialty_longersprint"}
WHY_E = "effect works on zombies / co-op only (slow, freeze, blast, zap, burn, power-ups, team...)"


def site(t):
    return "K" if t <= 30 else "D" if t <= 60 else "H" if t <= 90 else "P"


def translate(p):
    """-> (row dict, None) or (None, why)"""
    fx = p.get("fx") or {}
    if int(p.get("kind", 0)) != 20:
        return None, "classic perk kind %s has no multiplayer meaning" % p.get("kind")
    t, e = int(fx.get("t", 0)), int(fx.get("e", 0))
    s = site(t)
    ok_t = {"K": K_T, "H": H_T, "P": P_T}.get(s, set())
    if t not in ok_t:
        return None, "trigger %d (%s) has no multiplayer hook" % (t, fx.get("trigger"))
    ok_e = {"K": INSTANT_E, "H": H_E, "P": P_E}[s]
    if e not in ok_e:
        return None, "effect %d (%s): %s" % (e, fx.get("effect"), WHY_E if e in {8, 9, 10, 11, 12, 14, 19, 20, 22, 23, 25, 26, 27}
                                             else "no multiplayer version at site %s" % s)
    return dict(site=s, t=t, e=e, a=fx.get("a", 0), b=fx.get("b", 0), c=fx.get("c", 0), p=fx.get("p", 100),
                n=fx.get("n", 0)), None


BUFFS = r"""
init()
{
    if(GetDvar("bw_buffs") == "0")
        return;
    level.bw_b = [];
    level.bw_bid = [];
    bw_buff_rows();
    SetDvar("bw_buff_cmd", "");
    level thread bw_buff_connect();
    level thread bw_buff_cmd_loop();
}

bw_reg(id, name, cost, s, t, e, a, b, c, p, n, words)
{
    r = SpawnStruct();
    r.id = id;
    r.name = name;
    r.cost = cost;
    r.site = s;
    r.t = t;
    r.e = e;
    r.a = a;
    r.b = b;
    r.c = c;
    r.p = p;
    r.n = n;
    r.words = words;
    level.bw_bid[id] = level.bw_b.size;
    level.bw_b[level.bw_b.size] = r;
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

bw_dvar_int(name, def)
{
    if(GetDvar(name) == "")
        return def;
    return GetDvarInt(name);
}

bw_buff_connect()
{
    while(true)
    {
        level waittill("connected", p);
        p.bw_credits = 0;
        p.bw_has = [];
        p.bw_cd = [];
        p.bw_cnt = [];
        p.bw_kills = 0;
        p.bw_lastkill = 0;
        p.bw_spd_until = 0;
        p.bw_spd_pct = 0;
        p thread bw_buff_player();
        p thread bw_buff_listen();
    }
}

bw_buff_listen()
{
    self endon("disconnect");
    while(true)
    {
        self waittill("bw_buff_give", id);
        if(id == "all" || id == "clear")
        {
            if(self != level.players[0])
            {
                self IPrintLn("Only the host can do that");
                continue;
            }
            if(id == "clear")
                self.bw_has = [];
            else
            {
                for(i = 0; i < level.bw_b.size && self.bw_has.size < 64; i++)
                    self.bw_has[self.bw_has.size] = i;
            }
            self bw_apply_passive();
            continue;
        }
        self bw_buy(id);
    }
}

bw_buy(id)
{
    if(!isdefined(level.bw_bid[id]))
    {
        self IPrintLn("No buff " + id);
        return;
    }
    k = level.bw_bid[id];
    for(i = 0; i < self.bw_has.size; i++)
    {
        if(self.bw_has[i] == k)
        {
            self IPrintLn("You have " + level.bw_b[k].name);
            return;
        }
    }
    if(self.bw_has.size >= bw_dvar_int("bw_buffs_max", 6))
    {
        self IPrintLn("Buff slots full");
        return;
    }
    r = level.bw_b[k];
    if(self.bw_credits < r.cost)
    {
        self IPrintLn(r.name + " costs " + r.cost + " credits (you have " + self.bw_credits + ")");
        return;
    }
    self.bw_credits = self.bw_credits - r.cost;
    self.bw_has[self.bw_has.size] = k;
    self IPrintLn("^2" + r.name + "^7: " + r.words);
    self bw_apply_passive();
}

bw_buff_player()
{
    self endon("disconnect");
    while(true)
    {
        self waittill("spawned_player");
        if(GetDvar("bw_buffs_keep") != "1")
            self.bw_has = [];
        self.bw_cd = [];
        self.bw_spd_until = 0;
        self bw_apply_passive();
        self thread bw_buff_victim();
        self thread bw_buff_tick();
    }
}

// victim side: the last attacker of a dying player gets the kill triggers; hits taken run the H triggers
bw_buff_victim()
{
    self endon("disconnect");
    self endon("death");
    self thread bw_buff_death();
    while(true)
    {
        self waittill("damage", amount, attacker, dir, point, mod, model, tag, part);
        self.bw_last_att = attacker;
        self.bw_last_mod = mod;
        self.bw_last_part = part;
        self bw_run_hit(amount, mod);
    }
}

bw_buff_death()
{
    self endon("disconnect");
    self waittill("death");
    a = self.bw_last_att;
    if(!isdefined(a) || !isplayer(a) || a == self)
        return;
    a.bw_credits = a.bw_credits + bw_dvar_int("bw_buffs_kill_credit", 300);
    level notify("bw_enemy_killed", a, self);
    a bw_run_kill(self.bw_last_mod, self.bw_last_part);
}

bw_ok(r)
{
    now = GetTime();
    if(isdefined(self.bw_cd[r.id]) && now < self.bw_cd[r.id])
        return false;
    if(r.p < 100 && RandomInt(100) >= r.p)
        return false;
    if(r.c > 0)
        self.bw_cd[r.id] = now + int(r.c * 1000);
    return true;
}

bw_run_kill(mod, part)
{
    now = GetTime();
    quick = now - self.bw_lastkill <= 2000;
    self.bw_lastkill = now;
    self.bw_kills++;
    for(i = 0; i < self.bw_has.size; i++)
    {
        r = level.bw_b[self.bw_has[i]];
        if(r.site != "K")
            continue;
        ok = false;
        if(r.t == 1)
            ok = true;
        else if(r.t == 2)
            ok = isdefined(part) && (part == "head" || part == "helmet");
        else if(r.t == 3)
            ok = isdefined(mod) && mod == "MOD_MELEE";
        else if(r.t == 6)
            ok = self GetStance() != "stand";
        else if(r.t == 10)
            ok = quick;
        else if(r.t == 11)
        {
            if(!isdefined(self.bw_cnt[r.id]))
                self.bw_cnt[r.id] = 0;
            self.bw_cnt[r.id]++;
            m = r.n;
            if(m < 1)
                m = 5;
            ok = self.bw_cnt[r.id] % m == 0;
        }
        else if(r.t == 15)
            ok = Length(self GetVelocity()) < 10;
        else if(r.t == 21)
            ok = self.health >= self.maxhealth;
        if(ok && self bw_ok(r))
            self bw_fx(r);
    }
}

bw_run_hit(amount, mod)
{
    for(i = 0; i < self.bw_has.size; i++)
    {
        r = level.bw_b[self.bw_has[i]];
        if(r.site != "H")
            continue;
        ok = false;
        if(r.t == 61)
            ok = true;
        else if(r.t == 62)
            ok = isdefined(mod) && (mod == "MOD_GRENADE_SPLASH" || mod == "MOD_PROJECTILE_SPLASH" || mod == "MOD_EXPLOSIVE");
        else if(r.t == 63)
            ok = isdefined(mod) && mod == "MOD_FALLING";
        else if(r.t == 65)
            ok = Length(self GetVelocity()) < 10;
        else if(r.t == 66)
            ok = self GetStance() == "crouch";
        else if(r.t == 67)
            ok = self.health < self.maxhealth * 0.4;
        else if(r.t == 76)
            ok = self.health + amount >= self.maxhealth;
        if(!ok || !self bw_ok(r))
            continue;
        if(r.e == 41 && isalive(self))
            self.health = int(bw_min(self.maxhealth, self.health + amount * r.a / 100));
        else if(r.e == 42 && isalive(self))
            self.health = int(bw_min(self.maxhealth, self.health + amount));
        else
            self bw_fx(r);
    }
}

bw_fx(r)
{
    if(!isalive(self))
        return;
    e = r.e;
    a = r.a;
    if(e == 1)
        self.bw_credits = self.bw_credits + int(a);
    else if(e == 2)
        self.health = int(bw_min(self.maxhealth, self.health + a));
    else if(e == 5)
    {
        self.bw_spd_pct = a;
        self.bw_spd_until = GetTime() + int(bw_max(1, r.b) * 1000);
    }
    else if(e == 30)
    {
        ws = self GetWeaponsListPrimaries();
        for(i = 0; i < ws.size; i++)
            self GiveMaxAmmo(ws[i]);
    }
    else
    {
        w = self GetCurrentWeapon();
        if(!isdefined(w) || w == "none")
            return;
        cs = WeaponClipSize(w);
        if(e == 3)
            self SetWeaponAmmoClip(w, int(bw_min(cs, self GetWeaponAmmoClip(w) + a)));
        else if(e == 4)
            self SetWeaponAmmoStock(w, self GetWeaponAmmoStock(w) + int(bw_max(1, cs * a / 100)));
        else if(e == 16)
            self SetWeaponAmmoClip(w, cs);
        else if(e == 18)
            self GiveMaxAmmo(w);
    }
}

// passive buffs: unlimited sprint perk on while held (the state ones are checked every 0.25 s in bw_buff_tick)
bw_apply_passive()
{
    spr = false;
    for(i = 0; i < self.bw_has.size; i++)
    {
        r = level.bw_b[self.bw_has[i]];
        if(r.site == "P" && r.e == 51 && (r.t == 113 || r.t == 91))
            spr = true;
    }
    if(spr)
        self SetPerk("@@SPRINT@@");
}

bw_state_ok(r)
{
    if(r.t == 91 || r.t == 113)
        return true;
    if(r.t == 92)
        return Length(self GetVelocity()) < 10;
    if(r.t == 93)
        return self GetStance() == "crouch";
    if(r.t == 96)
        return self.health < self.maxhealth * 0.4;
    if(r.t == 97)
        return self.health >= self.maxhealth;
    return false;
}

bw_buff_tick()
{
    self endon("disconnect");
    self endon("death");
    acc = 0;
    while(true)
    {
        wait(0.25);
        now = GetTime();
        spd = 0;
        reg = 0;
        for(i = 0; i < self.bw_has.size; i++)
        {
            r = level.bw_b[self.bw_has[i]];
            if(r.site != "P" || !self bw_state_ok(r))
                continue;
            if(r.e == 46)
                spd = bw_max(spd, r.a);
            else if(r.e == 47)
                reg = reg + r.a;
            else if(r.e != 51)
            {
                every = r.c;
                if(every <= 0)
                    every = 5;
                if(!isdefined(self.bw_cd[r.id]) || now >= self.bw_cd[r.id])
                {
                    self.bw_cd[r.id] = now + int(every * 1000);
                    if(r.p >= 100 || RandomInt(100) < r.p)
                        self bw_fx(r);
                }
            }
        }
        if(now < self.bw_spd_until)
            spd = bw_max(spd, self.bw_spd_pct);
        self SetMoveSpeedScale(1 + bw_min(spd, 60) / 100);
        if(reg > 0 && self.health < self.maxhealth)
        {
            acc = acc + reg * 0.25;
            if(acc >= 1)
            {
                self.health = int(bw_min(self.maxhealth, self.health + int(acc)));
                acc = acc - int(acc);
            }
        }
    }
}

bw_buff_cmd_loop()
{
    while(true)
    {
        wait(0.5);
        c = GetDvar("bw_buff_cmd");
        if(c == "")
            continue;
        SetDvar("bw_buff_cmd", "");
        if(!level.players.size)
            continue;
        p = level.players[0];
        w = StrTok(c, " ");
        if(w[0] == "give" && w.size > 1)
        {
            p.bw_credits = p.bw_credits + 100000;
            p bw_buy(w[1]);
        }
        else if(w[0] == "clear")
            p.bw_has = [];
        else if(w[0] == "list")
        {
            for(i = 0; i < level.bw_b.size; i++)
                p IPrintLn(level.bw_b[i].id + " " + level.bw_b[i].cost);
        }
    }
}
"""

WAVES = r"""
init()
{
    level.bw_wave = 0;
    level.bw_wave_on = false;
    level thread bw_waves_watch();
    level thread bw_waves_connect();
}

bw_dvar_int(name, def)
{
    if(GetDvar(name) == "")
        return def;
    return GetDvarInt(name);
}

bw_waves_watch()
{
    while(true)
    {
        wait(1);
        on = GetDvar("bw_waves") == "1";
        if(on && !level.bw_wave_on)
        {
            level.bw_wave_on = true;
            level.bw_wave = 0;
            level thread bw_waves_run();
            n = bw_dvar_int("bw_waves_bots", 0);
            for(i = 0; i < n; i++)
            {
                b = AddTestClient();
                if(isdefined(b))
                    b thread bw_waves_bot();
                wait(0.2);
            }
        }
        else if(!on && level.bw_wave_on)
        {
            level.bw_wave_on = false;
            level notify("bw_waves_stop");
            bw_waves_say("^1WAVE SURVIVAL OFF");
        }
    }
}

// UNVERIFIED: the team / class pick a test client needs differs by client; this is the common IW4 / IW5 form
bw_waves_bot()
{
    self endon("disconnect");
    self.pers["isBot"] = true;
    wait(1);
    self notify("menuresponse", game["menu_team"], "axis");
    wait(0.5);
    self notify("menuresponse", "changeclass", "class1");
}

bw_waves_say(txt)
{
    for(i = 0; i < level.players.size; i++)
        level.players[i] IPrintLnBold(txt);
}

bw_waves_human_team()
{
    if(level.players.size && isdefined(level.players[0].pers["team"]))
        return level.players[0].pers["team"];
    return "allies";
}

bw_is_enemy(p)
{
    if(!level.players.size || p == level.players[0])
        return false;
    if(isdefined(p.pers["isBot"]) && p.pers["isBot"])
        return true;
    if(!isdefined(p.pers["team"]) || p.pers["team"] == "free" || p.pers["team"] == "spectator")
        return true;
    return p.pers["team"] != bw_waves_human_team();
}

bw_waves_connect()
{
    while(true)
    {
        level waittill("connected", p);
        p thread bw_waves_player();
    }
}

bw_waves_player()
{
    self endon("disconnect");
    while(true)
    {
        self waittill("spawned_player");
        self thread bw_waves_death();
        if(level.bw_wave_on && bw_is_enemy(self) && level.bw_wave > 1)
        {
            self.maxhealth = int(100 * (1 + (level.bw_wave - 1) * 0.1));
            self.health = self.maxhealth;
        }
    }
}

bw_waves_death()
{
    self endon("disconnect");
    self waittill("death");
    if(level.bw_wave_on && bw_is_enemy(self))
        level notify("bw_wave_kill");
}

bw_waves_run()
{
    level endon("bw_waves_stop");
    while(true)
    {
        level.bw_wave++;
        goal = 8 + 4 * level.bw_wave;
        bw_waves_say("^3WAVE " + level.bw_wave + "^7 - kill " + goal);
        got = 0;
        while(got < goal)
        {
            level waittill("bw_wave_kill");
            got++;
            if(got % 5 == 0 && got < goal)
            {
                for(i = 0; i < level.players.size; i++)
                    level.players[i] IPrintLn("Wave " + level.bw_wave + ": " + got + " / " + goal);
            }
        }
        bw_waves_say("^2WAVE " + level.bw_wave + " CLEARED");
        for(i = 0; i < level.players.size; i++)
        {
            p = level.players[i];
            if(bw_is_enemy(p) || !isalive(p))
                continue;
            p.health = p.maxhealth;
            ws = p GetWeaponsListPrimaries();
            for(k = 0; k < ws.size; k++)
                p GiveMaxAmmo(ws[k]);
            if(!isdefined(p.bw_credits))
                p.bw_credits = 0;
            p.bw_credits = p.bw_credits + 500 * level.bw_wave;
        }
        wait(bw_dvar_int("bw_waves_break", 10));
    }
}
"""

HEAD = "#include maps\\mp\\_utility;\n#include common_scripts\\utility;\n"
EXTRA_KNOWN = {"GetVelocity", "IsTestClient", "TakeAllWeapons"}

IW_STOCK_GUNS = {
    "iw4x": {
        "pistol": ["beretta_mp", "usp_mp", "deserteagle_mp", "coltanaconda_mp", "glock_mp"],
        "smg": ["mp5k_mp", "ump45_mp", "kriss_mp", "p90_mp", "uzi_mp"],
        "ar": ["m4_mp", "famas_mp", "scar_mp", "tavor_mp", "fal_mp", "m16_mp", "masada_mp", "ak47_mp"],
        "lmg": ["sa80_mp", "rpd_mp", "mg4_mp", "aug_mp", "m240_mp"],
        "shotgun": ["spas12_mp", "aa12_mp", "striker_mp", "ranger_mp", "m1014_mp", "model1887_mp"],
        "sniper": ["cheytac_mp", "barrett_mp", "wa2000_mp", "m21_mp"],
        "launcher": ["rpg_mp", "at4_mp"],
        "wonder": ["aa12_mp", "cheytac_mp"],
        "melee": ["deserteagle_mp"],
    },
    "iw5": {
        "pistol": ["iw5_usp45_mp", "iw5_p99_mp", "iw5_44magnum_mp", "iw5_deserteagle_mp", "iw5_fmg9_mp"],
        "smg": ["iw5_mp5_mp", "iw5_ump45_mp", "iw5_pp90m1_mp", "iw5_p90_mp", "iw5_mp7_mp"],
        "ar": ["iw5_m4_mp", "iw5_m16_mp", "iw5_scar_mp", "iw5_cm901_mp", "iw5_type95_mp", "iw5_g36c_mp", "iw5_acr_mp", "iw5_ak47_mp"],
        "lmg": ["iw5_l86_mp", "iw5_mg36_mp", "iw5_pecheneg_mp", "iw5_mk46_mp", "iw5_m60_mp"],
        "shotgun": ["iw5_usas12_mp", "iw5_ksg_mp", "iw5_spas12_mp", "iw5_aa12_mp", "iw5_striker_mp", "iw5_1887_mp"],
        "sniper": ["iw5_barrett_mp", "iw5_l96a1_mp", "iw5_dragunov_mp", "iw5_as50_mp", "iw5_msr_mp"],
        "launcher": ["rpg_mp", "iw5_smaw_mp"],
        "wonder": ["iw5_aa12_mp", "iw5_msr_mp"],
        "melee": ["iw5_deserteagle_mp"],
    },
}


def _iw_gun_class(key, g):
    c = (g.get("bo3_class") or "").lower()
    if c in IW_STOCK_GUNS["iw4x"]:
        return c
    if g.get("group") == "ww":
        return "wonder"
    t = (key + " " + (g.get("bo3_id") or "")).lower()
    for cls, words in (
        ("pistol", ("pi_", "pistol", "dl44", "dc17", "revolver")),
        ("smg", ("sm_", "smg")),
        ("lmg", ("lm_", "lmg", "z6", "mg")),
        ("shotgun", ("sh_", "shotgun", "scatter")),
        ("sniper", ("sn_", "sniper", "dmr", "dm_", "dc15x", "bowcaster")),
        ("launcher", ("la_", "launcher", "rocket")),
        ("wonder", ("ww_", "ray", "wonder")),
        ("melee", ("me_", "saber", "knife")),
    ):
        if any(w in t for w in words):
            return cls
    return "ar"


def _build_iw_guns_and_box(game):
    """Build scripts\\bw_guns.gsc, guns.csv, and scripts\\bw_box.gsc (no foreach)."""
    import zlib
    try:
        import zm_oldcod_gen as ZO
        info = ZO.gun_info()
    except Exception:  # noqa: BLE001
        info = {}
    csv_lines = ["our_key,our_name,class,%s_gun" % game]
    used = []
    for key, g in sorted(info.items()):
        cls = _iw_gun_class(key, g)
        pool = IW_STOCK_GUNS[game].get(cls) or IW_STOCK_GUNS[game]["ar"]
        gun = pool[zlib.crc32(key.encode()) % len(pool)]
        csv_lines.append('%s,"%s",%s,%s' % (key, (g.get("our_name") or "").replace('"', "'"), cls, gun))
        if gun not in used:
            used.append(gun)
    if not used:
        for pool in IW_STOCK_GUNS[game].values():
            for gun in pool:
                if gun not in used:
                    used.append(gun)
    used.sort()
    rows = "\n".join("    level.bw_guns[level.bw_guns.size] = %s;" % TT.gsc_str(g) for g in used)

    guns_gsc = "\n".join([
        "init()",
        "{",
        '    if(GetDvar("bw_guns") == "0")',
        "        return;",
        "    level.bw_guns = [];",
        rows,
        '    SetDvar("bw_gun_cmd", "");',
        "    level thread bw_guns_cmd_loop();",
        "}",
        "",
        "bw_guns_cmd_loop()",
        "{",
        "    while(true)",
        "    {",
        "        wait(0.25);",
        '        cmd = GetDvar("bw_gun_cmd");',
        '        if(cmd == "")',
        "            continue;",
        '        SetDvar("bw_gun_cmd", "");',
        "        if(!isdefined(level.players) || level.players.size == 0)",
        "            continue;",
        "        p = level.players[0];",
        '        if(cmd == "list")',
        "        {",
        '            p IPrintLn("Blackwing guns loaded: " + level.bw_guns.size);',
        "            continue;",
        "        }",
        "        idx = int(cmd);",
        "        if(idx >= 0 && idx < level.bw_guns.size)",
        "        {",
        "            w = level.bw_guns[idx];",
        "            p GiveWeapon(w);",
        "            p GiveMaxAmmo(w);",
        "            p SwitchToWeapon(w);",
        '            p IPrintLn("^2Gave gun: ^7" + w);',
        "        }",
        "    }",
        "}",
    ]) + "\n"

    box_gsc = "\n".join([
        "init()",
        "{",
        '    if(GetDvar("bw_box") == "0")',
        "        return;",
        "    level.bw_box_guns = [];",
        rows.replace("level.bw_guns", "level.bw_box_guns"),
        '    SetDvar("bw_box_roll", "");',
        "    level thread bw_box_loop();",
        "}",
        "",
        "bw_box_loop()",
        "{",
        "    while(true)",
        "    {",
        "        wait(0.25);",
        '        r = GetDvar("bw_box_roll");',
        '        if(r == "")',
        "            continue;",
        '        SetDvar("bw_box_roll", "");',
        "        if(!isdefined(level.players) || level.players.size == 0 || level.bw_box_guns.size == 0)",
        "            continue;",
        "        p = level.players[0];",
        "        if(!isdefined(p.bw_credits))",
        "            p.bw_credits = 1500;",
        "        if(p.bw_credits < 950)",
        "        {",
        '            p IPrintLnBold("^1Mystery Box needs 950 credits (have " + p.bw_credits + ")");',
        "            continue;",
        "        }",
        "        p.bw_credits = p.bw_credits - 950;",
        "        w = level.bw_box_guns[RandomInt(level.bw_box_guns.size)];",
        "        p GiveWeapon(w);",
        "        p GiveMaxAmmo(w);",
        "        p SwitchToWeapon(w);",
        '        p IPrintLnBold("^5Mystery Box: ^7" + w);',
        "    }",
        "}",
    ]) + "\n"
    return guns_gsc, box_gsc, "\n".join(csv_lines) + "\n", len(used)


README = """BLACKWING MODS FOR {title} - generated {stamp}
{bar}
STATUS: {verified}
Multiplayer, private match / own server only. Never for games with online anti-cheat.

Files (copy to {script_dir}\\ ; the client runs init() by itself, nothing to compile)
   scripts\\bw_buffs.gsc   {n} of {total} Blackwing perks as multiplayer buffs (dvar bw_buffs 0 = off)
   scripts\\bw_waves.gsc   simple wave survival (dvar bw_waves 1 = on / 0 = off)
   scripts\\bw_guns.gsc    stock MP gun list + give command (bw_gun_cmd "<index>" / "list")
   scripts\\bw_box.gsc     scripted Mystery Box (950 credits; console: set bw_box_roll 1)

Buffs
   - Credits: +300 a kill (bw_buffs_kill_credit), +500 x wave for a cleared wave, Menu Maker "points" items.
   - Buy: Menu Maker menu (bw_menu.gsc, "perk" items) or console  bw_buff_cmd "give <id>" / "list" / "clear".
   - 6 at once (bw_buffs_max), lost on death unless bw_buffs_keep 1.
   - Hits you take: "zombie hits you" = any enemy hit; damage cuts are HEALED BACK right after the hit.
   - Move speed buffs are capped at +60 %. Unlimited sprint = {sprint}.

Wave survival
   - Use Team Deathmatch with bots on the other team (IW4x: spawnBot <n> in the console; Plutonium IW5: private
     match bots), or bw_waves_bots <n> to add test clients (UNVERIFIED team pick; plain test clients stand still -
     a bot mod like Bot Warfare makes them fight - not shipped here).
   - Wave n = kill 8 + 4n enemies as a team; enemies get +10 % health a wave; break bw_waves_break s (10).

Not translated ({nu}) - see report.json
{untranslated}

UNVERIFIED names: player "damage" notify argument order (damage, attacker, dir, point, mod, model, tag, part),
"death" / "spawned_player" / level "connected", level.players, self.pers["team"], GetVelocity, {sprint},
AddTestClient + menuresponse team pick, notifyOnPlayerCommand (menu). Fix in the .gsc if the console names one.
"""


def run(game, perks_path=DEFAULT_PERKS, out=None):
    game = TT.norm_game(game)
    if game not in IW_GAMES:
        raise ValueError("iw_mods_gen is for iw4x / iw5")
    res = {"ok": False, "game": game, "out": None, "perks": 0, "translated": 0, "untranslated": [], "errors": [],
           "verified": TT.verified_label(game)}
    out = os.path.abspath(out or TT.out_dir(game, "mods"))
    res["out"] = out
    with open(perks_path, encoding="utf-8") as fh:
        perks = [p for p in json.load(fh)["perks"] if not p.get("hidden")]
    res["perks"] = len(perks)
    rows, report = [], []
    for p in sorted(perks, key=lambda q: q["idx"]):
        r, why = translate(p)
        report.append({"id": p["id"], "name": p["name"], game: "ok" if r else "NOT TRANSLATED: " + why})
        if r:
            rows.append("    bw_reg(%s, %s, %d, %s, %d, %d, %s, %s, %s, %s, %s, %s);" % (
                TT.gsc_str(TT.safe_id(p["id"])), TT.gsc_str(p["name"]), int(p.get("cost", 2000)), TT.gsc_str(r["site"]),
                r["t"], r["e"], TT.gsc_num(r["a"]), TT.gsc_num(r["b"]), TT.gsc_num(r["c"]), TT.gsc_num(r["p"]),
                TT.gsc_num(r["n"]), TT.gsc_str(p.get("desc", ""))))
        else:
            res["untranslated"].append({"id": p["id"], "why": why})
    res["translated"] = len(rows)
    # rows in chunks of 40 per function (keeps each function small)
    funcs, body = [], []
    for i in range(0, len(rows), 40):
        fn = "bw_buff_rows_%d" % (i // 40)
        funcs.append(fn)
        body += ["", fn + "()", "{"] + rows[i:i + 40] + ["}"]
    rowsfn = ["", "bw_buff_rows()", "{"] + ["    %s();" % f for f in funcs] + ["}"] + body
    stamp = TT.stamp()
    head = "// %%s - Blackwing for %s. Generated %s by tools/iw_mods_gen.py. UNVERIFIED (not run on this PC).\n" % (
        TT.GAME_TITLE[game], stamp)
    buffs = head % "bw_buffs.gsc" + HEAD + BUFFS.replace("@@SPRINT@@", SPRINT[game]) + "\n".join(rowsfn) + "\n"
    waves = head % "bw_waves.gsc" + HEAD + WAVES
    guns_body, box_body, guns_csv, n_guns = _build_iw_guns_and_box(game)
    guns = head % "bw_guns.gsc" + HEAD + guns_body
    box = head % "bw_box.gsc" + HEAD + box_body
    res["stock_guns"] = n_guns
    for nm, txt in (("bw_buffs", buffs), ("bw_waves", waves), ("bw_guns", guns), ("bw_box", box)):
        TT.write_text(os.path.join(out, "scripts", nm + ".gsc"), txt)
        res["errors"] += ["%s lint: %s" % (nm, p) for p in TT.lint_gsc(txt, game, extra_known=EXTRA_KNOWN)]
    TT.write_text(os.path.join(out, "guns.csv"), guns_csv)
    un = "\n".join("   - %s: %s" % (u["id"], u["why"]) for u in res["untranslated"]) or "   (none)"
    TT.write_text(os.path.join(out, "README.txt"), README.format(
        title=TT.GAME_TITLE[game].upper(), stamp=stamp, bar="=" * 100, verified=res["verified"],
        script_dir=TT.SCRIPT_DIR[game], n=len(rows), total=len(perks), sprint=SPRINT[game], nu=len(res["untranslated"]),
        untranslated=un))
    TT.write_json(os.path.join(out, "report.json"), {"result": res, "perks": report})
    res["ok"] = not res["errors"]
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="perks-as-buffs + wave survival for IW4x / Plutonium IW5")
    ap.add_argument("--game", required=True, help="iw4x / iw5 / both")
    ap.add_argument("--perks", default=DEFAULT_PERKS)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    games = IW_GAMES if a.game == "both" else (TT.norm_game(a.game),)
    allres = [run(g, a.perks, a.out if len(games) == 1 else None) for g in games]
    for r in allres:
        print("[%s] %s: %d of %d perks as buffs -> %s" % (r["game"], "OK" if r["ok"] else "PROBLEMS", r["translated"],
                                                          r["perks"], r["out"]))
        for e in r["errors"]:
            print("FAIL " + e)
    print("RESULT " + json.dumps([{k: r[k] for k in ("ok", "game", "out", "translated", "perks", "errors")} for r in allres]))
    return 0 if all(r["ok"] for r in allres) else 1


if __name__ == "__main__":
    sys.exit(main())
