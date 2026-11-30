#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\powerups;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;
#using scripts\mp\zm\systems\zm_round_spawning;

// Blackwing Station: Outbreak - BO3 QUALITY OF LIFE + PLAY-tab rules BO7 had no answer for (PARITY 2 helper, 11-29).
// Our own code, rebuilt from the BO3 menu mod (companion_mod\zm_outbreak_menu\scripts\zm\outbreak_any_qol.gsc,
// outbreak_powerup_sets.gsc, the PLAY rows ZOMBIES AT ONCE / BOX + PACK PRICES / POWER-UPS). Settings rows:
// lua\blackwing_parity2_post.lua (BLACKWING_PARITY2.sections). Every row is an INT dvar, 0 / unset = BO7 as it is:
//   bw_p2_nuke    1 = NUKE PAYS MORE: 100 Essence a zombie alive when it is grabbed (the stock 400 counts toward it)
//   bw_p2_maxclip 1 = MAX AMMO FILLS CLIPS: a Max Ammo also fills the magazine of every gun each player holds
//   bw_p2_maxz    N = ZOMBIES AT ONCE: at most N alive (8..24); spawning pauses at N (zm_round_spawning pause, own reason)
//   bw_p2_spawn   1 fast (x0.5) | 2 none (0.05 s) | 3 slow (x2): the delay between two spawns (round spawner hook
//                 level.var_7f3b57eeced54ded, chained the same way phantom_menu chains it)
//   bw_p2_prices  1 half | 2 double: Pack-a-Punch through level.get_pap_cost_override (chained, Cursed's own override
//                 wins in Cursed mode), the Mystery Box by refunding half / charging again what the spin cost
//                 ("magicbox_used" + "currency_sub" callbacks paired within 1.5 s)
//   bw_p2_puset   1 WORLD AT WAR | 2 BLACK OPS | 3 BLACK OPS II | 4 BLACK OPS III | 9 RANDOM: a dropped power-up outside
//                 the set is swapped for one inside it (level notify "powerup_dropped", entity field str_powerup)
// Kronos rules: no literal 0 (level.bw_qz = int("0")), all state on level / entity fields, no cross-file calls.
// Debug: bw_p2q_gsc = "loaded", bw_p2q_dbg = last step. bw_enabled 0 = all off.

autoexec bw_q_init()
{
    level thread bw_q_main();
}

bw_q_main()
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
    level.bw_qz = int("0");
    level.bw_q_on = 1;
    level.bw_q_alive = level.bw_qz;
    level.bw_q_paused = level.bw_qz;
    level.bw_q_spawn_hooked = level.bw_qz;
    level.bw_q_spawn_prev = undefined;
    level.bw_q_spawn_mult = 1;
    level.bw_q_pap_prev = undefined;
    level.bw_q_pr = level.bw_qz;
    level.bw_q_set_raw = -1;
    level.bw_q_set = level.bw_qz;
    level.bw_q_allowed = [];
    level.bw_q_swapped = level.bw_qz;
    level.bw_q_nuke_paid = level.bw_qz;
    level.bw_q_clips = level.bw_qz;
    level.bw_q_box_n = level.bw_qz;
    level.bw_q_last_dbg = "";
    setdvar("bw_p2q_gsc", "loaded");
    setdvar("bw_p2q_dbg", "main");
    level callback::add(#"player_powerup", &bw_q_on_powerup);
    level callback::add("magicbox_used", &bw_q_on_box);
    level callback::add("currency_sub", &bw_q_on_sub);
    level thread bw_q_drop_watch();
    level thread bw_q_loop();
    bw_q_dbg("hooked");
}

bw_q_dbg(s)
{
    level.bw_q_last_dbg = s;
    setdvar("bw_p2q_dbg", s);
}

bw_q_say(txt)
{
    level.bw_q_say_t = txt;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_q_si = level.bw_qz; level.bw_q_si < level.players.size; level.bw_q_si++)
    {
        if (isdefined(level.players[level.bw_q_si]) && isplayer(level.players[level.bw_q_si]))
        {
            level.players[level.bw_q_si] iprintln(level.bw_q_say_t);
        }
    }
}

// ---------------------------------------------------------------- the level loop (0.25 s)
bw_q_loop()
{
    for (;;)
    {
        wait 0.25;
        level.bw_q_on = getdvarint("bw_enabled", 1) >= 1;
        // zombies alive now (also the count NUKE PAYS MORE pays for)
        level.bw_q_zl = getaiarray(zm_utility::get_zombie_team());
        level.bw_q_n = level.bw_qz;
        if (isdefined(level.bw_q_zl))
        {
            for (level.bw_q_zi = level.bw_qz; level.bw_q_zi < level.bw_q_zl.size; level.bw_q_zi++)
            {
                if (isdefined(level.bw_q_zl[level.bw_q_zi]) && isalive(level.bw_q_zl[level.bw_q_zi]))
                {
                    level.bw_q_n = level.bw_q_n + 1;
                }
            }
        }
        level.bw_q_alive = level.bw_q_n;
        // ZOMBIES AT ONCE: pause the round spawner at the cap, go on below it
        level.bw_q_cap = getdvarint("bw_p2_maxz", level.bw_qz);
        if (!level.bw_q_on || level.bw_q_cap < 1)
        {
            level.bw_q_cap = level.bw_qz;
        }
        if (level.bw_q_cap >= 1 && level.bw_q_cap < 4)
        {
            level.bw_q_cap = 4;
        }
        if (level.bw_q_cap >= 1 && level.bw_q_alive >= level.bw_q_cap)
        {
            if (!level.bw_q_paused)
            {
                level.bw_q_paused = 1;
                level thread zm_round_spawning::pause_round_spawning(1, "bw_p2_cap");
                bw_q_dbg("cap " + level.bw_q_cap + ": spawning paused at " + level.bw_q_alive);
            }
        }
        else if (level.bw_q_paused)
        {
            level.bw_q_paused = level.bw_qz;
            level thread zm_round_spawning::pause_round_spawning(level.bw_qz, "bw_p2_cap");
            bw_q_dbg("cap " + level.bw_q_cap + ": spawning on at " + level.bw_q_alive);
        }
        // SPAWN DELAY: hooked once, the first time it is wanted; afterwards the hook only reads the multiplier
        level.bw_q_sd = getdvarint("bw_p2_spawn", level.bw_qz);
        level.bw_q_spawn_mult = 1;
        if (level.bw_q_on && level.bw_q_sd == 1)
        {
            level.bw_q_spawn_mult = 0.5;
        }
        else if (level.bw_q_on && level.bw_q_sd == 2)
        {
            level.bw_q_spawn_mult = 0.01;
        }
        else if (level.bw_q_on && level.bw_q_sd == 3)
        {
            level.bw_q_spawn_mult = 2;
        }
        if (level.bw_q_spawn_mult != 1 && !level.bw_q_spawn_hooked)
        {
            level.bw_q_spawn_hooked = 1;
            level.bw_q_spawn_prev = level.var_7f3b57eeced54ded;
            level.var_7f3b57eeced54ded = &bw_q_spawn_delay;
            bw_q_dbg("spawn delay hooked x" + level.bw_q_spawn_mult);
        }
        // BOX + PACK PRICES: the Pack-a-Punch override (re-put when another script replaced it)
        level.bw_q_pr = getdvarint("bw_p2_prices", level.bw_qz);
        if (!level.bw_q_on)
        {
            level.bw_q_pr = level.bw_qz;
        }
        if (level.bw_q_pr >= 1)
        {
            if (!isdefined(level.get_pap_cost_override) || level.get_pap_cost_override != &bw_q_pap_cost)
            {
                level.bw_q_pap_prev = level.get_pap_cost_override;
                level.get_pap_cost_override = &bw_q_pap_cost;
                bw_q_dbg("pap price hooked (" + level.bw_q_pr + ")");
            }
        }
        // POWER-UPS BY GAME: the set is resolved each time the row changes (RANDOM once)
        level.bw_q_sv = getdvarint("bw_p2_puset", level.bw_qz);
        if (!level.bw_q_on)
        {
            level.bw_q_sv = level.bw_qz;
        }
        if (level.bw_q_sv != level.bw_q_set_raw)
        {
            level.bw_q_set_raw = level.bw_q_sv;
            level bw_q_resolve_set();
        }
    }
}

// round spawner hook: the delay the game wanted, times our multiplier (never below 0.05 s)
bw_q_spawn_delay(round, info)
{
    level.bw_q_sr = round;
    level.bw_q_sinfo = info;
    level.bw_q_dl = undefined;
    if (isdefined(level.bw_q_spawn_prev))
    {
        level.bw_q_dl = [[ level.bw_q_spawn_prev ]](level.bw_q_sr, level.bw_q_sinfo);
    }
    if (!isdefined(level.bw_q_dl))
    {
        level.bw_q_dl = zm_round_spawning::function_5f35aa2e209190da(level.bw_q_sr, level.bw_q_sinfo);
    }
    if (!isdefined(level.bw_q_dl) || level.bw_q_spawn_mult == 1)
    {
        return level.bw_q_dl;
    }
    return max(0.05, level.bw_q_dl * level.bw_q_spawn_mult);
}

// Pack-a-Punch price hook (same contract as zm_cursed_reimagined pap_price: item -> cost)
bw_q_pap_cost(item)
{
    level.bw_q_pi = item;
    level.bw_q_pc = undefined;
    if (isdefined(level.bw_q_pap_prev))
    {
        level.bw_q_pc = [[ level.bw_q_pap_prev ]](level.bw_q_pi);
    }
    else if (isdefined(level.bw_q_pi) && isdefined(level.bw_q_pi.cost))
    {
        level.bw_q_pc = level.bw_q_pi.cost;
    }
    if (!isdefined(level.bw_q_pc))
    {
        return level.bw_qz;
    }
    if (level.bw_q_pr == 1)
    {
        return int(level.bw_q_pc / 2);
    }
    if (level.bw_q_pr == 2)
    {
        return int(level.bw_q_pc * 2);
    }
    return level.bw_q_pc;
}

// ---------------------------------------------------------------- Mystery Box price (self = player)
bw_q_on_sub(params)
{
    if (!isplayer(self) || !isdefined(params) || !isdefined(params.amount) || !isdefined(params.currencytype))
    {
        return;
    }
    if (params.currencytype != #"essence" || params.amount < 1 || isdefined(self.bw_q_box_busy))
    {
        return;
    }
    self.bw_q_sub_amt = params.amount;
    self.bw_q_sub_at = gettime();
    if (isdefined(self.bw_q_box_at) && !isdefined(self.bw_q_box_done) && gettime() - self.bw_q_box_at <= 1500)
    {
        self bw_q_box_adjust(self.bw_q_sub_amt);
    }
}

bw_q_on_box(params)
{
    if (!isplayer(self) || getdvarint("bw_p2_prices", level.bw_qz) < 1 || !level.bw_q_on)
    {
        return;
    }
    self.bw_q_box_at = gettime();
    self.bw_q_box_done = undefined;
    if (isdefined(self.bw_q_sub_at) && gettime() - self.bw_q_sub_at <= 1500 && isdefined(self.bw_q_sub_amt))
    {
        self bw_q_box_adjust(self.bw_q_sub_amt);
    }
}

bw_q_box_adjust(amt)
{
    self.bw_q_box_done = 1;
    self.bw_q_ba = amt;
    self.bw_q_sub_at = undefined;
    self.bw_q_bp = getdvarint("bw_p2_prices", level.bw_qz);
    if (!isdefined(self.bw_q_ba) || self.bw_q_ba < 2)
    {
        return;
    }
    level.bw_q_box_n = level.bw_q_box_n + 1;
    if (self.bw_q_bp == 1)
    {
        self.bw_q_back = int(self.bw_q_ba / 2);
        self.bw_q_box_busy = 1;
        self currency::add_currency_amount(#"essence", self.bw_q_back, #"bw_pm_bonus");
        self.bw_q_box_busy = undefined;
        self iprintln("HALF PRICE BOX: " + self.bw_q_back + " back");
        bw_q_dbg("box " + self.bw_q_ba + " -> half");
    }
    else if (self.bw_q_bp == 2)
    {
        self.bw_q_have = self currency::get_currency_amount(#"essence");
        self.bw_q_take = self.bw_q_ba;
        if (isdefined(self.bw_q_have) && self.bw_q_take > self.bw_q_have)
        {
            self.bw_q_take = self.bw_q_have;
        }
        if (self.bw_q_take >= 1)
        {
            self.bw_q_box_busy = 1;
            self currency::sub_currency_amount(#"essence", self.bw_q_take);
            self.bw_q_box_busy = undefined;
        }
        self.bw_q_sub_at = undefined;
        self iprintln("DOUBLE PRICE BOX: " + self.bw_q_take + " more");
        bw_q_dbg("box " + self.bw_q_ba + " -> double");
    }
}

// ---------------------------------------------------------------- power-up grabs
bw_q_on_powerup(params)
{
    if (!isdefined(params) || !isdefined(params.powerup) || !level.bw_q_on)
    {
        return;
    }
    level.bw_q_pn = params.powerup.str_powerup;
    if (!isdefined(level.bw_q_pn))
    {
        return;
    }
    if (level.bw_q_pn === "nuke" && getdvarint("bw_p2_nuke", level.bw_qz) >= 1)
    {
        level.bw_q_nk = level.bw_q_alive;
        level thread bw_q_nuke_pay();
    }
    if ((level.bw_q_pn === "full_ammo" || level.bw_q_pn === "max_ammo") && getdvarint("bw_p2_maxclip", level.bw_qz) >= 1)
    {
        level thread bw_q_fill_clips();
    }
}

// NUKE: 100 a zombie alive at the grab, the stock 400 included (so nothing extra up to 4 zombies)
bw_q_nuke_pay()
{
    level.bw_q_nkn = level.bw_q_nk;
    wait 0.1;
    level.bw_q_extra = level.bw_q_nkn * 100 - 400;
    if (level.bw_q_extra < 100 || !isdefined(level.players))
    {
        return;
    }
    for (level.bw_q_ni = level.bw_qz; level.bw_q_ni < level.players.size; level.bw_q_ni++)
    {
        level.bw_q_np = level.players[level.bw_q_ni];
        if (isdefined(level.bw_q_np) && isplayer(level.bw_q_np))
        {
            level.bw_q_np currency::add_currency_amount(#"essence", level.bw_q_extra, #"bw_pm_bonus");
        }
    }
    level.bw_q_nuke_paid = level.bw_q_nuke_paid + 1;
    bw_q_say("NUKE PAYS MORE: +" + level.bw_q_extra + " (" + level.bw_q_nkn + " zombies)");
    bw_q_dbg("nuke paid " + level.bw_q_extra);
}

// MAX AMMO: the stock refill runs first, then every held gun's magazine is filled
bw_q_fill_clips()
{
    wait 0.2;
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_q_ci = level.bw_qz; level.bw_q_ci < level.players.size; level.bw_q_ci++)
    {
        level.bw_q_cp = level.players[level.bw_q_ci];
        if (!isdefined(level.bw_q_cp) || !isalive(level.bw_q_cp))
        {
            continue;
        }
        level.bw_q_cp.bw_q_wl = level.bw_q_cp getweaponslistprimaries();
        if (!isdefined(level.bw_q_cp.bw_q_wl))
        {
            continue;
        }
        for (level.bw_q_cj = level.bw_qz; level.bw_q_cj < level.bw_q_cp.bw_q_wl.size; level.bw_q_cj++)
        {
            level.bw_q_cw = level.bw_q_cp.bw_q_wl[level.bw_q_cj];
            if (!isdefined(level.bw_q_cw))
            {
                continue;
            }
            level.bw_q_cs = weaponclipsize(level.bw_q_cw);
            if (isdefined(level.bw_q_cs) && level.bw_q_cs >= 1)
            {
                level.bw_q_cp setweaponammoclip(level.bw_q_cw, level.bw_q_cs);
            }
        }
    }
    level.bw_q_clips = level.bw_q_clips + 1;
    bw_q_dbg("max ammo: clips filled (" + level.bw_q_clips + ")");
}

// ---------------------------------------------------------------- POWER-UPS BY GAME
bw_q_resolve_set()
{
    level.bw_q_set = level.bw_q_set_raw;
    if (level.bw_q_set == 9)
    {
        level.bw_q_set = randomintrange(1, 5);
    }
    if (level.bw_q_set < 1 || level.bw_q_set > 4)
    {
        level.bw_q_set = level.bw_qz;
    }
    level.bw_q_want = [];
    if (level.bw_q_set >= 1)
    {
        level.bw_q_want[level.bw_q_want.size] = "full_ammo";
        level.bw_q_want[level.bw_q_want.size] = "insta_kill";
        level.bw_q_want[level.bw_q_want.size] = "double_points";
        level.bw_q_want[level.bw_q_want.size] = "nuke";
        level.bw_q_want[level.bw_q_want.size] = "carpenter";
    }
    if (level.bw_q_set >= 2)
    {
        level.bw_q_want[level.bw_q_want.size] = "fire_sale";
    }
    if (level.bw_q_set == 2 || level.bw_q_set == 4)
    {
        level.bw_q_want[level.bw_q_want.size] = "death_machine";
        level.bw_q_want[level.bw_q_want.size] = "minigun";
    }
    if (level.bw_q_set >= 3)
    {
        level.bw_q_want[level.bw_q_want.size] = "free_perk";
    }
    // keep the names this map registered (the same check as zm_blackwing_rules / Forge Tools' powerup list)
    level.bw_q_allowed = [];
    level.bw_q_root = undefined;
    if (utility::issharedfuncdefined(#"powerups", #"hash_a25fdc7ee24539fb"))
    {
        level.bw_q_root = utility::callsharedfunc(#"powerups", #"hash_a25fdc7ee24539fb");
    }
    for (level.bw_q_wi = level.bw_qz; level.bw_q_wi < level.bw_q_want.size; level.bw_q_wi++)
    {
        if (!isdefined(level.bw_q_root) || !isdefined(level.bw_q_root.powerups) || isdefined(level.bw_q_root.powerups[level.bw_q_want[level.bw_q_wi]]))
        {
            level.bw_q_allowed[level.bw_q_allowed.size] = level.bw_q_want[level.bw_q_wi];
        }
    }
    bw_q_dbg("power-up set " + level.bw_q_set_raw + " -> " + level.bw_q_set + ": " + level.bw_q_allowed.size + " allowed");
}

bw_q_drop_watch()
{
    for (;;)
    {
        level waittill(#"powerup_dropped", e_pu);
        level.bw_q_dp = e_pu;
        if (!isdefined(level.bw_q_dp) || level.bw_q_set < 1 || level.bw_q_allowed.size < 1)
        {
            continue;
        }
        level bw_q_check_drop();
    }
}

bw_q_check_drop()
{
    level.bw_q_dn = level.bw_q_dp.str_powerup;
    if (!isdefined(level.bw_q_dn))
    {
        return;
    }
    for (level.bw_q_ai = level.bw_qz; level.bw_q_ai < level.bw_q_allowed.size; level.bw_q_ai++)
    {
        if (level.bw_q_dn === level.bw_q_allowed[level.bw_q_ai])
        {
            return;
        }
    }
    level.bw_q_dpos = level.bw_q_dp.origin;
    level.bw_q_dp delete();
    level.bw_q_swapped = level.bw_q_swapped + 1;
    level.bw_q_new = level.bw_q_allowed[randomint(level.bw_q_allowed.size)];
    level thread powerups::powerup_drop(level.bw_q_new, level.bw_q_dpos);
    bw_q_dbg("power-up swapped (" + level.bw_q_swapped + "): -> " + level.bw_q_new);
}
