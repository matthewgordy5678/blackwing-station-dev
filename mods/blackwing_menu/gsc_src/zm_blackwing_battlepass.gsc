#using scripts\common\utility;
#using scripts\common\weapon;
#using scripts\mp\interaction;
#using script_4c770a9a4ad7659c;
#using script_77dca3b46e01eb1e;
#using script_3f8889c16399185c;
#using script_2301d27669c5a079;
#using script_692b19b8e5f8f9e8;
#using script_3b64eb40368c1450;
#using script_25a8fa2ac8997425;
#using script_1ade2fa7cae9593d;

// Blackwing Station: BLACKWING PASS (BO3 outbreak_battlepass.gsc + sheets/battle_pass.json, ported to BO7 Kronos)
// Page: mods/blackwing_menu/lua/blackwing_battlepass_post.lua (F9 / top-bar tab). Tier data: blackwing_battlepass_data_post.lua.
// Nothing is locked behind the pass (owner 11-28: "dont lock anything behind the battlepass"): rewards are extras only.
// Every hero stays playable without the pass; the hero tiers are portrait calling cards.
// Pass XP: 25 per zombie kill, 250 per round reached, 1000 per match played. 5000 XP per tier, 30 tiers (BO3 Season 0).
// 11-29 PASS MAKER: tier count, XP per tier, XP rules, Essence + free-perk tiers and the season number come from the
// BW PASS MAKER block in bw_bp_main (written by tools\battlepass_maker.pyw from data\battlepass\season.json, together
// with lua\blackwing_battlepass_data_post.lua). A new season number (1 and up) starts a fresh pass (XP + claims).
// Saved in kronos/blackwing_battlepass/career.json: xp, claims ("C" + one "0"/"1" per tier), title, card, matches, kills, season.
// Lua <-> GSC by dvars: bw_bp_xp, bw_bp_tier, bw_bp_claimed, bw_bp_title, bw_bp_card, bw_bp_msg (+ bw_bp_status).
// Real reward effects (host, first spawn of every match, and right away when claimed in a match):
//   ESSENCE tiers add their Essence; PERK tiers (15 Quick Revive, 25 Juggernog) give that BO7 perk free (BO3 did this);
//   the equipped title is named in the start-of-match toast.
// 11-29 PASS REWARDS fix: Kronos traps. A literal 0 comes out undefined in this acts->BO7 build (GetZero), so the old
// save (nengine_store_set ... "season", 0) and every "i = 0" loop died before career.json was ever written. All zeros are
// int("0") now, loop counters live on level fields, "> 0" became ">= 1". Kills come from the on_ai_killed callback
// (self.kills is not kept up in BO7 zombies; it stays as a fallback only when the callback never fires).

autoexec bw_bp_init()
{
    level namespace_42ffbe510c7bd5b1::function_3e93ae4f7823fe81(#"player_spawned", &bw_bp_player_spawned);
    level namespace_42ffbe510c7bd5b1::function_3e93ae4f7823fe81("on_round_start", &bw_bp_round_start);
    level namespace_42ffbe510c7bd5b1::function_3e93ae4f7823fe81(#"on_ai_killed", &bw_bp_on_ai_killed);
    level thread bw_bp_main();
}

bw_bp_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1;

    level.bw_bp_zero = int("0");
    level.bw_bp_xp = int("0");
    level.bw_bp_tier = int("0");
    level.bw_bp_title = "";
    level.bw_bp_card = "";
    level.bw_bp_dirty = int("0");
    level.bw_bp_matches = int("0");
    level.bw_bp_kills = int("0");
    level.bw_bp_saves = int("0");
    if (!isdefined(level.bw_bp_kill_q))
    {
        level.bw_bp_kill_q = int("0");
    }

    // ===== BW PASS MAKER BEGIN (tools\battlepass_maker.pyw writes this block from data\battlepass\season.json) =====
    level.bw_bp_season = int("0");
    level.bw_bp_tier_xp = 5000;
    level.bw_bp_tiers = 30;
    level.bw_bp_xp_kill = 25;
    level.bw_bp_xp_round = 250;
    level.bw_bp_xp_match = 1000;
    level.bw_bp_claimed = "000000000000000000000000000000";
    // total XP needed for each tier
    level.bw_bp_need = [];
    level.bw_bp_need[1] = 5000;
    level.bw_bp_need[2] = 10000;
    level.bw_bp_need[3] = 15000;
    level.bw_bp_need[4] = 20000;
    level.bw_bp_need[5] = 25000;
    level.bw_bp_need[6] = 30000;
    level.bw_bp_need[7] = 35000;
    level.bw_bp_need[8] = 40000;
    level.bw_bp_need[9] = 45000;
    level.bw_bp_need[10] = 50000;
    level.bw_bp_need[11] = 55000;
    level.bw_bp_need[12] = 60000;
    level.bw_bp_need[13] = 65000;
    level.bw_bp_need[14] = 70000;
    level.bw_bp_need[15] = 75000;
    level.bw_bp_need[16] = 80000;
    level.bw_bp_need[17] = 85000;
    level.bw_bp_need[18] = 90000;
    level.bw_bp_need[19] = 95000;
    level.bw_bp_need[20] = 100000;
    level.bw_bp_need[21] = 105000;
    level.bw_bp_need[22] = 110000;
    level.bw_bp_need[23] = 115000;
    level.bw_bp_need[24] = 120000;
    level.bw_bp_need[25] = 125000;
    level.bw_bp_need[26] = 130000;
    level.bw_bp_need[27] = 135000;
    level.bw_bp_need[28] = 140000;
    level.bw_bp_need[29] = 145000;
    level.bw_bp_need[30] = 150000;
    // Essence per tier (the BO3 "points" tiers); 0 = not an Essence tier.
    level.bw_bp_ess = [];
    level.bw_bp_i = 1;
    while (level.bw_bp_i <= level.bw_bp_tiers)
    {
        level.bw_bp_ess[level.bw_bp_i] = int("0");
        level.bw_bp_i = level.bw_bp_i + 1;
    }
    level.bw_bp_ess[1] = 250;
    level.bw_bp_ess[3] = 250;
    level.bw_bp_ess[6] = 250;
    level.bw_bp_ess[8] = 250;
    level.bw_bp_ess[11] = 500;
    level.bw_bp_ess[13] = 500;
    level.bw_bp_ess[16] = 500;
    level.bw_bp_ess[18] = 500;
    level.bw_bp_ess[21] = 500;
    level.bw_bp_ess[23] = 750;
    level.bw_bp_ess[26] = 750;
    level.bw_bp_ess[28] = 1000;

    // Free-perk tiers (BO3 tiers 15 + 25 gave the perk at first spawn).
    level.bw_bp_perk = [];
    level.bw_bp_perk_name = [];
    level.bw_bp_perk[15] = "specialty_quickrevive";
    level.bw_bp_perk_name[15] = "Quick Revive";
    level.bw_bp_perk[25] = "specialty_juggernog";
    level.bw_bp_perk_name[25] = "Juggernog";
    level.bw_bp_perk_tiers = [];
    level.bw_bp_perk_tiers[level.bw_bp_perk_tiers.size] = 15;
    level.bw_bp_perk_tiers[level.bw_bp_perk_tiers.size] = 25;

    // ===== BW PASS MAKER END =====

    level.bw_bp_loaded = int("0");
    level.bw_bp_newseason = int("0");
    if (nengine_store_load("blackwing_battlepass", "career"))
    {
        level.bw_bp_loaded = 1;
        level.bw_bp_svn = int("0");
        level.bw_bp_v = nengine_store_get("blackwing_battlepass", "season");
        if (isdefined(level.bw_bp_v))
        {
            level.bw_bp_svn = int(level.bw_bp_v);
        }
        if (level.bw_bp_season >= 1 && level.bw_bp_svn != level.bw_bp_season)
        {
            level.bw_bp_newseason = 1; // new season: XP, claims, title and card start fresh (matches / kills stay)
        }
        level.bw_bp_v = undefined;
        if (level.bw_bp_newseason < 1)
        {
            level.bw_bp_v = nengine_store_get("blackwing_battlepass", "xp");
        }
        if (isdefined(level.bw_bp_v))
        {
            level.bw_bp_v = int(level.bw_bp_v);
            if (level.bw_bp_v >= 1)
            {
                level.bw_bp_xp = level.bw_bp_v;
            }
        }
        bw_bp_calc_tier(); // saved claims are checked against the saved XP
        // claims are saved as "C" + 30 digits so the store can never turn them into a number
        if (level.bw_bp_newseason < 1)
        {
            level.bw_bp_v = nengine_store_get("blackwing_battlepass", "claims");
            if (isdefined(level.bw_bp_v) && isstring(level.bw_bp_v) && level.bw_bp_v.size >= 2 && getsubstr(level.bw_bp_v, level.bw_bp_zero, 1) == "C")
            {
                bw_bp_merge_claims(getsubstr(level.bw_bp_v, 1, level.bw_bp_v.size));
            }
            level.bw_bp_v = nengine_store_get("blackwing_battlepass", "claimed");
            if (isdefined(level.bw_bp_v) && isstring(level.bw_bp_v))
            {
                bw_bp_merge_claims(level.bw_bp_v);
            }
            level.bw_bp_v = nengine_store_get("blackwing_battlepass", "title");
            if (isdefined(level.bw_bp_v) && isstring(level.bw_bp_v))
            {
                level.bw_bp_title = level.bw_bp_v;
            }
            level.bw_bp_v = nengine_store_get("blackwing_battlepass", "card");
            if (isdefined(level.bw_bp_v) && isstring(level.bw_bp_v))
            {
                level.bw_bp_card = level.bw_bp_v;
            }
        }
        level.bw_bp_v = nengine_store_get("blackwing_battlepass", "matches");
        if (isdefined(level.bw_bp_v))
        {
            level.bw_bp_matches = int(level.bw_bp_v);
        }
        level.bw_bp_v = nengine_store_get("blackwing_battlepass", "kills");
        if (isdefined(level.bw_bp_v))
        {
            level.bw_bp_kills = int(level.bw_bp_v);
        }
    }

    // bw_bp_xp is set once a match ran in this game session: then the page's dvars are the newest state
    // (claims, an equip or an un-equip made on the main-menu page). A fresh game start keeps the save.
    level.bw_bp_session = int("0");
    level.bw_bp_dv = getdvar("bw_bp_xp", "");
    if (isdefined(level.bw_bp_dv) && level.bw_bp_dv != "" && level.bw_bp_newseason < 1)
    {
        level.bw_bp_session = 1;
        level.bw_bp_v = int(level.bw_bp_dv);
        if (level.bw_bp_v > level.bw_bp_xp)
        {
            level.bw_bp_xp = level.bw_bp_v; // never lose session XP if a save failed
        }
    }
    bw_bp_calc_tier();
    if (level.bw_bp_newseason < 1)
    {
        bw_bp_merge_claims(getdvar("bw_bp_claimed", ""));
    }
    if (level.bw_bp_session >= 1)
    {
        level.bw_bp_title = getdvar("bw_bp_title", "");
        level.bw_bp_card = getdvar("bw_bp_card", "");
    }

    // One match played.
    level.bw_bp_matches = level.bw_bp_matches + 1;
    level.bw_bp_xp = level.bw_bp_xp + level.bw_bp_xp_match;
    bw_bp_calc_tier();
    bw_bp_publish();
    bw_bp_save();
    level.bw_bp_ready = 1;
    level thread bw_bp_end_watch();

    level.bw_bp_savet = int("0");
    while (true)
    {
        wait 1;

        // kills counted by the on_ai_killed callback
        if (level.bw_bp_kill_q >= 1)
        {
            level.bw_bp_kn = level.bw_bp_kill_q;
            level.bw_bp_kill_q = int("0");
            level.bw_bp_kills = level.bw_bp_kills + level.bw_bp_kn;
            bw_bp_add_xp(level.bw_bp_kn * level.bw_bp_xp_kill);
        }

        // in-match claims / equips from the page
        level.bw_bp_dv = getdvar("bw_bp_claimed", "");
        if (level.bw_bp_dv != "" && level.bw_bp_dv != level.bw_bp_claimed)
        {
            bw_bp_merge_claims(level.bw_bp_dv);
            setdvar("bw_bp_claimed", level.bw_bp_claimed);
            level.bw_bp_dirty = 1;
        }
        level.bw_bp_dv = getdvar("bw_bp_title", "");
        if (level.bw_bp_dv != level.bw_bp_title)
        {
            level.bw_bp_title = level.bw_bp_dv;
            level.bw_bp_dirty = 1;
        }
        level.bw_bp_dv = getdvar("bw_bp_card", "");
        if (level.bw_bp_dv != level.bw_bp_card)
        {
            level.bw_bp_card = level.bw_bp_dv;
            level.bw_bp_dirty = 1;
        }

        level.bw_bp_savet = level.bw_bp_savet + 1;
        if (level.bw_bp_dirty >= 1 && level.bw_bp_savet >= 10)
        {
            bw_bp_save();
        }
    }
}

// 11-29 PASS MAKER: tier = the last tier whose total XP (level.bw_bp_need) is reached (tiers may cost different XP)
bw_bp_calc_tier()
{
    level.bw_bp_tier = int("0");
    level.bw_bp_ct = 1;
    while (level.bw_bp_ct <= level.bw_bp_tiers)
    {
        if (isdefined(level.bw_bp_need[level.bw_bp_ct]) && level.bw_bp_xp >= level.bw_bp_need[level.bw_bp_ct])
        {
            level.bw_bp_tier = level.bw_bp_ct;
        }
        level.bw_bp_ct = level.bw_bp_ct + 1;
    }
}

// Merge a "0"/"1" string into level.bw_bp_claimed (only tiers already reached; a claim is never taken back).
// In a match, a newly claimed Essence tier pays out now and a newly claimed perk tier gives the perk now.
bw_bp_merge_claims(s)
{
    if (!isdefined(s) || !isstring(s) || s.size < 1)
    {
        return;
    }
    if (!isdefined(level.bw_bp_tier))
    {
        bw_bp_calc_tier();
    }
    level.bw_bp_new = "";
    level.bw_bp_pay = int("0");
    level.bw_bp_newperks = [];
    level.bw_bp_j = int("0");
    while (level.bw_bp_j < level.bw_bp_tiers)
    {
        level.bw_bp_c = getsubstr(level.bw_bp_claimed, level.bw_bp_j, level.bw_bp_j + 1);
        if (level.bw_bp_j < s.size && getsubstr(s, level.bw_bp_j, level.bw_bp_j + 1) == "1" && level.bw_bp_j + 1 <= level.bw_bp_tier)
        {
            if (level.bw_bp_c != "1" && isdefined(level.bw_bp_ready))
            {
                level.bw_bp_pay = level.bw_bp_pay + level.bw_bp_ess[level.bw_bp_j + 1];
                if (isdefined(level.bw_bp_perk[level.bw_bp_j + 1]))
                {
                    level.bw_bp_newperks[level.bw_bp_newperks.size] = level.bw_bp_j + 1;
                }
            }
            level.bw_bp_c = "1";
        }
        if (level.bw_bp_c != "1")
        {
            level.bw_bp_c = "0";
        }
        level.bw_bp_new = level.bw_bp_new + level.bw_bp_c;
        level.bw_bp_j = level.bw_bp_j + 1;
    }
    level.bw_bp_claimed = level.bw_bp_new;
    if ((level.bw_bp_pay >= 1 || level.bw_bp_newperks.size >= 1) && isdefined(level.players))
    {
        level.bw_bp_text = "BLACKWING PASS:";
        if (level.bw_bp_pay >= 1)
        {
            level.bw_bp_text = level.bw_bp_text + " +" + level.bw_bp_pay + " Essence";
        }
        // 11-29 LOCALS AUDIT: index loops on level.bw_bpc_* fields (script calls in the body; were foreach)
        level.bw_bpc_parr = level.players;
        level.bw_bpc_pkeys = getarraykeys(level.bw_bpc_parr);
        for (level.bw_bpc_pi = int("0"); level.bw_bpc_pi < level.bw_bpc_pkeys.size; level.bw_bpc_pi++)
        {
            level.bw_bpc_p = level.bw_bpc_parr[level.bw_bpc_pkeys[level.bw_bpc_pi]];
            if (isdefined(level.bw_bpc_p) && isdefined(level.bw_bpc_p.bw_bp_paid))
            {
                if (level.bw_bp_pay >= 1)
                {
                    level.bw_bpc_p namespace_c40c7bec6c50de09::function_95df551cd7179ba3(level.bw_bp_pay);
                }
                level.bw_bpc_tarr = level.bw_bp_newperks;
                level.bw_bpc_tkeys = getarraykeys(level.bw_bpc_tarr);
                for (level.bw_bpc_ti = int("0"); level.bw_bpc_ti < level.bw_bpc_tkeys.size; level.bw_bpc_ti++)
                {
                    level.bw_bpc_t = level.bw_bpc_tarr[level.bw_bpc_tkeys[level.bw_bpc_ti]];
                    level.bw_bpc_p bw_bp_give_perk(level.bw_bp_perk[level.bw_bpc_t]);
                }
            }
        }
        foreach (t in level.bw_bp_newperks)
        {
            level.bw_bp_text = level.bw_bp_text + " +FREE " + level.bw_bp_perk_name[t];
        }
        setdvar("bw_bp_msg", "" + gettime() + "|" + level.bw_bp_text);
    }
}

// self = player. Gives a BO7 perk the way Cursed Reimagined's classic perks do (zombie_perks::give_perk).
bw_bp_give_perk(perk)
{
    if (!isdefined(perk) || !isdefined(level._custom_perks) || !isdefined(level._custom_perks[perk]))
    {
        return;
    }
    if (isdefined(level._custom_perks[perk].str_perk_root) && self zombie_perks::has_perk(level._custom_perks[perk].str_perk_root))
    {
        return;
    }
    self zombie_perks::give_perk(perk, 1, int("0"));
}

bw_bp_essence_total()
{
    level.bw_bp_sum = int("0");
    level.bw_bp_j = int("0");
    while (level.bw_bp_j < level.bw_bp_tiers)
    {
        if (getsubstr(level.bw_bp_claimed, level.bw_bp_j, level.bw_bp_j + 1) == "1")
        {
            level.bw_bp_sum = level.bw_bp_sum + level.bw_bp_ess[level.bw_bp_j + 1];
        }
        level.bw_bp_j = level.bw_bp_j + 1;
    }
    return level.bw_bp_sum;
}

bw_bp_claimed_count()
{
    level.bw_bp_cnt = int("0");
    level.bw_bp_j = int("0");
    while (level.bw_bp_j < level.bw_bp_tiers)
    {
        if (getsubstr(level.bw_bp_claimed, level.bw_bp_j, level.bw_bp_j + 1) == "1")
        {
            level.bw_bp_cnt = level.bw_bp_cnt + 1;
        }
        level.bw_bp_j = level.bw_bp_j + 1;
    }
    return level.bw_bp_cnt;
}

bw_bp_publish()
{
    setdvar("bw_bp_xp", "" + level.bw_bp_xp);
    setdvar("bw_bp_tier", "" + level.bw_bp_tier);
    setdvar("bw_bp_claimed", level.bw_bp_claimed);
    setdvar("bw_bp_title", level.bw_bp_title);
    setdvar("bw_bp_card", level.bw_bp_card);
}

bw_bp_save()
{
    level.bw_bp_saves = level.bw_bp_saves + 1;
    nengine_store_set("blackwing_battlepass", "xp", level.bw_bp_xp);
    nengine_store_set("blackwing_battlepass", "tier", level.bw_bp_tier);
    nengine_store_set("blackwing_battlepass", "claims", "C" + level.bw_bp_claimed);
    nengine_store_set("blackwing_battlepass", "claimed", level.bw_bp_claimed);
    nengine_store_set("blackwing_battlepass", "title", level.bw_bp_title);
    nengine_store_set("blackwing_battlepass", "card", level.bw_bp_card);
    nengine_store_set("blackwing_battlepass", "matches", level.bw_bp_matches);
    nengine_store_set("blackwing_battlepass", "kills", level.bw_bp_kills);
    nengine_store_set("blackwing_battlepass", "season", level.bw_bp_season);
    nengine_store_set("blackwing_battlepass", "status", "ok");
    nengine_store_save("blackwing_battlepass", "career");
    level.bw_bp_dirty = int("0");
    level.bw_bp_savet = int("0");
    level.bw_bp_cb = "off";
    if (isdefined(level.bw_bp_killcb_seen))
    {
        level.bw_bp_cb = "on";
    }
    setdvar("bw_bp_status", "xp=" + level.bw_bp_xp + " tier=" + level.bw_bp_tier + " claimed=" + bw_bp_claimed_count() + " kills=" + level.bw_bp_kills + " killcb=" + level.bw_bp_cb + " saves=" + level.bw_bp_saves + " loaded=" + level.bw_bp_loaded);
}

bw_bp_add_xp(amount)
{
    if (!isdefined(level.bw_bp_ready))
    {
        return;
    }
    level.bw_bp_xp = level.bw_bp_xp + amount;
    level.bw_bp_dirty = 1;
    level.bw_bp_oldtier = level.bw_bp_tier;
    bw_bp_calc_tier();
    if (level.bw_bp_tier > level.bw_bp_oldtier)
    {
        setdvar("bw_bp_msg", "" + gettime() + "|BLACKWING PASS: TIER " + level.bw_bp_tier + " REACHED (F9 to claim)");
    }
    setdvar("bw_bp_xp", "" + level.bw_bp_xp);
    setdvar("bw_bp_tier", "" + level.bw_bp_tier);
}

// Count the pending kills now and write the save (round start, match end).
bw_bp_flush()
{
    if (!isdefined(level.bw_bp_ready))
    {
        return;
    }
    if (level.bw_bp_kill_q >= 1)
    {
        level.bw_bp_kn = level.bw_bp_kill_q;
        level.bw_bp_kill_q = int("0");
        level.bw_bp_kills = level.bw_bp_kills + level.bw_bp_kn;
        bw_bp_add_xp(level.bw_bp_kn * level.bw_bp_xp_kill);
    }
    bw_bp_save();
}

bw_bp_end_watch()
{
    level waittill(#"game_ended"); // same notify Forge Tools / Rex Arena save on
    bw_bp_flush();
}

bw_bp_round_start(params)
{
    if (!isdefined(level.bw_bp_ready))
    {
        return;
    }
    bw_bp_add_xp(level.bw_bp_xp_round);
    bw_bp_flush();
}

// on_ai_killed callback (self = the zombie that died): a kill by the pass owner (host) or by something they own.
bw_bp_on_ai_killed(params)
{
    if (!isdefined(params) || !isdefined(params.eattacker))
    {
        return;
    }
    level.bw_bp_killcb_seen = 1;
    level.bw_bp_ka = undefined;
    if (isplayer(params.eattacker))
    {
        level.bw_bp_ka = params.eattacker;
    }
    else if (isdefined(params.eattacker.owner) && isplayer(params.eattacker.owner))
    {
        level.bw_bp_ka = params.eattacker.owner;
    }
    if (!isdefined(level.bw_bp_ka) || !isdefined(level.bw_bp_ka.bw_bp_started))
    {
        return;
    }
    if (!isdefined(level.bw_bp_kill_q))
    {
        level.bw_bp_kill_q = int("0");
    }
    level.bw_bp_kill_q = level.bw_bp_kill_q + 1;
}

bw_bp_player_spawned(params)
{
    if (isdefined(self.bw_bp_started) || !self function_b36623eefe0028c8())
    {
        return;
    }
    self.bw_bp_started = 1;
    self thread bw_bp_player_loop();
}

bw_bp_player_loop()
{
    self endon(#"disconnect");
    while (!isdefined(level.bw_bp_ready))
    {
        wait 0.5;
    }
    // wait until really in the game (intro / spectating), at most 10 s
    self.bw_bp_w = int("0");
    while (isdefined(self) && isdefined(self.sessionstate) && self.sessionstate != "playing" && self.bw_bp_w < 20)
    {
        wait 0.5;
        self.bw_bp_w = self.bw_bp_w + 1;
    }
    wait 2;
    if (isdefined(self) && !isdefined(self.bw_bp_paid))
    {
        self.bw_bp_paid = 1;
        self.bw_bp_text = "";
        self.bw_bp_start_ess = bw_bp_essence_total();
        if (self.bw_bp_start_ess >= 1)
        {
            self namespace_c40c7bec6c50de09::function_95df551cd7179ba3(self.bw_bp_start_ess);
            self.bw_bp_text = " +" + self.bw_bp_start_ess + " starting Essence";
        }
        // 11-29 LOCALS AUDIT: index loop on self.bw_bpl_* fields (t was read after a script call; was foreach)
        self.bw_bpl_tarr = level.bw_bp_perk_tiers;
        self.bw_bpl_tkeys = getarraykeys(self.bw_bpl_tarr);
        for (self.bw_bpl_ti = int("0"); self.bw_bpl_ti < self.bw_bpl_tkeys.size; self.bw_bpl_ti++)
        {
            self.bw_bpl_t = self.bw_bpl_tarr[self.bw_bpl_tkeys[self.bw_bpl_ti]];
            if (getsubstr(level.bw_bp_claimed, self.bw_bpl_t - 1, self.bw_bpl_t) == "1")
            {
                self bw_bp_give_perk(level.bw_bp_perk[self.bw_bpl_t]);
                self.bw_bp_text = self.bw_bp_text + " +FREE " + level.bw_bp_perk_name[self.bw_bpl_t];
            }
        }
        if (level.bw_bp_title != "")
        {
            self.bw_bp_text = self.bw_bp_text + "  |  " + level.bw_bp_title;
        }
        if (self.bw_bp_text != "")
        {
            setdvar("bw_bp_msg", "" + gettime() + "|BLACKWING PASS TIER " + level.bw_bp_tier + ":" + self.bw_bp_text);
        }
    }

    // Fallback kill count from self.kills, only while the on_ai_killed callback has never fired.
    self.bw_bp_last_kills = int("0");
    if (isdefined(self.kills))
    {
        self.bw_bp_last_kills = self.kills;
    }
    while (isdefined(self))
    {
        wait 1;
        self.bw_bp_know = self.bw_bp_last_kills;
        if (isdefined(self.kills))
        {
            self.bw_bp_know = self.kills;
        }
        if (self.bw_bp_know > self.bw_bp_last_kills && !isdefined(level.bw_bp_killcb_seen))
        {
            level.bw_bp_kill_q = level.bw_bp_kill_q + (self.bw_bp_know - self.bw_bp_last_kills);
        }
        self.bw_bp_last_kills = self.bw_bp_know;
    }
}
