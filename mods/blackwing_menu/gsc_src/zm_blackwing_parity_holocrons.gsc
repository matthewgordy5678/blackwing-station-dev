#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\magicbox;
#using scripts\mp\common\perks\zombie\zombie_perks;

// Blackwing Station: Outbreak - CURSED HOLOCRON EFFECTS (BO3 HOLOCRONS tab -> BO7 Kronos), 11-29, BO3->BO7 PARITY helper.
// The holocrons are already picked in BO7's own RelicSelectMenu (lua/blackwing_cursed_holocrons_post.lua), in the F7 RELICS
// tab and in the Settings section CURSED HOLOCRONS (lua/blackwing_native_pages_post.lua). All of them only set dvar
// outbreak_relic_<id> = 1; until now no script made a picked holocron DO anything. This file is that part.
// Our own code, rebuilt from the BO3 effect texts (blackwing_menu_post.lua HOLOCRONS / HOLO_TIER_REWARDS).
//
// WORKS here (dvar outbreak_relic_<id>):
//   power_cell  +50% damage, every shot costs 2 bullets      ash        health comes back later (5 s) and slower (5/s)
//   fracture    only headshots + melee hurt zombies           jawa_tax   10% fewer points (paid at the next round start)
//   hutt_debt   everyone pays 10% of their points each round  tusken     zombies take 10% less damage
//   sith_wound  75 health at most                             executor   zombies take half damage
//   mouse_droid the match starts with no points               darksaber  zombies take 25% less damage
//   starkiller  half points (paid at the next round start)    rancor     melee does no damage
//   sith_eternal every zombie sprints                         vader_grip 50 health at most
//   burnt_pie   fire + explosions do half damage              frostbite  stand still 2 s and you lose health until you move
//   full_belly  no jumping (unless Force Jump is on)          blockade   no Mystery Box (boxes hidden at the first round)
// NOT here (see docs/bo3_bo7_parity.md): speed ones (bantha, dagobah, hoth) wait on the perks' speed sum; perk caps
//   (bolt, malachor, ysalamiri, order66) are the Augments agent's; detonator, decree, dragon_wings, embargo, ewok_snare,
//   exogorth, probe_droid, carbonite, spoiled_cider, wishbone, empty_cornucopia, hungry_crows, uninvited_guests, fallow_field.
// TIER REWARDS (3 holocron points a tier, as the F7 page shows): points x1.5 (T1) x2 (T2) x2.5 (T3) x3 (T5) x3.5 (T11)
//   x4 (T18) x4.5 (T25); T4 Max Ammo for everyone at every round start; T7 one free random perk at the start;
//   T26 insta-kill for the first 30 s of each round. The other tiers are listed in the doc.
// Kronos rules: no literal 0 (level.bw_hz = int("0")), all state on level / entity fields, no cross-file calls.
// Debug: dvar bw_ph_gsc = "loaded", bw_ph_status = "<n> holocrons <p> pts tier <t> x<mult>", bw_ph_dbg = last step.
// bw_enabled 0 or bw_holocron_fx 0 = every effect here off.

autoexec bw_ph_init()
{
    level thread bw_ph_main();
}

bw_ph_main()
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
    level.bw_hz = int("0");
    level.bw_ph_round = level.bw_hz;
    level.bw_ph_first = undefined;
    level.bw_ph_ik_until = level.bw_hz;
    level.bw_ph_box_done = undefined;
    level.bw_ph_mult = 1.0;
    level.bw_ph_tier = level.bw_hz;
    level.bw_ph_points = level.bw_hz;
    level.bw_ph_count = level.bw_hz;
    level.bw_ph_last_status = "";
    level.bw_ph_ids = [];
    level.bw_ph_pt = [];
    bw_ph_add("power_cell", 1);
    bw_ph_add("ash", 2);
    bw_ph_add("fracture", 3);
    bw_ph_add("detonator", 1);
    bw_ph_add("order66", 2);
    bw_ph_add("decree", 3);
    bw_ph_add("dragon_wings", 1);
    bw_ph_add("bolt", 2);
    bw_ph_add("embargo", 3);
    bw_ph_add("jawa_tax", 1);
    bw_ph_add("blockade", 2);
    bw_ph_add("ysalamiri", 3);
    bw_ph_add("bantha", 1);
    bw_ph_add("hutt_debt", 2);
    bw_ph_add("hoth", 3);
    bw_ph_add("tusken", 1);
    bw_ph_add("sith_wound", 2);
    bw_ph_add("executor", 3);
    bw_ph_add("mouse_droid", 1);
    bw_ph_add("darksaber", 2);
    bw_ph_add("starkiller", 3);
    bw_ph_add("ewok_snare", 1);
    bw_ph_add("dagobah", 2);
    bw_ph_add("malachor", 3);
    bw_ph_add("rancor", 1);
    bw_ph_add("exogorth", 2);
    bw_ph_add("sith_eternal", 3);
    bw_ph_add("probe_droid", 1);
    bw_ph_add("carbonite", 2);
    bw_ph_add("vader_grip", 3);
    bw_ph_add("spoiled_cider", 1);
    bw_ph_add("wishbone", 2);
    bw_ph_add("empty_cornucopia", 3);
    bw_ph_add("burnt_pie", 1);
    bw_ph_add("hungry_crows", 2);
    bw_ph_add("frostbite", 3);
    bw_ph_add("full_belly", 1);
    bw_ph_add("uninvited_guests", 2);
    bw_ph_add("fallow_field", 3);
    bw_ph_refresh();
    setdvar("bw_ph_gsc", "loaded");
    setdvar("bw_ph_dbg", "main");

    level zombie_utils::register_zombie_agent_damage_callback(&bw_ph_on_damage);
    level callback::add("currency_add", &bw_ph_on_currency);
    level callback::add(#"player_spawned", &bw_ph_player_spawned);
    level thread bw_ph_level_loop();
    setdvar("bw_ph_dbg", "hooked");
}

bw_ph_add(id, pts)
{
    level.bw_ph_ids[level.bw_ph_ids.size] = id;
    level.bw_ph_pt[level.bw_ph_pt.size] = pts;
}

bw_ph_on(id)
{
    return getdvarint("outbreak_relic_" + id, level.bw_hz) >= 1;
}

bw_ph_active()
{
    if (getdvarint("bw_enabled", 1) < 1)
    {
        return level.bw_hz >= 1;
    }
    return getdvarint("bw_holocron_fx", 1) >= 1;
}

// ---------------------------------------------------------------- the picked holocrons -> level flags (every 0.5 s)
bw_ph_refresh()
{
    level.bw_ph_points = level.bw_hz;
    level.bw_ph_count = level.bw_hz;
    level.bw_ph_live = bw_ph_active();
    for (level.bw_ph_i = level.bw_hz; level.bw_ph_i < level.bw_ph_ids.size; level.bw_ph_i++)
    {
        if (level.bw_ph_live && bw_ph_on(level.bw_ph_ids[level.bw_ph_i]))
        {
            level.bw_ph_points = level.bw_ph_points + level.bw_ph_pt[level.bw_ph_i];
            level.bw_ph_count = level.bw_ph_count + 1;
        }
    }
    level.bw_ph_pc = level.bw_ph_live && bw_ph_on("power_cell");
    level.bw_ph_ash = level.bw_ph_live && bw_ph_on("ash");
    level.bw_ph_frac = level.bw_ph_live && bw_ph_on("fracture");
    level.bw_ph_jawa = level.bw_ph_live && bw_ph_on("jawa_tax");
    level.bw_ph_block = level.bw_ph_live && bw_ph_on("blockade");
    level.bw_ph_hutt = level.bw_ph_live && bw_ph_on("hutt_debt");
    level.bw_ph_tusk = level.bw_ph_live && bw_ph_on("tusken");
    level.bw_ph_wound = level.bw_ph_live && bw_ph_on("sith_wound");
    level.bw_ph_exec = level.bw_ph_live && bw_ph_on("executor");
    level.bw_ph_mouse = level.bw_ph_live && bw_ph_on("mouse_droid");
    level.bw_ph_dark = level.bw_ph_live && bw_ph_on("darksaber");
    level.bw_ph_stark = level.bw_ph_live && bw_ph_on("starkiller");
    level.bw_ph_rancor = level.bw_ph_live && bw_ph_on("rancor");
    level.bw_ph_eternal = level.bw_ph_live && bw_ph_on("sith_eternal");
    level.bw_ph_grip = level.bw_ph_live && bw_ph_on("vader_grip");
    level.bw_ph_pie = level.bw_ph_live && bw_ph_on("burnt_pie");
    level.bw_ph_frost = level.bw_ph_live && bw_ph_on("frostbite");
    level.bw_ph_belly = level.bw_ph_live && bw_ph_on("full_belly");

    // tier = 3 holocron points a tier (the F7 RELICS page math)
    level.bw_ph_tier = int(level.bw_ph_points / 3);
    level.bw_ph_mult = 1.0;
    if (level.bw_ph_tier >= 1)
    {
        level.bw_ph_mult = 1.5;
    }
    if (level.bw_ph_tier >= 2)
    {
        level.bw_ph_mult = 2.0;
    }
    if (level.bw_ph_tier >= 3)
    {
        level.bw_ph_mult = 2.5;
    }
    if (level.bw_ph_tier >= 5)
    {
        level.bw_ph_mult = 3.0;
    }
    if (level.bw_ph_tier >= 11)
    {
        level.bw_ph_mult = 3.5;
    }
    if (level.bw_ph_tier >= 18)
    {
        level.bw_ph_mult = 4.0;
    }
    if (level.bw_ph_tier >= 25)
    {
        level.bw_ph_mult = 4.5;
    }
    level.bw_ph_status = "" + level.bw_ph_count + " holocrons " + level.bw_ph_points + " pts tier " + level.bw_ph_tier + " x" + level.bw_ph_mult;
    // for the Augments agent's perks GSC (it owns move speed, max health and perk counts; we only publish):
    //   bw_ph_speed_mult (bantha 0.95, dagobah 0.85), bw_ph_nosprint (hoth), bw_ph_perk_cap (bolt 4, malachor 2, else 0),
    //   bw_ph_aug_off (ysalamiri), bw_ph_maxhp_bonus (tier 24: +50)
    level.bw_ph_spd = 1.0;
    if (level.bw_ph_live && bw_ph_on("bantha"))
    {
        level.bw_ph_spd = level.bw_ph_spd * 0.95;
    }
    if (level.bw_ph_live && bw_ph_on("dagobah"))
    {
        level.bw_ph_spd = level.bw_ph_spd * 0.85;
    }
    level.bw_ph_cap_n = level.bw_hz;
    if (level.bw_ph_live && bw_ph_on("bolt"))
    {
        level.bw_ph_cap_n = 4;
    }
    if (level.bw_ph_live && bw_ph_on("malachor"))
    {
        level.bw_ph_cap_n = 2;
    }
    level.bw_ph_hp_n = level.bw_hz;
    if (level.bw_ph_tier >= 24)
    {
        level.bw_ph_hp_n = 50;
    }
    level.bw_ph_pub = "" + level.bw_ph_spd + "|" + (level.bw_ph_live && bw_ph_on("hoth")) + "|" + level.bw_ph_cap_n + "|" + (level.bw_ph_live && bw_ph_on("ysalamiri")) + "|" + level.bw_ph_hp_n;
    if (level.bw_ph_status != level.bw_ph_last_status || !isdefined(level.bw_ph_last_pub) || level.bw_ph_pub != level.bw_ph_last_pub)
    {
        level.bw_ph_last_status = level.bw_ph_status;
        level.bw_ph_last_pub = level.bw_ph_pub;
        setdvar("bw_ph_status", level.bw_ph_status);
        setdvar("bw_ph_speed_mult", "" + level.bw_ph_spd);
        if (level.bw_ph_live && bw_ph_on("hoth"))
        {
            setdvar("bw_ph_nosprint", "1");
        }
        else
        {
            setdvar("bw_ph_nosprint", "0");
        }
        setdvar("bw_ph_perk_cap", "" + level.bw_ph_cap_n);
        if (level.bw_ph_live && bw_ph_on("ysalamiri"))
        {
            setdvar("bw_ph_aug_off", "1");
        }
        else
        {
            setdvar("bw_ph_aug_off", "0");
        }
        setdvar("bw_ph_maxhp_bonus", "" + level.bw_ph_hp_n);
    }
}

// ---------------------------------------------------------------- level loop: refresh, rounds, players, zombie speed
bw_ph_level_loop()
{
    for (;;)
    {
        wait 0.5;
        bw_ph_refresh();
        if (isdefined(level.players))
        {
            for (level.bw_ph_pi = level.bw_hz; level.bw_ph_pi < level.players.size; level.bw_ph_pi++)
            {
                level.bw_ph_pp = level.players[level.bw_ph_pi];
                if (isdefined(level.bw_ph_pp) && isplayer(level.bw_ph_pp) && !isdefined(level.bw_ph_pp.bw_ph_running))
                {
                    level.bw_ph_pp.bw_ph_running = 1;
                    level.bw_ph_pp thread bw_ph_player_loop();
                    level.bw_ph_pp thread bw_ph_fire_watch();
                }
            }
        }
        level.bw_ph_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_ph_rn) && level.bw_ph_rn >= 1 && level.bw_ph_rn != level.bw_ph_round)
        {
            level.bw_ph_round = level.bw_ph_rn;
            level bw_ph_round_start();
        }
        level bw_ph_speed();
    }
}

bw_ph_speed()
{
    level.bw_ph_zl = getaiarray(zm_utility::get_zombie_team());
    if (!isdefined(level.bw_ph_zl))
    {
        return;
    }
    for (level.bw_ph_zi = level.bw_hz; level.bw_ph_zi < level.bw_ph_zl.size; level.bw_ph_zi++)
    {
        level.bw_ph_z = level.bw_ph_zl[level.bw_ph_zi];
        if (!isdefined(level.bw_ph_z) || !isalive(level.bw_ph_z) || !(level.bw_ph_z.aicategory === "normal"))
        {
            continue;
        }
        if (level.bw_ph_eternal)
        {
            if (!isdefined(level.bw_ph_z.bw_ph_spd))
            {
                level.bw_ph_z.bw_ph_spd = 1;
                level.bw_ph_z zombie_utils::function_a8ce00e0448cb6f0("sprint", "bw_ph_speed", 190);
            }
        }
        else if (isdefined(level.bw_ph_z.bw_ph_spd))
        {
            level.bw_ph_z.bw_ph_spd = undefined;
            level.bw_ph_z zombie_utils::function_a8ce00e0448cb6f0(undefined, "bw_ph_speed");
        }
    }
}

// ---------------------------------------------------------------- each new round
bw_ph_round_start()
{
    setdvar("bw_ph_dbg", "round " + level.bw_ph_round + " " + level.bw_ph_status);
    level.bw_ph_firstround = !isdefined(level.bw_ph_first);
    level.bw_ph_first = 1;
    // T26: insta-kill for the first 30 s of each round
    if (level.bw_ph_tier >= 26)
    {
        level.bw_ph_ik_until = gettime() + 30000;
    }
    // blockade: no Mystery Box (each box hidden once, at the first round the holocron is on)
    if (level.bw_ph_block && !isdefined(level.bw_ph_box_done) && isdefined(level.a_s_magicboxes))
    {
        level.bw_ph_box_done = 1;
        for (level.bw_ph_bi = level.bw_hz; level.bw_ph_bi < level.a_s_magicboxes.size; level.bw_ph_bi++)
        {
            level.bw_ph_bs = level.a_s_magicboxes[level.bw_ph_bi];
            if (isdefined(level.bw_ph_bs))
            {
                level.bw_ph_bs magicbox::hide_magicbox(1);
            }
        }
        setdvar("bw_ph_dbg", "blockade: " + level.a_s_magicboxes.size + " boxes hidden");
    }
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_ph_ri = level.bw_hz; level.bw_ph_ri < level.players.size; level.bw_ph_ri++)
    {
        level.bw_ph_rp = level.players[level.bw_ph_ri];
        if (isdefined(level.bw_ph_rp) && isplayer(level.bw_ph_rp))
        {
            level.bw_ph_rp bw_ph_player_round();
        }
    }
}

// self = player, at a round start
bw_ph_player_round()
{
    // the points owed from jawa_tax / starkiller, then hutt_debt's 10%
    self.bw_ph_have = self currency::get_currency_amount(#"essence");
    if (!isdefined(self.bw_ph_have))
    {
        return;
    }
    // mouse_droid: the match starts with no points (the first round only, once a player)
    if (level.bw_ph_mouse && level.bw_ph_firstround && !isdefined(self.bw_ph_broke))
    {
        self.bw_ph_broke = 1;
        self currency::set_currency_amount(#"essence", level.bw_hz);
        self.bw_ph_have = level.bw_hz;
        self iprintln("HOLOCRONS: Mouse Droid - you start with no Essence");
    }
    self.bw_ph_pay = level.bw_hz;
    if (isdefined(self.bw_ph_debt) && self.bw_ph_debt >= 1)
    {
        self.bw_ph_pay = int(self.bw_ph_debt);
    }
    self.bw_ph_debt = level.bw_hz;
    if (level.bw_ph_hutt)
    {
        self.bw_ph_pay = self.bw_ph_pay + int((self.bw_ph_have - self.bw_ph_pay) * 0.1);
    }
    if (self.bw_ph_pay > self.bw_ph_have)
    {
        self.bw_ph_pay = self.bw_ph_have;
    }
    if (self.bw_ph_pay >= 1)
    {
        self currency::sub_currency_amount(#"essence", self.bw_ph_pay);
        self iprintln("HOLOCRONS: -" + self.bw_ph_pay + " Essence (curse)");
    }
    // T4: Max Ammo for everyone at every round start
    if (level.bw_ph_tier >= 4 && isalive(self))
    {
        self.bw_ph_wl = self getweaponslistprimaries();
        if (isdefined(self.bw_ph_wl))
        {
            for (self.bw_ph_wi = level.bw_hz; self.bw_ph_wi < self.bw_ph_wl.size; self.bw_ph_wi++)
            {
                self givemaxammo(self.bw_ph_wl[self.bw_ph_wi]);
            }
        }
    }
    // T7: one free random perk at the start (once a match)
    if (level.bw_ph_tier >= 7 && !isdefined(self.bw_ph_freeperk) && isalive(self))
    {
        self.bw_ph_freeperk = 1;
        self zombie_perks::give_random_new_perk(undefined, undefined, undefined, 1);
        self iprintln("HOLOCRONS: a free perk (tier 7)");
    }
}

// ---------------------------------------------------------------- damage to zombies (self = zombie)
bw_ph_on_damage(dmg_struct)
{
    self.bw_ph_ds = dmg_struct;
    if (!isdefined(self.bw_ph_ds) || !isdefined(self.bw_ph_ds.idamage))
    {
        return -1;
    }
    if (!level.bw_ph_live)
    {
        return self.bw_ph_ds.idamage;
    }
    self.bw_ph_atk = self.bw_ph_ds.eattacker;
    if (isdefined(self.bw_ph_atk) && !isplayer(self.bw_ph_atk) && isdefined(self.bw_ph_atk.owner) && isplayer(self.bw_ph_atk.owner))
    {
        self.bw_ph_atk = self.bw_ph_atk.owner;
    }
    if (!isdefined(self.bw_ph_atk) || !isplayer(self.bw_ph_atk))
    {
        return self.bw_ph_ds.idamage;
    }
    self.bw_ph_mod = self.bw_ph_ds.smeansofdeath;
    if (!isdefined(self.bw_ph_mod))
    {
        self.bw_ph_mod = "MOD_UNKNOWN";
    }
    // T26: the first 30 s of a round kill plain zombies at once
    if (gettime() < level.bw_ph_ik_until && self.aicategory === "normal" && isdefined(self.health))
    {
        return self.health + 100;
    }
    if (level.bw_ph_rancor && self.bw_ph_mod == "MOD_MELEE")
    {
        return level.bw_hz;
    }
    if (level.bw_ph_frac && self.bw_ph_mod != "MOD_MELEE" && utility::isbulletdamage(self.bw_ph_mod))
    {
        self.bw_ph_loc = self.bw_ph_ds.shitloc;
        if (!isdefined(self.bw_ph_loc) || !(self.bw_ph_loc == "head" || self.bw_ph_loc == "helmet" || self.bw_ph_loc == "neck"))
        {
            return level.bw_hz;
        }
    }
    self.bw_ph_m = 1.0;
    if (level.bw_ph_pc)
    {
        self.bw_ph_m = self.bw_ph_m * 1.5;
    }
    if (level.bw_ph_tusk)
    {
        self.bw_ph_m = self.bw_ph_m * 0.9;
    }
    if (level.bw_ph_dark)
    {
        self.bw_ph_m = self.bw_ph_m * 0.75;
    }
    if (level.bw_ph_exec)
    {
        self.bw_ph_m = self.bw_ph_m * 0.5;
    }
    if (level.bw_ph_pie && (self.bw_ph_mod == "MOD_BURNED" || self.bw_ph_mod == "MOD_GRENADE" || self.bw_ph_mod == "MOD_GRENADE_SPLASH" || self.bw_ph_mod == "MOD_EXPLOSIVE" || self.bw_ph_mod == "MOD_PROJECTILE_SPLASH" || self.bw_ph_mod == "MOD_FIRE"))
    {
        self.bw_ph_m = self.bw_ph_m * 0.5;
    }
    if (self.bw_ph_m == 1.0)
    {
        return self.bw_ph_ds.idamage;
    }
    self.bw_ph_out = int(self.bw_ph_ds.idamage * self.bw_ph_m);
    if (self.bw_ph_out < 1)
    {
        self.bw_ph_out = 1;
    }
    return self.bw_ph_out;
}

// ---------------------------------------------------------------- Essence earned (self = player): multipliers + curses
bw_ph_on_currency(params)
{
    if (!isplayer(self) || !isdefined(params) || !isdefined(params.amount) || !isdefined(params.currencytype))
    {
        return;
    }
    if (params.currencytype != #"essence" || params.amount < 1)
    {
        return;
    }
    if (isdefined(params.reason) && (params.reason == #"bw_ph_bonus" || params.reason == #"bw_pm_bonus"))
    {
        return;
    }
    if (!level.bw_ph_live)
    {
        return;
    }
    self.bw_ph_amt = params.amount;
    if (!isdefined(self.bw_ph_debt))
    {
        self.bw_ph_debt = level.bw_hz;
    }
    if (level.bw_ph_jawa)
    {
        self.bw_ph_debt = self.bw_ph_debt + self.bw_ph_amt * 0.1;
    }
    if (level.bw_ph_stark)
    {
        self.bw_ph_debt = self.bw_ph_debt + self.bw_ph_amt * 0.5;
    }
    if (level.bw_ph_mult > 1.0)
    {
        if (!isdefined(self.bw_ph_extra))
        {
            self.bw_ph_extra = level.bw_hz;
        }
        self.bw_ph_extra = self.bw_ph_extra + self.bw_ph_amt * (level.bw_ph_mult - 1.0);
        if (self.bw_ph_extra >= 1)
        {
            self.bw_ph_give = int(self.bw_ph_extra);
            self.bw_ph_extra = self.bw_ph_extra - self.bw_ph_give;
            self currency::add_currency_amount(#"essence", self.bw_ph_give, #"bw_ph_bonus");
        }
    }
}

// ---------------------------------------------------------------- players
bw_ph_player_spawned(params)
{
    if (!isplayer(self) || isdefined(self.bw_ph_running))
    {
        return;
    }
    self.bw_ph_running = 1;
    self thread bw_ph_player_loop();
    self thread bw_ph_fire_watch();
}

// power_cell: every shot costs one more bullet
bw_ph_fire_watch()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill(#"weapon_fired");
        if (!level.bw_ph_pc)
        {
            continue;
        }
        self.bw_ph_fw = self getcurrentweapon();
        if (!isdefined(self.bw_ph_fw))
        {
            continue;
        }
        self.bw_ph_fc = self getweaponammoclip(self.bw_ph_fw);
        if (isdefined(self.bw_ph_fc) && self.bw_ph_fc >= 1)
        {
            self setweaponammoclip(self.bw_ph_fw, self.bw_ph_fc - 1);
        }
    }
}

bw_ph_player_loop()
{
    self endon(#"disconnect");
    self.bw_ph_tick = level.bw_hz;
    self.bw_ph_ahp = undefined;
    self.bw_ph_hurt_at = level.bw_hz;
    self.bw_ph_still_at = gettime();
    self.bw_ph_fpos = self.origin;
    self.bw_ph_jmp = undefined;
    for (;;)
    {
        wait 0.1;
        self.bw_ph_tick = self.bw_ph_tick + 1;
        if (self.bw_ph_tick >= 10)
        {
            self.bw_ph_tick = level.bw_hz;
        }
        // full_belly: no jumping (Force Jump wins)
        if (level.bw_ph_belly && getdvarint("bw_force_jump", level.bw_hz) < 1)
        {
            if (!isdefined(self.bw_ph_jmp))
            {
                self.bw_ph_jmp = 1;
                self setjumpheightscale(0.1);
            }
        }
        else if (isdefined(self.bw_ph_jmp))
        {
            self.bw_ph_jmp = undefined;
            if (getdvarint("bw_force_jump", level.bw_hz) < 1)
            {
                self setjumpheightscale(1.0);
            }
        }
        if (!isalive(self) || !isdefined(self.health) || istrue(self.inlaststand) || getdvarint("bw_godmode", level.bw_hz) >= 1)
        {
            self.bw_ph_ahp = undefined;
            continue;
        }
        // sith_wound 75 / vader_grip 50 health at most
        self.bw_ph_cap = undefined;
        if (level.bw_ph_wound)
        {
            self.bw_ph_cap = 75;
        }
        if (level.bw_ph_grip)
        {
            self.bw_ph_cap = 50;
        }
        if (isdefined(self.bw_ph_cap) && self.health > self.bw_ph_cap)
        {
            self.health = self.bw_ph_cap;
        }
        // ash: health comes back only 5 s after the last hit, at 5 a second
        if (level.bw_ph_ash)
        {
            if (!isdefined(self.bw_ph_ahp))
            {
                self.bw_ph_ahp = self.health;
            }
            if (self.health < self.bw_ph_ahp)
            {
                self.bw_ph_ahp = self.health;
                self.bw_ph_hurt_at = gettime();
            }
            else if (self.health > self.bw_ph_ahp)
            {
                if (gettime() - self.bw_ph_hurt_at >= 5000)
                {
                    self.bw_ph_ahp = self.bw_ph_ahp + 0.5;
                }
                if (self.health > int(self.bw_ph_ahp))
                {
                    self.health = int(self.bw_ph_ahp);
                }
            }
        }
        else
        {
            self.bw_ph_ahp = undefined;
        }
        // frostbite: standing still more than 2 s costs 3 health a half second (never below 10) until you move
        if (level.bw_ph_frost)
        {
            if (distance(self.origin, self.bw_ph_fpos) > 12)
            {
                self.bw_ph_fpos = self.origin;
                self.bw_ph_still_at = gettime();
            }
            else if (gettime() - self.bw_ph_still_at > 2000 && (self.bw_ph_tick == 1 || self.bw_ph_tick == 6) && self.health > 10)
            {
                self.health = self.health - 3;
                if (self.health < 10)
                {
                    self.health = 10;
                }
                if (isdefined(self.bw_ph_ahp))
                {
                    self.bw_ph_ahp = self.health;
                }
            }
        }
    }
}
