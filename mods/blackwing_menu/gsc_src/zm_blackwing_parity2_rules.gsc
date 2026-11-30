#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\mp\zm\zm_utility;
#using scripts\mp\currency;

// Blackwing Station: Outbreak - BO3 rows CURSED ALTAR, CARRY-FORWARD RULES, TESTER: TARGET on BO7 (PARITY 2 helper, 11-29).
// Our own code, rebuilt from outbreak_altar.gsc / outbreak_carry_forward.gsc / the BO3 TESTER rows. Rows:
//   bw_p2_altar    1 = CURSED ALTAR: the CURSED HOLOCRONS picks (dvars outbreak_relic_<id>, read live by
//                  zm_blackwing_parity_holocrons.gsc) may change in the match during rounds 1-2 (pause > Settings or the
//                  Relics page); from round 3 they are sealed (a change is put back). +15% Essence per active holocron.
//   bw_p2_carry    1 = CARRY-FORWARD RULES: level.carry_forward_on = 1 and each player is told what carries over
//                  (augments, research, rank, pass, Settings picks) and what resets (guns, points, armor, PaP)
//   bw_p2_ttarget  TESTER: TARGET  0 ME (the host) | 1 EVERYONE: who the TESTER buttons below act on
//   bw_p2_tpoints  one-shot: 1 +1,000 | 2 +10,000 | 3 +100,000 | 4 +900,000 Essence (BO3 TESTER: POINTS)
//   bw_p2_tammo    one-shot: 1 = refill every gun (magazine + reserve) now
// Kronos rules: no literal 0 (level.bw_rz2 = int("0")), state on level / entity fields, no cross-file calls.
// Debug: bw_p2r_gsc = "loaded", bw_p2r_dbg = last step.

autoexec bw_r2_init()
{
    level thread bw_r2_main();
}

bw_r2_main()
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
    level.bw_rz2 = int("0");
    level.bw_r2_round = level.bw_rz2;
    level.bw_r2_sealed = level.bw_rz2;
    level.bw_r2_seal = [];
    level.bw_r2_active = level.bw_rz2;
    level.bw_r2_ids = [];
    level.bw_r2_ids[level.bw_r2_ids.size] = "power_cell";
    level.bw_r2_ids[level.bw_r2_ids.size] = "ash";
    level.bw_r2_ids[level.bw_r2_ids.size] = "fracture";
    level.bw_r2_ids[level.bw_r2_ids.size] = "detonator";
    level.bw_r2_ids[level.bw_r2_ids.size] = "order66";
    level.bw_r2_ids[level.bw_r2_ids.size] = "decree";
    level.bw_r2_ids[level.bw_r2_ids.size] = "dragon_wings";
    level.bw_r2_ids[level.bw_r2_ids.size] = "bolt";
    level.bw_r2_ids[level.bw_r2_ids.size] = "embargo";
    level.bw_r2_ids[level.bw_r2_ids.size] = "jawa_tax";
    level.bw_r2_ids[level.bw_r2_ids.size] = "blockade";
    level.bw_r2_ids[level.bw_r2_ids.size] = "ysalamiri";
    level.bw_r2_ids[level.bw_r2_ids.size] = "bantha";
    level.bw_r2_ids[level.bw_r2_ids.size] = "hutt_debt";
    level.bw_r2_ids[level.bw_r2_ids.size] = "hoth";
    level.bw_r2_ids[level.bw_r2_ids.size] = "tusken";
    level.bw_r2_ids[level.bw_r2_ids.size] = "sith_wound";
    level.bw_r2_ids[level.bw_r2_ids.size] = "executor";
    level.bw_r2_ids[level.bw_r2_ids.size] = "mouse_droid";
    level.bw_r2_ids[level.bw_r2_ids.size] = "darksaber";
    level.bw_r2_ids[level.bw_r2_ids.size] = "starkiller";
    level.bw_r2_ids[level.bw_r2_ids.size] = "ewok_snare";
    level.bw_r2_ids[level.bw_r2_ids.size] = "dagobah";
    level.bw_r2_ids[level.bw_r2_ids.size] = "malachor";
    level.bw_r2_ids[level.bw_r2_ids.size] = "rancor";
    level.bw_r2_ids[level.bw_r2_ids.size] = "exogorth";
    level.bw_r2_ids[level.bw_r2_ids.size] = "sith_eternal";
    level.bw_r2_ids[level.bw_r2_ids.size] = "probe_droid";
    level.bw_r2_ids[level.bw_r2_ids.size] = "carbonite";
    level.bw_r2_ids[level.bw_r2_ids.size] = "vader_grip";
    level.bw_r2_ids[level.bw_r2_ids.size] = "spoiled_cider";
    level.bw_r2_ids[level.bw_r2_ids.size] = "wishbone";
    level.bw_r2_ids[level.bw_r2_ids.size] = "empty_cornucopia";
    level.bw_r2_ids[level.bw_r2_ids.size] = "burnt_pie";
    level.bw_r2_ids[level.bw_r2_ids.size] = "hungry_crows";
    level.bw_r2_ids[level.bw_r2_ids.size] = "frostbite";
    level.bw_r2_ids[level.bw_r2_ids.size] = "full_belly";
    level.bw_r2_ids[level.bw_r2_ids.size] = "uninvited_guests";
    level.bw_r2_ids[level.bw_r2_ids.size] = "fallow_field";
    setdvar("bw_p2r_gsc", "loaded");
    setdvar("bw_p2r_dbg", "main");
    level callback::add("currency_add", &bw_r2_on_currency);
    level callback::add(#"player_spawned", &bw_r2_spawned);
    level thread bw_r2_loop();
    setdvar("bw_p2r_dbg", "hooked " + level.bw_r2_ids.size + " holocrons");
}

bw_r2_on()
{
    return getdvarint("bw_enabled", 1) >= 1;
}

bw_r2_targets()
{
    level.bw_r2_tl = [];
    if (!isdefined(level.players))
    {
        return level.bw_r2_tl;
    }
    level.bw_r2_all = getdvarint("bw_p2_ttarget", level.bw_rz2) >= 1;
    for (level.bw_r2_ti = level.bw_rz2; level.bw_r2_ti < level.players.size; level.bw_r2_ti++)
    {
        if (isdefined(level.players[level.bw_r2_ti]) && isplayer(level.players[level.bw_r2_ti]))
        {
            level.bw_r2_tl[level.bw_r2_tl.size] = level.players[level.bw_r2_ti];
            if (!level.bw_r2_all)
            {
                break;
            }
        }
    }
    return level.bw_r2_tl;
}

bw_r2_loop()
{
    for (;;)
    {
        wait 0.5;
        if (!bw_r2_on())
        {
            continue;
        }
        level.bw_r2_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_r2_rn) && level.bw_r2_rn != level.bw_r2_round)
        {
            level.bw_r2_round = level.bw_r2_rn;
            level bw_r2_round_start();
        }
        level bw_r2_altar_tick();
        // TESTER buttons
        level.bw_r2_tp = getdvarint("bw_p2_tpoints", level.bw_rz2);
        if (level.bw_r2_tp >= 1)
        {
            setdvar("bw_p2_tpoints", "0");
            level.bw_r2_amt = 1000;
            if (level.bw_r2_tp == 2)
            {
                level.bw_r2_amt = 10000;
            }
            if (level.bw_r2_tp == 3)
            {
                level.bw_r2_amt = 100000;
            }
            if (level.bw_r2_tp >= 4)
            {
                level.bw_r2_amt = 900000;
            }
            level.bw_r2_tg = bw_r2_targets();
            for (level.bw_r2_gi = level.bw_rz2; level.bw_r2_gi < level.bw_r2_tg.size; level.bw_r2_gi++)
            {
                level.bw_r2_tg[level.bw_r2_gi] currency::add_currency_amount(#"essence", level.bw_r2_amt, #"bw_pm_bonus");
                level.bw_r2_tg[level.bw_r2_gi] iprintln("TESTER: +" + level.bw_r2_amt + " Essence");
            }
            setdvar("bw_p2r_dbg", "tester points " + level.bw_r2_amt + " x" + level.bw_r2_tg.size);
        }
        if (getdvarint("bw_p2_tammo", level.bw_rz2) >= 1)
        {
            setdvar("bw_p2_tammo", "0");
            level.bw_r2_tg = bw_r2_targets();
            for (level.bw_r2_gi = level.bw_rz2; level.bw_r2_gi < level.bw_r2_tg.size; level.bw_r2_gi++)
            {
                level.bw_r2_gp = level.bw_r2_tg[level.bw_r2_gi];
                level.bw_r2_gp.bw_r2_wl = level.bw_r2_gp getweaponslistprimaries();
                if (!isdefined(level.bw_r2_gp.bw_r2_wl))
                {
                    continue;
                }
                for (level.bw_r2_gj = level.bw_rz2; level.bw_r2_gj < level.bw_r2_gp.bw_r2_wl.size; level.bw_r2_gj++)
                {
                    level.bw_r2_gw = level.bw_r2_gp.bw_r2_wl[level.bw_r2_gj];
                    level.bw_r2_gp givemaxammo(level.bw_r2_gw);
                    level.bw_r2_cs = weaponclipsize(level.bw_r2_gw);
                    if (isdefined(level.bw_r2_cs) && level.bw_r2_cs >= 1)
                    {
                        level.bw_r2_gp setweaponammoclip(level.bw_r2_gw, level.bw_r2_cs);
                    }
                }
                level.bw_r2_gp iprintln("TESTER: guns refilled");
            }
            setdvar("bw_p2r_dbg", "tester ammo x" + level.bw_r2_tg.size);
        }
    }
}

bw_r2_round_start()
{
    if (getdvarint("bw_p2_altar", level.bw_rz2) < 1)
    {
        level.bw_r2_sealed = level.bw_rz2;
        return;
    }
    if (level.bw_r2_round <= 2)
    {
        level.bw_r2_sealed = level.bw_rz2;
        if (level.bw_r2_round == 1 && isdefined(level.players))
        {
            for (level.bw_r2_pi = level.bw_rz2; level.bw_r2_pi < level.players.size; level.bw_r2_pi++)
            {
                if (isdefined(level.players[level.bw_r2_pi]))
                {
                    level.players[level.bw_r2_pi] iprintlnbold("^1CURSED ALTAR: ^7pick or drop holocrons (pause > Settings) until round 3; +15% Essence each");
                }
            }
        }
        return;
    }
    if (!level.bw_r2_sealed)
    {
        // round 3: the picks are sealed as they stand now
        level.bw_r2_sealed = 1;
        level.bw_r2_seal = [];
        for (level.bw_r2_si = level.bw_rz2; level.bw_r2_si < level.bw_r2_ids.size; level.bw_r2_si++)
        {
            level.bw_r2_seal[level.bw_r2_si] = getdvarint("outbreak_relic_" + level.bw_r2_ids[level.bw_r2_si], level.bw_rz2) >= 1;
        }
        level bw_r2_count();
        setdvar("bw_p2r_dbg", "altar sealed: " + level.bw_r2_active + " holocrons");
        for (level.bw_r2_pi = level.bw_rz2; level.bw_r2_pi < level.players.size; level.bw_r2_pi++)
        {
            if (isdefined(level.players[level.bw_r2_pi]))
            {
                level.players[level.bw_r2_pi] iprintlnbold("^1CURSED ALTAR SEALED: ^7" + level.bw_r2_active + " holocrons for the rest of the match");
            }
        }
    }
}

bw_r2_count()
{
    level.bw_r2_active = level.bw_rz2;
    for (level.bw_r2_ci = level.bw_rz2; level.bw_r2_ci < level.bw_r2_ids.size; level.bw_r2_ci++)
    {
        if (getdvarint("outbreak_relic_" + level.bw_r2_ids[level.bw_r2_ci], level.bw_rz2) >= 1)
        {
            level.bw_r2_active = level.bw_r2_active + 1;
        }
    }
}

bw_r2_altar_tick()
{
    if (getdvarint("bw_p2_altar", level.bw_rz2) < 1)
    {
        return;
    }
    if (!level.bw_r2_sealed)
    {
        level bw_r2_count();
        return;
    }
    level.bw_r2_fixed = level.bw_rz2;
    for (level.bw_r2_ai = level.bw_rz2; level.bw_r2_ai < level.bw_r2_ids.size; level.bw_r2_ai++)
    {
        level.bw_r2_now = getdvarint("outbreak_relic_" + level.bw_r2_ids[level.bw_r2_ai], level.bw_rz2) >= 1;
        if (level.bw_r2_now != level.bw_r2_seal[level.bw_r2_ai])
        {
            level.bw_r2_fixed = level.bw_r2_fixed + 1;
            if (level.bw_r2_seal[level.bw_r2_ai])
            {
                setdvar("outbreak_relic_" + level.bw_r2_ids[level.bw_r2_ai], "1");
            }
            else
            {
                setdvar("outbreak_relic_" + level.bw_r2_ids[level.bw_r2_ai], "0");
            }
        }
    }
    if (level.bw_r2_fixed >= 1 && isdefined(level.players))
    {
        for (level.bw_r2_pi = level.bw_rz2; level.bw_r2_pi < level.players.size; level.bw_r2_pi++)
        {
            if (isdefined(level.players[level.bw_r2_pi]))
            {
                level.players[level.bw_r2_pi] iprintln("CURSED ALTAR: the holocrons are sealed after round 2");
            }
        }
    }
}

// +15% Essence per active holocron while the altar is on (our own bonuses are skipped)
bw_r2_on_currency(params)
{
    if (!isplayer(self) || !isdefined(params) || !isdefined(params.amount) || !isdefined(params.currencytype))
    {
        return;
    }
    if (params.currencytype != #"essence" || params.amount < 1 || getdvarint("bw_p2_altar", level.bw_rz2) < 1 || level.bw_r2_active < 1)
    {
        return;
    }
    if (isdefined(params.reason) && (params.reason == #"bw_pm_bonus" || params.reason == #"bw_ph_bonus" || params.reason == #"bw_p2_altar"))
    {
        return;
    }
    self.bw_r2_extra = int(params.amount * 15 * level.bw_r2_active / 100);
    if (self.bw_r2_extra >= 1)
    {
        self currency::add_currency_amount(#"essence", self.bw_r2_extra, #"bw_pm_bonus");
    }
}

// CARRY-FORWARD RULES: told once a match at the first spawn
bw_r2_spawned(params)
{
    if (!isplayer(self) || isdefined(self.bw_r2_told) || getdvarint("bw_p2_carry", level.bw_rz2) < 1)
    {
        return;
    }
    self.bw_r2_told = 1;
    level.carry_forward_on = 1;
    self iprintlnbold("CARRY-FORWARD RULES: augments, research, rank, the pass and your Settings picks carry over");
    self iprintln("Guns, points, armor and Pack-a-Punch start fresh each match (SAVED MATCH > CONTINUE keeps them)");
}
