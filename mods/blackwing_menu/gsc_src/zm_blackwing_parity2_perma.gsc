#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\weapon;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\pack_a_punch;

// Blackwing Station: Outbreak - BO3 MODES rows PERMA-PERKS and WEAPONS LOCKER on BO7 (PARITY 2 helper, 11-29). Our own
// code, rebuilt from outbreak_any_perma.gsc / outbreak_any_locker.gsc (idea: BO2 persistent upgrades + bank locker via
// T6MOD; nothing copied). Kept between games for the HOST with the Kronos store (nengine_store_*, as the battle pass):
// cod25\kronos\bw_p2_perma\perma.json and cod25\kronos\bw_p2_locker\locker.json. Other players: this match only.
// PERMA-PERKS (bw_p2_perma 1), hidden bonuses earned by playing a certain way, lost by the opposite:
//   hs HEADSHOTS    earn 25 headshot kills in a row          lose 25 body-shot kills in a row   headshots +25% damage
//   qr QUICK REVIVE earn 10 revives                          lose bleeding out                  who you revive gets up with full health
//   cb CASH BACK    earn 10 times prone within 3 s of a 500+ buy   lose bleeding out          that prone refunds 10% (max 300)
//   jg JUGGERNOG    earn 15 melee kills before round 6       lose reaching round 15             the first 3 zombie hits a round cost nothing (rounds 1-14)
//   ik INSTA-KILL   earn 25 kills in Insta-Kills, unhurt     lose going down in an Insta-Kill   in an Insta-Kill a zombie that hits you dies, no damage
//   (BO2's BOARDS and FLOPPER have no BO7 counterpart: no barriers, no fall-damage hook.)
//   bw_p2_perma_show one-shot: the host's list on screen
// WEAPONS LOCKER (host, Settings buttons): bw_p2_locker_put 1 = the gun in your hands goes in (never your last gun, a
//   wonder weapon or a knife) | bw_p2_locker_take 1 = take it back (this map or any later match). One gun.
//   Published: bw_p2_locker_info = "EMPTY" or "<gun> PAP n".
// Kronos rules: no literal 0 (level.bw_mz2 = int("0")), state on level / entity fields, no cross-file calls.
// Debug: bw_p2p_gsc = "loaded", bw_p2p_dbg = last step.

autoexec bw_pp_init()
{
    level thread bw_pp_main();
}

bw_pp_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1;
    if (!utility::iszm())
    {
        return;
    }
    level.bw_mz2 = int("0");
    level.bw_pp_round = level.bw_mz2;
    level.bw_pp_ids = [];
    level.bw_pp_ids[level.bw_pp_ids.size] = "hs";
    level.bw_pp_ids[level.bw_pp_ids.size] = "qr";
    level.bw_pp_ids[level.bw_pp_ids.size] = "cb";
    level.bw_pp_ids[level.bw_pp_ids.size] = "jg";
    level.bw_pp_ids[level.bw_pp_ids.size] = "ik";
    level.bw_pp_names = [];
    level.bw_pp_names["hs"] = "HEADSHOTS";
    level.bw_pp_names["qr"] = "QUICK REVIVE";
    level.bw_pp_names["cb"] = "CASH BACK";
    level.bw_pp_names["jg"] = "JUGGERNOG";
    level.bw_pp_names["ik"] = "INSTA-KILL";
    level.bw_pp_goal = [];
    level.bw_pp_goal["hs"] = 25;
    level.bw_pp_goal["qr"] = 10;
    level.bw_pp_goal["cb"] = 10;
    level.bw_pp_goal["jg"] = 15;
    level.bw_pp_goal["ik"] = 25;
    // the host's saved progress / perks
    level.bw_pp_saved_n = [];
    level.bw_pp_saved_has = [];
    for (level.bw_pp_i = level.bw_mz2; level.bw_pp_i < level.bw_pp_ids.size; level.bw_pp_i++)
    {
        level.bw_pp_saved_n[level.bw_pp_ids[level.bw_pp_i]] = level.bw_mz2;
        level.bw_pp_saved_has[level.bw_pp_ids[level.bw_pp_i]] = level.bw_mz2;
    }
    level.bw_pp_loaded = level.bw_mz2;
    if (nengine_store_load("bw_p2_perma", "perma"))
    {
        level.bw_pp_loaded = 1;
        for (level.bw_pp_i = level.bw_mz2; level.bw_pp_i < level.bw_pp_ids.size; level.bw_pp_i++)
        {
            level.bw_pp_id = level.bw_pp_ids[level.bw_pp_i];
            level.bw_pp_v = nengine_store_get("bw_p2_perma", level.bw_pp_id + "_n");
            if (isdefined(level.bw_pp_v))
            {
                level.bw_pp_saved_n[level.bw_pp_id] = int(level.bw_pp_v);
            }
            level.bw_pp_v = nengine_store_get("bw_p2_perma", level.bw_pp_id + "_has");
            if (isdefined(level.bw_pp_v))
            {
                level.bw_pp_saved_has[level.bw_pp_id] = int(level.bw_pp_v);
            }
        }
    }
    level.bw_pp_dirty = level.bw_mz2;
    level.bw_pp_save_at = level.bw_mz2;
    // the locker
    level.bw_pp_lk = "";
    if (nengine_store_load("bw_p2_locker", "locker"))
    {
        level.bw_pp_v = nengine_store_get("bw_p2_locker", "gun");
        if (isdefined(level.bw_pp_v) && isstring(level.bw_pp_v) && level.bw_pp_v.size >= 2)
        {
            level.bw_pp_lk = getsubstr(level.bw_pp_v, 1, level.bw_pp_v.size);
        }
    }
    level bw_pp_locker_info();
    setdvar("bw_p2p_gsc", "loaded");
    setdvar("bw_p2p_dbg", "store perma=" + level.bw_pp_loaded + " locker=" + level.bw_pp_lk);
    level callback::add(#"on_ai_killed", &bw_pp_on_killed);
    level callback::add("currency_sub", &bw_pp_on_sub);
    level callback::add(#"player_spawned", &bw_pp_spawned);
    level zombie_utils::register_zombie_agent_damage_callback(&bw_pp_on_damage);
    level thread bw_pp_loop();
}

bw_pp_on()
{
    return getdvarint("bw_enabled", 1) >= 1 && getdvarint("bw_p2_perma", level.bw_mz2) >= 1;
}

// self = player: the host (first player) carries the saved state, the others start empty
bw_pp_setup()
{
    if (isdefined(self.bw_pp_n))
    {
        return;
    }
    self.bw_pp_n = [];
    self.bw_pp_has = [];
    self.bw_pp_host = (isdefined(level.players) && level.players.size >= 1 && level.players[level.bw_mz2] == self);
    for (self.bw_pp_i = level.bw_mz2; self.bw_pp_i < level.bw_pp_ids.size; self.bw_pp_i++)
    {
        self.bw_pp_id = level.bw_pp_ids[self.bw_pp_i];
        self.bw_pp_n[self.bw_pp_id] = level.bw_mz2;
        self.bw_pp_has[self.bw_pp_id] = level.bw_mz2;
        if (self.bw_pp_host)
        {
            self.bw_pp_n[self.bw_pp_id] = level.bw_pp_saved_n[self.bw_pp_id];
            self.bw_pp_has[self.bw_pp_id] = level.bw_pp_saved_has[self.bw_pp_id];
        }
    }
    self.bw_pp_body = level.bw_mz2;
    self.bw_pp_jg_hits = level.bw_mz2;
}

bw_pp_spawned(params)
{
    if (!isplayer(self) || isdefined(self.bw_pp_running))
    {
        return;
    }
    self.bw_pp_running = 1;
    self bw_pp_setup();
    self thread bw_pp_player();
}

// one step toward earning (self = player)
bw_pp_step(id)
{
    self.bw_pp_sid = id;
    self bw_pp_setup();
    if (self.bw_pp_has[self.bw_pp_sid] >= 1)
    {
        return;
    }
    self.bw_pp_n[self.bw_pp_sid] = self.bw_pp_n[self.bw_pp_sid] + 1;
    if (self.bw_pp_n[self.bw_pp_sid] >= level.bw_pp_goal[self.bw_pp_sid])
    {
        self.bw_pp_has[self.bw_pp_sid] = 1;
        self.bw_pp_n[self.bw_pp_sid] = level.bw_mz2;
        self iprintlnbold("^2PERMA-PERK EARNED: ^7" + level.bw_pp_names[self.bw_pp_sid]);
        setdvar("bw_p2p_dbg", "earned " + self.bw_pp_sid);
    }
    self bw_pp_mark();
}

// progress back to 0 (lose = 1 also takes the perk)
bw_pp_reset(id, lose)
{
    self.bw_pp_rid = id;
    self.bw_pp_rlose = lose;
    self bw_pp_setup();
    if (self.bw_pp_rlose && self.bw_pp_has[self.bw_pp_rid] >= 1)
    {
        self.bw_pp_has[self.bw_pp_rid] = level.bw_mz2;
        self iprintlnbold("^1PERMA-PERK LOST: ^7" + level.bw_pp_names[self.bw_pp_rid]);
        setdvar("bw_p2p_dbg", "lost " + self.bw_pp_rid);
    }
    self.bw_pp_n[self.bw_pp_rid] = level.bw_mz2;
    self bw_pp_mark();
}

bw_pp_mark()
{
    if (isdefined(self.bw_pp_host) && self.bw_pp_host)
    {
        level.bw_pp_dirty = 1;
    }
}

bw_pp_has_it(id)
{
    self.bw_pp_hid = id;
    if (!bw_pp_on() || !isdefined(self.bw_pp_has) || !isdefined(self.bw_pp_has[self.bw_pp_hid]))
    {
        return level.bw_mz2;
    }
    return self.bw_pp_has[self.bw_pp_hid] >= 1;
}

bw_pp_save()
{
    level.bw_pp_dirty = level.bw_mz2;
    if (!isdefined(level.players) || level.players.size < 1 || !isdefined(level.players[level.bw_mz2]))
    {
        return;
    }
    level.bw_pp_hp = level.players[level.bw_mz2];
    if (!isdefined(level.bw_pp_hp.bw_pp_n))
    {
        return;
    }
    for (level.bw_pp_i = level.bw_mz2; level.bw_pp_i < level.bw_pp_ids.size; level.bw_pp_i++)
    {
        level.bw_pp_id = level.bw_pp_ids[level.bw_pp_i];
        nengine_store_set("bw_p2_perma", level.bw_pp_id + "_n", level.bw_pp_hp.bw_pp_n[level.bw_pp_id]);
        nengine_store_set("bw_p2_perma", level.bw_pp_id + "_has", level.bw_pp_hp.bw_pp_has[level.bw_pp_id]);
    }
    nengine_store_set("bw_p2_perma", "status", "ok");
    nengine_store_save("bw_p2_perma", "perma");
}

// ---------------------------------------------------------------- the level loop (0.5 s)
bw_pp_loop()
{
    for (;;)
    {
        wait 0.5;
        if (isdefined(level.players))
        {
            for (level.bw_pp_pi = level.bw_mz2; level.bw_pp_pi < level.players.size; level.bw_pp_pi++)
            {
                level.bw_pp_pp = level.players[level.bw_pp_pi];
                if (isdefined(level.bw_pp_pp) && isplayer(level.bw_pp_pp) && !isdefined(level.bw_pp_pp.bw_pp_running))
                {
                    level.bw_pp_pp.bw_pp_running = 1;
                    level.bw_pp_pp bw_pp_setup();
                    level.bw_pp_pp thread bw_pp_player();
                }
            }
        }
        level.bw_pp_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_pp_rn) && level.bw_pp_rn != level.bw_pp_round)
        {
            level.bw_pp_round = level.bw_pp_rn;
            for (level.bw_pp_ri = level.bw_mz2; level.bw_pp_ri < level.players.size; level.bw_pp_ri++)
            {
                level.bw_pp_rp = level.players[level.bw_pp_ri];
                if (!isdefined(level.bw_pp_rp) || !isdefined(level.bw_pp_rp.bw_pp_n))
                {
                    continue;
                }
                level.bw_pp_rp.bw_pp_jg_hits = level.bw_mz2;
                // JUGGERNOG is lost by reaching round 15
                if (bw_pp_on() && level.bw_pp_round >= 15)
                {
                    level.bw_pp_rp bw_pp_reset("jg", 1);
                }
            }
        }
        if (level.bw_pp_dirty && gettime() > level.bw_pp_save_at)
        {
            level.bw_pp_save_at = gettime() + 5000;
            level bw_pp_save();
        }
        if (getdvarint("bw_p2_perma_show", level.bw_mz2) >= 1)
        {
            setdvar("bw_p2_perma_show", "0");
            level bw_pp_show();
        }
        if (getdvarint("bw_p2_locker_put", level.bw_mz2) >= 1)
        {
            setdvar("bw_p2_locker_put", "0");
            level thread bw_pp_locker_put();
        }
        if (getdvarint("bw_p2_locker_take", level.bw_mz2) >= 1)
        {
            setdvar("bw_p2_locker_take", "0");
            level thread bw_pp_locker_take();
        }
    }
}

bw_pp_show()
{
    if (!isdefined(level.players) || level.players.size < 1)
    {
        return;
    }
    level.bw_pp_sp = level.players[level.bw_mz2];
    level.bw_pp_sp bw_pp_setup();
    level.bw_pp_txt = "PERMA-PERKS:";
    for (level.bw_pp_i = level.bw_mz2; level.bw_pp_i < level.bw_pp_ids.size; level.bw_pp_i++)
    {
        level.bw_pp_id = level.bw_pp_ids[level.bw_pp_i];
        if (level.bw_pp_sp.bw_pp_has[level.bw_pp_id] >= 1)
        {
            level.bw_pp_txt = level.bw_pp_txt + " " + level.bw_pp_names[level.bw_pp_id] + " (ON)";
        }
        else
        {
            level.bw_pp_txt = level.bw_pp_txt + " " + level.bw_pp_names[level.bw_pp_id] + " " + level.bw_pp_sp.bw_pp_n[level.bw_pp_id] + "/" + level.bw_pp_goal[level.bw_pp_id];
        }
    }
    level.bw_pp_sp iprintlnbold(level.bw_pp_txt);
}

// ---------------------------------------------------------------- the player (0.1 s): hits, revives, prone, bleed-out
bw_pp_player()
{
    self endon(#"disconnect");
    self.bw_pp_lasthp = undefined;
    self.bw_pp_down = level.bw_mz2;
    self.bw_pp_down_ik = level.bw_mz2;
    for (;;)
    {
        wait 0.1;
        if (!bw_pp_on())
        {
            self.bw_pp_lasthp = undefined;
            continue;
        }
        self bw_pp_setup();
        self.bw_pp_insta = self utility::ent_flag("powerup_insta_kill_active");
        // bleed-out: down, then dead
        if (istrue(self.inlaststand))
        {
            if (!self.bw_pp_down)
            {
                self.bw_pp_down = 1;
                self.bw_pp_down_ik = self.bw_pp_insta;
                if (self.bw_pp_insta)
                {
                    self bw_pp_reset("ik", 1);
                }
            }
            self.bw_pp_lasthp = undefined;
            continue;
        }
        if (!isalive(self))
        {
            if (self.bw_pp_down)
            {
                self.bw_pp_down = level.bw_mz2;
                self bw_pp_reset("qr", 1);
                self bw_pp_reset("cb", 1);
            }
            self.bw_pp_lasthp = undefined;
            continue;
        }
        if (self.bw_pp_down)
        {
            // back up: the nearest standing teammate counts a revive (QUICK REVIVE gives full health)
            self.bw_pp_down = level.bw_mz2;
            self.bw_pp_rv = undefined;
            self.bw_pp_rd = 150;
            for (self.bw_pp_ri = level.bw_mz2; self.bw_pp_ri < level.players.size; self.bw_pp_ri++)
            {
                self.bw_pp_rq = level.players[self.bw_pp_ri];
                if (isdefined(self.bw_pp_rq) && self.bw_pp_rq != self && isalive(self.bw_pp_rq) && !istrue(self.bw_pp_rq.inlaststand) && distance(self.bw_pp_rq.origin, self.origin) < self.bw_pp_rd)
                {
                    self.bw_pp_rd = distance(self.bw_pp_rq.origin, self.origin);
                    self.bw_pp_rv = self.bw_pp_rq;
                }
            }
            if (isdefined(self.bw_pp_rv))
            {
                self.bw_pp_rv bw_pp_step("qr");
                if (self.bw_pp_rv bw_pp_has_it("qr") && isdefined(self.maxhealth))
                {
                    self.health = self.maxhealth;
                }
            }
        }
        // CASH BACK: prone within 3 s of a 500+ buy
        if (isdefined(self.bw_pp_buy_at) && gettime() - self.bw_pp_buy_at <= 3000 && self getstance() == "prone")
        {
            self.bw_pp_buy_at = undefined;
            if (self bw_pp_has_it("cb"))
            {
                self.bw_pp_back = int(self.bw_pp_buy_amt / 10);
                if (self.bw_pp_back > 300)
                {
                    self.bw_pp_back = 300;
                }
                if (self.bw_pp_back >= 1)
                {
                    self currency::add_currency_amount(#"essence", self.bw_pp_back, #"bw_pm_bonus");
                    self iprintln("CASH BACK: +" + self.bw_pp_back);
                }
            }
            else
            {
                self bw_pp_step("cb");
            }
        }
        // a zombie hit (health down with a zombie close by)
        if (isdefined(self.bw_pp_lasthp) && isdefined(self.health) && self.health < self.bw_pp_lasthp && bw_pp_zombie_near(self.origin, 150))
        {
            self.bw_pp_lost = self.bw_pp_lasthp - self.health;
            if (self.bw_pp_insta)
            {
                self.bw_pp_ik_hit = 1;
                if (self bw_pp_has_it("ik"))
                {
                    self.health = self.bw_pp_lasthp;
                    if (isdefined(level.bw_pp_near_z) && isalive(level.bw_pp_near_z))
                    {
                        level.bw_pp_near_z kill();
                    }
                }
            }
            else if (self bw_pp_has_it("jg") && level.bw_pp_round < 15 && self.bw_pp_jg_hits < 3)
            {
                self.bw_pp_jg_hits = self.bw_pp_jg_hits + 1;
                self.health = self.bw_pp_lasthp;
            }
        }
        if (!self.bw_pp_insta)
        {
            self.bw_pp_ik_hit = undefined;
        }
        self.bw_pp_lasthp = self.health;
    }
}

bw_pp_zombie_near(org, r)
{
    level.bw_pp_zorg = org;
    level.bw_pp_zr = r;
    level.bw_pp_near_z = undefined;
    level.bw_pp_zl = getaiarray(zm_utility::get_zombie_team());
    if (!isdefined(level.bw_pp_zl))
    {
        return level.bw_mz2;
    }
    for (level.bw_pp_zi = level.bw_mz2; level.bw_pp_zi < level.bw_pp_zl.size; level.bw_pp_zi++)
    {
        if (isdefined(level.bw_pp_zl[level.bw_pp_zi]) && isalive(level.bw_pp_zl[level.bw_pp_zi]) && distance(level.bw_pp_zl[level.bw_pp_zi].origin, level.bw_pp_zorg) < level.bw_pp_zr)
        {
            level.bw_pp_near_z = level.bw_pp_zl[level.bw_pp_zi];
            return 1;
        }
    }
    return level.bw_mz2;
}

bw_pp_on_sub(params)
{
    if (!isplayer(self) || !isdefined(params) || !isdefined(params.amount) || !isdefined(params.currencytype))
    {
        return;
    }
    if (params.currencytype != #"essence" || params.amount < 500)
    {
        return;
    }
    self.bw_pp_buy_at = gettime();
    self.bw_pp_buy_amt = params.amount;
}

// kills: HEADSHOTS in a row / body shots in a row, JUGGERNOG melee before round 6, INSTA-KILL kills unhurt
bw_pp_on_killed(params)
{
    if (!bw_pp_on() || !isdefined(params))
    {
        return;
    }
    level.bw_pp_ka = params.eattacker;
    if (!isdefined(level.bw_pp_ka) || !isplayer(level.bw_pp_ka))
    {
        return;
    }
    level.bw_pp_ka bw_pp_setup();
    level.bw_pp_kmod = params.smeansofdeath;
    level.bw_pp_kloc = params.shitloc;
    level.bw_pp_khead = (level.bw_pp_kloc === "head" || level.bw_pp_kloc === "helmet" || level.bw_pp_kloc === "neck" || level.bw_pp_kmod === "MOD_HEAD_SHOT");
    if (level.bw_pp_kmod === "MOD_MELEE")
    {
        if (level.bw_pp_round < 6)
        {
            level.bw_pp_ka bw_pp_step("jg");
        }
    }
    else if (level.bw_pp_khead)
    {
        level.bw_pp_ka.bw_pp_body = level.bw_mz2;
        level.bw_pp_ka bw_pp_step("hs");
    }
    else if (isdefined(level.bw_pp_kmod) && utility::isbulletdamage(level.bw_pp_kmod))
    {
        // a body shot breaks the headshot run; 25 in a row lose the perk
        if (level.bw_pp_ka.bw_pp_has["hs"] < 1)
        {
            level.bw_pp_ka.bw_pp_n["hs"] = level.bw_mz2;
        }
        level.bw_pp_ka.bw_pp_body = level.bw_pp_ka.bw_pp_body + 1;
        if (level.bw_pp_ka.bw_pp_body >= 25)
        {
            level.bw_pp_ka.bw_pp_body = level.bw_mz2;
            level.bw_pp_ka bw_pp_reset("hs", 1);
        }
    }
    if (level.bw_pp_ka utility::ent_flag("powerup_insta_kill_active") && !isdefined(level.bw_pp_ka.bw_pp_ik_hit))
    {
        level.bw_pp_ka bw_pp_step("ik");
    }
}

// HEADSHOTS: +25% on headshots (self = zombie)
bw_pp_on_damage(dmg_struct)
{
    if (!bw_pp_on())
    {
        return -1;
    }
    self.bw_pp_ds = dmg_struct;
    if (!isdefined(self.bw_pp_ds) || !isdefined(self.bw_pp_ds.idamage) || !isdefined(self.bw_pp_ds.eattacker) || !isplayer(self.bw_pp_ds.eattacker))
    {
        return -1;
    }
    if (!self.bw_pp_ds.eattacker bw_pp_has_it("hs"))
    {
        return -1;
    }
    self.bw_pp_loc = self.bw_pp_ds.shitloc;
    if (!(self.bw_pp_loc === "head" || self.bw_pp_loc === "helmet" || self.bw_pp_loc === "neck"))
    {
        return -1;
    }
    return int(self.bw_pp_ds.idamage * 1.25);
}

// ---------------------------------------------------------------- WEAPONS LOCKER (host)
bw_pp_locker_info()
{
    if (level.bw_pp_lk == "")
    {
        setdvar("bw_p2_locker_info", "EMPTY");
        return;
    }
    level.bw_pp_li = strtok(level.bw_pp_lk, ":");
    if (level.bw_pp_li.size >= 2)
    {
        setdvar("bw_p2_locker_info", level.bw_pp_li[level.bw_mz2] + " PAP " + level.bw_pp_li[1]);
    }
}

bw_pp_locker_put()
{
    if (!isdefined(level.players) || level.players.size < 1)
    {
        return;
    }
    level.bw_pp_lp = level.players[level.bw_mz2];
    if (level.bw_pp_lk != "")
    {
        level.bw_pp_lp iprintlnbold("LOCKER: already holds a gun - take it out first");
        return;
    }
    level.bw_pp_lw = level.bw_pp_lp getcurrentweapon();
    level.bw_pp_lpr = level.bw_pp_lp getweaponslistprimaries();
    if (!isdefined(level.bw_pp_lw) || !isweapon(level.bw_pp_lw) || isnullweapon(level.bw_pp_lw) || !isdefined(level.bw_pp_lw.basename))
    {
        level.bw_pp_lp iprintlnbold("LOCKER: hold the gun you want to keep");
        return;
    }
    level.bw_pp_lname = "" + level.bw_pp_lw.basename;
    if (issubstr(level.bw_pp_lname, "_me_") || weapon::iswonderweapon(level.bw_pp_lw) || !isdefined(level.bw_pp_lpr) || level.bw_pp_lpr.size < 2)
    {
        level.bw_pp_lp iprintlnbold("LOCKER: not this one (never your last gun, a wonder weapon or a knife)");
        return;
    }
    level.bw_pp_llv = level.bw_pp_lp pack_a_punch::get_pap_level(level.bw_pp_lw);
    if (!isdefined(level.bw_pp_llv))
    {
        level.bw_pp_llv = level.bw_mz2;
    }
    level.bw_pp_lk = level.bw_pp_lname + ":" + level.bw_pp_llv + ":" + level.bw_pp_lp getweaponammoclip(level.bw_pp_lw) + ":" + level.bw_pp_lp getweaponammostock(level.bw_pp_lw);
    nengine_store_set("bw_p2_locker", "gun", "G" + level.bw_pp_lk);
    nengine_store_save("bw_p2_locker", "locker");
    level.bw_pp_lp takeweapon(level.bw_pp_lw);
    level.bw_pp_lpr = level.bw_pp_lp getweaponslistprimaries();
    if (isdefined(level.bw_pp_lpr) && level.bw_pp_lpr.size >= 1)
    {
        level.bw_pp_lp switchtoweapon(level.bw_pp_lpr[level.bw_mz2]);
    }
    level bw_pp_locker_info();
    level.bw_pp_lp iprintlnbold("LOCKER: " + level.bw_pp_lname + " is kept for you (any later match)");
    setdvar("bw_p2p_dbg", "locker put " + level.bw_pp_lk);
}

bw_pp_locker_take()
{
    if (!isdefined(level.players) || level.players.size < 1)
    {
        return;
    }
    level.bw_pp_lp = level.players[level.bw_mz2];
    if (level.bw_pp_lk == "")
    {
        level.bw_pp_lp iprintlnbold("LOCKER: empty");
        return;
    }
    level.bw_pp_lparts = strtok(level.bw_pp_lk, ":");
    if (level.bw_pp_lparts.size < 4)
    {
        return;
    }
    level.bw_pp_lname = level.bw_pp_lparts[level.bw_mz2];
    level.bw_pp_lbuilt = undefined;
    level thread bw_pp_locker_build();
    waitframe();
    waitframe();
    if (!isdefined(level.bw_pp_lbuilt) || !isweapon(level.bw_pp_lbuilt) || isnullweapon(level.bw_pp_lbuilt))
    {
        level.bw_pp_lp iprintlnbold("LOCKER: this map can't give back " + level.bw_pp_lname);
        setdvar("bw_p2p_dbg", "locker: could not build " + level.bw_pp_lname);
        return;
    }
    level.bw_pp_ll = [];
    level.bw_pp_ll[level.bw_pp_ll.size] = level.bw_pp_lbuilt;
    level.bw_pp_lp loadweaponsforplayer(level.bw_pp_ll, 1);
    for (level.bw_pp_lt = level.bw_mz2; level.bw_pp_lt < 30; level.bw_pp_lt++)
    {
        if (level.bw_pp_lp hasloadedviewweapons(level.bw_pp_ll))
        {
            break;
        }
        wait 0.1;
    }
    level.bw_pp_lpr = level.bw_pp_lp getweaponslistprimaries();
    if (isdefined(level.bw_pp_lpr) && level.bw_pp_lpr.size >= 3)
    {
        level.bw_pp_lold = level.bw_pp_lp getcurrentweapon();
        if (isdefined(level.bw_pp_lold) && !isnullweapon(level.bw_pp_lold) && isdefined(level.bw_pp_lold.basename) && !issubstr("" + level.bw_pp_lold.basename, "_me_"))
        {
            level.bw_pp_lp takeweapon(level.bw_pp_lold);
            wait 0.1;
        }
    }
    level.bw_pp_lp giveweapon(level.bw_pp_lbuilt, undefined, level.bw_mz2, -1, level.bw_mz2);
    level.bw_pp_llv = int(level.bw_pp_lparts[1]);
    if (level.bw_pp_llv >= 1)
    {
        level.bw_pp_lp pack_a_punch::set_pap_level(level.bw_pp_lbuilt, level.bw_pp_llv, 1);
    }
    level.bw_pp_lp setweaponammoclip(level.bw_pp_lbuilt, int(level.bw_pp_lparts[2]));
    level.bw_pp_lp setweaponammostock(level.bw_pp_lbuilt, int(level.bw_pp_lparts[3]));
    level.bw_pp_lp switchtoweapon(level.bw_pp_lbuilt);
    level.bw_pp_lk = "";
    nengine_store_set("bw_p2_locker", "gun", "E");
    nengine_store_save("bw_p2_locker", "locker");
    level bw_pp_locker_info();
    level.bw_pp_lp iprintlnbold("LOCKER: " + level.bw_pp_lname + " is back");
    setdvar("bw_p2p_dbg", "locker take " + level.bw_pp_lname);
}

bw_pp_locker_build()
{
    level.bw_pp_lbuilt = weapon::buildweapon(level.bw_pp_lname, getweapondefaultattachments(level.bw_pp_lname));
}
