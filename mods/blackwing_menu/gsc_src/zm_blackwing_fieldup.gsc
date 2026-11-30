#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\values;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\common\status_effects\effect_slow;
#using scripts\mp\zm\zm_utility;

// Blackwing Station: Outbreak - FIELD UPGRADES (with a cooldown) and AMMO MODS for BO7 Kronos.
// Ported from BO3 companion_mod/zm_outbreak_menu/scripts/zm/outbreak_any_field.gsc (18 field upgrades, same numbers
// and cooldowns) and outbreak_any_ammo.gsc + docs/bo7_new_ammo_mods.md (10 ammo mods), simplified to BO7 functions
// that our other BO7 scripts already use (zm_blackwing_rules / perks / computers, custom_perks, phantom_menu).
// Dvars (the Lua menu sets / reads them):
//   bw_fu_pick   "0".."18"  field upgrade (1 ENERGY MINE .. 18 FROST BLAST), 0 = none
//   bw_fu_use    counter: each new value = the host fires the picked field upgrade (if its cooldown is ready)
//   bw_am_pick   "0".."10"  ammo mod for every real player's bullet hits on zombies, 0 = none
//   bw_fu_state  "<pick>|<NAME>|<seconds until ready, 0 = ready>" (host), about once a second, only when changed
//   bw_am_state  "<pick>|<NAME>"
//   bw_fu_key    "0" off | "1".."4" = +actionslot 1..4 (D-pad up/down/left/right) also fires it (default "2")
//   bw_fu_hook   "1" (default) = also fire ours when BO7's own field upgrade is used (unproven detection, see below)
//   bw_am_aug / bw_fu_aug   generic augment percents (chance,damage,cooldown,radius,heal / cooldown,power,duration,radius)
//   bw_am_fx  / bw_fu_fx    specific augment effects "<gsc_effect>:<value>,..." of the current pick
//                           (data/research/ammo_mods.json + field_upgrades.json); same name = summed,
//                           exec_threshold / exec_threshold_head = summed too, capped at 50 (11-29 PERK FIXES 3)
// Kronos rules: no literal 0 (level.bw_fz = int("0")), no false, every value on level / entity / struct fields (locals
// do not survive waits), constant vectors only (a vector built from a 0 literal is GetZero), no cross-file calls.

autoexec bw_fu_init()
{
    // FX are loaded while assets are available (blackwater_lake: "preload during autoexec"); bw_fu_main retries
    bw_fu_fx_load();
    level thread bw_fu_main();
}

bw_fu_fx_load()
{
    if (!isdefined(level.bw_fu_fx_boom))
    {
        level.bw_fu_fx_boom = loadfxasset("vfx_jup_ob_gameplay_zm_weapons_perk_pdh_explo_med");
    }
    if (!isdefined(level.bw_fu_fx_frost))
    {
        level.bw_fu_fx_frost = loadfxasset("vfx_t10_gameplay_zm_weapons_frost_blast_explo");
    }
    if (!isdefined(level.bw_fu_fx_ice))
    {
        level.bw_fu_fx_ice = loadfxasset("vfx_t10_gameplay_zm_weapons_fld_frost_blast_ice_slick");
    }
    if (!isdefined(level.bw_fu_fx_shock))
    {
        level.bw_fu_fx_shock = loadfxasset("vfx_jup_ob_gameplay_zm_tesla_shock_zmb");
    }
    if (!isdefined(level.bw_fu_fx_glow))
    {
        level.bw_fu_fx_glow = loadfxasset("vfx_t10_gameplay_zm_powerup_glow_green");
    }
    if (!isdefined(level.bw_fu_fx_shroud))
    {
        level.bw_fu_fx_shroud = loadfxasset("vfx_t10_gameplay_zm_ai_aether_shroud_quickmove");
    }
    if (!isdefined(level.bw_fu_fx_gas))
    {
        level.bw_fu_fx_gas = loadfxasset("vfx_t10_gameplay_zm_augment_gas_cloud_concealing");
    }
    if (!isdefined(level.bw_fu_fx_lighty))
    {
        level.bw_fu_fx_lighty = loadfxasset("vfx_t10_gameplay_zm_field_trap_light_yellow");
    }
    if (!isdefined(level.bw_fu_fx_lightg))
    {
        level.bw_fu_fx_lightg = loadfxasset("vfx_t10_gameplay_zm_field_trap_light_green");
    }
    if (!isdefined(level.bw_fu_fx_void))
    {
        level.bw_fu_fx_void = loadfxasset("vfx_jup_ob_gameplay_zm_rampage_inducer_despawn");
    }
    if (!isdefined(level.bw_fu_fx_spark))
    {
        level.bw_fu_fx_spark = loadfxasset("vfx_sat_zm_weapons_fireworks_burst_ch_yellow");
    }
    if (!isdefined(level.bw_fu_fx_cash))
    {
        level.bw_fu_fx_cash = loadfxasset("vfx_sat_zm_weapons_fireworks_ground");
    }
}

bw_fu_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1.5;
    if (!utility::iszm())
    {
        return;
    }
    // level vars set before level.gamemodebundle can be wiped at match start: everything is set here
    level.bw_fz = int("0");
    bw_fu_tables();
    bw_fu_fx_load();
    level.bw_fu_last_use = getdvar("bw_fu_use");
    if (!isdefined(level.bw_fu_last_use))
    {
        level.bw_fu_last_use = "";
    }
    level.bw_fu_pick = level.bw_fz;
    level.bw_am_pick = level.bw_fz;
    level.bw_am_bpick = level.bw_fz;
    level.bw_fu_pick_last = -1;
    level.bw_am_pick_last = -1;
    level.bw_fu_st_last = "-";
    level.bw_am_st_last = "-";
    level.bw_fu_tick = level.bw_fz;
    bw_fu_aug_init();
    bw_fu_aug_read();
    level.bw_fu_k = getdvar("bw_fu_key");
    if (!isdefined(level.bw_fu_k) || level.bw_fu_k == "")
    {
        setdvar("bw_fu_key", "2");
    }
    level.bw_fu_k = getdvar("bw_fu_hook");
    if (!isdefined(level.bw_fu_k) || level.bw_fu_k == "")
    {
        setdvar("bw_fu_hook", "1");
    }
    level zombie_utils::register_zombie_agent_damage_callback(&bw_am_on_damage);
    level callback::add(#"on_ai_killed", &bw_fu_on_killed);
    level callback::add(#"player_spawned", &bw_fu_player_spawned);
    setdvar("bw_fu_gsc", "loaded");
    level thread bw_fu_loop();
}

bw_fu_reg(idx, name, cd)
{
    level.bw_fu_nm[idx] = name;
    level.bw_fu_cdt[idx] = cd;
}

// 11-29 AUGMENTS MAKER (tools\perk_maker.pyw, data\perks\items_field.json / items_ammo.json): an item that works like
// field upgrade / ammo mod <beh> (its code is reused) with its own strength in percent of that one (100 = the same).
// Only items that differ from the original get a line, so the 18 + 10 originals behave exactly as before.
bw_fu_set(idx, beh, pw, du, ra)
{
    level.bw_fu_bh[idx] = beh;
    level.bw_fu_spw[idx] = pw;
    level.bw_fu_sdu[idx] = du;
    level.bw_fu_sra[idx] = ra;
}

bw_am_set(idx, beh, ch, dm, cd, rd, hl)
{
    level.bw_am_bh[idx] = beh;
    level.bw_am_sch[idx] = ch;
    level.bw_am_sdm[idx] = dm;
    level.bw_am_scd[idx] = cd;
    level.bw_am_srd[idx] = rd;
    level.bw_am_shl[idx] = hl;
}

bw_fu_tables()
{
    level.bw_fu_nm = [];
    level.bw_fu_cdt = [];
    level.bw_am_nm = [];
    level.bw_fu_bh = [];
    level.bw_fu_spw = [];
    level.bw_fu_sdu = [];
    level.bw_fu_sra = [];
    level.bw_am_bh = [];
    level.bw_am_sch = [];
    level.bw_am_sdm = [];
    level.bw_am_scd = [];
    level.bw_am_srd = [];
    level.bw_am_shl = [];
    // ===== BEGIN GENERATED by blackwing_bo7_prototype\tools\items_gen.py from data\perks\items_*.json (edit there or in Blackwing Augments Maker) =====
    level.bw_fu_count = 18;
    bw_fu_reg(int("0"), "NONE", 60);
    bw_fu_reg(1, "ENERGY MINE", 45);
    bw_fu_reg(2, "HEALING AURA", 60);
    bw_fu_reg(3, "FRENZIED GUARD", 75);
    bw_fu_reg(4, "AETHER SHROUD", 60);
    bw_fu_reg(5, "SHOCK PULSE", 60);
    bw_fu_reg(6, "LOCKDOWN FIELD", 75);
    bw_fu_reg(7, "SCARECROW", 90);
    bw_fu_reg(8, "SUN DISC", 90);
    bw_fu_reg(9, "WOLF HOWL", 100);
    bw_fu_reg(10, "VALKYRIE DRONE", 110);
    bw_fu_reg(11, "SPRING PAD", 90);
    bw_fu_reg(12, "BANK HEIST", 120);
    bw_fu_reg(13, "THORN PATCH", 75);
    bw_fu_reg(14, "TESLA STORM", 90);
    bw_fu_reg(15, "SMART MINE", 60);
    bw_fu_reg(16, "BRAWLER AURA", 90);
    bw_fu_reg(17, "DARK FLARE", 90);
    bw_fu_reg(18, "FROST BLAST", 75);
    level.bw_am_count = 10;
    level.bw_am_nm[int("0")] = "NONE";
    level.bw_am_nm[1] = "FINAL NAIL";
    level.bw_am_nm[2] = "ROCKFALL ROUNDS";
    level.bw_am_nm[3] = "RUNE BRAND";
    level.bw_am_nm[4] = "ROT ROUNDS";
    level.bw_am_nm[5] = "RIOT ROUNDS";
    level.bw_am_nm[6] = "OPENING HAND";
    level.bw_am_nm[7] = "LIGHT MEND";
    level.bw_am_nm[8] = "SHADOW RIFT";
    level.bw_am_nm[9] = "SHATTER CHARGE";
    level.bw_am_nm[10] = "BACTA ROUNDS";
    // ===== END GENERATED items_gen.py =====
}

// ---------------------------------------------------------------- AUGMENTS (the Lua sums the equipped ones)
//   bw_am_aug = "<chance>,<damage>,<cooldown>,<radius>,<heal>"  integer percents for the current ammo mod
//   bw_fu_aug = "<cooldown>,<power>,<duration>,<radius>"        integer percents for the current field upgrade
// Kept as level multipliers (1.0 = none): bw_am_mch / mdm / mcd / mrd / mhl and bw_fu_mc / mp / md / mr.
// Cooldown cuts are capped at 70%. Empty / missing dvar = no bonus.
//   bw_am_fx / bw_fu_fx = the specific effects, kept in level.bw_amx / level.bw_fux (name -> value), read with
//   bw_am_x(name) / bw_fu_x(name) (0 when not equipped).
bw_fu_aug_init()
{
    level.bw_am_aug_chance = level.bw_fz;
    level.bw_am_aug_dmg = level.bw_fz;
    level.bw_am_aug_cd = level.bw_fz;
    level.bw_am_aug_rad = level.bw_fz;
    level.bw_am_aug_heal = level.bw_fz;
    level.bw_fu_aug_cd = level.bw_fz;
    level.bw_fu_aug_pow = level.bw_fz;
    level.bw_fu_aug_dur = level.bw_fz;
    level.bw_fu_aug_rad = level.bw_fz;
    level.bw_am_aug_last = "";
    level.bw_fu_aug_last = "";
    level.bw_am_aug_shown = level.bw_fz;
    level.bw_fu_aug_shown = level.bw_fz;
    level.bw_amx = [];
    level.bw_fux = [];
    level.bw_amx_last = "";
    level.bw_fux_last = "";
    bw_fu_aug_mults();
}

bw_fu_aug_mults()
{
    level.bw_am_mch = 1.0 + level.bw_am_aug_chance / 100.0;
    level.bw_am_mdm = 1.0 + level.bw_am_aug_dmg / 100.0;
    level.bw_ag_c = level.bw_am_aug_cd;
    if (level.bw_ag_c > 70)
    {
        level.bw_ag_c = 70;
    }
    level.bw_am_mcd = 1.0 - level.bw_ag_c / 100.0;
    level.bw_am_mrd = 1.0 + level.bw_am_aug_rad / 100.0;
    level.bw_am_mhl = 1.0 + level.bw_am_aug_heal / 100.0;
    level.bw_ag_c = level.bw_fu_aug_cd;
    if (level.bw_ag_c > 70)
    {
        level.bw_ag_c = 70;
    }
    level.bw_fu_mc = 1.0 - level.bw_ag_c / 100.0;
    level.bw_fu_mp = 1.0 + level.bw_fu_aug_pow / 100.0;
    level.bw_fu_md = 1.0 + level.bw_fu_aug_dur / 100.0;
    level.bw_fu_mr = 1.0 + level.bw_fu_aug_rad / 100.0;
    // 11-29 AUGMENTS MAKER: the picked item's own strength (bw_fu_set / bw_am_set; none = 100%)
    if (isdefined(level.bw_fu_pick) && isdefined(level.bw_fu_spw) && isdefined(level.bw_fu_spw[level.bw_fu_pick]))
    {
        level.bw_fu_mp = level.bw_fu_mp * level.bw_fu_spw[level.bw_fu_pick] / 100.0;
        level.bw_fu_md = level.bw_fu_md * level.bw_fu_sdu[level.bw_fu_pick] / 100.0;
        level.bw_fu_mr = level.bw_fu_mr * level.bw_fu_sra[level.bw_fu_pick] / 100.0;
    }
    if (isdefined(level.bw_am_pick) && isdefined(level.bw_am_sch) && isdefined(level.bw_am_sch[level.bw_am_pick]))
    {
        level.bw_am_mch = level.bw_am_mch * level.bw_am_sch[level.bw_am_pick] / 100.0;
        level.bw_am_mdm = level.bw_am_mdm * level.bw_am_sdm[level.bw_am_pick] / 100.0;
        level.bw_am_mcd = level.bw_am_mcd * level.bw_am_scd[level.bw_am_pick] / 100.0;
        level.bw_am_mrd = level.bw_am_mrd * level.bw_am_srd[level.bw_am_pick] / 100.0;
        level.bw_am_mhl = level.bw_am_mhl * level.bw_am_shl[level.bw_am_pick] / 100.0;
    }
}

bw_fu_aug_split(raw)
{
    level.bw_ag_parts = undefined;
    if (isdefined(raw) && raw != "")
    {
        level.bw_ag_parts = strtok(raw, ",");
    }
    if (!isdefined(level.bw_ag_parts))
    {
        level.bw_ag_parts = [];
    }
}

// part i of the last split as a percent 0..500 (missing / bad = 0)
bw_fu_aug_part(i)
{
    level.bw_ag_i = i;
    if (level.bw_ag_i >= level.bw_ag_parts.size)
    {
        return level.bw_fz;
    }
    level.bw_ag_v = int(level.bw_ag_parts[level.bw_ag_i]);
    if (!isdefined(level.bw_ag_v) || level.bw_ag_v < 1)
    {
        return level.bw_fz;
    }
    if (level.bw_ag_v > 500)
    {
        level.bw_ag_v = 500;
    }
    return level.bw_ag_v;
}

bw_fu_aug_add(v, sign, word)
{
    level.bw_ag_av = v;
    if (level.bw_ag_av < 1)
    {
        return;
    }
    if (level.bw_ag_txt != "")
    {
        level.bw_ag_txt = level.bw_ag_txt + ", ";
    }
    level.bw_ag_txt = level.bw_ag_txt + sign + level.bw_ag_av + word;
}

// "<name>:<value>,..." -> level.bw_px (name -> value); same name summed, the two thresholds keep the largest
bw_fu_fxs_parse(raw)
{
    level.bw_px = [];
    level.bw_px_n = level.bw_fz;
    if (!isdefined(raw) || raw == "")
    {
        return;
    }
    level.bw_px_parts = strtok(raw, ",");
    if (!isdefined(level.bw_px_parts))
    {
        return;
    }
    for (level.bw_px_i = level.bw_fz; level.bw_px_i < level.bw_px_parts.size; level.bw_px_i++)
    {
        level.bw_px_kv = strtok(level.bw_px_parts[level.bw_px_i], ":");
        if (!isdefined(level.bw_px_kv) || level.bw_px_kv.size < 2)
        {
            continue;
        }
        level.bw_px_k = level.bw_px_kv[level.bw_fz];
        level.bw_px_v = float(level.bw_px_kv[1]);
        if (!isdefined(level.bw_px_k) || !isdefined(level.bw_px_v) || level.bw_px_k == "" || level.bw_px_k == "extra_minor_slot")
        {
            continue;
        }
        if (!isdefined(level.bw_px[level.bw_px_k]))
        {
            level.bw_px[level.bw_px_k] = level.bw_px_v;
            level.bw_px_n = level.bw_px_n + 1;
        }
        else if (level.bw_px_k == "exec_threshold" || level.bw_px_k == "exec_threshold_head")
        {
            // 11-29 PERK FIXES 3 (sweep: Coffin Lid 25 + Sharp Nail 18 read 25, the minor did nothing): the two
            // thresholds now add up, capped at 50% of max health (was: largest wins)
            level.bw_px[level.bw_px_k] = level.bw_px[level.bw_px_k] + level.bw_px_v;
            if (level.bw_px[level.bw_px_k] > 50)
            {
                level.bw_px[level.bw_px_k] = 50.0;
            }
        }
        else
        {
            level.bw_px[level.bw_px_k] = level.bw_px[level.bw_px_k] + level.bw_px_v;
        }
    }
}

// the value of a specific ammo mod / field upgrade augment effect (0 = not equipped)
bw_am_x(name)
{
    level.bw_xk = name;
    if (isdefined(level.bw_amx) && isdefined(level.bw_amx[level.bw_xk]))
    {
        return level.bw_amx[level.bw_xk];
    }
    return level.bw_fz;
}

bw_fu_x(name)
{
    level.bw_xk = name;
    if (isdefined(level.bw_fux) && isdefined(level.bw_fux[level.bw_xk]))
    {
        return level.bw_fux[level.bw_xk];
    }
    return level.bw_fz;
}

// about once a second (and at start): re-read the four dvars, say it once when the values change
bw_fu_aug_read()
{
    level.bw_ag_raw = getdvar("bw_am_aug");
    if (!isdefined(level.bw_ag_raw))
    {
        level.bw_ag_raw = "";
    }
    if (level.bw_ag_raw != level.bw_am_aug_last)
    {
        level.bw_am_aug_last = level.bw_ag_raw;
        bw_fu_aug_split(level.bw_ag_raw);
        level.bw_am_aug_chance = bw_fu_aug_part(level.bw_fz);
        level.bw_am_aug_dmg = bw_fu_aug_part(1);
        level.bw_am_aug_cd = bw_fu_aug_part(2);
        level.bw_am_aug_rad = bw_fu_aug_part(3);
        level.bw_am_aug_heal = bw_fu_aug_part(4);
        bw_fu_aug_mults();
        level.bw_ag_txt = "";
        bw_fu_aug_add(level.bw_am_aug_chance, "+", "% chance");
        bw_fu_aug_add(level.bw_am_aug_dmg, "+", "% damage");
        bw_fu_aug_add(level.bw_am_aug_cd, "-", "% cooldown");
        bw_fu_aug_add(level.bw_am_aug_rad, "+", "% radius");
        bw_fu_aug_add(level.bw_am_aug_heal, "+", "% heal");
        if (level.bw_ag_txt != "")
        {
            iprintlnbold("Ammo Mod Augments: " + level.bw_ag_txt);
            level.bw_am_aug_shown = 1;
        }
        else if (level.bw_am_aug_shown)
        {
            iprintlnbold("Ammo Mod Augments: none");
            level.bw_am_aug_shown = level.bw_fz;
        }
    }
    level.bw_ag_raw = getdvar("bw_fu_aug");
    if (!isdefined(level.bw_ag_raw))
    {
        level.bw_ag_raw = "";
    }
    if (level.bw_ag_raw != level.bw_fu_aug_last)
    {
        level.bw_fu_aug_last = level.bw_ag_raw;
        bw_fu_aug_split(level.bw_ag_raw);
        level.bw_fu_aug_cd = bw_fu_aug_part(level.bw_fz);
        level.bw_fu_aug_pow = bw_fu_aug_part(1);
        level.bw_fu_aug_dur = bw_fu_aug_part(2);
        level.bw_fu_aug_rad = bw_fu_aug_part(3);
        bw_fu_aug_mults();
        level.bw_ag_txt = "";
        bw_fu_aug_add(level.bw_fu_aug_cd, "-", "% cooldown");
        bw_fu_aug_add(level.bw_fu_aug_pow, "+", "% power");
        bw_fu_aug_add(level.bw_fu_aug_dur, "+", "% duration");
        bw_fu_aug_add(level.bw_fu_aug_rad, "+", "% radius");
        if (level.bw_ag_txt != "")
        {
            iprintlnbold("Field Upgrade Augments: " + level.bw_ag_txt);
            level.bw_fu_aug_shown = 1;
        }
        else if (level.bw_fu_aug_shown)
        {
            iprintlnbold("Field Upgrade Augments: none");
            level.bw_fu_aug_shown = level.bw_fz;
        }
        level.bw_fu_st_force = 1;
    }
    level.bw_ag_raw = getdvar("bw_am_fx");
    if (!isdefined(level.bw_ag_raw))
    {
        level.bw_ag_raw = "";
    }
    if (level.bw_ag_raw != level.bw_amx_last)
    {
        level.bw_amx_last = level.bw_ag_raw;
        bw_fu_fxs_parse(level.bw_ag_raw);
        level.bw_amx = level.bw_px;
        if (level.bw_px_n >= 1)
        {
            iprintlnbold("Ammo Mod augment effects: " + level.bw_px_n + " on");
        }
    }
    level.bw_ag_raw = getdvar("bw_fu_fx");
    if (!isdefined(level.bw_ag_raw))
    {
        level.bw_ag_raw = "";
    }
    if (level.bw_ag_raw != level.bw_fux_last)
    {
        level.bw_fux_last = level.bw_ag_raw;
        bw_fu_fxs_parse(level.bw_ag_raw);
        level.bw_fux = level.bw_px;
        if (level.bw_px_n >= 1)
        {
            iprintlnbold("Field Upgrade augment effects: " + level.bw_px_n + " on");
        }
    }
}

// ---------------------------------------------------------------- the 0.1 s dvar loop (level)
bw_fu_loop()
{
    for (;;)
    {
        wait 0.1;
        level.bw_fu_tick = level.bw_fu_tick + 1;
        if ((level.bw_fu_tick % 10) < 1)
        {
            bw_fu_start_players();
            bw_fu_guard_release();
            bw_fu_aug_read();
        }
        level.bw_fu_host = bw_fu_get_host();

        // field upgrade pick
        level.bw_fu_pv = getdvarint("bw_fu_pick", level.bw_fz);
        if (!isdefined(level.bw_fu_pv) || level.bw_fu_pv < 1 || level.bw_fu_pv > level.bw_fu_count)
        {
            level.bw_fu_pv = level.bw_fz;
        }
        level.bw_fu_pick = level.bw_fu_pv;
        if (level.bw_fu_pick != level.bw_fu_pick_last)
        {
            level.bw_fu_first = level.bw_fu_pick_last <= -1;
            level.bw_fu_pick_last = level.bw_fu_pick;
            bw_fu_aug_mults();
            if (level.bw_fu_pick >= 1)
            {
                iprintlnbold("Field Upgrade: ^3" + level.bw_fu_nm[level.bw_fu_pick] + "^7 (" + int(level.bw_fu_cdt[level.bw_fu_pick] * level.bw_fu_mc) + " s cooldown)");
            }
            else if (!level.bw_fu_first)
            {
                iprintlnbold("Field Upgrade: none");
            }
            level.bw_fu_st_force = 1;
        }

        // ammo mod pick
        level.bw_am_pv = getdvarint("bw_am_pick", level.bw_fz);
        if (!isdefined(level.bw_am_pv) || level.bw_am_pv < 1 || level.bw_am_pv > level.bw_am_count)
        {
            level.bw_am_pv = level.bw_fz;
        }
        level.bw_am_pick = level.bw_am_pv;
        // 11-29 AUGMENTS MAKER: the ammo mod whose code runs (an item made with the tool reuses one of the 10)
        level.bw_am_bpick = level.bw_am_pick;
        if (isdefined(level.bw_am_bh[level.bw_am_pick]))
        {
            level.bw_am_bpick = level.bw_am_bh[level.bw_am_pick];
        }
        if (level.bw_am_pick != level.bw_am_pick_last)
        {
            level.bw_am_first = level.bw_am_pick_last <= -1;
            level.bw_am_pick_last = level.bw_am_pick;
            bw_fu_aug_mults();
            if (level.bw_am_pick >= 1)
            {
                iprintlnbold("Ammo Mod: ^3" + level.bw_am_nm[level.bw_am_pick]);
            }
            else if (!level.bw_am_first)
            {
                iprintlnbold("Ammo Mod: none");
            }
            level.bw_am_st = "" + level.bw_am_pick + "|" + level.bw_am_nm[level.bw_am_pick];
            if (level.bw_am_st != level.bw_am_st_last)
            {
                level.bw_am_st_last = level.bw_am_st;
                setdvar("bw_am_state", level.bw_am_st);
            }
        }

        // the use counter (Lua bumps it): the host fires
        level.bw_fu_use_now = getdvar("bw_fu_use");
        if (isdefined(level.bw_fu_use_now) && level.bw_fu_use_now != "" && level.bw_fu_use_now != level.bw_fu_last_use)
        {
            level.bw_fu_last_use = level.bw_fu_use_now;
            if (isdefined(level.bw_fu_host))
            {
                level.bw_fu_host bw_fu_try(1);
            }
        }

        if ((level.bw_fu_tick % 10) < 1 || isdefined(level.bw_fu_st_force))
        {
            level.bw_fu_st_force = undefined;
            bw_fu_write_state();
        }
    }
}

bw_fu_write_state()
{
    level.bw_fs_secs = level.bw_fz;
    if (isdefined(level.bw_fu_host) && isdefined(level.bw_fu_host.bw_fu_ready_at))
    {
        level.bw_fs_left = level.bw_fu_host.bw_fu_ready_at - gettime();
        if (level.bw_fs_left >= 1)
        {
            level.bw_fs_secs = int((level.bw_fs_left + 999) / 1000);
        }
    }
    level.bw_fs_txt = "" + level.bw_fu_pick + "|" + level.bw_fu_nm[level.bw_fu_pick] + "|" + level.bw_fs_secs;
    if (level.bw_fs_txt != level.bw_fu_st_last)
    {
        level.bw_fu_st_last = level.bw_fs_txt;
        setdvar("bw_fu_state", level.bw_fs_txt);
    }
}

// first real (non-bot) player, the host one when there is one
bw_fu_get_host()
{
    level.bw_gh_best = undefined;
    if (!isdefined(level.players))
    {
        return undefined;
    }
    for (level.bw_gh_i = level.bw_fz; level.bw_gh_i < level.players.size; level.bw_gh_i++)
    {
        level.bw_gh_p = level.players[level.bw_gh_i];
        if (!isdefined(level.bw_gh_p) || !isplayer(level.bw_gh_p) || isbot(level.bw_gh_p) || isdefined(level.bw_gh_p.bw_is_bot))
        {
            continue;
        }
        if (level.bw_gh_p ishost())
        {
            return level.bw_gh_p;
        }
        if (!isdefined(level.bw_gh_best))
        {
            level.bw_gh_best = level.bw_gh_p;
        }
    }
    return level.bw_gh_best;
}

// ---------------------------------------------------------------- players (key + BO7 field upgrade hook)
bw_fu_start_players()
{
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_sp_i = level.bw_fz; level.bw_sp_i < level.players.size; level.bw_sp_i++)
    {
        level.bw_sp_p = level.players[level.bw_sp_i];
        if (isdefined(level.bw_sp_p) && isplayer(level.bw_sp_p) && !isbot(level.bw_sp_p) && !isdefined(level.bw_sp_p.bw_is_bot)
            && !isdefined(level.bw_sp_p.bw_fu_started))
        {
            level.bw_sp_p.bw_fu_started = 1;
            level.bw_sp_p thread bw_fu_player_start();
        }
    }
}

bw_fu_player_spawned(params)
{
    if (!isdefined(level.bw_fz) || !isplayer(self) || isbot(self) || isdefined(self.bw_is_bot) || isdefined(self.bw_fu_started))
    {
        return;
    }
    self.bw_fu_started = 1;
    self thread bw_fu_player_start();
}

bw_fu_player_start()
{
    self endon(#"disconnect");
    if (!isdefined(self.bw_fu_ready_at))
    {
        self.bw_fu_ready_at = level.bw_fz;
    }
    self.bw_fu_msg_at = level.bw_fz;
    // button EVENTS (phantom_menu: ...buttonpressed() polling returned 0 in BO7 tests); BO7 still gets its own press
    self notifyonplayercommand("bw_fu_as1", "+actionslot 1");
    self notifyonplayercommand("bw_fu_as2", "+actionslot 2");
    self notifyonplayercommand("bw_fu_as3", "+actionslot 3");
    self notifyonplayercommand("bw_fu_as4", "+actionslot 4");
    self thread bw_fu_wait_as1();
    self thread bw_fu_wait_as2();
    self thread bw_fu_wait_as3();
    self thread bw_fu_wait_as4();
    self thread bw_fu_wait_wf();
    self thread bw_fu_wait_gf();
    self.bw_fu_sic_last = self.superincreasecost;
    self.bw_fu_pt = level.bw_fz;
    for (;;)
    {
        wait 0.1;
        self.bw_fu_pt = self.bw_fu_pt + 1;
        // BO7 field upgrade hook 2: field_upgrades on_field_upgrade_used() raises player.superincreasecost by the
        // gametype's step (zm_cursed_reimagined notes); a rise = a use. Mode-dependent, may never fire.
        if (getdvarint("bw_fu_hook", 1) >= 1 && isdefined(self.superincreasecost))
        {
            if (isdefined(self.bw_fu_sic_last) && self.superincreasecost > self.bw_fu_sic_last)
            {
                self bw_fu_try(3);
            }
        }
        self.bw_fu_sic_last = self.superincreasecost;
        // ROT ROUNDS Rotten Core: a rotting zombie within 120 = part of every hit you take comes back
        if ((self.bw_fu_pt % 3) < 1 && level.bw_am_bpick == 4)
        {
            self.bw_rg_v = bw_am_x("rot_guard");
            if (self.bw_rg_v > level.bw_fz)
            {
                self.bw_rg_now = gettime();
                self.bw_rg_on = level.bw_fz;
                self bw_fu_enemies(self.origin, 120);
                self.bw_rg_list = self.bw_fe_list;
                for (self.bw_rg_i = level.bw_fz; self.bw_rg_i < self.bw_rg_list.size; self.bw_rg_i++)
                {
                    self.bw_rg_z = self.bw_rg_list[self.bw_rg_i];
                    if (isdefined(self.bw_rg_z) && isdefined(self.bw_rg_z.bw_am_rot) && self.bw_rg_z.bw_am_rot > self.bw_rg_now)
                    {
                        self.bw_rg_on = 1;
                    }
                }
                if (self.bw_rg_on)
                {
                    self bw_fu_gb_add("rot", self.bw_rg_v / 100.0, 400);
                }
            }
        }
    }
}

// one function per slot: locals do not survive a wait (phantom_menu pattern)
bw_fu_wait_as1()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill("bw_fu_as1");
        self.bw_fu_kv = getdvar("bw_fu_key");
        if (isdefined(self.bw_fu_kv) && self.bw_fu_kv == "1")
        {
            self bw_fu_try(2);
        }
    }
}

bw_fu_wait_as2()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill("bw_fu_as2");
        self.bw_fu_kv = getdvar("bw_fu_key");
        if (isdefined(self.bw_fu_kv) && self.bw_fu_kv == "2")
        {
            self bw_fu_try(2);
        }
    }
}

bw_fu_wait_as3()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill("bw_fu_as3");
        self.bw_fu_kv = getdvar("bw_fu_key");
        if (isdefined(self.bw_fu_kv) && self.bw_fu_kv == "3")
        {
            self bw_fu_try(2);
        }
    }
}

bw_fu_wait_as4()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill("bw_fu_as4");
        self.bw_fu_kv = getdvar("bw_fu_key");
        if (isdefined(self.bw_fu_kv) && self.bw_fu_kv == "4")
        {
            self bw_fu_try(2);
        }
    }
}

// BO7 field upgrade hook 1: a fired / thrown weapon whose base name is a key of level.field_upgrade_bundles
// (the table custom_perks / forge_tool read "super_aether_shroud" from). Unproven that supers send these notifies.
bw_fu_wait_wf()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill(#"weapon_fired", weapon);
        self.bw_fu_wfw = weapon;
        self bw_fu_check_super(self.bw_fu_wfw);
    }
}

bw_fu_wait_gf()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill(#"grenade_fire", grenade, weapon);
        self.bw_fu_gfw = weapon;
        self bw_fu_check_super(self.bw_fu_gfw);
    }
}

bw_fu_check_super(w)
{
    self.bw_cs_w = w;
    if (getdvarint("bw_fu_hook", 1) < 1 || !isdefined(self.bw_cs_w) || !isdefined(level.field_upgrade_bundles))
    {
        return;
    }
    self.bw_cs_b = self.bw_cs_w.basename;
    if (isdefined(self.bw_cs_b) && isdefined(level.field_upgrade_bundles[self.bw_cs_b]))
    {
        self bw_fu_try(3);
    }
}

// self = player; src 1 = menu (bw_fu_use), 2 = key, 3 = BO7 field upgrade hook
bw_fu_try(src)
{
    self.bw_ft_src = src;
    if (!isdefined(level.bw_fz) || !isdefined(level.bw_fu_pick))
    {
        return;
    }
    if (!isdefined(self.bw_fu_ready_at))
    {
        self.bw_fu_ready_at = level.bw_fz;
    }
    if (!isdefined(self.bw_fu_msg_at))
    {
        self.bw_fu_msg_at = level.bw_fz;
    }
    self.bw_ft_n = level.bw_fu_pick;
    self.bw_ft_now = gettime();
    if (self.bw_ft_n < 1)
    {
        if (self.bw_ft_src == 1)
        {
            self iprintlnbold("No Field Upgrade picked");
        }
        return;
    }
    if (!isalive(self) || istrue(self.inlaststand))
    {
        if (self.bw_ft_src == 1)
        {
            self iprintlnbold("Field Upgrade can't be used now");
        }
        return;
    }
    if (self.bw_ft_now < self.bw_fu_ready_at)
    {
        // menu: always say it; key / hook: at most every 2 s
        if (self.bw_ft_src == 1 || self.bw_ft_now >= self.bw_fu_msg_at)
        {
            self.bw_fu_msg_at = self.bw_ft_now + 2000;
            self.bw_ft_left = int((self.bw_fu_ready_at - self.bw_ft_now + 999) / 1000);
            self iprintlnbold("^3" + level.bw_fu_nm[self.bw_ft_n] + "^7 cooling down: " + self.bw_ft_left + " s");
        }
        return;
    }
    self.bw_fu_ready_at = int(self.bw_ft_now + level.bw_fu_cdt[self.bw_ft_n] * 1000 * level.bw_fu_mc);
    self.bw_fu_msg_at = self.bw_ft_now + 1500;
    self iprintlnbold("^3" + level.bw_fu_nm[self.bw_ft_n] + "^7 activated!");
    level.bw_fu_st_force = 1;
    self bw_fu_fire(self.bw_ft_n);
}

bw_fu_fire(n)
{
    self.bw_ff_n = n;
    // 11-29 AUGMENTS MAKER: an item made with the tool runs the code of the field upgrade it is based on
    if (isdefined(level.bw_fu_bh) && isdefined(level.bw_fu_bh[n]))
    {
        self.bw_ff_n = level.bw_fu_bh[n];
    }
    // the "a kill while it runs" augments (Crow Pay, Gold Pay, Spoils, Spirit Return, Demo Pay, Inside Man):
    // a timer on the player, read by bw_fu_on_killed
    self.bw_uk_pts = bw_fu_x("use_kill_points");
    self.bw_uk_ammo = bw_fu_x("use_kill_ammo");
    self.bw_uk_heal = bw_fu_x("use_kill_heal");
    self.bw_uk_ms = 12000;
    if (self.bw_ff_n == 9)
    {
        self.bw_uk_ms = 10000;
    }
    else if (self.bw_ff_n == 15)
    {
        self.bw_uk_ms = 30000;
    }
    else if (self.bw_ff_n == 12)
    {
        self.bw_uk_ms = int(20000 * level.bw_fu_md);
    }
    self.bw_uk_until = level.bw_fz;
    if (self.bw_uk_pts > level.bw_fz || self.bw_uk_ammo > level.bw_fz || self.bw_uk_heal > level.bw_fz)
    {
        self.bw_uk_until = gettime() + self.bw_uk_ms;
    }
    if (self.bw_ff_n == 1)
    {
        self thread bw_fu_mine();
    }
    else if (self.bw_ff_n == 2)
    {
        self thread bw_fu_aura();
    }
    else if (self.bw_ff_n == 3)
    {
        self thread bw_fu_guard();
    }
    else if (self.bw_ff_n == 4)
    {
        self bw_fu_shroud_for(int(6000 * level.bw_fu_md));
    }
    else if (self.bw_ff_n == 5)
    {
        self bw_fu_pulse();
    }
    else if (self.bw_ff_n == 6)
    {
        self thread bw_fu_lock();
    }
    else if (self.bw_ff_n == 7)
    {
        self bw_fu_crow();
    }
    else if (self.bw_ff_n == 8)
    {
        self thread bw_fu_disc();
    }
    else if (self.bw_ff_n == 9)
    {
        self bw_fu_wolf();
    }
    else if (self.bw_ff_n == 10)
    {
        self thread bw_fu_drone();
    }
    else if (self.bw_ff_n == 11)
    {
        self thread bw_fu_pad();
    }
    else if (self.bw_ff_n == 12)
    {
        self bw_fu_heist();
    }
    else if (self.bw_ff_n == 13)
    {
        self thread bw_fu_thorn();
    }
    else if (self.bw_ff_n == 14)
    {
        self thread bw_fu_tesla();
    }
    else if (self.bw_ff_n == 15)
    {
        self thread bw_fu_smine();
    }
    else if (self.bw_ff_n == 16)
    {
        self thread bw_fu_brawl();
    }
    else if (self.bw_ff_n == 17)
    {
        self thread bw_fu_flare();
    }
    else if (self.bw_ff_n == 18)
    {
        self thread bw_fu_frost();
    }
}

// ---------------------------------------------------------------- shared helpers (no waits inside)
bw_fu_fx(fx, pos)
{
    if (isdefined(fx) && isdefined(pos))
    {
        playfx(fx, pos);
    }
}

// a lasting effect (custom_perks form: last arg 1), killed with bw_fu_fx_kill
bw_fu_fx_keep(fx, pos)
{
    if (!isdefined(fx) || !isdefined(pos))
    {
        return undefined;
    }
    return playfx(fx, pos, undefined, undefined, undefined, undefined, 1);
}

bw_fu_fx_kill(h)
{
    if (isdefined(h))
    {
        killfx(h);
    }
}

bw_fu_round()
{
    level.bw_fr_n = zm_utility::get_round_number();
    if (!isdefined(level.bw_fr_n) || level.bw_fr_n < 1)
    {
        level.bw_fr_n = 1;
    }
    return level.bw_fr_n;
}

// self = player: + n points
bw_fu_pts(n)
{
    self.bw_pt_n = int(n);
    if (self.bw_pt_n >= 1)
    {
        self namespace_c40c7bec6c50de09::function_95df551cd7179ba3(self.bw_pt_n);
    }
}

// self = player: the gun in hand + n rounds in the clip (full = 1: a full clip), capped at the clip size
bw_fu_clip(n, full)
{
    self.bw_cl_n = int(n);
    self.bw_cl_full = full;
    self.bw_cl_w = self getcurrentweapon();
    if (!isdefined(self.bw_cl_w) || isnullweapon(self.bw_cl_w))
    {
        return;
    }
    self.bw_cl_max = weaponclipsize(self.bw_cl_w);
    self.bw_cl_c = self getweaponammoclip(self.bw_cl_w);
    if (!isdefined(self.bw_cl_c) || !isdefined(self.bw_cl_max) || self.bw_cl_max < 1)
    {
        return;
    }
    self.bw_cl_new = self.bw_cl_c + self.bw_cl_n;
    if (self.bw_cl_full || self.bw_cl_new > self.bw_cl_max)
    {
        self.bw_cl_new = self.bw_cl_max;
    }
    if (self.bw_cl_new > self.bw_cl_c)
    {
        self setweaponammoclip(self.bw_cl_w, self.bw_cl_new);
    }
}

// self = player: e is a live enemy AI (not a player, not on our team)
bw_fu_is_enemy(e)
{
    if (!isdefined(e) || !isalive(e) || isplayer(e) || !isdefined(e.health) || !isdefined(e.origin))
    {
        return level.bw_fz;
    }
    if (isdefined(e.team) && isdefined(self.team) && e.team == self.team)
    {
        return level.bw_fz;
    }
    return 1;
}

// bosses / elites / HVTs get the small share
bw_fu_big(e)
{
    if (!isdefined(e))
    {
        return level.bw_fz;
    }
    if (e.aicategory === "boss" || e.aicategory === "elite" || e.aicategory === "hvt")
    {
        return 1;
    }
    return level.bw_fz;
}

// self = player: self.bw_fe_list = live enemies within radius of origin
bw_fu_enemies(origin, radius)
{
    self.bw_fe_o = origin;
    self.bw_fe_r = radius;
    self.bw_fe_list = [];
    self.bw_fe_all = getaiarrayinradius(self.bw_fe_o, self.bw_fe_r);
    if (!isdefined(self.bw_fe_all))
    {
        return;
    }
    for (self.bw_fe_i = level.bw_fz; self.bw_fe_i < self.bw_fe_all.size; self.bw_fe_i++)
    {
        self.bw_fe_e = self.bw_fe_all[self.bw_fe_i];
        if (self bw_fu_is_enemy(self.bw_fe_e))
        {
            self.bw_fe_list[self.bw_fe_list.size] = self.bw_fe_e;
        }
    }
}

// the damage multiplier of a helper hit: raw (bw_cut_raw), the ammo mod DAMAGE augment (bw_cut_am) or the field
// upgrade POWER augment
bw_fu_pw()
{
    if (isdefined(self.bw_cut_raw))
    {
        return 1.0;
    }
    if (isdefined(self.bw_cut_am))
    {
        return level.bw_am_mdm;
    }
    return level.bw_fu_mp;
}

// self = player: a share of z's max health (bosses their own share); 1 when it killed
bw_fu_cut(z, part, bosspart, mod)
{
    self.bw_fc_z = z;
    self.bw_fc_p = part;
    self.bw_fc_m = mod;
    if (!isdefined(self.bw_fc_z) || !isalive(self.bw_fc_z))
    {
        return level.bw_fz;
    }
    if (bw_fu_big(self.bw_fc_z))
    {
        self.bw_fc_p = bosspart;
    }
    self.bw_fc_top = self.bw_fc_z.maxhealth;
    if (!isdefined(self.bw_fc_top))
    {
        self.bw_fc_top = self.bw_fc_z.health;
    }
    self.bw_fc_pw = self bw_fu_pw();
    self.bw_fc_d = int(self.bw_fc_top * self.bw_fc_p * self.bw_fc_pw);
    if (self.bw_fc_d < 1)
    {
        self.bw_fc_d = 1;
    }
    self.bw_fc_z dodamage(self.bw_fc_d, self.bw_fc_z.origin, self, self, self.bw_fc_m, "<explicitweaponnone>", "none", undefined, 65536);
    if (!isdefined(self.bw_fc_z) || !isalive(self.bw_fc_z))
    {
        return 1;
    }
    return level.bw_fz;
}

// self = player: share damage to every enemy within radius; self.bw_fh_kills = kills
bw_fu_hurt(origin, radius, part, bosspart, mod, fx)
{
    self.bw_fh_o = origin;
    self.bw_fh_p = part;
    self.bw_fh_bp = bosspart;
    self.bw_fh_m = mod;
    self.bw_fh_fx = fx;
    self.bw_fh_kills = level.bw_fz;
    self bw_fu_enemies(self.bw_fh_o, radius);
    self.bw_fh_list = self.bw_fe_list;
    for (self.bw_fh_i = level.bw_fz; self.bw_fh_i < self.bw_fh_list.size; self.bw_fh_i++)
    {
        self.bw_fh_z = self.bw_fh_list[self.bw_fh_i];
        if (!isdefined(self.bw_fh_z) || !isalive(self.bw_fh_z))
        {
            continue;
        }
        bw_fu_fx(self.bw_fh_fx, self.bw_fh_z.origin + (0, 0, 40));
        if (self bw_fu_cut(self.bw_fh_z, self.bw_fh_p, self.bw_fh_bp, self.bw_fh_m))
        {
            self.bw_fh_kills = self.bw_fh_kills + 1;
        }
    }
}

// self = player: flat damage to every enemy within radius (bigmult for bosses / elites); self.bw_hf_dead = the spots
// of the ones it killed, self.bw_hf_skip = one zombie left out
bw_fu_hurt_flat(origin, radius, dmg, mod, fx, bigmult)
{
    self.bw_hf_o = origin;
    self.bw_hf_d = dmg * (self bw_fu_pw());
    self.bw_hf_m = mod;
    self.bw_hf_fx = fx;
    self.bw_hf_bm = bigmult;
    self.bw_hf_dead = [];
    self bw_fu_enemies(self.bw_hf_o, radius);
    self.bw_hf_list = self.bw_fe_list;
    for (self.bw_hf_i = level.bw_fz; self.bw_hf_i < self.bw_hf_list.size; self.bw_hf_i++)
    {
        self.bw_hf_z = self.bw_hf_list[self.bw_hf_i];
        if (!isdefined(self.bw_hf_z) || !isalive(self.bw_hf_z))
        {
            continue;
        }
        if (isdefined(self.bw_hf_skip) && self.bw_hf_z == self.bw_hf_skip)
        {
            continue;
        }
        self.bw_hf_n = int(self.bw_hf_d);
        if (bw_fu_big(self.bw_hf_z))
        {
            self.bw_hf_n = int(self.bw_hf_d * self.bw_hf_bm);
        }
        if (self.bw_hf_n < 1)
        {
            self.bw_hf_n = 1;
        }
        self.bw_hf_at = self.bw_hf_z.origin;
        bw_fu_fx(self.bw_hf_fx, self.bw_hf_at + (0, 0, 40));
        self.bw_hf_z dodamage(self.bw_hf_n, self.bw_hf_at, self, self, self.bw_hf_m, "<explicitweaponnone>", "none", undefined, 65536);
        if (!isdefined(self.bw_hf_z) || !isalive(self.bw_hf_z))
        {
            self.bw_hf_dead[self.bw_hf_dead.size] = self.bw_hf_at;
        }
    }
}

// self = player: slow (factor 0.0001 = frozen, custom_perks Ice Cold Cola) every enemy within radius;
// self.bw_sl_list = the ones it reached
bw_fu_slow_all(origin, radius, factor, secs, name, skipbig)
{
    self.bw_sl_o = origin;
    self.bw_sl_f = factor;
    self.bw_sl_s = secs;
    self.bw_sl_n = name;
    self.bw_sl_sb = skipbig;
    self bw_fu_enemies(self.bw_sl_o, radius);
    self.bw_sl_list = self.bw_fe_list;
    for (self.bw_sl_i = level.bw_fz; self.bw_sl_i < self.bw_sl_list.size; self.bw_sl_i++)
    {
        self.bw_sl_z = self.bw_sl_list[self.bw_sl_i];
        if (!isdefined(self.bw_sl_z) || !isalive(self.bw_sl_z))
        {
            continue;
        }
        if (self.bw_sl_sb && bw_fu_big(self.bw_sl_z))
        {
            continue;
        }
        self.bw_sl_z effect_slow::slow(self.bw_sl_n, self.bw_sl_f, self.bw_sl_s, self, undefined, undefined, "cold");
    }
}

// self = player: self.bw_fn_best = the nearest enemy within range of origin (sight = 1: a clear line from origin;
// a few sight traces at most); self.bw_fn_skip = one zombie left out
bw_fu_nearest(origin, range, sight)
{
    self.bw_fn_o = origin;
    self.bw_fn_s = sight;
    self.bw_fn_best = undefined;
    self.bw_fn_bd = range * range + 1;
    self.bw_fn_tries = level.bw_fz;
    self bw_fu_enemies(self.bw_fn_o, range);
    self.bw_fn_list = self.bw_fe_list;
    for (self.bw_fn_i = level.bw_fz; self.bw_fn_i < self.bw_fn_list.size; self.bw_fn_i++)
    {
        self.bw_fn_e = self.bw_fn_list[self.bw_fn_i];
        if (!isdefined(self.bw_fn_e) || !isalive(self.bw_fn_e))
        {
            continue;
        }
        if (isdefined(self.bw_fn_skip) && self.bw_fn_e == self.bw_fn_skip)
        {
            continue;
        }
        self.bw_fn_d = distancesquared(self.bw_fn_e.origin, self.bw_fn_o);
        if (self.bw_fn_d >= self.bw_fn_bd)
        {
            continue;
        }
        if (self.bw_fn_s)
        {
            if (self.bw_fn_tries >= 6)
            {
                continue;
            }
            self.bw_fn_tries = self.bw_fn_tries + 1;
            if (!sighttracepassed(self.bw_fn_o, self.bw_fn_e.origin + (0, 0, 48), level.bw_fz, self))
            {
                continue;
            }
        }
        self.bw_fn_best = self.bw_fn_e;
        self.bw_fn_bd = self.bw_fn_d;
    }
}

// self = player: squared distance from p to the segment a..b
bw_fu_segd2(p, a, b)
{
    self.bw_sg_p = p;
    self.bw_sg_a = a;
    self.bw_sg_ab = b - a;
    self.bw_sg_l2 = vectordot(self.bw_sg_ab, self.bw_sg_ab);
    if (self.bw_sg_l2 < 1)
    {
        return distancesquared(self.bw_sg_p, self.bw_sg_a);
    }
    self.bw_sg_t = vectordot(self.bw_sg_p - self.bw_sg_a, self.bw_sg_ab) / self.bw_sg_l2;
    if (self.bw_sg_t < level.bw_fz)
    {
        self.bw_sg_t = level.bw_fz;
    }
    if (self.bw_sg_t > 1)
    {
        self.bw_sg_t = 1;
    }
    return distancesquared(self.bw_sg_p, self.bw_sg_a + self.bw_sg_ab * self.bw_sg_t);
}

// self = player: + amount health, to max, not while down
bw_fu_heal(amount)
{
    self.bw_hl_a = amount;
    if (!isalive(self) || istrue(self.inlaststand) || !isdefined(self.health) || !isdefined(self.maxhealth))
    {
        return;
    }
    if (self.health >= self.maxhealth)
    {
        return;
    }
    self.bw_hl_n = int(self.health + self.bw_hl_a);
    if (self.bw_hl_n > self.maxhealth)
    {
        self.bw_hl_n = self.maxhealth;
    }
    self.health = self.bw_hl_n;
}

// self = player: ignoreme back off, unless something else of ours / the perks / the menu still wants it on
bw_fu_ign_clear()
{
    if (isdefined(self.bw_as_until) && self.bw_as_until > gettime())
    {
        return;
    }
    if (isdefined(self.bw_fg_ign))
    {
        return;
    }
    if (isdefined(self.bw_p_cloak_on) && self.bw_p_cloak_on)
    {
        return;
    }
    if (getdvarint("bw_ignoreme", level.bw_fz) >= 1)
    {
        return;
    }
    self.ignoreme = level.bw_fz;
}

// ---------------------------------------------------------------- GIVE-BACK (the augments' "bw_fu_guard method")
// self = player: for ms, share (1.0 = all) of every health loss comes back the same frame. Several sources add up
// (to all of it at most); one frame loop a player while any source lives.
bw_fu_gb_add(key, share, ms)
{
    self.bw_gb_k = key;
    self.bw_gb_sh = share;
    self.bw_gb_ms = ms;
    if (!isdefined(self.bw_gb_s))
    {
        self.bw_gb_s = [];
        self.bw_gb_u = [];
    }
    self.bw_gb_s[self.bw_gb_k] = self.bw_gb_sh;
    self.bw_gb_u[self.bw_gb_k] = gettime() + int(self.bw_gb_ms);
    if (!isdefined(self.bw_gb_run))
    {
        self.bw_gb_run = 1;
        self thread bw_fu_gb_loop();
    }
}

bw_fu_gb_loop()
{
    self endon(#"disconnect");
    self.bw_gb_last = self.health;
    for (;;)
    {
        waitframe();
        self.bw_gb_now = gettime();
        self.bw_gb_tot = level.bw_fz;
        self.bw_gb_live = level.bw_fz;
        self.bw_gb_keys = getarraykeys(self.bw_gb_s);
        for (self.bw_gb_i = level.bw_fz; self.bw_gb_i < self.bw_gb_keys.size; self.bw_gb_i++)
        {
            self.bw_gb_kk = self.bw_gb_keys[self.bw_gb_i];
            if (self.bw_gb_u[self.bw_gb_kk] > self.bw_gb_now)
            {
                self.bw_gb_tot = self.bw_gb_tot + self.bw_gb_s[self.bw_gb_kk];
                self.bw_gb_live = 1;
            }
        }
        if (!self.bw_gb_live)
        {
            break;
        }
        if (self.bw_gb_tot > 1)
        {
            self.bw_gb_tot = 1;
        }
        if (isalive(self) && !istrue(self.inlaststand) && isdefined(self.health) && isdefined(self.bw_gb_last)
            && self.health >= 1 && self.health < self.bw_gb_last)
        {
            self.health = int(self.health + (self.bw_gb_last - self.health) * self.bw_gb_tot);
        }
        self.bw_gb_last = self.health;
    }
    self.bw_gb_run = undefined;
}

// a hurt one frame later (from a kill / damage callback), on its own struct so two at once keep their own values
bw_fu_later_hurt(owner, origin, radius, part, bosspart, mod, am)
{
    self.owner = owner;
    self.o = origin;
    self.r = radius;
    self.p = part;
    self.bp = bosspart;
    self.m = mod;
    self.am = am;
    waitframe();
    if (!isdefined(self.owner))
    {
        return;
    }
    if (self.am)
    {
        self.owner.bw_cut_am = 1;
    }
    self.owner bw_fu_hurt(self.o, self.r, self.p, self.bp, self.m, undefined);
    self.owner.bw_cut_am = undefined;
}

// flat damage one frame later at raw value (Avalanche), the hit zombie left out
bw_fu_later_flat(owner, origin, radius, dmg, skip)
{
    self.owner = owner;
    self.o = origin;
    self.r = radius;
    self.d = dmg;
    self.skip = skip;
    waitframe();
    if (!isdefined(self.owner))
    {
        return;
    }
    self.owner.bw_cut_raw = 1;
    self.owner.bw_hf_skip = self.skip;
    self.owner bw_fu_hurt_flat(self.o, self.r, self.d, "MOD_UNKNOWN", undefined, 1);
    self.owner.bw_hf_skip = undefined;
    self.owner.bw_cut_raw = undefined;
}

// ---------------------------------------------------------------- 1 ENERGY MINE
// at your feet, armed after 1 s, 90 s life: a zombie within 90 sets it off (1500 + 300 x round within 260)
bw_fu_mine()
{
    self notify("bw_fu_mine_new");
    self endon("bw_fu_mine_new");
    self endon(#"disconnect");
    bw_fu_fx_kill(self.bw_mn_fx);
    self.bw_mn_spot = self.origin;
    self.bw_mn_fx = bw_fu_fx_keep(level.bw_fu_fx_lighty, self.bw_mn_spot + (0, 0, 4));
    wait 1;
    self.bw_mn_end = gettime() + int(90000 * level.bw_fu_md);
    self.bw_mn_r = level.bw_fu_mr;
    self.bw_mn_go = level.bw_fz;
    while (!self.bw_mn_go && gettime() < self.bw_mn_end)
    {
        wait 0.25;
        self bw_fu_enemies(self.bw_mn_spot, 90 * self.bw_mn_r);
        if (self.bw_fe_list.size >= 1)
        {
            self.bw_mn_go = 1;
        }
    }
    bw_fu_fx_kill(self.bw_mn_fx);
    self.bw_mn_fx = undefined;
    if (self.bw_mn_go)
    {
        bw_fu_fx(level.bw_fu_fx_boom, self.bw_mn_spot);
        earthquake(0.4, 0.7, self.bw_mn_spot, 520);
        self.bw_mn_dmg = 1500 + 300 * bw_fu_round();
        self bw_fu_hurt_flat(self.bw_mn_spot, 260 * self.bw_mn_r, self.bw_mn_dmg, "MOD_EXPLOSIVE", undefined, 1);
    }
}

// ---------------------------------------------------------------- 2 HEALING AURA
// 8 s: +15 health every 0.5 s to you and every survivor within 320 (the BO3 auto-revive has no proven BO7 call)
bw_fu_aura()
{
    self notify("bw_fu_aura_new");
    self endon("bw_fu_aura_new");
    self endon(#"disconnect");
    self.bw_ha_t = level.bw_fz;
    self.bw_ha_max = int(16 * level.bw_fu_md);
    self.bw_ha_r = 320 * level.bw_fu_mr;
    self.bw_ha_h = int(15 * level.bw_fu_mp);
    while (self.bw_ha_t < self.bw_ha_max)
    {
        if (!isalive(self) || istrue(self.inlaststand))
        {
            break;
        }
        if ((self.bw_ha_t % 3) < 1)
        {
            bw_fu_fx_kill(self.bw_ha_fx);
            self.bw_ha_fx = bw_fu_fx_keep(level.bw_fu_fx_glow, self.origin + (0, 0, 8));
        }
        for (self.bw_ha_i = level.bw_fz; self.bw_ha_i < level.players.size; self.bw_ha_i++)
        {
            self.bw_ha_p = level.players[self.bw_ha_i];
            if (isdefined(self.bw_ha_p) && isalive(self.bw_ha_p) && distance(self.bw_ha_p.origin, self.origin) <= self.bw_ha_r)
            {
                self.bw_ha_p bw_fu_heal(self.bw_ha_h);
            }
        }
        self.bw_ha_t = self.bw_ha_t + 1;
        wait 0.5;
    }
    bw_fu_fx_kill(self.bw_ha_fx);
    self.bw_ha_fx = undefined;
}

// ---------------------------------------------------------------- 3 FRENZIED GUARD
// 10 s: the other players are ignored (zombies go for you), half of every hit you take comes back the same frame,
// your kills heal 10% (BO3 refilled wall armor: no proven BO7 armor call)
bw_fu_guard()
{
    self endon(#"disconnect");
    self.bw_fg_until = gettime() + int(10000 * level.bw_fu_md);
    bw_fu_fx(level.bw_fu_fx_void, self.origin + (0, 0, 30));
    if (isdefined(self.bw_fg_running))
    {
        return;
    }
    self.bw_fg_running = 1;
    self.bw_fg_last = self.health;
    while (gettime() < self.bw_fg_until)
    {
        waitframe();
        if (!isalive(self) || istrue(self.inlaststand))
        {
            break;
        }
        if (isdefined(self.health) && isdefined(self.bw_fg_last) && self.health >= 1 && self.health < self.bw_fg_last)
        {
            self.bw_fg_loss = self.bw_fg_last - self.health;
            self.health = int(self.health + self.bw_fg_loss * 0.5);
        }
        self.bw_fg_last = self.health;
        for (self.bw_fg_i = level.bw_fz; self.bw_fg_i < level.players.size; self.bw_fg_i++)
        {
            self.bw_fg_p = level.players[self.bw_fg_i];
            if (!isdefined(self.bw_fg_p) || self.bw_fg_p == self)
            {
                continue;
            }
            self.bw_fg_p.bw_fg_ign = 1;
            if (!isdefined(self.bw_fg_p.bw_fg_val))
            {
                self.bw_fg_p.bw_fg_val = 1;
                self.bw_fg_p val::set("bw_fu_guard", "ignoreme", 1);
            }
            self.bw_fg_p.ignoreme = 1;
        }
    }
    self.bw_fg_until = level.bw_fz;
    self.bw_fg_running = undefined;
    bw_fu_guard_release();
}

// level: when no guard runs any more (also after a guard left the match), the others are let go
bw_fu_guard_release()
{
    if (!isdefined(level.players))
    {
        return;
    }
    level.bw_gr_now = gettime();
    for (level.bw_gr_i = level.bw_fz; level.bw_gr_i < level.players.size; level.bw_gr_i++)
    {
        level.bw_gr_p = level.players[level.bw_gr_i];
        if (isdefined(level.bw_gr_p) && isdefined(level.bw_gr_p.bw_fg_until) && level.bw_gr_p.bw_fg_until > level.bw_gr_now)
        {
            return;
        }
    }
    for (level.bw_gr_i = level.bw_fz; level.bw_gr_i < level.players.size; level.bw_gr_i++)
    {
        level.bw_gr_p = level.players[level.bw_gr_i];
        if (!isdefined(level.bw_gr_p) || !isdefined(level.bw_gr_p.bw_fg_ign))
        {
            continue;
        }
        level.bw_gr_p.bw_fg_ign = undefined;
        if (isdefined(level.bw_gr_p.bw_fg_val))
        {
            level.bw_gr_p.bw_fg_val = undefined;
            level.bw_gr_p val::reset("bw_fu_guard", "ignoreme");
        }
        level.bw_gr_p bw_fu_ign_clear();
    }
}

// ---------------------------------------------------------------- 4 AETHER SHROUD (+ Bank Heist Clean Escape)
// zombies ignore you for ms (val system + every frame, as the perks' Cloaking Device)
bw_fu_shroud_for(ms)
{
    self.bw_as_ms = ms;
    self.bw_as_new = gettime() + int(self.bw_as_ms);
    if (!isdefined(self.bw_as_until) || self.bw_as_until < self.bw_as_new)
    {
        self.bw_as_until = self.bw_as_new;
    }
    bw_fu_fx(level.bw_fu_fx_shroud, self.origin + (0, 0, 30));
    if (!isdefined(self.bw_as_running))
    {
        self.bw_as_running = 1;
        self thread bw_fu_shroud_run();
    }
}

bw_fu_shroud_run()
{
    self endon(#"disconnect");
    self val::set("bw_fu_shroud", "ignoreme", 1);
    while (gettime() < self.bw_as_until)
    {
        self.ignoreme = 1;
        waitframe();
    }
    self.bw_as_running = undefined;
    self val::reset("bw_fu_shroud", "ignoreme");
    self bw_fu_ign_clear();
    bw_fu_fx(level.bw_fu_fx_shroud, self.origin + (0, 0, 30));
}

// ---------------------------------------------------------------- 5 SHOCK PULSE
// 3000 + 200 x round to every zombie within 400. Augments: Live Current (x survivors near), Static (points per zombie
// reached), Overload Pulse (the dead burst), Pulse Echo, Storm Shell, Thunder Wall.
bw_fu_pulse()
{
    self.bw_pu_o = self.origin;
    self.bw_pu_r = 400 * level.bw_fu_mr;
    self.bw_pu_d = 3000 + 200 * bw_fu_round();
    self.bw_pu_team = bw_fu_x("pulse_team");
    if (self.bw_pu_team > level.bw_fz)
    {
        self.bw_pu_n = level.bw_fz;
        for (self.bw_pu_i = level.bw_fz; self.bw_pu_i < level.players.size; self.bw_pu_i++)
        {
            self.bw_pu_p = level.players[self.bw_pu_i];
            if (isdefined(self.bw_pu_p) && self.bw_pu_p != self && isalive(self.bw_pu_p) && distance(self.bw_pu_p.origin, self.origin) <= 400)
            {
                self.bw_pu_n = self.bw_pu_n + 1;
            }
        }
        self.bw_pu_d = self.bw_pu_d * (1.0 + self.bw_pu_team / 100.0 * self.bw_pu_n);
    }
    self bw_fu_hurt_flat(self.bw_pu_o, self.bw_pu_r, self.bw_pu_d, "MOD_ELEMENTAL_ELEC", level.bw_fu_fx_shock, 1);
    earthquake(0.4, 0.8, self.bw_pu_o, self.bw_pu_r);
    self.bw_pu_reach = self.bw_hf_list.size;
    self.bw_pu_dead = self.bw_hf_dead;
    self.bw_pu_v = bw_fu_x("pulse_points");
    if (self.bw_pu_v > level.bw_fz)
    {
        self bw_fu_pts(self.bw_pu_v * self.bw_pu_reach);
    }
    self.bw_pu_v = bw_fu_x("pulse_burst");
    if (self.bw_pu_v > level.bw_fz)
    {
        for (self.bw_pu_i = level.bw_fz; self.bw_pu_i < self.bw_pu_dead.size; self.bw_pu_i++)
        {
            self bw_fu_hurt(self.bw_pu_dead[self.bw_pu_i], 120 * level.bw_fu_mr, self.bw_pu_v / 100.0, self.bw_pu_v / 1000.0, "MOD_ELEMENTAL_ELEC", level.bw_fu_fx_shock);
        }
    }
    self.bw_pe_n = int(bw_fu_x("pulse_echo"));
    if (self.bw_pe_n >= 1)
    {
        self.bw_pe_d = self.bw_pu_d * 0.5;
        self.bw_pe_r = self.bw_pu_r;
        self thread bw_fu_pulse_echo();
    }
    self.bw_ps_v = bw_fu_x("pulse_shell");
    if (self.bw_ps_v > level.bw_fz)
    {
        self thread bw_fu_pulse_shell();
    }
    self.bw_pt_v = bw_fu_x("pulse_thorns");
    if (self.bw_pt_v > level.bw_fz)
    {
        self thread bw_fu_thorns(10000, self.bw_pt_v / 100.0);
    }
}

// Pulse Echo: every 2 s, half the pulse at your spot, n times
bw_fu_pulse_echo()
{
    self endon(#"disconnect");
    self notify("bw_fu_echo_new");
    self endon("bw_fu_echo_new");
    self.bw_pe_i = level.bw_fz;
    while (self.bw_pe_i < self.bw_pe_n)
    {
        wait 2;
        self.bw_pe_i = self.bw_pe_i + 1;
        if (!isalive(self))
        {
            return;
        }
        bw_fu_fx(level.bw_fu_fx_shock, self.origin + (0, 0, 40));
        self bw_fu_hurt_flat(self.origin, self.bw_pe_r, self.bw_pe_d, "MOD_ELEMENTAL_ELEC", undefined, 1);
    }
}

// Storm Shell: 10 ticks 1 s apart, v% (bosses v/10%) within 150
bw_fu_pulse_shell()
{
    self endon(#"disconnect");
    self notify("bw_fu_shell_new");
    self endon("bw_fu_shell_new");
    self.bw_ps_t = level.bw_fz;
    while (self.bw_ps_t < 10)
    {
        wait 1;
        self.bw_ps_t = self.bw_ps_t + 1;
        if (!isalive(self))
        {
            return;
        }
        self bw_fu_hurt(self.origin, 150 * level.bw_fu_mr, self.bw_ps_v / 100.0, self.bw_ps_v / 1000.0, "MOD_ELEMENTAL_ELEC", level.bw_fu_fx_shock);
    }
}

// Thunder Wall: for ms, losing health = the nearest zombie within 120 takes part (bosses part/10), once a second
bw_fu_thorns(ms, part)
{
    self endon(#"disconnect");
    self.bw_th_until = gettime() + int(ms);
    self.bw_th_part = part;
    if (isdefined(self.bw_th_running))
    {
        return;
    }
    self.bw_th_running = 1;
    self.bw_th_last = self.health;
    while (gettime() < self.bw_th_until)
    {
        waitframe();
        if (!isalive(self) || istrue(self.inlaststand))
        {
            break;
        }
        if (isdefined(self.health) && isdefined(self.bw_th_last) && self.health < self.bw_th_last
            && (!isdefined(self.bw_th_cd) || self.bw_th_cd <= gettime()))
        {
            self.bw_th_cd = gettime() + 1000;
            self bw_fu_nearest(self.origin, 120, level.bw_fz);
            if (isdefined(self.bw_fn_best))
            {
                self bw_fu_cut(self.bw_fn_best, self.bw_th_part, self.bw_th_part / 10.0, "MOD_ELEMENTAL_ELEC");
            }
        }
        self.bw_th_last = self.health;
    }
    self.bw_th_running = undefined;
}

// ---------------------------------------------------------------- 6 LOCKDOWN FIELD
// zombies within 500 slowed hard for 12 s (BO3: walk override; BO7: effect_slow). Augments: Pinned (points per slowed
// zombie), Brittle Field / Hard Lock (marks read by bw_am_on_damage), Stasis Net (slow again every second), Tight Field
// (heal in the field each second), Containment (give-back in the field).
bw_fu_lock()
{
    self endon(#"disconnect");
    self.bw_ld_o = self.origin;
    self.bw_ld_s = 12 * level.bw_fu_md;
    self.bw_ld_r = 500 * level.bw_fu_mr;
    self.bw_ld_end = gettime() + int(self.bw_ld_s * 1000);
    self.bw_ld_net = bw_fu_x("lock_net");
    self.bw_ld_heal = bw_fu_x("lock_heal");
    self.bw_ld_guard = bw_fu_x("lock_guard");
    self.bw_ld_brit = bw_fu_x("lock_brittle");
    self.bw_ld_boss = bw_fu_x("lock_boss_damage");
    self bw_fu_slow_all(self.bw_ld_o, self.bw_ld_r, 0.35, self.bw_ld_s, "bw_fu_lockdown", level.bw_fz);
    self bw_fu_lock_mark();
    self.bw_ld_v = bw_fu_x("lock_points");
    if (self.bw_ld_v > level.bw_fz)
    {
        self bw_fu_pts(self.bw_ld_v * self.bw_sl_list.size);
    }
    bw_fu_fx_kill(self.bw_ld_fx);
    self.bw_ld_fx = bw_fu_fx_keep(level.bw_fu_fx_lightg, self.bw_ld_o + (0, 0, 4));
    self.bw_ld_t = level.bw_fz;
    while (gettime() < self.bw_ld_end)
    {
        wait 0.25;
        self.bw_ld_t = self.bw_ld_t + 1;
        if ((self.bw_ld_t % 4) < 1 && self.bw_ld_net > level.bw_fz)
        {
            self bw_fu_slow_all(self.bw_ld_o, self.bw_ld_r, 0.35, 1.2, "bw_fu_lockdown", level.bw_fz);
            self bw_fu_lock_mark();
        }
        if (self.bw_ld_heal <= level.bw_fz && self.bw_ld_guard <= level.bw_fz)
        {
            continue;
        }
        for (self.bw_ld_i = level.bw_fz; self.bw_ld_i < level.players.size; self.bw_ld_i++)
        {
            self.bw_ld_p = level.players[self.bw_ld_i];
            if (!isdefined(self.bw_ld_p) || !isalive(self.bw_ld_p) || distance(self.bw_ld_p.origin, self.bw_ld_o) > self.bw_ld_r)
            {
                continue;
            }
            if (self.bw_ld_guard > level.bw_fz)
            {
                self.bw_ld_p bw_fu_gb_add("lock", self.bw_ld_guard / 100.0, 400);
            }
            if ((self.bw_ld_t % 4) < 1 && self.bw_ld_heal > level.bw_fz)
            {
                self.bw_ld_p bw_fu_heal(self.bw_ld_heal);
            }
        }
    }
    bw_fu_fx_kill(self.bw_ld_fx);
    self.bw_ld_fx = undefined;
}

// the zombies the last bw_fu_slow_all reached get the field's damage marks
bw_fu_lock_mark()
{
    for (self.bw_lm_i = level.bw_fz; self.bw_lm_i < self.bw_sl_list.size; self.bw_lm_i++)
    {
        self.bw_lm_z = self.bw_sl_list[self.bw_lm_i];
        if (!isdefined(self.bw_lm_z) || !isalive(self.bw_lm_z))
        {
            continue;
        }
        if (self.bw_ld_brit > level.bw_fz)
        {
            self.bw_lm_z.bw_lk_brit = self.bw_ld_end;
            self.bw_lm_z.bw_lk_brm = 1.0 + self.bw_ld_brit / 100.0;
        }
        if (self.bw_ld_boss > level.bw_fz && bw_fu_big(self.bw_lm_z))
        {
            self.bw_lm_z.bw_lk_boss = self.bw_ld_end;
            self.bw_lm_z.bw_lk_bbm = 1.0 + self.bw_ld_boss / 100.0;
        }
    }
}

// ---------------------------------------------------------------- 7 SCARECROW
// a post at your feet for 12 s: zombies within 700 are held at half speed (BO3 pulled them with a point of interest:
// no proven BO7 call), 10% a second within 120, then a burst (1000 + 200 x round within 250). Each post runs on its
// own struct (Two Scarecrows = a second one 150 to your right). Augments: Pitchfork Bristles, Bonfire, Harvest Guard.
bw_fu_crow()
{
    self notify("bw_fu_crow_new");
    bw_fu_fx_kill(self.bw_sc_fxa);
    bw_fu_fx_kill(self.bw_sc_fxb);
    self.bw_sc_fxa = undefined;
    self.bw_sc_fxb = undefined;
    self.bw_sc_tick = bw_fu_x("crow_tick");
    self.bw_sc_fire = bw_fu_x("crow_bonfire");
    self.bw_sc_g = bw_fu_x("crow_guard");
    if (self.bw_sc_g > level.bw_fz)
    {
        self bw_fu_gb_add("crow", self.bw_sc_g / 100.0, 12000 * level.bw_fu_md);
    }
    self.bw_sc_spot = getclosestpointonnavmesh(self.origin);
    if (!isdefined(self.bw_sc_spot))
    {
        self.bw_sc_spot = self.origin;
    }
    level.bw_sc_s = spawnstruct();
    level.bw_sc_s thread bw_fu_crow_run(self, self.bw_sc_spot, 1);
    if (bw_fu_x("crow_twin") > level.bw_fz)
    {
        self.bw_sc_ang = self getplayerangles();
        self.bw_sc_fwd = anglestoforward((level.bw_fz, self.bw_sc_ang[1], level.bw_fz));
        self.bw_sc_right = (self.bw_sc_fwd[1], self.bw_sc_fwd[level.bw_fz] * -1, level.bw_fz);
        self.bw_sc_spot2 = getclosestpointonnavmesh(self.origin + self.bw_sc_right * 150);
        if (isdefined(self.bw_sc_spot2))
        {
            level.bw_sc_s = spawnstruct();
            level.bw_sc_s thread bw_fu_crow_run(self, self.bw_sc_spot2, 2);
        }
    }
}

// self = the post's struct
bw_fu_crow_run(owner, spot, slot)
{
    owner endon(#"disconnect");
    owner endon("bw_fu_crow_new");
    self.owner = owner;
    self.o = spot;
    self.slot = slot;
    self.fx = bw_fu_fx_keep(level.bw_fu_fx_lighty, self.o + (0, 0, 4));
    if (self.slot == 1)
    {
        self.owner.bw_sc_fxa = self.fx;
    }
    else
    {
        self.owner.bw_sc_fxb = self.fx;
    }
    self.t = level.bw_fz;
    self.tmax = int(24 * level.bw_fu_md);
    self.rm = level.bw_fu_mr;
    self.part = 0.1;
    if (self.owner.bw_sc_tick > level.bw_fz)
    {
        self.part = self.owner.bw_sc_tick / 100.0;
    }
    self.fire = self.owner.bw_sc_fire;
    while (self.t < self.tmax)
    {
        wait 0.5;
        if (!isdefined(self.owner))
        {
            return;
        }
        self.owner bw_fu_slow_all(self.o, 700 * self.rm, 0.5, 0.75, "bw_fu_scarecrow", level.bw_fz);
        if ((self.t % 2) < 1)
        {
            self.owner bw_fu_hurt(self.o, 120 * self.rm, self.part, self.part / 10.0, "MOD_UNKNOWN", undefined);
        }
        self.t = self.t + 1;
    }
    bw_fu_fx_kill(self.fx);
    bw_fu_fx(level.bw_fu_fx_boom, self.o);
    self.burst = 250 * self.rm;
    if (self.fire > level.bw_fz)
    {
        self.burst = 500 * self.rm;
    }
    self.owner bw_fu_hurt_flat(self.o, self.burst, 1000 + 200 * bw_fu_round(), "MOD_EXPLOSIVE", undefined, 1);
    if (self.fire <= level.bw_fz)
    {
        return;
    }
    // Bonfire: 4 more ticks of fire over the burst area
    self.t = level.bw_fz;
    while (self.t < 4)
    {
        wait 1;
        self.t = self.t + 1;
        if (!isdefined(self.owner))
        {
            return;
        }
        self.owner bw_fu_hurt(self.o, self.burst, self.fire / 100.0, self.fire / 1000.0, "MOD_BURNED", undefined);
    }
}

// ---------------------------------------------------------------- 8 SUN DISC
// 12 s: a disc circles you (110 out, a lap every 1.2 s), cutting each zombie it touches 25% (bosses 2%), 0.5 s apart.
// Augments: Twin Suns (a second disc opposite), Halo (give-back), Sun Burst (a blast at the end).
bw_fu_disc()
{
    self endon(#"disconnect");
    self.bw_sd_turn = level.bw_fz;
    self.bw_sd_t = level.bw_fz;
    self.bw_sd_max = int(240 * level.bw_fu_md);
    self.bw_sd_orb = 110 * level.bw_fu_mr;
    self.bw_sd_hit = 75 * level.bw_fu_mr;
    self.bw_sd_n = 1;
    if (bw_fu_x("disc_twin") > level.bw_fz)
    {
        self.bw_sd_n = 2;
    }
    self.bw_sd_g = bw_fu_x("disc_guard");
    if (self.bw_sd_g > level.bw_fz)
    {
        self bw_fu_gb_add("disc", self.bw_sd_g / 100.0, self.bw_sd_max * 50);
    }
    self.bw_sd_burst = bw_fu_x("disc_burst");
    while (self.bw_sd_t < self.bw_sd_max)
    {
        wait 0.05;
        self.bw_sd_t = self.bw_sd_t + 1;
        if (!isalive(self) || istrue(self.inlaststand))
        {
            break;
        }
        self.bw_sd_turn = self.bw_sd_turn + 15;
        if (self.bw_sd_turn >= 360)
        {
            self.bw_sd_turn = self.bw_sd_turn - 360;
        }
        for (self.bw_sd_k = level.bw_fz; self.bw_sd_k < self.bw_sd_n; self.bw_sd_k++)
        {
            self.bw_sd_a = self.bw_sd_turn + 180 * self.bw_sd_k;
            self.bw_sd_at = self.origin + (cos(self.bw_sd_a) * self.bw_sd_orb, sin(self.bw_sd_a) * self.bw_sd_orb, 40);
            if ((self.bw_sd_t % 6) < 1)
            {
                bw_fu_fx(level.bw_fu_fx_spark, self.bw_sd_at);
            }
            self bw_fu_enemies(self.bw_sd_at, self.bw_sd_hit);
            self.bw_sd_list = self.bw_fe_list;
            for (self.bw_sd_i = level.bw_fz; self.bw_sd_i < self.bw_sd_list.size; self.bw_sd_i++)
            {
                self.bw_sd_z = self.bw_sd_list[self.bw_sd_i];
                if (!isdefined(self.bw_sd_z) || !isalive(self.bw_sd_z))
                {
                    continue;
                }
                if (isdefined(self.bw_sd_z.bw_sd_cd) && self.bw_sd_z.bw_sd_cd > gettime())
                {
                    continue;
                }
                self.bw_sd_z.bw_sd_cd = gettime() + 500;
                self bw_fu_cut(self.bw_sd_z, 0.25, 0.02, "MOD_BURNED");
            }
        }
    }
    if (self.bw_sd_burst > level.bw_fz && isalive(self))
    {
        bw_fu_fx(level.bw_fu_fx_boom, self.origin);
        self bw_fu_hurt(self.origin, 200 * level.bw_fu_mr, self.bw_sd_burst / 100.0, self.bw_sd_burst / 1000.0, "MOD_BURNED", undefined);
    }
}

// ---------------------------------------------------------------- 9 WOLF HOWL
// a spirit runs to the nearest zombie (1200) and bites it 50% (bosses 5%), then the next: 6 bites, 10 s at most.
// Each wolf runs on its own struct. Augments: Pack of Two, Crushing Jaws, Guard Wolf, Hungry Wolf, Fleet Wolf.
bw_fu_wolf()
{
    self notify("bw_fu_wolf_new");
    self.bw_wf_cur = [];
    level.bw_wf_s = spawnstruct();
    level.bw_wf_s thread bw_fu_wolf_run(self, 1);
    if (bw_fu_x("wolf_twin") > level.bw_fz)
    {
        level.bw_wf_s = spawnstruct();
        level.bw_wf_s thread bw_fu_wolf_run(self, 2);
    }
}

// self = the wolf's struct
bw_fu_wolf_run(owner, slot)
{
    owner endon(#"disconnect");
    owner endon("bw_fu_wolf_new");
    self.owner = owner;
    self.slot = slot;
    self.other = 1;
    if (self.slot == 1)
    {
        self.other = 2;
    }
    self.most = 6;
    self.ms = 10000;
    self.v = bw_fu_x("wolf_bites");
    if (self.v > level.bw_fz)
    {
        self.most = int(self.v);
        self.ms = 12000;
    }
    self.ms = int(self.ms * level.bw_fu_md);
    self.gap = 1.0;
    self.v = bw_fu_x("wolf_speed");
    if (self.v > level.bw_fz)
    {
        self.gap = 1.0 - self.v / 100.0;
        if (self.gap < 0.25)
        {
            self.gap = 0.25;
        }
    }
    self.hold = bw_fu_x("wolf_hold");
    self.guard = bw_fu_x("wolf_guard");
    self.r = 1200 * level.bw_fu_mr;
    if (self.slot == 2)
    {
        wait 0.5;
    }
    self.pos = self.owner.origin + (0, 0, 30);
    self.end = gettime() + self.ms;
    self.bites = level.bw_fz;
    while (self.bites < self.most && gettime() < self.end)
    {
        self.owner.bw_fn_skip = self.owner.bw_wf_cur[self.other];
        self.owner bw_fu_nearest(self.pos, self.r, level.bw_fz);
        self.owner.bw_fn_skip = undefined;
        self.tg = self.owner.bw_fn_best;
        self.owner.bw_wf_cur[self.slot] = self.tg;
        if (!isdefined(self.tg))
        {
            self.pos = self.owner.origin + (0, 0, 30);
            wait 0.5;
            continue;
        }
        self.dt = distance(self.pos, self.tg.origin) / 1500;
        if (self.dt < 0.15)
        {
            self.dt = 0.15;
        }
        if (self.dt > 0.6)
        {
            self.dt = 0.6;
        }
        bw_fu_fx(level.bw_fu_fx_shroud, self.pos);
        wait self.dt;
        if (isdefined(self.tg) && isalive(self.tg))
        {
            self.pos = self.tg.origin + (0, 0, 30);
            bw_fu_fx(level.bw_fu_fx_shroud, self.pos);
            if (!self.owner bw_fu_cut(self.tg, 0.5, 0.05, "MOD_UNKNOWN") && self.hold > level.bw_fz
                && isdefined(self.tg) && isalive(self.tg) && !bw_fu_big(self.tg))
            {
                self.tg effect_slow::slow("bw_fu_wolf", 0.0001, self.hold, self.owner, undefined, undefined, "cold");
            }
        }
        self.bites = self.bites + 1;
        wait self.gap;
    }
    self.owner.bw_wf_cur[self.slot] = undefined;
    if (self.guard <= level.bw_fz || self.slot != 1)
    {
        return;
    }
    // Guard Wolf: then at your side, 5 ticks 1 s apart, biting the nearest within 150
    self.t = level.bw_fz;
    while (self.t < int(self.guard))
    {
        wait 1;
        self.t = self.t + 1;
        self.owner bw_fu_nearest(self.owner.origin, 150, level.bw_fz);
        if (isdefined(self.owner.bw_fn_best))
        {
            bw_fu_fx(level.bw_fu_fx_shroud, self.owner.bw_fn_best.origin + (0, 0, 30));
            self.owner bw_fu_cut(self.owner.bw_fn_best, 0.25, 0.025, "MOD_UNKNOWN");
        }
    }
}

// ---------------------------------------------------------------- 10 VALKYRIE DRONE
// 20 s: every 0.4 s the nearest zombie in sight (1200) of a spot over you takes 15% (bosses 1%)
// (BO3 also fired the start pistol with MagicBullet; here the hit is a plain share). Augments: Quick Rotor, Guardian
// Drone, Twin Drone, Rocket Pod (every 12th shot), Medic Drone (every 12th tick).
bw_fu_drone()
{
    self endon(#"disconnect");
    self notify("bw_fu_drone_new");
    self endon("bw_fu_drone_new");
    self.bw_dr_t = level.bw_fz;
    self.bw_dr_rate = 0.4;
    self.bw_dr_v = bw_fu_x("drone_rate");
    if (self.bw_dr_v >= 0.1 && self.bw_dr_v < 0.4)
    {
        self.bw_dr_rate = self.bw_dr_v;
    }
    self.bw_dr_max = int(20 * level.bw_fu_md / self.bw_dr_rate);
    self.bw_dr_r = 1200 * level.bw_fu_mr;
    self.bw_dr_rocket = bw_fu_x("drone_rocket");
    self.bw_dr_twin = bw_fu_x("drone_twin");
    self.bw_dr_guard = bw_fu_x("drone_guard");
    self.bw_dr_heal = bw_fu_x("drone_heal");
    self.bw_dr_shots = level.bw_fz;
    while (self.bw_dr_t < self.bw_dr_max)
    {
        wait self.bw_dr_rate;
        self.bw_dr_t = self.bw_dr_t + 1;
        if (!isalive(self))
        {
            break;
        }
        if (self.bw_dr_heal > level.bw_fz && (self.bw_dr_t % 12) < 1)
        {
            self bw_fu_heal(self.bw_dr_heal);
        }
        self.bw_dr_from = self.origin + (0, 0, 80);
        self.bw_dr_tg = undefined;
        self.bw_dr_held = level.bw_fz;
        if (self.bw_dr_guard > level.bw_fz)
        {
            self bw_fu_nearest(self.origin, 150, level.bw_fz);
            self.bw_dr_tg = self.bw_fn_best;
            if (isdefined(self.bw_dr_tg))
            {
                self.bw_dr_held = 1;
            }
        }
        if (!isdefined(self.bw_dr_tg))
        {
            self bw_fu_nearest(self.bw_dr_from, self.bw_dr_r, 1);
            self.bw_dr_tg = self.bw_fn_best;
        }
        if (!isdefined(self.bw_dr_tg))
        {
            continue;
        }
        self.bw_dr_shots = self.bw_dr_shots + 1;
        self.bw_dr_at = self.bw_dr_tg.origin;
        bw_fu_fx(level.bw_fu_fx_shock, self.bw_dr_at + (0, 0, 48));
        if (!self bw_fu_cut(self.bw_dr_tg, 0.15, 0.01, "MOD_UNKNOWN") && self.bw_dr_held
            && isdefined(self.bw_dr_tg) && isalive(self.bw_dr_tg) && !bw_fu_big(self.bw_dr_tg))
        {
            self.bw_dr_tg effect_slow::slow("bw_fu_drone", 0.0001, 1, self, undefined, undefined, "cold");
        }
        if (self.bw_dr_rocket > level.bw_fz && (self.bw_dr_shots % 12) < 1)
        {
            bw_fu_fx(level.bw_fu_fx_boom, self.bw_dr_at);
            self bw_fu_hurt(self.bw_dr_at, 120, self.bw_dr_rocket / 100.0, self.bw_dr_rocket / 1000.0, "MOD_EXPLOSIVE", undefined);
        }
        if (self.bw_dr_twin > level.bw_fz)
        {
            self.bw_fn_skip = self.bw_dr_tg;
            self bw_fu_nearest(self.bw_dr_from, self.bw_dr_r, 1);
            self.bw_fn_skip = undefined;
            if (isdefined(self.bw_fn_best))
            {
                self.bw_dr_tg2 = self.bw_fn_best;
                bw_fu_fx(level.bw_fu_fx_shock, self.bw_dr_tg2.origin + (0, 0, 48));
                self bw_fu_cut(self.bw_dr_tg2, 0.15, 0.01, "MOD_UNKNOWN");
            }
        }
    }
}

// ---------------------------------------------------------------- 11 SPRING PAD
// 30 s at your feet: players on it are flung forward + up, zombies on it take 30% (bosses 3%), once a second each.
// Augments: Twin Pads (a second spot 120 along the fling), Tight Spring, Safe Flight (no damage 2 s after a fling: the
// give-back at 100%), Jumping Jack (a pulse every 2 s), Air Mail (a landing blast).
bw_fu_pad()
{
    self notify("bw_fu_pad_new");
    self endon("bw_fu_pad_new");
    self endon(#"disconnect");
    bw_fu_fx_kill(self.bw_pd_fx);
    bw_fu_fx_kill(self.bw_pd_fx2);
    self.bw_pd_fx2 = undefined;
    self.bw_pd_ang = self getplayerangles();
    self.bw_pd_fwd = anglestoforward((level.bw_fz, self.bw_pd_ang[1], level.bw_fz));
    self.bw_pd_push = 600.0;
    self.bw_pd_v = bw_fu_x("pad_fling");
    if (self.bw_pd_v > level.bw_fz)
    {
        self.bw_pd_push = 600.0 * (1.0 + self.bw_pd_v / 100.0);
    }
    self.bw_pd_vel = (self.bw_pd_fwd[level.bw_fz] * self.bw_pd_push, self.bw_pd_fwd[1] * self.bw_pd_push, 450);
    self.bw_pd_spots = [];
    self.bw_pd_spots[self.bw_pd_spots.size] = self.origin;
    self.bw_pd_fx = bw_fu_fx_keep(level.bw_fu_fx_lightg, self.origin + (0, 0, 2));
    if (bw_fu_x("pad_twin") > level.bw_fz)
    {
        self.bw_pd_s2 = getclosestpointonnavmesh(self.origin + self.bw_pd_fwd * 120);
        if (isdefined(self.bw_pd_s2))
        {
            self.bw_pd_spots[self.bw_pd_spots.size] = self.bw_pd_s2;
            self.bw_pd_fx2 = bw_fu_fx_keep(level.bw_fu_fx_lightg, self.bw_pd_s2 + (0, 0, 2));
        }
    }
    self.bw_pd_safe = bw_fu_x("pad_safe");
    self.bw_pd_pulse = bw_fu_x("pad_pulse");
    self.bw_pd_land = bw_fu_x("pad_landing");
    self.bw_pd_pe = int(self.bw_pd_pulse * 10);
    if (self.bw_pd_pe < 1)
    {
        self.bw_pd_pe = 1;
    }
    self.bw_pd_t = level.bw_fz;
    self.bw_pd_max = int(300 * level.bw_fu_md);
    self.bw_pd_rp = 52 * level.bw_fu_mr;
    self.bw_pd_rz = 64 * level.bw_fu_mr;
    while (self.bw_pd_t < self.bw_pd_max)
    {
        wait 0.1;
        self.bw_pd_t = self.bw_pd_t + 1;
        self.bw_pd_now = gettime();
        for (self.bw_pd_k = level.bw_fz; self.bw_pd_k < self.bw_pd_spots.size; self.bw_pd_k++)
        {
            self.bw_pd_o = self.bw_pd_spots[self.bw_pd_k];
            for (self.bw_pd_i = level.bw_fz; self.bw_pd_i < level.players.size; self.bw_pd_i++)
            {
                self.bw_pd_p = level.players[self.bw_pd_i];
                if (!isdefined(self.bw_pd_p) || !isalive(self.bw_pd_p) || istrue(self.bw_pd_p.inlaststand))
                {
                    continue;
                }
                if (distance2d(self.bw_pd_p.origin, self.bw_pd_o) > self.bw_pd_rp || abs(self.bw_pd_p.origin[2] - self.bw_pd_o[2]) > 40)
                {
                    continue;
                }
                if (isdefined(self.bw_pd_p.bw_pd_cd) && self.bw_pd_p.bw_pd_cd > self.bw_pd_now)
                {
                    continue;
                }
                self.bw_pd_p.bw_pd_cd = self.bw_pd_now + 1000;
                self.bw_pd_p setvelocity(self.bw_pd_vel);
                if (self.bw_pd_safe > level.bw_fz)
                {
                    self.bw_pd_p bw_fu_gb_add("pad", 1.0, self.bw_pd_safe * 1000);
                }
                if (self.bw_pd_land > level.bw_fz)
                {
                    level.bw_pd_ls = spawnstruct();
                    level.bw_pd_ls thread bw_fu_pad_landing(self, self.bw_pd_p, self.bw_pd_land);
                }
            }
            if (self.bw_pd_pulse > level.bw_fz && (self.bw_pd_t % self.bw_pd_pe) < 1)
            {
                bw_fu_fx(level.bw_fu_fx_boom, self.bw_pd_o);
                self bw_fu_hurt(self.bw_pd_o, 120 * level.bw_fu_mr, 0.3, 0.03, "MOD_IMPACT", undefined);
            }
            if ((self.bw_pd_t % 5) >= 1)
            {
                continue;
            }
            self bw_fu_enemies(self.bw_pd_o, self.bw_pd_rz);
            self.bw_pd_list = self.bw_fe_list;
            for (self.bw_pd_i = level.bw_fz; self.bw_pd_i < self.bw_pd_list.size; self.bw_pd_i++)
            {
                self.bw_pd_z = self.bw_pd_list[self.bw_pd_i];
                if (!isdefined(self.bw_pd_z) || !isalive(self.bw_pd_z) || abs(self.bw_pd_z.origin[2] - self.bw_pd_o[2]) > 40)
                {
                    continue;
                }
                if (isdefined(self.bw_pd_z.bw_pd_cd) && self.bw_pd_z.bw_pd_cd > self.bw_pd_now)
                {
                    continue;
                }
                self.bw_pd_z.bw_pd_cd = self.bw_pd_now + 1000;
                self bw_fu_cut(self.bw_pd_z, 0.3, 0.03, "MOD_IMPACT");
            }
        }
    }
    bw_fu_fx_kill(self.bw_pd_fx);
    bw_fu_fx_kill(self.bw_pd_fx2);
    self.bw_pd_fx = undefined;
    self.bw_pd_fx2 = undefined;
}

// Air Mail (self = a struct): when the flung player is on the ground again (3 s at most), v% (bosses v/10%) and a 1 s
// freeze within 150
bw_fu_pad_landing(owner, p, v)
{
    self.owner = owner;
    self.p = p;
    self.v = v;
    wait 0.4;
    self.t = level.bw_fz;
    while (self.t < 30)
    {
        if (!isdefined(self.p) || !isalive(self.p))
        {
            return;
        }
        if (self.p isonground())
        {
            break;
        }
        self.t = self.t + 1;
        wait 0.1;
    }
    if (!isdefined(self.owner) || !isdefined(self.p))
    {
        return;
    }
    self.at = self.p.origin;
    bw_fu_fx(level.bw_fu_fx_boom, self.at);
    self.owner bw_fu_hurt(self.at, 150 * level.bw_fu_mr, self.v / 100.0, self.v / 1000.0, "MOD_IMPACT", undefined);
    self.owner bw_fu_slow_all(self.at, 150 * level.bw_fu_mr, 0.0001, 1, "bw_fu_pad", 1);
}

// ---------------------------------------------------------------- 12 BANK HEIST
// 20 s: your kills pay +100 (about triple). Augments are read at the kill (bw_fu_on_killed) from what is set here;
// Clean Escape = ignoreme + full give-back for v s when it ends.
bw_fu_heist()
{
    self.bw_bh_until = gettime() + int(20000 * level.bw_fu_md);
    self.bw_bh_head = bw_fu_x("heist_head_points");
    self.bw_bh_knife = bw_fu_x("heist_knife_points");
    self.bw_bh_team = bw_fu_x("heist_team");
    self.bw_bh_refill = level.bw_fz;
    if (bw_fu_x("heist_first_refill") > level.bw_fz)
    {
        self.bw_bh_refill = 1;
    }
    self.bw_bh_esc = bw_fu_x("heist_escape");
    bw_fu_fx(level.bw_fu_fx_cash, self.origin + (0, 0, 10));
    if (self.bw_bh_esc > level.bw_fz)
    {
        self thread bw_fu_heist_escape();
    }
}

bw_fu_heist_escape()
{
    self endon(#"disconnect");
    self notify("bw_fu_escape_new");
    self endon("bw_fu_escape_new");
    while (gettime() < self.bw_bh_until)
    {
        wait 0.25;
    }
    if (!isalive(self) || istrue(self.inlaststand))
    {
        return;
    }
    self bw_fu_shroud_for(self.bw_bh_esc * 1000);
    self bw_fu_gb_add("escape", 1.0, self.bw_bh_esc * 1000);
}

// ---------------------------------------------------------------- 13 THORN PATCH
// 12 s, 200 around the spot: zombies inside slowed and cut 4% a second (bosses 0.5%)
bw_fu_thorn()
{
    self endon(#"disconnect");
    bw_fu_fx_kill(self.bw_tp_fx);
    self.bw_tp_o = getclosestpointonnavmesh(self.origin);
    if (!isdefined(self.bw_tp_o))
    {
        self.bw_tp_o = self.origin;
    }
    self.bw_tp_fx = bw_fu_fx_keep(level.bw_fu_fx_gas, self.bw_tp_o + (0, 0, 4));
    self.bw_tp_t = level.bw_fz;
    self.bw_tp_max = int(12 * level.bw_fu_md);
    self.bw_tp_r = 200 * level.bw_fu_mr;
    while (self.bw_tp_t < self.bw_tp_max)
    {
        self bw_fu_slow_all(self.bw_tp_o, self.bw_tp_r, 0.45, 1.2, "bw_fu_thorn", level.bw_fz);
        self bw_fu_hurt(self.bw_tp_o, self.bw_tp_r, 0.04, 0.005, "MOD_ELEMENTAL_TOXIC", undefined);
        self.bw_tp_t = self.bw_tp_t + 1;
        wait 1;
    }
    bw_fu_fx_kill(self.bw_tp_fx);
    self.bw_tp_fx = undefined;
}

// ---------------------------------------------------------------- 14 TESLA STORM
// on use 20% within 250 (plain ones frozen 2 s); then 15 s: zombies within 200 of you or 40 of a wire (you to each
// survivor within 600) take 10% (bosses 1%) and are frozen 1 s, once a second each
bw_fu_tesla()
{
    self endon(#"disconnect");
    bw_fu_fx(level.bw_fu_fx_shock, self.origin + (0, 0, 40));
    self.bw_ts_r = level.bw_fu_mr;
    self.bw_ts_max = int(30 * level.bw_fu_md);
    self.bw_ts_near2 = (200 * self.bw_ts_r) * (200 * self.bw_ts_r);
    self.bw_ts_wire2 = (40 * self.bw_ts_r) * (40 * self.bw_ts_r);
    self bw_fu_hurt(self.origin, 250 * self.bw_ts_r, 0.2, 0.02, "MOD_ELEMENTAL_ELEC", level.bw_fu_fx_shock);
    self bw_fu_slow_all(self.origin, 250 * self.bw_ts_r, 0.0001, 2, "bw_fu_tesla", 1);
    self.bw_ts_t = level.bw_fz;
    while (self.bw_ts_t < self.bw_ts_max)
    {
        wait 0.5;
        self.bw_ts_t = self.bw_ts_t + 1;
        if (!isalive(self) || istrue(self.inlaststand))
        {
            break;
        }
        self.bw_ts_now = gettime();
        self.bw_ts_from = self.origin + (0, 0, 30);
        self.bw_ts_ends = [];
        for (self.bw_ts_i = level.bw_fz; self.bw_ts_i < level.players.size; self.bw_ts_i++)
        {
            self.bw_ts_p = level.players[self.bw_ts_i];
            if (!isdefined(self.bw_ts_p) || self.bw_ts_p == self || !isalive(self.bw_ts_p) || distance(self.bw_ts_p.origin, self.origin) > 600 * self.bw_ts_r)
            {
                continue;
            }
            self.bw_ts_ends[self.bw_ts_ends.size] = self.bw_ts_p.origin + (0, 0, 30);
            if ((self.bw_ts_t % 2) < 1)
            {
                bw_fu_fx(level.bw_fu_fx_shock, (self.bw_ts_from + self.bw_ts_p.origin + (0, 0, 30)) * 0.5);
            }
        }
        self bw_fu_enemies(self.origin, 640 * self.bw_ts_r);
        self.bw_ts_list = self.bw_fe_list;
        for (self.bw_ts_i = level.bw_fz; self.bw_ts_i < self.bw_ts_list.size; self.bw_ts_i++)
        {
            self.bw_ts_z = self.bw_ts_list[self.bw_ts_i];
            if (!isdefined(self.bw_ts_z) || !isalive(self.bw_ts_z))
            {
                continue;
            }
            if (isdefined(self.bw_ts_z.bw_ts_cd) && self.bw_ts_z.bw_ts_cd > self.bw_ts_now)
            {
                continue;
            }
            self.bw_ts_at = self.bw_ts_z.origin + (0, 0, 30);
            self.bw_ts_hit = distancesquared(self.bw_ts_at, self.bw_ts_from) <= self.bw_ts_near2;
            for (self.bw_ts_k = level.bw_fz; !self.bw_ts_hit && self.bw_ts_k < self.bw_ts_ends.size; self.bw_ts_k++)
            {
                if (self bw_fu_segd2(self.bw_ts_at, self.bw_ts_from, self.bw_ts_ends[self.bw_ts_k]) <= self.bw_ts_wire2)
                {
                    self.bw_ts_hit = 1;
                }
            }
            if (!self.bw_ts_hit)
            {
                continue;
            }
            self.bw_ts_z.bw_ts_cd = self.bw_ts_now + 1000;
            if (!self bw_fu_cut(self.bw_ts_z, 0.1, 0.01, "MOD_ELEMENTAL_ELEC") && isdefined(self.bw_ts_z) && isalive(self.bw_ts_z) && !bw_fu_big(self.bw_ts_z))
            {
                self.bw_ts_z effect_slow::slow("bw_fu_tesla", 0.0001, 1, self, undefined, undefined, "cold");
            }
        }
    }
}

// ---------------------------------------------------------------- 15 SMART MINE
// at your feet, armed after 1 s, 90 s life: once a zombie is within 90 it waits up to 1.5 s for a group (3 within 160,
// or a boss), then blows 3 times 0.6 s apart (two thirds of the Energy Mine blast each, radius 220).
// Augments: Four Count (blasts), Patient Fuse (wait), Sapper (boss multiplier), Shrapnel Pay (points per kill).
bw_fu_smine()
{
    self notify("bw_fu_smine_new");
    self endon("bw_fu_smine_new");
    self endon(#"disconnect");
    bw_fu_fx_kill(self.bw_sm_fx);
    self.bw_sm_spot = self.origin;
    self.bw_sm_fx = bw_fu_fx_keep(level.bw_fu_fx_lighty, self.bw_sm_spot + (0, 0, 4));
    self.bw_sm_blasts = 3;
    self.bw_sm_v = bw_fu_x("smine_blasts");
    if (self.bw_sm_v >= 1)
    {
        self.bw_sm_blasts = int(self.bw_sm_v);
    }
    self.bw_sm_wait = 1500;
    self.bw_sm_v = bw_fu_x("smine_wait");
    if (self.bw_sm_v > level.bw_fz)
    {
        self.bw_sm_wait = int(self.bw_sm_v * 1000);
    }
    self.bw_sm_bm = 1.0 + bw_fu_x("smine_boss") / 100.0;
    self.bw_sm_kp = bw_fu_x("smine_kill_points");
    wait 1;
    self.bw_sm_end = gettime() + int(90000 * level.bw_fu_md);
    self.bw_sm_r = level.bw_fu_mr;
    self.bw_sm_trig2 = (90 * self.bw_sm_r) * (90 * self.bw_sm_r);
    self.bw_sm_seen = level.bw_fz;
    self.bw_sm_go = level.bw_fz;
    while (!self.bw_sm_go && gettime() < self.bw_sm_end)
    {
        wait 0.25;
        self bw_fu_enemies(self.bw_sm_spot, 160 * self.bw_sm_r);
        self.bw_sm_list = self.bw_fe_list;
        self.bw_sm_near = level.bw_fz;
        self.bw_sm_boss = level.bw_fz;
        for (self.bw_sm_i = level.bw_fz; self.bw_sm_i < self.bw_sm_list.size; self.bw_sm_i++)
        {
            self.bw_sm_z = self.bw_sm_list[self.bw_sm_i];
            if (isdefined(self.bw_sm_z) && distancesquared(self.bw_sm_z.origin, self.bw_sm_spot) <= self.bw_sm_trig2)
            {
                self.bw_sm_near = self.bw_sm_near + 1;
                if (bw_fu_big(self.bw_sm_z))
                {
                    self.bw_sm_boss = 1;
                }
            }
        }
        if (self.bw_sm_near < 1)
        {
            self.bw_sm_seen = level.bw_fz;
            continue;
        }
        if (self.bw_sm_seen < 1)
        {
            self.bw_sm_seen = gettime();
        }
        if (self.bw_sm_list.size < 3 && !self.bw_sm_boss && gettime() - self.bw_sm_seen < self.bw_sm_wait)
        {
            continue;
        }
        self.bw_sm_go = 1;
    }
    bw_fu_fx_kill(self.bw_sm_fx);
    self.bw_sm_fx = undefined;
    if (!self.bw_sm_go)
    {
        return;
    }
    self.bw_sm_dmg = int((1500 + 300 * bw_fu_round()) * 2 / 3);
    self.bw_sm_b = level.bw_fz;
    while (self.bw_sm_b < self.bw_sm_blasts)
    {
        bw_fu_fx(level.bw_fu_fx_boom, self.bw_sm_spot);
        earthquake(0.3, 0.5, self.bw_sm_spot, 440);
        self bw_fu_hurt_flat(self.bw_sm_spot, 220 * self.bw_sm_r, self.bw_sm_dmg, "MOD_EXPLOSIVE", undefined, self.bw_sm_bm);
        if (self.bw_sm_kp > level.bw_fz)
        {
            self bw_fu_pts(self.bw_sm_kp * self.bw_hf_dead.size);
        }
        self.bw_sm_b = self.bw_sm_b + 1;
        if (self.bw_sm_b < self.bw_sm_blasts)
        {
            wait 0.6;
        }
    }
}

// ---------------------------------------------------------------- 16 BRAWLER AURA
// a shove on use (15% within 180, plain ones frozen 1 s); 12 s: 30% of every hit you take comes back, the zombie that
// hits you loses 10% (once a second, nearest within 120), kills near you heal the killer (BO3: wall armor repair).
// Augments: Wild Swing, Counterpunch, Rallying Cry, Field Repair (at the kill), Bruiser (bw_am_on_damage), Iron Jaw.
bw_fu_brawl()
{
    self endon(#"disconnect");
    self.bw_ba_until = gettime() + int(12000 * level.bw_fu_md);
    self.bw_ba_r = level.bw_fu_mr;
    self.bw_ba_kh = bw_fu_x("brawl_kill_heal");
    self.bw_ba_melee = bw_fu_x("brawl_melee");
    self.bw_ba_share = 0.3;
    self.bw_ba_v = bw_fu_x("brawl_guard");
    if (self.bw_ba_v > level.bw_fz)
    {
        self.bw_ba_share = self.bw_ba_v / 100.0;
    }
    self.bw_ba_cp = 0.1;
    self.bw_ba_v = bw_fu_x("brawl_counter");
    if (self.bw_ba_v > level.bw_fz)
    {
        self.bw_ba_cp = self.bw_ba_v / 100.0;
    }
    self.bw_ba_sr = 180;
    self.bw_ba_sp = 0.15;
    self.bw_ba_v = bw_fu_x("brawl_shove");
    if (self.bw_ba_v > level.bw_fz)
    {
        self.bw_ba_sr = 300;
        self.bw_ba_sp = self.bw_ba_v / 100.0;
    }
    bw_fu_fx(level.bw_fu_fx_boom, self.origin);
    self bw_fu_hurt(self.origin, self.bw_ba_sr * self.bw_ba_r, self.bw_ba_sp, self.bw_ba_sp / 10.0, "MOD_IMPACT", undefined);
    self bw_fu_slow_all(self.origin, self.bw_ba_sr * self.bw_ba_r, 0.0001, 1, "bw_fu_brawl", 1);
    self.bw_ba_v = bw_fu_x("brawl_rally");
    if (self.bw_ba_v > level.bw_fz)
    {
        for (self.bw_ba_i = level.bw_fz; self.bw_ba_i < level.players.size; self.bw_ba_i++)
        {
            self.bw_ba_p = level.players[self.bw_ba_i];
            if (isdefined(self.bw_ba_p) && isalive(self.bw_ba_p) && distance(self.bw_ba_p.origin, self.origin) <= 400)
            {
                self.bw_ba_p bw_fu_gb_add("rally", 1.0, self.bw_ba_v * 1000);
            }
        }
    }
    if (isdefined(self.bw_ba_running))
    {
        return;
    }
    self.bw_ba_running = 1;
    self.bw_ba_last = self.health;
    while (gettime() < self.bw_ba_until)
    {
        waitframe();
        if (!isalive(self) || istrue(self.inlaststand))
        {
            break;
        }
        if (isdefined(self.health) && isdefined(self.bw_ba_last) && self.health >= 1 && self.health < self.bw_ba_last)
        {
            self.bw_ba_loss = self.bw_ba_last - self.health;
            self.health = int(self.health + self.bw_ba_loss * self.bw_ba_share);
            if (!isdefined(self.bw_ba_hb) || self.bw_ba_hb <= gettime())
            {
                self.bw_ba_hb = gettime() + 1000;
                self bw_fu_nearest(self.origin, 120 * self.bw_ba_r, level.bw_fz);
                if (isdefined(self.bw_fn_best))
                {
                    self bw_fu_cut(self.bw_fn_best, self.bw_ba_cp, self.bw_ba_cp / 10.0, "MOD_IMPACT");
                }
            }
        }
        self.bw_ba_last = self.health;
    }
    self.bw_ba_running = undefined;
    self.bw_ba_until = level.bw_fz;
}

// ---------------------------------------------------------------- 17 DARK FLARE
// 6 s: a beam from your eyes where you aim (800 long, 56 wide), every 0.25 s 18% (bosses 2%) to zombies in it that
// have a clear line to you
bw_fu_flare()
{
    self endon(#"disconnect");
    bw_fu_fx(level.bw_fu_fx_void, self.origin + (0, 0, 48));
    self.bw_df_t = level.bw_fz;
    self.bw_df_max = int(24 * level.bw_fu_md);
    self.bw_df_len = 800 * level.bw_fu_mr;
    self.bw_df_w2 = (56 * level.bw_fu_mr) * (56 * level.bw_fu_mr);
    while (self.bw_df_t < self.bw_df_max)
    {
        if (!isalive(self) || istrue(self.inlaststand))
        {
            break;
        }
        self.bw_df_from = self geteye();
        self.bw_df_fwd = anglestoforward(self getplayerangles());
        if (isdefined(self.bw_df_from) && isdefined(self.bw_df_fwd))
        {
            self.bw_df_to = self.bw_df_from + self.bw_df_fwd * self.bw_df_len;
            if ((self.bw_df_t % 2) < 1)
            {
                bw_fu_fx(level.bw_fu_fx_void, (self.bw_df_from + self.bw_df_to) * 0.5);
                bw_fu_fx(level.bw_fu_fx_void, self.bw_df_to);
            }
            self bw_fu_enemies(self.bw_df_from, self.bw_df_len + 20);
            self.bw_df_list = self.bw_fe_list;
            for (self.bw_df_i = level.bw_fz; self.bw_df_i < self.bw_df_list.size; self.bw_df_i++)
            {
                self.bw_df_z = self.bw_df_list[self.bw_df_i];
                if (!isdefined(self.bw_df_z) || !isalive(self.bw_df_z))
                {
                    continue;
                }
                self.bw_df_at = self.bw_df_z.origin + (0, 0, 42);
                if (self bw_fu_segd2(self.bw_df_at, self.bw_df_from, self.bw_df_to) > self.bw_df_w2)
                {
                    continue;
                }
                if (!sighttracepassed(self.bw_df_from, self.bw_df_at, level.bw_fz, self))
                {
                    continue;
                }
                self bw_fu_cut(self.bw_df_z, 0.18, 0.02, "MOD_UNKNOWN");
            }
        }
        self.bw_df_t = self.bw_df_t + 1;
        wait 0.25;
    }
}

// ---------------------------------------------------------------- 18 FROST BLAST
// burst: 30% within 260 (bosses 3%), plain ones frozen 2 s; then a 10 s dome (240): 10% + frozen 1 s, once a second each
bw_fu_frost()
{
    self endon(#"disconnect");
    self.bw_fb_o = self.origin;
    bw_fu_fx(level.bw_fu_fx_frost, self.bw_fb_o);
    self.bw_fb_r = level.bw_fu_mr;
    self.bw_fb_max = int(20 * level.bw_fu_md);
    self bw_fu_hurt(self.bw_fb_o, 260 * self.bw_fb_r, 0.3, 0.03, "MOD_ELEMENTAL_COLD", undefined);
    self bw_fu_slow_all(self.bw_fb_o, 260 * self.bw_fb_r, 0.0001, 2, "bw_fu_frost", 1);
    bw_fu_fx_kill(self.bw_fb_fx);
    self.bw_fb_fx = bw_fu_fx_keep(level.bw_fu_fx_ice, self.bw_fb_o + (0, 0, 2));
    self.bw_fb_t = level.bw_fz;
    while (self.bw_fb_t < self.bw_fb_max)
    {
        wait 0.5;
        self.bw_fb_t = self.bw_fb_t + 1;
        self.bw_fb_now = gettime();
        self bw_fu_enemies(self.bw_fb_o, 240 * self.bw_fb_r);
        self.bw_fb_list = self.bw_fe_list;
        for (self.bw_fb_i = level.bw_fz; self.bw_fb_i < self.bw_fb_list.size; self.bw_fb_i++)
        {
            self.bw_fb_z = self.bw_fb_list[self.bw_fb_i];
            if (!isdefined(self.bw_fb_z) || !isalive(self.bw_fb_z))
            {
                continue;
            }
            if (isdefined(self.bw_fb_z.bw_fb_cd) && self.bw_fb_z.bw_fb_cd > self.bw_fb_now)
            {
                continue;
            }
            self.bw_fb_z.bw_fb_cd = self.bw_fb_now + 1000;
            if (!self bw_fu_cut(self.bw_fb_z, 0.1, 0.01, "MOD_ELEMENTAL_COLD") && isdefined(self.bw_fb_z) && isalive(self.bw_fb_z) && !bw_fu_big(self.bw_fb_z))
            {
                self.bw_fb_z effect_slow::slow("bw_fu_frost", 0.0001, 1, self, undefined, undefined, "cold");
            }
        }
    }
    bw_fu_fx_kill(self.bw_fb_fx);
    self.bw_fb_fx = undefined;
    bw_fu_fx(level.bw_fu_fx_frost, self.bw_fb_o);
}

// ---------------------------------------------------------------- kills (self = the AI that died)
// field upgrades: BANK HEIST +100 a kill (+ its augments), FRENZIED GUARD heal, BRAWLER AURA heal, the use_kill_*
// timers; ammo mods: the kill-side augments of the current pick (only real players)
bw_fu_on_killed(params)
{
    level.bw_fk_p = params;
    if (!isdefined(level.bw_fz) || !isdefined(level.bw_fk_p) || !isdefined(level.bw_fk_p.eattacker))
    {
        return;
    }
    level.bw_fk_a = level.bw_fk_p.eattacker;
    if (!isplayer(level.bw_fk_a) && isdefined(level.bw_fk_a.owner) && isplayer(level.bw_fk_a.owner))
    {
        level.bw_fk_a = level.bw_fk_a.owner;
    }
    if (!isplayer(level.bw_fk_a))
    {
        return;
    }
    level.bw_fk_now = gettime();
    level.bw_fk_mod = level.bw_fk_p.smeansofdeath;
    level.bw_fk_melee = level.bw_fk_mod === "MOD_MELEE";
    level.bw_fk_head = level.bw_fk_mod === "MOD_HEAD_SHOT" || level.bw_fk_p.shitloc === "head" || level.bw_fk_p.shitloc === "helmet";
    level.bw_fk_o = self.origin;

    // the "a kill while it runs" timers
    if (isdefined(level.bw_fk_a.bw_uk_until) && level.bw_fk_a.bw_uk_until > level.bw_fk_now)
    {
        if (level.bw_fk_a.bw_uk_pts > level.bw_fz)
        {
            level.bw_fk_a bw_fu_pts(level.bw_fk_a.bw_uk_pts);
        }
        if (level.bw_fk_a.bw_uk_ammo > level.bw_fz)
        {
            level.bw_fk_a bw_fu_clip(level.bw_fk_a.bw_uk_ammo, level.bw_fz);
        }
        if (level.bw_fk_a.bw_uk_heal > level.bw_fz)
        {
            level.bw_fk_a bw_fu_heal(level.bw_fk_a.bw_uk_heal);
        }
    }
    // BANK HEIST
    if (isdefined(level.bw_fk_a.bw_bh_until) && level.bw_fk_a.bw_bh_until > level.bw_fk_now)
    {
        level.bw_fk_a bw_fu_pts(100 * level.bw_fu_mp);
        if (level.bw_fk_head && level.bw_fk_a.bw_bh_head > level.bw_fz)
        {
            level.bw_fk_a bw_fu_pts(level.bw_fk_a.bw_bh_head);
        }
        if (level.bw_fk_melee && level.bw_fk_a.bw_bh_knife > level.bw_fz)
        {
            level.bw_fk_a bw_fu_pts(level.bw_fk_a.bw_bh_knife);
        }
        if (level.bw_fk_a.bw_bh_refill)
        {
            level.bw_fk_a.bw_bh_refill = level.bw_fz;
            level.bw_fk_a bw_fu_clip(1, 1);
        }
    }
    if (isdefined(level.bw_fk_a.bw_fg_until) && level.bw_fk_a.bw_fg_until > level.bw_fk_now && isdefined(level.bw_fk_a.maxhealth))
    {
        level.bw_fk_a bw_fu_heal(int(level.bw_fk_a.maxhealth * 0.1 * level.bw_fu_mp));
    }
    if (isdefined(level.players))
    {
        level.bw_fk_bdone = level.bw_fz;
        level.bw_fk_tdone = level.bw_fz;
        for (level.bw_fk_i = level.bw_fz; level.bw_fk_i < level.players.size; level.bw_fk_i++)
        {
            level.bw_fk_b = level.players[level.bw_fk_i];
            if (!isdefined(level.bw_fk_b))
            {
                continue;
            }
            // BANK HEIST Split the Take: a kill near someone else's heist pays the killer too
            if (!level.bw_fk_tdone && level.bw_fk_b != level.bw_fk_a && isdefined(level.bw_fk_b.bw_bh_until) && level.bw_fk_b.bw_bh_until > level.bw_fk_now
                && isdefined(level.bw_fk_b.bw_bh_team) && level.bw_fk_b.bw_bh_team > level.bw_fz
                && distance(level.bw_fk_b.origin, level.bw_fk_a.origin) <= level.bw_fk_b.bw_bh_team)
            {
                level.bw_fk_tdone = 1;
                level.bw_fk_a bw_fu_pts(100 * level.bw_fu_mp);
            }
            // BRAWLER AURA: a kill by a survivor within 400 of a brawler heals that survivor 25 (melee kills 50)
            if (level.bw_fk_bdone || !isdefined(level.bw_fk_b.bw_ba_until) || level.bw_fk_b.bw_ba_until <= level.bw_fk_now)
            {
                continue;
            }
            if (distance(level.bw_fk_b.origin, level.bw_fk_a.origin) > 400 * level.bw_fu_mr)
            {
                continue;
            }
            level.bw_fk_bdone = 1;
            level.bw_fk_h = 25;
            if (level.bw_fk_b == level.bw_fk_a && level.bw_fk_melee)
            {
                level.bw_fk_h = 50;
            }
            if (isdefined(level.bw_fk_b.bw_ba_kh) && level.bw_fk_b.bw_ba_kh > level.bw_fz)
            {
                level.bw_fk_h = level.bw_fk_h * (1.0 + level.bw_fk_b.bw_ba_kh / 50.0);
            }
            level.bw_fk_a bw_fu_heal(int(level.bw_fk_h * level.bw_fu_mp));
        }
    }

    // ammo mod kill augments (real players only)
    if (isbot(level.bw_fk_a) || isdefined(level.bw_fk_a.bw_is_bot) || !isdefined(level.bw_am_bpick))
    {
        return;
    }
    level.bw_fk_am = level.bw_am_bpick;
    if (level.bw_fk_am == 1)
    {
        // FINAL NAIL: the nail turned the hit into this kill this frame
        if (isdefined(self.bw_am_exec_at) && self.bw_am_exec_at == level.bw_fk_now)
        {
            level.bw_fk_a bw_am_exec_kill();
        }
    }
    else if (level.bw_fk_am == 2)
    {
        if (isdefined(self.bw_am_crowd_n))
        {
            level.bw_fk_v = bw_am_x("crowd_kill_points");
            if (level.bw_fk_v > level.bw_fz && self.bw_am_crowd_n >= 5)
            {
                level.bw_fk_a bw_fu_pts(level.bw_fk_v);
            }
            level.bw_fk_v = bw_am_x("crowd_kill_guard");
            if (level.bw_fk_v > level.bw_fz)
            {
                if (!isdefined(level.bw_fk_a.bw_rk_until) || level.bw_fk_a.bw_rk_until <= level.bw_fk_now)
                {
                    level.bw_fk_a.bw_rk_stacks = level.bw_fz;
                }
                if (level.bw_fk_a.bw_rk_stacks < 5)
                {
                    level.bw_fk_a.bw_rk_stacks = level.bw_fk_a.bw_rk_stacks + 1;
                }
                level.bw_fk_a.bw_rk_until = level.bw_fk_now + 5000;
                level.bw_fk_a bw_fu_gb_add("rock", level.bw_fk_a.bw_rk_stacks * level.bw_fk_v / 100.0, 5000);
            }
        }
    }
    else if (level.bw_fk_am == 3)
    {
        if (bw_am_x("brand_after_kill") > level.bw_fz)
        {
            level.bw_fk_a.bw_am_bak = 1;
        }
        if (isdefined(self.bw_am_brand) && self.bw_am_brand > level.bw_fk_now)
        {
            level.bw_fk_v = bw_am_x("brand_kill_points");
            if (level.bw_fk_v > level.bw_fz)
            {
                level.bw_fk_a bw_fu_pts(level.bw_fk_v);
            }
            level.bw_fk_v = bw_am_x("brand_chain");
            if (level.bw_fk_v > level.bw_fz)
            {
                level.bw_fk_a.bw_fn_skip = self;
                level.bw_fk_a bw_fu_nearest(level.bw_fk_o, level.bw_fk_v * level.bw_am_mrd, level.bw_fz);
                level.bw_fk_a.bw_fn_skip = undefined;
                if (isdefined(level.bw_fk_a.bw_fn_best))
                {
                    level.bw_fk_a.bw_fn_best.bw_am_brand = level.bw_fk_now + bw_am_brand_ms();
                    bw_fu_fx(level.bw_fu_fx_shroud, level.bw_fk_a.bw_fn_best.origin + (0, 0, 60));
                }
            }
        }
    }
    else if (level.bw_fk_am == 4)
    {
        if (level.bw_fk_melee && isdefined(self.bw_am_rot) && self.bw_am_rot > level.bw_fk_now)
        {
            level.bw_fk_v = bw_am_x("rot_knife_points");
            if (level.bw_fk_v > level.bw_fz)
            {
                level.bw_fk_a bw_fu_pts(level.bw_fk_v);
            }
            level.bw_fk_v = bw_am_x("rot_knife_ammo");
            if (level.bw_fk_v > level.bw_fz)
            {
                level.bw_fk_a bw_fu_clip(level.bw_fk_v, level.bw_fz);
            }
            level.bw_fk_v = bw_am_x("rot_knife_heal");
            if (level.bw_fk_v > level.bw_fz)
            {
                level.bw_fk_a bw_fu_heal(level.bw_fk_v);
            }
            level.bw_fk_v = bw_am_x("rot_burst");
            if (level.bw_fk_v > level.bw_fz)
            {
                bw_fu_fx(level.bw_fu_fx_gas, level.bw_fk_o);
                level.bw_fk_s = spawnstruct();
                level.bw_fk_s thread bw_fu_later_hurt(level.bw_fk_a, level.bw_fk_o, 100 * level.bw_am_mrd, level.bw_fk_v / 100.0, level.bw_fk_v / 1000.0, "MOD_ELEMENTAL_TOXIC", 1);
            }
        }
    }
    else if (level.bw_fk_am == 5)
    {
        if (distance(level.bw_fk_o, level.bw_fk_a.origin) <= 200 * level.bw_am_mrd)
        {
            level.bw_fk_v = bw_am_x("close_kill_ammo");
            if (level.bw_fk_v > level.bw_fz)
            {
                level.bw_fk_a bw_fu_clip(level.bw_fk_v, level.bw_fz);
            }
            level.bw_fk_v = bw_am_x("close_kill_points");
            if (level.bw_fk_v > level.bw_fz)
            {
                level.bw_fk_a bw_fu_pts(level.bw_fk_v);
            }
            level.bw_fk_v = bw_am_x("close_kill_heal");
            if (level.bw_fk_v > level.bw_fz)
            {
                level.bw_fk_a bw_fu_heal(level.bw_fk_v);
            }
        }
    }
    else if (level.bw_fk_am == 6)
    {
        // OPENING HAND: the first-hit bonus was used on this zombie this frame = a first-hit kill
        if (isdefined(self.bw_am_open_at) && self.bw_am_open_at == level.bw_fk_now)
        {
            level.bw_fk_v = bw_am_x("open_kill_points");
            if (level.bw_fk_v > level.bw_fz)
            {
                level.bw_fk_a bw_fu_pts(level.bw_fk_v);
            }
            if (bw_am_x("open_domino") > level.bw_fz)
            {
                level.bw_fk_a.bw_am_dom = 1;
            }
            level.bw_fk_v = bw_am_x("open_kill_splash");
            if (level.bw_fk_v > level.bw_fz)
            {
                level.bw_fk_s = spawnstruct();
                level.bw_fk_s thread bw_fu_later_hurt(level.bw_fk_a, level.bw_fk_o, 80 * level.bw_am_mrd, level.bw_fk_v / 100.0, level.bw_fk_v / 1000.0, "MOD_UNKNOWN", 1);
            }
        }
    }
}

// self = player: FINAL NAIL execution kill augments (Nail Pay, Nail Spray, Neat Finish, Grave Count, Rusty Nail)
bw_am_exec_kill()
{
    self.bw_ex_v = bw_am_x("exec_points");
    if (self.bw_ex_v > level.bw_fz)
    {
        self bw_fu_pts(self.bw_ex_v);
    }
    self.bw_ex_v = bw_am_x("exec_heal");
    if (self.bw_ex_v > level.bw_fz)
    {
        self bw_fu_heal(self.bw_ex_v);
    }
    self.bw_ex_v = bw_am_x("exec_ammo");
    if (self.bw_ex_v > level.bw_fz)
    {
        self bw_fu_clip(self.bw_ex_v, level.bw_fz);
    }
    self.bw_ex_v = bw_am_x("exec_refill_every");
    if (self.bw_ex_v >= 1)
    {
        if (!isdefined(self.bw_ex_n))
        {
            self.bw_ex_n = level.bw_fz;
        }
        self.bw_ex_n = self.bw_ex_n + 1;
        if (self.bw_ex_n >= self.bw_ex_v)
        {
            self.bw_ex_n = level.bw_fz;
            self bw_fu_clip(1, 1);
        }
    }
    self.bw_ex_v = bw_am_x("exec_splash");
    if (self.bw_ex_v > level.bw_fz)
    {
        level.bw_ex_s = spawnstruct();
        level.bw_ex_s thread bw_fu_later_hurt(self, level.bw_fk_o, 100 * level.bw_am_mrd, self.bw_ex_v / 100.0, self.bw_ex_v / 1000.0, "MOD_UNKNOWN", 1);
    }
}

// RUNE BRAND length (Long Rune: v seconds)
bw_am_brand_ms()
{
    level.bw_bm_v = bw_am_x("brand_duration");
    if (level.bw_bm_v > level.bw_fz)
    {
        return int(level.bw_bm_v * 1000);
    }
    return 5000;
}

// ---------------------------------------------------------------- AMMO MODS: zombie damage (self = the zombie)
// Returns -1 = leave the damage alone, else the damage to deal (zm_blackwing_rules / cursed_reimagined convention).
bw_am_on_damage(ds)
{
    self.bw_am_ds = ds;
    if (!isdefined(level.bw_fz) || !isdefined(self.bw_am_ds) || !isdefined(self.bw_am_ds.idamage) || self.bw_am_ds.idamage < 1)
    {
        return -1;
    }
    self.bw_am_atk = self.bw_am_ds.eattacker;
    if (!isdefined(self.bw_am_atk) || !isplayer(self.bw_am_atk) || isbot(self.bw_am_atk) || isdefined(self.bw_am_atk.bw_is_bot))
    {
        return -1;
    }
    self.bw_am_now = gettime();
    self.bw_am_mult = 1.0;
    self.bw_am_nail = level.bw_fz;
    self.bw_am_splash = level.bw_fz;
    self.bw_am_mod = self.bw_am_ds.smeansofdeath;
    self.bw_am_hs = self.bw_am_mod === "MOD_HEAD_SHOT" || self.bw_am_ds.shitloc === "head" || self.bw_am_ds.shitloc === "helmet";
    // the marks count for every real player's hit: branded +20%, rotting x3 to knife hits, Lockdown Brittle / Hard Lock
    if (isdefined(self.bw_am_brand) && self.bw_am_brand > self.bw_am_now)
    {
        self.bw_am_mult = self.bw_am_mult * (1.0 + 0.2 * level.bw_am_mdm);
    }
    if (self.bw_am_mod === "MOD_MELEE" && isdefined(self.bw_am_rot) && self.bw_am_rot > self.bw_am_now)
    {
        self.bw_am_mult = self.bw_am_mult * (1.0 + 2 * level.bw_am_mdm);
    }
    if (isdefined(self.bw_lk_brit) && self.bw_lk_brit > self.bw_am_now)
    {
        self.bw_am_mult = self.bw_am_mult * self.bw_lk_brm;
    }
    if (isdefined(self.bw_lk_boss) && self.bw_lk_boss > self.bw_am_now)
    {
        self.bw_am_mult = self.bw_am_mult * self.bw_lk_bbm;
    }
    // BRAWLER AURA Bruiser: your knife hits while it runs
    if (self.bw_am_mod === "MOD_MELEE" && isdefined(self.bw_am_atk.bw_ba_until) && self.bw_am_atk.bw_ba_until > self.bw_am_now
        && isdefined(self.bw_am_atk.bw_ba_melee) && self.bw_am_atk.bw_ba_melee > level.bw_fz)
    {
        self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_atk.bw_ba_melee / 100.0);
    }
    self.bw_am_id = level.bw_am_bpick;
    if (isdefined(self.bw_am_id) && self.bw_am_id >= 1 && isdefined(self.bw_am_mod)
        && (self.bw_am_mod === "MOD_HEAD_SHOT" || utility::isbulletdamage(self.bw_am_mod)))
    {
        if (self.bw_am_id == 1)
        {
            self.bw_am_nail = 1;
            // Boss Nail: a boss / elite under 20% health takes more
            self.bw_am_v = bw_am_x("boss_low_damage");
            if (self.bw_am_v > level.bw_fz && bw_fu_big(self) && isdefined(self.maxhealth) && self.health * 100 < self.maxhealth * 20)
            {
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_v / 100.0);
            }
        }
        else if (self.bw_am_id == 2)
        {
            // ROCKFALL ROUNDS: +6% for every other zombie within 200 of this one, +60% at most
            self.bw_am_n = level.bw_fz;
            self.bw_am_all = getaiarrayinradius(self.origin, 200 * level.bw_am_mrd);
            if (isdefined(self.bw_am_all))
            {
                for (self.bw_am_i = level.bw_fz; self.bw_am_i < self.bw_am_all.size; self.bw_am_i++)
                {
                    self.bw_am_e = self.bw_am_all[self.bw_am_i];
                    if (isdefined(self.bw_am_e) && self.bw_am_e != self && (self.bw_am_atk bw_fu_is_enemy(self.bw_am_e)))
                    {
                        self.bw_am_n = self.bw_am_n + 1;
                    }
                }
            }
            if (self.bw_am_hs)
            {
                self.bw_am_n = self.bw_am_n + bw_am_x("crowd_head_bonus");
            }
            self.bw_am_crowd_n = self.bw_am_n;
            self.bw_am_v = bw_am_x("crowd_double");
            if (self.bw_am_v >= 1 && self.bw_am_n >= self.bw_am_v)
            {
                self.bw_am_mult = self.bw_am_mult * 2;
            }
            else if (self.bw_am_n >= 1)
            {
                self.bw_am_b = self.bw_am_n * 0.06;
                if (self.bw_am_b > 0.6)
                {
                    self.bw_am_b = 0.6;
                }
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_b * level.bw_am_mdm);
            }
            self.bw_am_v = bw_am_x("crowd_cap_bonus");
            if (self.bw_am_v > level.bw_fz && self.bw_am_n >= 10)
            {
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_v / 100.0);
            }
            self.bw_am_v = bw_am_x("lone_damage");
            if (self.bw_am_v > level.bw_fz && self.bw_am_n < 1)
            {
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_v / 100.0);
            }
            self.bw_am_v = bw_am_x("crowd_splash");
            if (self.bw_am_v > level.bw_fz && self.bw_am_n >= 10)
            {
                self.bw_am_splash = self.bw_am_v;
            }
        }
        else if (self.bw_am_id == 3)
        {
            // RUNE BRAND: 20% a hit to brand it for 5 s (Sure Mark: headshots always; Wolf Rune: the hit after a kill)
            self.bw_am_go = randomint(100) < 20 * level.bw_am_mch;
            if (self.bw_am_hs && bw_am_x("brand_on_headshot") > level.bw_fz)
            {
                self.bw_am_go = 1;
            }
            if (isdefined(self.bw_am_atk.bw_am_bak))
            {
                self.bw_am_atk.bw_am_bak = undefined;
                self.bw_am_go = 1;
            }
            if (self.bw_am_go)
            {
                if (!isdefined(self.bw_am_brand) || self.bw_am_brand <= self.bw_am_now)
                {
                    bw_fu_fx(level.bw_fu_fx_shroud, self.origin + (0, 0, 60));
                }
                self.bw_am_brand = self.bw_am_now + bw_am_brand_ms();
            }
            self.bw_am_v = bw_am_x("boss_damage");
            if (self.bw_am_v > level.bw_fz && bw_fu_big(self))
            {
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_v / 100.0);
            }
        }
        else if (self.bw_am_id == 4)
        {
            // ROT ROUNDS: rots 4 s (Deep Rot: v s); Soft Flesh: gun hits on a rotting one
            self.bw_am_v = bw_am_x("rot_gun_damage");
            if (self.bw_am_v > level.bw_fz && isdefined(self.bw_am_rot) && self.bw_am_rot > self.bw_am_now)
            {
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_v / 100.0);
            }
            self.bw_am_rms = 4000;
            self.bw_am_v = bw_am_x("rot_duration");
            if (self.bw_am_v > level.bw_fz)
            {
                self.bw_am_rms = int(self.bw_am_v * 1000);
            }
            self.bw_am_rot = self.bw_am_now + self.bw_am_rms;
            self.bw_am_v = bw_am_x("rot_spread");
            if (self.bw_am_v > level.bw_fz && randomint(100) < self.bw_am_v)
            {
                self.bw_am_atk.bw_fn_skip = self;
                self.bw_am_atk bw_fu_nearest(self.origin, 100 * level.bw_am_mrd, level.bw_fz);
                self.bw_am_atk.bw_fn_skip = undefined;
                if (isdefined(self.bw_am_atk.bw_fn_best))
                {
                    self.bw_am_atk.bw_fn_best.bw_am_rot = self.bw_am_now + self.bw_am_rms;
                }
            }
        }
        else if (self.bw_am_id == 5)
        {
            // RIOT ROUNDS: +50% within 200 of the shooter, down to nothing at 600
            self.bw_am_dist = distance(self.bw_am_atk.origin, self.origin);
            self.bw_am_near = 200 * level.bw_am_mrd;
            self.bw_am_far = 600 * level.bw_am_mrd;
            if (self.bw_am_dist < self.bw_am_far)
            {
                self.bw_am_b = 0.5;
                if (self.bw_am_dist > self.bw_am_near)
                {
                    self.bw_am_b = 0.5 * (self.bw_am_far - self.bw_am_dist) / (self.bw_am_far - self.bw_am_near);
                }
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_b * level.bw_am_mdm);
            }
            self.bw_am_v = bw_am_x("point_blank_damage");
            if (self.bw_am_v > level.bw_fz && self.bw_am_dist <= 100)
            {
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_v / 100.0);
            }
            self.bw_am_v = bw_am_x("mid_damage");
            if (self.bw_am_v > level.bw_fz && self.bw_am_dist > self.bw_am_near && self.bw_am_dist <= self.bw_am_near * 1.5)
            {
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_v / 100.0);
            }
            self.bw_am_v = bw_am_x("close_boss_damage");
            if (self.bw_am_v > level.bw_fz && self.bw_am_dist <= self.bw_am_near && bw_fu_big(self))
            {
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_v / 100.0);
            }
            // Blunder: every v-th hit within 100 freezes a plain zombie 1 s
            self.bw_am_v = bw_am_x("close_hold");
            if (self.bw_am_v >= 1 && self.bw_am_dist <= 100)
            {
                if (!isdefined(self.bw_am_atk.bw_rh_n))
                {
                    self.bw_am_atk.bw_rh_n = level.bw_fz;
                }
                self.bw_am_atk.bw_rh_n = self.bw_am_atk.bw_rh_n + 1;
                if (self.bw_am_atk.bw_rh_n >= self.bw_am_v)
                {
                    self.bw_am_atk.bw_rh_n = level.bw_fz;
                    if (!bw_fu_big(self))
                    {
                        self effect_slow::slow("bw_am_riot", 0.0001, 1, self.bw_am_atk, undefined, undefined, "cold");
                    }
                }
            }
        }
        else if (self.bw_am_id == 6)
        {
            // OPENING HAND: each player's first hit (all pellets of that shot) on each zombie x2
            if (!isdefined(self.bw_am_open))
            {
                self.bw_am_open = [];
                self.bw_am_hits = [];
                self.bw_am_hit_at = [];
            }
            self.bw_am_num = self.bw_am_atk getentitynumber();
            // Next Card: the second hit (another shot) of this player on this zombie
            if (!isdefined(self.bw_am_hits[self.bw_am_num]))
            {
                self.bw_am_hits[self.bw_am_num] = level.bw_fz;
                self.bw_am_hit_at[self.bw_am_num] = -1;
            }
            if (self.bw_am_hit_at[self.bw_am_num] != self.bw_am_now)
            {
                self.bw_am_hit_at[self.bw_am_num] = self.bw_am_now;
                self.bw_am_hits[self.bw_am_num] = self.bw_am_hits[self.bw_am_num] + 1;
            }
            self.bw_am_v = bw_am_x("second_hit_damage");
            if (self.bw_am_v > level.bw_fz && self.bw_am_hits[self.bw_am_num] == 2)
            {
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_v / 100.0);
            }
            if (!isdefined(self.bw_am_open[self.bw_am_num]) || self.bw_am_open[self.bw_am_num] == self.bw_am_now)
            {
                self.bw_am_open[self.bw_am_num] = self.bw_am_now;
                self.bw_am_open_at = self.bw_am_now;
                self.bw_am_mult = self.bw_am_mult * (1.0 + level.bw_am_mdm);
                self.bw_am_v = bw_am_x("open_head_damage");
                if (self.bw_am_v > level.bw_fz && self.bw_am_hs)
                {
                    self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_v / 100.0);
                }
                // Domino: after a first-hit kill, the next first hit (another zombie) x v more
                self.bw_am_v = bw_am_x("open_domino");
                if (self.bw_am_v > level.bw_fz && isdefined(self.bw_am_atk.bw_am_dom) && !(self.bw_am_atk.bw_am_dom_on === self))
                {
                    self.bw_am_atk.bw_am_dom = undefined;
                    self.bw_am_mult = self.bw_am_mult * self.bw_am_v;
                }
                self.bw_am_atk.bw_am_dom_on = self;
                self.bw_am_v = bw_am_x("open_ammo");
                if (self.bw_am_v > level.bw_fz && randomint(100) < self.bw_am_v)
                {
                    self.bw_am_atk bw_fu_clip(1, level.bw_fz);
                }
            }
            // Boss Opener: a boss / elite, once every 20 s for each player
            self.bw_am_v = bw_am_x("open_boss");
            if (self.bw_am_v > level.bw_fz && bw_fu_big(self)
                && (!isdefined(self.bw_am_atk.bw_ob_at) || self.bw_am_atk.bw_ob_at <= self.bw_am_now))
            {
                self.bw_am_atk.bw_ob_at = self.bw_am_now + 20000;
                self.bw_am_mult = self.bw_am_mult * (1.0 + self.bw_am_v / 100.0);
            }
        }
        else if (self.bw_am_id == 7)
        {
            // LIGHT MEND: 15% a hit, 12 s cooldown: +35 you, +25 survivors within 250
            if ((!isdefined(self.bw_am_atk.bw_lm_at) || self.bw_am_atk.bw_lm_at <= self.bw_am_now) && randomint(100) < 15 * level.bw_am_mch)
            {
                self.bw_am_atk.bw_lm_at = self.bw_am_now + int(12000 * level.bw_am_mcd);
                self.bw_am_atk thread bw_am_mend(int(35 * level.bw_am_mhl), int(25 * level.bw_am_mhl), 250 * level.bw_am_mrd);
            }
        }
        else if (self.bw_am_id == 8)
        {
            // SHADOW RIFT: 12% a hit, 15 s cooldown: up to 3 zombies near the hit slammed
            if ((!isdefined(self.bw_am_atk.bw_rf_at) || self.bw_am_atk.bw_rf_at <= self.bw_am_now) && randomint(100) < 12 * level.bw_am_mch)
            {
                self.bw_am_atk.bw_rf_at = self.bw_am_now + int(15000 * level.bw_am_mcd);
                self.bw_am_atk thread bw_am_rift(self.origin);
            }
        }
        else if (self.bw_am_id == 9)
        {
            // SHATTER CHARGE: 15% a hit, 5 s cooldown: a 140 blast for 2500 (bosses / elites double)
            if ((!isdefined(self.bw_am_atk.bw_sc_at) || self.bw_am_atk.bw_sc_at <= self.bw_am_now) && randomint(100) < 15 * level.bw_am_mch)
            {
                self.bw_am_atk.bw_sc_at = self.bw_am_now + int(5000 * level.bw_am_mcd);
                self.bw_am_atk thread bw_am_shatter(self.origin);
            }
        }
        else if (self.bw_am_id == 10)
        {
            // BACTA ROUNDS: 20% a hit, 3 s cooldown: +20 you, +10 survivors within 300
            if ((!isdefined(self.bw_am_atk.bw_bt_at) || self.bw_am_atk.bw_bt_at <= self.bw_am_now) && randomint(100) < 20 * level.bw_am_mch)
            {
                self.bw_am_atk.bw_bt_at = self.bw_am_now + int(3000 * level.bw_am_mcd);
                self.bw_am_atk thread bw_am_mend(int(20 * level.bw_am_mhl), int(10 * level.bw_am_mhl), 300 * level.bw_am_mrd);
            }
        }
    }
    if (self.bw_am_mult == 1.0 && !self.bw_am_nail && !self.bw_am_splash)
    {
        return -1;
    }
    self.bw_am_out = int(self.bw_am_ds.idamage * self.bw_am_mult);
    if (self.bw_am_out < 1)
    {
        self.bw_am_out = 1;
    }
    // FINAL NAIL: the hit leaves it under 15% of its max health = it dies (never a boss / elite). Sharp Nail / Coffin
    // Lid (largest wins) and Headshot Nail raise the threshold; the DAMAGE augment scales it; 50% at most.
    if (self.bw_am_nail && isdefined(self.health) && isdefined(self.maxhealth) && self.maxhealth >= 1 && !bw_fu_big(self))
    {
        self.bw_am_left = self.health - self.bw_am_out;
        self.bw_am_th = 15;
        self.bw_am_v = bw_am_x("exec_threshold");
        if (self.bw_am_v > self.bw_am_th)
        {
            self.bw_am_th = self.bw_am_v;
        }
        self.bw_am_v = bw_am_x("exec_threshold_head");
        if (self.bw_am_hs && self.bw_am_v > self.bw_am_th)
        {
            self.bw_am_th = self.bw_am_v;
        }
        self.bw_am_th = self.bw_am_th * level.bw_am_mdm;
        if (self.bw_am_th > 50)
        {
            self.bw_am_th = 50;
        }
        if (self.bw_am_left >= 1 && self.bw_am_left * 100 < self.maxhealth * self.bw_am_th)
        {
            self.bw_am_out = int(self.health) + 1;
            self.bw_am_exec_at = self.bw_am_now;
        }
    }
    // ROCKFALL Avalanche: a frame later the crowd around takes v% of this hit
    if (self.bw_am_splash > level.bw_fz)
    {
        level.bw_am_ls = spawnstruct();
        level.bw_am_ls thread bw_fu_later_flat(self.bw_am_atk, self.origin, 200 * level.bw_am_mrd, self.bw_am_out * self.bw_am_splash / 100.0, self);
    }
    return self.bw_am_out;
}

// self = player: + me health, + team to the others within radius
bw_am_mend(me, team, radius)
{
    self endon(#"disconnect");
    self.bw_md_me = me;
    self.bw_md_team = team;
    self.bw_md_r = radius;
    waitframe();
    self bw_fu_heal(self.bw_md_me);
    for (self.bw_md_i = level.bw_fz; self.bw_md_i < level.players.size; self.bw_md_i++)
    {
        self.bw_md_p = level.players[self.bw_md_i];
        if (isdefined(self.bw_md_p) && self.bw_md_p != self && isalive(self.bw_md_p) && distance(self.bw_md_p.origin, self.origin) <= self.bw_md_r)
        {
            self.bw_md_p bw_fu_heal(self.bw_md_team);
        }
    }
}

// self = player: SHADOW RIFT, a frame after the hit (no damage from inside the damage callback)
bw_am_rift(spot)
{
    self endon(#"disconnect");
    self.bw_rf_o = spot;
    waitframe();
    bw_fu_fx(level.bw_fu_fx_void, self.bw_rf_o + (0, 0, 56));
    self bw_fu_enemies(self.bw_rf_o, 200 * level.bw_am_mrd);
    self.bw_cut_am = 1;
    self.bw_rf_list = self.bw_fe_list;
    self.bw_rf_hits = level.bw_fz;
    for (self.bw_rf_i = level.bw_fz; self.bw_rf_i < self.bw_rf_list.size && self.bw_rf_hits < 3; self.bw_rf_i++)
    {
        self.bw_rf_z = self.bw_rf_list[self.bw_rf_i];
        if (!isdefined(self.bw_rf_z) || !isalive(self.bw_rf_z))
        {
            continue;
        }
        self.bw_rf_hits = self.bw_rf_hits + 1;
        bw_fu_fx(level.bw_fu_fx_void, self.bw_rf_z.origin + (0, 0, 48));
        self bw_fu_cut(self.bw_rf_z, 0.65, 0.08, "MOD_UNKNOWN");
    }
    self.bw_cut_am = undefined;
}

// self = player: SHATTER CHARGE, a frame after the hit
bw_am_shatter(spot)
{
    self endon(#"disconnect");
    self.bw_sh_o = spot;
    waitframe();
    bw_fu_fx(level.bw_fu_fx_boom, self.bw_sh_o);
    self.bw_cut_am = 1;
    self bw_fu_hurt_flat(self.bw_sh_o, 140 * level.bw_am_mrd, 2500, "MOD_EXPLOSIVE", undefined, 2);
    self.bw_cut_am = undefined;
}
