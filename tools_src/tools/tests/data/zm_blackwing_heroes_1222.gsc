#using scripts\common\utility;
#using scripts\common\weapon;
#using script_1ade2fa7cae9593d;
#using script_2dc447b1dd033a26;

// Blackwing Station: Outbreak - HERO PACKAGE body keeper (BO7 Kronos), 11-29.
// Picking a hero (lua\blackwing_operators_post.lua) sets bw_hero / bw_hero_grp / bw_hero_skin / bw_hero_body. This file
// makes the host WEAR that hero in the match and keeps it on: first spawn, mid-match pick, revive, respawn, every round.
//   Route A "skin"  : bw_hero_skin (verified BO7 operator skin ref from the hero data) or, for an operator body
//                     body_c_<x>_pl_<y>, the matching loot skin "<x>_pl_<y>_skin" when the game accepts it for the
//                     player. Uses the game's own operator call (the one Phantom Menu "look" and modes.gsc use), so
//                     body + head + first-person arms all come from the real BO7 skin. First person stays.
//   Route B "model" : every other body (BO7 zombie / NPC / civilian models): Forge-style detachall + setmodel(body),
//                     third person (bw_hero_cam). setmodel does not touch the first-person arms; for body_c_* models
//                     the matching vm_c_* arms name goes to dvar bw_hero_arms_want for zm_blackwing_heroes_arms.gsc.
// Re-apply triggers (polled every 0.5 s, no Lua timer needed): pick changed, host (re)spawned (+1.5 s), revived
//   (+1 s), round number changed, and a 5 s check that the skin id / model is still ours.
// Forge play-as hand-over: while this file runs it sets bw_hero_playas 0 (+ bw_hero_gsc_owned 1) so the Lua 8 s
//   timer and the in-match pick no longer send scr_gb_playas (Forge would detachall + setmodel over our skin). If
//   this file fails to link, nothing is changed and the old Forge path still works.
// Dvars read : bw_hero, bw_hero_body, bw_hero_skin, bw_hero_gsc (1 = on, 0 = off + hand back to Forge),
//              bw_hero_cam (0 first person, 1 third person, 2 auto = third only for route B; default 2),
//              bw_hero_head (1 = ask the arms file to attach head_c_<x> on a route-B body_c_* model; default 0),
//              bw_hero_arms (manual arms model override, read by the arms file).
// Dvars set  : bw_hero_status (debug line), bw_hero_playas, bw_hero_gsc_owned, bw_hero_arms_want, bw_hero_arms_seq,
//              bw_hero_head_want, bw_hero_detach_seq (bumped only when detachall + setmodel really ran).
// Kronos rules: no literal 0 (level.bwh_z = int("0")), values on level / self fields (locals are lost after calls
//   and waits), no calls into our other files or Forge, getdvar (never getdvarstring), apply runs in its own thread
//   so a failing game call cannot stop the keeper loop.

autoexec bwh_init()
{
    level thread bwh_main();
}

bwh_main()
{
    while (!isdefined(level.gamemodebundle))
    {
        waitframe();
    }
    wait 1;
    level.bwh_z = int("0");
    level.bwh_neg = int("-1");
    setdvar("bw_hero_status", "started");
    bwh_import();
    level.bwh_custom_models = [];
    level.bwh_map_code = getdvar(@"mapname", "");
    if (level.bwh_map_code == "zm_sat_firefly" || level.bwh_map_code == "zm_sat_mantis" || level.bwh_map_code == "zm_sat_ruby" || level.bwh_map_code == "zm_sat_scarab")
    {
        level.bwh_custom_models[101] = "bw_ch_luke_skywalker";
        level.bwh_custom_models[102] = "bw_ch_obi_wan_kenobi";
        level.bwh_custom_models[103] = "bw_ch_mace_windu";
        level.bwh_custom_models[104] = "bw_ch_ahsoka_tano";
        level.bwh_custom_models[105] = "bw_ch_cal_kestis";
        level.bwh_custom_models[106] = "bw_ch_kanan_jarrus";
        level.bwh_custom_models[107] = "bw_ch_princess_leia";
        level.bwh_custom_models[108] = "bw_ch_ezra_bridger";
        level.bwh_custom_models[109] = "bw_ch_chewbacca";
        level.bwh_custom_models[110] = "bw_ch_anakin_skywalker";
        level.bwh_custom_models[111] = "bw_ch_yoda";
        level.bwh_custom_models[112] = "bw_ch_din_djarin";
        level.bwh_custom_models[113] = "bw_ch_sabine_wren";
        level.bwh_custom_models[114] = "bw_ch_hera_syndulla";
        level.bwh_custom_models[115] = "bw_ch_han_solo_hoth";
        level.bwh_custom_models[116] = "bw_ch_orgus_din_jedi_master";
        level.bwh_custom_models[117] = "bw_ch_bo_katan_kryze";
        level.bwh_custom_models[118] = "bw_ch_padme_amidala";
        level.bwh_custom_models[119] = "bw_ch_obi_wan_kenobi_2005";
        level.bwh_custom_models[120] = "bw_ch_boba_fett_2005";
        level.bwh_custom_models[121] = "bw_ch_clone_trooper_phase_ii_2017";
        level.bwh_custom_models[122] = "bw_ch_clone_commander_2005";
        level.bwh_custom_models[123] = "bw_ch_stormtrooper_2017";
        level.bwh_custom_models[124] = "bw_ch_arc_trooper_2005";
        level.bwh_custom_models[125] = "bw_ch_scout_trooper_2017";
        level.bwh_custom_models[126] = "bw_ch_wampanoag_1621";
        level.bwh_custom_models[127] = "bw_ch_pilgrim_1621";
        level.bwh_custom_models[128] = "bw_ch_dark_trooper_2005";
        level.bwh_custom_models[129] = "bw_ch_b1_battle_droid_2017";
        level.bwh_custom_models[130] = "bw_ch_magnaguard_2005";
        level.bwh_custom_models[131] = "bw_ch_wookiee_warrior_2005";
        level.bwh_custom_models[132] = "bw_ch_obi_wan_kenobi_2017";
        level.bwh_custom_models[147] = "bw_ch_clone_trooper_2005";
        level.bwh_custom_models[148] = "bw_ch_rebel_pilot_2005";
        level.bwh_custom_models[149] = "bw_ch_tie_fighter_pilot_2005";
        level.bwh_custom_models[150] = "bw_ch_snowtrooper_2005";
        level.bwh_custom_models[151] = "bw_ch_tusken_raider_2005";
        level.bwh_custom_models[152] = "bw_ch_imperial_officer_2005";
        level.bwh_custom_models[153] = "bw_ch_clone_jet_trooper_2005";
        level.bwh_custom_models[154] = "bw_ch_clone_trooper_phase_i_2005";
        level.bwh_custom_models[155] = "bw_ch_hoth_rebel_trooper_2005";
        level.bwh_custom_models[156] = "bw_ch_shock_trooper_2005";
        level.bwh_custom_models[157] = "bw_ch_bothan_spy_2005";
        level.bwh_custom_models[158] = "bw_ch_at_at_driver_2005";
        level.bwh_custom_models[159] = "bw_ch_clone_sharpshooter_2005";
        level.bwh_custom_models[160] = "bw_ch_rebel_vanguard_2005";
        level.bwh_custom_models[161] = "bw_ch_clone_heavy_trooper_2005";
        level.bwh_custom_models[162] = "bw_ch_rebel_fleet_trooper_2005";
        level.bwh_custom_models[163] = "bw_ch_jawa_2005";
        level.bwh_custom_models[164] = "bw_ch_darth_vader_2017";
        level.bwh_custom_models[170] = "bw_ch_bx_commando_droid_2017";
        level.bwh_custom_models[171] = "bw_ch_luke_skywalker_2005";
        level.bwh_custom_models[172] = "bw_ch_darth_vader_2005";
        level.bwh_custom_models[173] = "bw_ch_darth_maul_2005";
        level.bwh_custom_models[174] = "bw_ch_mace_windu_2005";
        level.bwh_custom_models[175] = "bw_ch_count_dooku_2005";
        level.bwh_custom_models[176] = "bw_ch_emperor_palpatine_2005";
        level.bwh_custom_models[177] = "bw_ch_anakin_skywalker_2005";
        level.bwh_custom_models[178] = "bw_ch_han_solo_2005";
        level.bwh_custom_models[179] = "bw_ch_princess_leia_2005";
        level.bwh_custom_models[180] = "bw_ch_yoda_2005";
        level.bwh_custom_models[181] = "bw_ch_aayla_secura_2005";
        level.bwh_custom_models[182] = "bw_ch_ki_adi_mundi_2005";
        level.bwh_custom_models[183] = "bw_ch_general_grievous_2005";
        level.bwh_custom_models[184] = "bw_ch_jango_fett_2005";
        level.bwh_custom_models[185] = "bw_ch_b1_battle_droid_2005";
        level.bwh_custom_models[186] = "bw_ch_super_battle_droid_2005";
        level.bwh_custom_models[187] = "bw_ch_boss_republic_commando";
        level.bwh_custom_models[188] = "bw_ch_fixer_republic_commando";
        level.bwh_custom_models[189] = "bw_ch_scorch_republic_commando";
        level.bwh_custom_models[190] = "bw_ch_sev_republic_commando";
        level.bwh_custom_models[191] = "bw_ch_clone_trooper_republic_commando";
        level.bwh_custom_models[192] = "bw_ch_trandoshan_mercenary_republic_commando";
        level.bwh_custom_models[193] = "bw_ch_kyle_katarn_jedi_outcast";
        level.bwh_custom_models[194] = "bw_ch_jan_ors_jedi_outcast";
        level.bwh_custom_models[195] = "bw_ch_luke_skywalker_jedi_outcast";
        level.bwh_custom_models[196] = "bw_ch_lando_calrissian_jedi_outcast";
        level.bwh_custom_models[197] = "bw_ch_desann_jedi_outcast";
        level.bwh_custom_models[198] = "bw_ch_tavion_axmis_jedi_outcast";
        level.bwh_custom_models[199] = "bw_ch_galak_fyyar_jedi_outcast";
        level.bwh_custom_models[517] = "bw_ch_darth_vader_lego";
        level.bwh_custom_models[811] = "bw_ch_darth_vader_cloaked_lego";
    }
    bwh_pcodes();   // 12-09 HEROES-COOP-400
    level thread bwh_hearall();
    for (;;)
    {
        wait 0.5;
        level bwh_tick();
    }
}

// ---------------------------------------------------------------- saved picks (11-29 CHARACTERS LOAD)
// Lua cannot CREATE a dvar, so a lobby pick never reached the match. blackwing_operators_post.lua also keeps the picks as
// one entry "bwhero=<v1>.<v2>..." in Kronos's own dvar kronos_bo6_var, which exists in the lobby and which Kronos's
// mp_bo6_store.gsc saves to its store file (so it survives a restart). Here, once per match: every pick dvar is
// created (so the Lua can write it later) and, when empty, filled from that entry. "-" = empty slot.
// Dvar set: bw_hero_import (debug line, copied into poi_reg.log by the Lua).
bwh_import()
{
    level.bwh_im_names = [];
    level.bwh_im_names[level.bwh_im_names.size] = "bw_hero";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_hero_grp";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_hero_skin";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_hero_body";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_hero_outfit";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_op_skin";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_comp_pick_1";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_comp_pick_2";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_comp_pick_3";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_comp_pick_4";
    level.bwh_im_names[level.bwh_im_names.size] = "bw_comp_pick_5";
    level.bwh_im_vals = [];
    level.bwh_im_found = "no";
    level.bwh_im_parts = strtok(getdvar(@"kronos_bo6_var", ""), ";");
    for (level.bwh_im_i = level.bwh_z; level.bwh_im_i < level.bwh_im_parts.size; level.bwh_im_i++)
    {
        level.bwh_im_kv = strtok(level.bwh_im_parts[level.bwh_im_i], "=");
        if (level.bwh_im_kv.size == 2 && level.bwh_im_kv[level.bwh_z] == "bwhero")
        {
            level.bwh_im_vals = strtok(level.bwh_im_kv[1], ".");
            level.bwh_im_found = "yes";
        }
    }
    level.bwh_im_filled = level.bwh_z;
    for (level.bwh_im_i = level.bwh_z; level.bwh_im_i < level.bwh_im_names.size; level.bwh_im_i++)
    {
        level.bwh_im_n = level.bwh_im_names[level.bwh_im_i];
        level.bwh_im_v = getdvar(level.bwh_im_n);
        if (!isdefined(level.bwh_im_v))
        {
            level.bwh_im_v = "";
        }
        if (level.bwh_im_v == "" && level.bwh_im_i < level.bwh_im_vals.size && level.bwh_im_vals[level.bwh_im_i] != "-")
        {
            level.bwh_im_v = level.bwh_im_vals[level.bwh_im_i];
            level.bwh_im_filled = level.bwh_im_filled + 1;
        }
        setdvar(level.bwh_im_n, level.bwh_im_v);
    }
    // created empty so the Lua (names, Hero Assault kits) can write them in the match
    for (level.bwh_im_i = 1; level.bwh_im_i <= 5; level.bwh_im_i++)
    {
        level.bwh_im_k = "bw_comp_pick_name_" + level.bwh_im_i;
        level.bwh_im_v = getdvar(level.bwh_im_k);
        if (!isdefined(level.bwh_im_v))
        {
            level.bwh_im_v = "";
        }
        setdvar(level.bwh_im_k, level.bwh_im_v);
    }
    setdvar("bw_hero_import", "entry=" + level.bwh_im_found + " filled=" + level.bwh_im_filled + " hero=" + getdvar("bw_hero")
        + " skin=" + getdvar("bw_hero_skin"));
}

// BWH_SKIN_CODES begin (tools/bw_hero_skin_codes.py from data/bw_hero_skin_codes.json - do not edit by hand)
bwh_pcodes()
{
    level.bwh_sc = [];
    level.bwh_sc[1] = "sat_chn_pl_gold_blood_skin";
    level.bwh_sc[2] = "sat_chn_pl_gold_force_skin";
    level.bwh_sc[3] = "sat_chn_pl_gold_hooded_skin";
    level.bwh_sc[4] = "sat_chn_pl_gold_jungle_bc_skin";
    level.bwh_sc[5] = "sat_chn_pl_gold_jungle_skin";
    level.bwh_sc[6] = "sat_chn_pl_gold_milsim_skin";
    level.bwh_sc[7] = "sat_chn_pl_gold_proto_skin";
    level.bwh_sc[8] = "sat_ger_pl_blue_active_skin";
    level.bwh_sc[9] = "sat_ger_pl_blue_caesars_skin";
    level.bwh_sc[10] = "sat_ger_pl_blue_fire_skin";
    level.bwh_sc[11] = "sat_ger_pl_blue_proto_skin";
    level.bwh_sc[12] = "sat_ger_pl_blue_vein_skin";
    level.bwh_sc[13] = "sat_ger_pl_purple_chemicals_bc_skin";
    level.bwh_sc[14] = "sat_ger_pl_purple_chemicals_skin";
    level.bwh_sc[15] = "sat_ger_pl_purple_cryo_bc_skin";
    level.bwh_sc[16] = "sat_ger_pl_purple_cryo_skin";
    level.bwh_sc[17] = "sat_ger_pl_purple_fancy_skin";
    level.bwh_sc[18] = "sat_ind_pl_azure_merc_skin";
    level.bwh_sc[19] = "sat_ind_pl_azure_proto_skin";
    level.bwh_sc[20] = "sat_ind_pl_azure_rhino_skin";
    level.bwh_sc[21] = "sat_ind_pl_azure_surgeon_bc_skin";
    level.bwh_sc[22] = "sat_ind_pl_azure_surgeon_bp_skin";
    level.bwh_sc[23] = "sat_ind_pl_violet_assassin_skin";
    level.bwh_sc[24] = "sat_ind_pl_violet_techcult_bc_skin";
    level.bwh_sc[25] = "sat_ind_pl_violet_techcult_skin";
    level.bwh_sc[26] = "sat_jpn_pl_scarlet_battle_skin";
    level.bwh_sc[27] = "sat_jpn_pl_scarlet_fold_skin";
    level.bwh_sc[28] = "sat_jpn_pl_scarlet_samurai_skin";
    level.bwh_sc[29] = "sat_jpn_pl_scarlet_shepard_skin";
    level.bwh_sc[30] = "sat_mex_pl_green_beta_skin";
    level.bwh_sc[31] = "sat_mex_pl_green_phase_skin";
    level.bwh_sc[32] = "sat_mex_pl_green_proto_skin";
    level.bwh_sc[33] = "sat_mex_pl_indigo_heist_skin";
    level.bwh_sc[34] = "sat_mex_pl_indigo_pirate_skin";
    level.bwh_sc[35] = "sat_nzl_pl_rose_proto_skin";
    level.bwh_sc[36] = "sat_nzl_pl_rose_toa_skin";
    level.bwh_sc[37] = "sat_rus_pl_magenta_handler_bc_skin";
    level.bwh_sc[38] = "sat_rus_pl_magenta_wasteland_skin";
    level.bwh_sc[39] = "sat_usa_pl_amber_alpine_bc_skin";
    level.bwh_sc[40] = "sat_usa_pl_amber_alpine_bp_skin";
    level.bwh_sc[41] = "sat_usa_pl_amber_celtic_skin";
    level.bwh_sc[42] = "sat_usa_pl_amber_magic_skin";
    level.bwh_sc[43] = "sat_usa_pl_black_bot_skin";
    level.bwh_sc[44] = "sat_usa_pl_black_subject_bp_skin";
    level.bwh_sc[45] = "sat_usa_pl_black_virus_skin";
    level.bwh_sc[46] = "sat_usa_pl_cyan_augment_skin";
    level.bwh_sc[47] = "sat_usa_pl_cyan_deadeye_skin";
    level.bwh_sc[48] = "sat_usa_pl_cyan_proto_skin";
    level.bwh_sc[49] = "sat_usa_pl_cyan_trained_skin";
    level.bwh_sc[50] = "sat_usa_pl_director_base_bc_skin";
    level.bwh_sc[51] = "sat_usa_pl_director_base_skin";
    level.bwh_sc[52] = "sat_usa_pl_director_vector_bc_skin";
    level.bwh_sc[53] = "sat_usa_pl_director_vector_skin";
    level.bwh_sc[54] = "sat_usa_pl_gray_proto_skin";
    level.bwh_sc[55] = "sat_usa_pl_gray_robot_bc_skin";
    level.bwh_sc[56] = "sat_usa_pl_gray_robot_bp_skin";
    level.bwh_sc[57] = "sat_usa_pl_gray_slugger_skin";
    level.bwh_sc[58] = "sat_usa_pl_maroon_medic_bp_skin";
    level.bwh_sc[59] = "sat_usa_pl_maroon_proto_skin";
    level.bwh_sc[60] = "sat_usa_pl_maroon_redacted_skin";
    level.bwh_sc[61] = "sat_usa_pl_maroon_shadow_bc_skin";
    level.bwh_sc[62] = "sat_usa_pl_maroon_shadow_skin";
    level.bwh_sc[63] = "sat_usa_pl_orange_countermeasure_bc_skin";
    level.bwh_sc[64] = "sat_usa_pl_orange_countermeasure_skin";
    level.bwh_sc[65] = "sat_usa_pl_orange_emea_skin";
    level.bwh_sc[66] = "sat_usa_pl_orange_proto_skin";
    level.bwh_sc[67] = "sat_usa_pl_overlord_base_alt_skin";
    level.bwh_sc[68] = "sat_usa_pl_raven_altitude_bc_skin";
    level.bwh_sc[69] = "sat_usa_pl_raven_altitude_skin";
    level.bwh_sc[70] = "sat_usa_pl_raven_base_bc_skin";
    level.bwh_sc[71] = "sat_usa_pl_raven_base_skin";
    level.bwh_sc[72] = "sat_usa_pl_red_beta_skin";
    level.bwh_sc[73] = "sat_usa_pl_red_proto_skin";
    level.bwh_sc[74] = "sat_usa_pl_red_urban_bc_skin";
    level.bwh_sc[75] = "sat_usa_pl_voss_base_bc_skin";
    level.bwh_sc[76] = "sat_usa_pl_voss_base_skin";
    level.bwh_sc[77] = "sat_usa_pl_voss_cape_bc_skin";
    level.bwh_sc[78] = "sat_usa_pl_voss_cape_skin";
    level.bwh_sc[79] = "sat_usa_pl_white_karma_skin";
    level.bwh_sc[80] = "sat_usa_pl_white_legacy_bc_skin";
    level.bwh_sc[81] = "sat_zaf_pl_peach_cryo_skin";
    level.bwh_sc[82] = "sat_zaf_pl_peach_mud_skin";
    level.bwh_sc[83] = "sat_zaf_pl_peach_proto_skin";
    level.bwh_sc[84] = "sat_zaf_pl_peach_stargazer_skin";
    level.bwh_sc[85] = "sat_zaf_pl_peach_xo_bc_skin";
}
// BWH_SKIN_CODES end

// ---------------------------------------------------------------- every player (12-09 HEROES-COOP-400, Claude 10)
// A friend's pick lives in THEIR PC's kronos_bo6_var; the host script can not read it. Their operators Lua sends
// Engine.NotifyServer("bw_hero_pick", 40000 + code) in a match (code = bwh_pcodes, 0 = no pick); bwh_hear stores it on the player and
// bwh_others ticks every human player that has sent one with the same keeper as the host (stock skin or allowlisted custom body; the
// third-person camera, the arms dvars and the Forge hand-over stay host-only). UNPROVEN in game (no friend run yet).
// Logs (results.json): k_hero_msg_p<n> = the message, k_hero_p<n> = what the keeper did for that player.
bwh_say(step, text)
{
    nengine_store_set("blackwing_own_maps_out", step, text + " | " + gettime());
    nengine_store_save("blackwing_own_maps_out", "results");
}

// 1-based place of this player in level.players (0 = not found)
bwh_pn()
{
    for (self.bwh_pj = level.bwh_z; self.bwh_pj < level.players.size; self.bwh_pj++)
    {
        if (level.players[self.bwh_pj] == self)
        {
            return self.bwh_pj + 1;
        }
    }
    return level.bwh_z;
}

// one listener per player for its operators Lua's messages
bwh_hearall()
{
    for (;;)
    {
        if (isdefined(level.players))
        {
            foreach (bwh_hp in level.players)
            {
                level.bwh_hq = bwh_hp;
                if (isdefined(level.bwh_hq) && !isdefined(level.bwh_hq.bwh_hon))
                {
                    level.bwh_hq.bwh_hon = 1;
                    level.bwh_hq thread bwh_hear();
                }
            }
        }
        wait 0.5;
    }
}

// value = 40000 + code (code 1..999 = bwh_pcodes, 0 = no pick). The client dvar bw_hpick_fb 1 also takes perk_choice_purchase (fallback, off)
bwh_hear()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill(#"luinotifyserver", bwh_hch, bwh_hva);
        self.bwh_hc = bwh_hch;
        self.bwh_hv = bwh_hva;
        if (!isdefined(self.bwh_hc) || !isdefined(self.bwh_hv))
        {
            continue;
        }
        if (self.bwh_hc != "bw_hero_pick" && !(self.bwh_hc == "perk_choice_purchase" && getdvar(@"bw_hpick_fb", "") == "1"))
        {
            continue;
        }
        // 12-09 HEROES-FRIEND-PERK-404: value 50000 + sig = the friend's hero signature perk (sig = perkIdx * 8 + level, 0 = Fat Wallet only);
        // zm_blackwing_perks (bw_hero_perk_watch, bundle zm_bwb_makers) reads self.bwh_psig and gives it free to that player
        self.bwh_pv = int(self.bwh_hv);
        if (self.bwh_pv >= 50000 && self.bwh_pv <= 52047)
        {
            self.bwh_psig = self.bwh_pv - 50000;
            continue;
        }
        self.bwh_hn = int(self.bwh_hv) - 40000;
        if (self.bwh_hn < level.bwh_z || self.bwh_hn > 999)
        {
            continue;
        }
        self.bwh_pbody = "";
        self.bwh_pcode = self.bwh_hn;
        if (self.bwh_hn > 100)
        {
            if (isdefined(level.bwh_custom_models[self.bwh_hn]) && getdvarint("bw_hero_custom", 1) >= 1)
            {
                self.bwh_pbody = level.bwh_custom_models[self.bwh_hn];
                self.bwh_pcode = self.bwh_hn - 100;
            }
            else
            {
                self.bwh_pcode = level.bwh_z;
            }
        }
        if (self.bwh_hn < 1)
        {
            self.bwh_psig = level.bwh_z - 1;
        }
        self.bwh_pskin = "";
        if (self.bwh_hn >= 1 && isdefined(level.bwh_sc[self.bwh_hn]))
        {
            self.bwh_pskin = level.bwh_sc[self.bwh_hn];
        }
        if (!isdefined(self.bwh_hl) || self.bwh_hl != self.bwh_hn)
        {
            self.bwh_hl = self.bwh_hn;
            bwh_say("k_hero_msg_p" + (self bwh_pn()), self.bwh_hc + " " + self.bwh_hv + " = code " + self.bwh_hn + " skin '" + self.bwh_pskin + "'");
        }
    }
}

// the keeper for every human player that is not the host and has sent a message
bwh_others()
{
    foreach (bwh_op in level.players)
    {
        level.bwh_oq = bwh_op;
        if (!isdefined(level.bwh_oq) || isbot(level.bwh_oq) || level.bwh_oq == level.bwh_p || !isdefined(level.bwh_oq.bwh_pcode))
        {
            continue;
        }
        level.bwh_oq bwh_player_tick();
    }
}

// non-host players have no status dvar: the line goes to results.json when it changes
bwh_psay()
{
    // 12-09 HEROES-FRIEND-PERK-404: what zm_blackwing_perks (bw_hero_perk_watch) gave this friend (text in self.bw_hp_info)
    if (isdefined(self.bw_hp_info) && (!isdefined(self.bwh_hp_say) || self.bwh_hp_say != self.bw_hp_info))
    {
        self.bwh_hp_say = self.bw_hp_info;
        bwh_say("k_hero_perk_p" + (self bwh_pn()), self.bw_hp_info);
    }
    if (!isdefined(self.bwh_info) || (isdefined(self.bwh_info_say) && self.bwh_info_say == self.bwh_info))
    {
        return;
    }
    self.bwh_info_say = self.bwh_info;
    bwh_say("k_hero_p" + (self bwh_pn()), self.bwh_info);
}

// ---------------------------------------------------------------- host + switches
bwh_host()
{
    if (!isdefined(level.players) || level.players.size < 1)
    {
        return undefined;
    }
    for (level.bwh_i = level.bwh_z; level.bwh_i < level.players.size; level.bwh_i++)
    {
        level.bwh_c = level.players[level.bwh_i];
        if (isdefined(level.bwh_c) && !isbot(level.bwh_c) && level.bwh_c function_b36623eefe0028c8())
        {
            return level.bwh_c;
        }
    }
    return level.players[level.bwh_z];
}

bwh_tick()
{
    level.bwh_p = bwh_host();
    if (!isdefined(level.bwh_p))
    {
        setdvar("bw_hero_status", "waiting for the host");
        return;
    }

    // kill switch: bw_hero_gsc 0 = this file stops, restores the stock operator and gives play-as back to Forge/Lua
    if (getdvarint("bw_hero_gsc", 1) < 1)
    {
        if (getdvar(@"bw_hero_gsc_owned", "0") == "1")
        {
            setdvar("bw_hero_gsc_owned", "0");
            setdvar("bw_hero_playas", "1");
        }
        if (isdefined(level.bwh_p.bwh_mode) && level.bwh_p.bwh_mode != "" && !istrue(level.bwh_p.bwh_busy))
        {
            level.bwh_p.bwh_busy = 1;
            level.bwh_p.bwh_busy_t = gettime();
            level.bwh_p thread bwh_restore();
        }
        setdvar("bw_hero_status", "off (bw_hero_gsc 0) - Forge play-as path is back");
        return;
    }

    // Forge play-as hand-over. bw_hero_playas 0 that we did not set = the player turned hero bodies off.
    level.bwh_pa = getdvar(@"bw_hero_playas", "1");
    if (level.bwh_pa == "0" && getdvar(@"bw_hero_gsc_owned", "0") != "1")
    {
        setdvar("bw_hero_status", "off (bw_hero_playas 0 set by the player; bw_hero_gsc_owned 1 lets this file run)");
        return;
    }
    if (level.bwh_pa != "0")
    {
        setdvar("bw_hero_playas", "0");
        setdvar("bw_hero_gsc_owned", "1");
    }

    level.bwh_p bwh_player_tick();
    bwh_others();   // 12-09 HEROES-COOP-400: every other human player that sent its pick
}

// ---------------------------------------------------------------- per tick, self = host
bwh_player_tick()
{
    if (!isdefined(self.bwh_init))
    {
        self.bwh_init = 1;
        self.bwh_hid = level.bwh_z;
        self.bwh_alive_was = level.bwh_z;
        self.bwh_ls_was = level.bwh_z;
        self.bwh_life = level.bwh_z;
        self.bwh_round = level.bwh_neg;
        self.bwh_applies = level.bwh_z;
        self.bwh_need = 1;
        self.bwh_why = "match start";
        self.bwh_due = gettime() + 1500;
        self.bwh_key_done = "";
        self.bwh_mode = "";
        self.bwh_info = "";
        self.bwh_busy = level.bwh_z;
        self.bwh_vfail = level.bwh_z;
        self.bwh_next_check = gettime() + 5000;
        self.bwh_bad_ref = "";
        self.bwh_cam3 = level.bwh_z;
    }

    // a game call that errored inside the apply thread leaves bwh_busy set: give up on that skin ref after 4 s
    if (istrue(self.bwh_busy))
    {
        if (gettime() - self.bwh_busy_t > 4000)
        {
            self.bwh_busy = level.bwh_z;
            if (isdefined(self.bwh_try_ref) && self.bwh_try_ref != "")
            {
                self.bwh_bad_ref = self.bwh_try_ref;
            }
            self.bwh_need = 1;
            self.bwh_why = "retry after a stuck apply";
            self.bwh_due = gettime() + 500;
        }
        return;
    }

    if (!isalive(self))
    {
        self.bwh_alive_was = level.bwh_z;
        if (self == level.bwh_p)
        {
            bwh_status("host dead - re-applies on respawn");   // Claude 9 (400 verify): the host's status line only
        }
        return;
    }
    if (!self.bwh_alive_was)
    {
        self.bwh_alive_was = 1;
        self.bwh_life = self.bwh_life + 1;
        self.bwh_vfail = level.bwh_z;
        if (self.bwh_life >= 2)
        {
            self.bwh_need = 1;
            self.bwh_why = "respawn";
            self.bwh_due = gettime() + 1500;
        }
    }

    if (isdefined(self.inlaststand) && self.inlaststand)
    {
        self.bwh_ls_was = 1;
        return;
    }
    if (self.bwh_ls_was)
    {
        self.bwh_ls_was = level.bwh_z;
        self.bwh_need = 1;
        self.bwh_why = "revive";
        self.bwh_due = gettime() + 1000;
    }

    if (isdefined(level.round_number) && level.round_number != self.bwh_round)
    {
        if (self.bwh_round >= 1)
        {
            self.bwh_need = 1;
            self.bwh_why = "round " + level.round_number;
        }
        self.bwh_round = level.round_number;
    }

    // what this player picked: the host from its dvars, every other player from its own message (12-09 HEROES-COOP-400)
    if (self == level.bwh_p)
    {
        self.bwh_hid = getdvarint("bw_hero", level.bwh_z);
        self.bwh_want_body = getdvar(@"bw_hero_body", "");
        self.bwh_want_skin = getdvar(@"bw_hero_skin", "");
        // 12-09 HEROES-FRIEND-UI-401: a friend who HOSTS has the small picker mod, not blackwing_menu, so no hero dvars:
        // then its own message (bwh_hear) is used. A host with a menu pick keeps the dvars (a message of 0 = no pick changes nothing).
        if (self.bwh_hid < 1 && isdefined(self.bwh_pcode) && self.bwh_pcode >= 1)
        {
            self.bwh_hid = self.bwh_pcode;
            self.bwh_want_body = self.bwh_pbody;
            self.bwh_want_skin = self.bwh_pskin;
        }
    }
    else
    {
        self.bwh_hid = self.bwh_pcode;
        self.bwh_want_body = self.bwh_pbody;
        self.bwh_want_skin = self.bwh_pskin;
    }
    if (!isdefined(self.bwh_want_body))
    {
        self.bwh_want_body = "";
    }
    if (!isdefined(self.bwh_want_skin))
    {
        self.bwh_want_skin = "";
    }
    if (self.bwh_hid < 1)
    {
        self.bwh_want_body = "";
        self.bwh_want_skin = "";
    }
    self.bwh_key = "" + self.bwh_hid + "|" + self.bwh_want_body + "|" + self.bwh_want_skin;
    // 11-29 fix: only a NEW key (re)schedules. Before, the due time was pushed 250 ms ahead on EVERY tick while
    // key != key_done, so the apply never started ("applies 0" for ever).
    if (!isdefined(self.bwh_key_seen))
    {
        self.bwh_key_seen = "";
    }
    if (self.bwh_key != self.bwh_key_done && self.bwh_key != self.bwh_key_seen)
    {
        self.bwh_key_seen = self.bwh_key;
        self.bwh_need = 1;
        self.bwh_why = "pick";
        self.bwh_vfail = level.bwh_z;
        self.bwh_bad_ref = "";
        if (self.bwh_due < gettime() + 250)
        {
            self.bwh_due = gettime() + 250;
        }
    }

    // 5 s check: is the body still ours?
    if (!self.bwh_need && gettime() >= self.bwh_next_check)
    {
        self.bwh_next_check = gettime() + 5000;
        if (self bwh_still_ours() < 1 && self.bwh_vfail < 3)
        {
            self.bwh_vfail = self.bwh_vfail + 1;
            self.bwh_need = 1;
            self.bwh_why = "body was reset (" + self.bwh_vfail + "/3)";
            self.bwh_due = gettime();
        }
    }

    // 12-09 HEROES-CAM-TOGGLE-408: bw_hero_cam (0 = first person, 1 = third person, 2 = default: third person only for a look-alike body) was only
    // read when a hero was APPLIED; now the host's value is also watched while a hero is on, so `set bw_hero_cam 1` shows the whole skin at once.
    if (self == level.bwh_p && self.bwh_mode != "" && !self.bwh_need && !istrue(self.bwh_busy))
    {
        self.bwh_cam_now = getdvarint("bw_hero_cam", 2);
        if (!isdefined(self.bwh_cam_seen))
        {
            self.bwh_cam_seen = self.bwh_cam_now;
        }
        if (self.bwh_cam_now != self.bwh_cam_seen)
        {
            self.bwh_cam_seen = self.bwh_cam_now;
            if (self.bwh_mode == "model")
            {
                self bwh_cam(1);
            }
            else
            {
                self bwh_cam(level.bwh_z);
            }
        }
    }

    if (self.bwh_need && gettime() >= self.bwh_due)
    {
        self.bwh_need = level.bwh_z;
        self.bwh_key_done = self.bwh_key;
        self.bwh_applies = self.bwh_applies + 1;
        self.bwh_busy = 1;
        self.bwh_busy_t = gettime();
        self.bwh_info = "apply " + self.bwh_applies + " started (" + self.bwh_why + ")";
        if (self.bwh_want_body == "" && self.bwh_want_skin == "")
        {
            if (self == level.bwh_p)
            {
                setdvar("bw_hero_path", "none");
            }
            self thread bwh_restore();
        }
        else
        {
            self thread bwh_apply();
        }
    }
    if (self == level.bwh_p)
    {
        bwh_status(self.bwh_info);
    }
    else
    {
        self bwh_psay();   // 12-09 HEROES-COOP-400
    }
}

bwh_status(text)
{
    level.bwh_st = text;
    if (!isdefined(level.bwh_p))
    {
        setdvar("bw_hero_status", level.bwh_st);
        return;
    }
    setdvar("bw_hero_status", level.bwh_st + " | path " + getdvar(@"bw_hero_path", "-") + " | hero " + level.bwh_p.bwh_hid
        + " why " + level.bwh_p.bwh_why + " life " + level.bwh_p.bwh_life + " round " + level.bwh_p.bwh_round + " applies "
        + level.bwh_p.bwh_applies + " cam3 " + level.bwh_p.bwh_cam3);
}

// 1 = the host still wears what we put on, 0 = the game reset it (or nothing to check)
bwh_still_ours()
{
    if (self.bwh_mode == "skin")
    {
        if (!isdefined(self.operatorcustomization) || !isdefined(self.operatorcustomization.skinref) || !isdefined(self.bwh_skin_id))
        {
            return 1;
        }
        self.bwh_now_id = namespace_952965bfef60cff8::function_fae2e7aa6e279966(self.operatorcustomization.skinref);
        if (isdefined(self.bwh_now_id) && self.bwh_now_id != self.bwh_skin_id)
        {
            return level.bwh_z;
        }
        return 1;
    }
    if (self.bwh_mode == "model")
    {
        if (isdefined(self.model) && ("" + self.model) != self.bwh_model)
        {
            return level.bwh_z;
        }
        return 1;
    }
    return 1;
}

// ---------------------------------------------------------------- names
// operator ref of a skin ref: up to the part after "pl" (sat_usa_pl_red_proto_skin -> sat_usa_pl_red)
bwh_op_of(r)
{
    level.bwh_oo_r = r;
    level.bwh_oo_t = strtok(level.bwh_oo_r, "_");
    level.bwh_oo_s = "";
    for (level.bwh_oo_i = level.bwh_z; level.bwh_oo_i < level.bwh_oo_t.size; level.bwh_oo_i++)
    {
        if (level.bwh_oo_s != "")
        {
            level.bwh_oo_s = level.bwh_oo_s + "_";
        }
        level.bwh_oo_s = level.bwh_oo_s + level.bwh_oo_t[level.bwh_oo_i];
        if (level.bwh_oo_i >= 1 && level.bwh_oo_t[level.bwh_oo_i - 1] == "pl")
        {
            return level.bwh_oo_s;
        }
    }
    return level.bwh_oo_s;
}

// body_c_sat_usa_pl_amber_proto -> level.bwh_rest = "sat_usa_pl_amber_proto" (1), else "" (0)
bwh_body_rest(b)
{
    level.bwh_br_b = b;
    level.bwh_rest = "";
    level.bwh_br_t = strtok(level.bwh_br_b, "_");
    if (level.bwh_br_t.size < 6 || level.bwh_br_t[level.bwh_z] != "body" || level.bwh_br_t[1] != "c")
    {
        return level.bwh_z;
    }
    level.bwh_br_pl = level.bwh_z;
    for (level.bwh_br_i = 2; level.bwh_br_i < level.bwh_br_t.size; level.bwh_br_i++)
    {
        if (level.bwh_rest != "")
        {
            level.bwh_rest = level.bwh_rest + "_";
        }
        level.bwh_rest = level.bwh_rest + level.bwh_br_t[level.bwh_br_i];
        if (level.bwh_br_t[level.bwh_br_i] == "pl" && level.bwh_br_i >= 3 && level.bwh_br_i < level.bwh_br_t.size - 1)
        {
            level.bwh_br_pl = 1;
        }
    }
    if (!level.bwh_br_pl)
    {
        return level.bwh_z;
    }
    return 1;
}

bwh_cam(third)
{
    self.bwh_cam_want = third;
    self.bwh_cam_mode = getdvarint("bw_hero_cam", 2);
    self.bwh_cam_seen = self.bwh_cam_mode;   // 12-09 HEROES-CAM-TOGGLE-408: what the live watch compares against
    if (self.bwh_cam_mode == 1)
    {
        self.bwh_cam_want = 1;
    }
    else if (self.bwh_cam_mode < 1)
    {
        self.bwh_cam_want = level.bwh_z;
    }
    if (self.bwh_cam_want)
    {
        self setcamerathirdperson(1);
        self.bwh_cam3 = 1;
        return;
    }
    if (self.bwh_cam3)
    {
        self setcamerathirdperson(level.bwh_z);
        self.bwh_cam3 = level.bwh_z;
    }
}

bwh_arms(name)
{
    level.bwh_arms_n = name;
    setdvar("bw_hero_arms_want", level.bwh_arms_n);
    level.bwh_arms_seq = getdvarint("bw_hero_arms_seq", level.bwh_z) + 1;
    setdvar("bw_hero_arms_seq", "" + level.bwh_arms_seq);
}

// ---------------------------------------------------------------- apply (own thread, self = host)
bwh_remember_orig()
{
    if (isdefined(self.bwh_orig_id) || !isdefined(self.operatorcustomization) || !isdefined(self.operatorcustomization.skinref))
    {
        return;
    }
    self.bwh_orig_id = namespace_952965bfef60cff8::function_fae2e7aa6e279966(self.operatorcustomization.skinref);
    if (isdefined(self.bwh_orig_id) && self.bwh_orig_id >= 1)
    {
        self.bwh_orig_ref = namespace_952965bfef60cff8::function_f54ecb89dfab8e8c(self.bwh_orig_id);
    }
}

bwh_apply()
{
    self endon(#"disconnect");
    self bwh_remember_orig();

    // Route A: a real BO7 operator skin (body + head + arms)
    // Custom 3D character models (bw_ch_*) take priority over stock BO7 skins unless bw_hero_custom = 0
    self.bwh_is_custom = getdvarint("bw_hero_custom", 1) >= 1 && self.bwh_want_body != "" && getsubstr(self.bwh_want_body, level.bwh_z, 6) == "bw_ch_";
    self.bwh_try_ref = "";
    if (!self.bwh_is_custom)
    {
        if (self.bwh_want_skin != "")
        {
            self.bwh_try_ref = self.bwh_want_skin;
        }
        else if (bwh_body_rest(self.bwh_want_body))
        {
            self.bwh_try_ref = level.bwh_rest + "_skin";
        }
    }
    self.bwh_steps = "A ref '" + self.bwh_try_ref + "'";
    if (!isdefined(self.operatorcustomization))
    {
        self.bwh_steps = self.bwh_steps + " no operatorcustomization";
    }
    else if (self.bwh_try_ref != "" && self.bwh_try_ref == self.bwh_bad_ref)
    {
        self.bwh_steps = self.bwh_steps + " refused before (skipped)";
    }
    if (self.bwh_try_ref != "" && self.bwh_try_ref != self.bwh_bad_ref && isdefined(self.operatorcustomization))
    {
        self.bwh_info = "A: checking " + self.bwh_try_ref;
        self.bwh_ok = self function_41d9b8754a37a071(self.bwh_try_ref);
        self.bwh_steps = self.bwh_steps + " valid=" + (istrue(self.bwh_ok) ? "1" : "0");
        if (istrue(self.bwh_ok))
        {
            self.bwh_try_op = bwh_op_of(self.bwh_try_ref);
            self.bwh_info = "A: operator call " + self.bwh_try_op + " / " + self.bwh_try_ref;
            self operator::function_8a20b5520866f917(self.bwh_try_op, self.bwh_try_ref);
            self.bwh_steps = self.bwh_steps + " call(" + self.bwh_try_op + ") returned";
            wait 0.25;
            self.bwh_skin_id = undefined;
            if (isdefined(self.operatorcustomization) && isdefined(self.operatorcustomization.skinref))
            {
                self.bwh_skin_id = namespace_952965bfef60cff8::function_fae2e7aa6e279966(self.operatorcustomization.skinref);
            }
            if (isdefined(self.bwh_skin_id) && (!isdefined(self.bwh_orig_id) || self.bwh_skin_id != self.bwh_orig_id || self.bwh_try_ref == self.bwh_orig_ref))
            {
                self.bwh_mode = "skin";
                self.bwh_model = "";
                if (self == level.bwh_p)
                {
                    self bwh_cam(level.bwh_z);
                    self bwh_arms("");
                    setdvar("bw_hero_path", "skin");
                }
                self.bwh_info = "SKIN " + self.bwh_try_ref + " (id " + self.bwh_skin_id + ", was " + (isdefined(self.bwh_orig_id) ? self.bwh_orig_id : "?")
                    + ", arms from the skin) [" + self.bwh_steps + "]";
                self.bwh_try_ref = "";
                self.bwh_busy = level.bwh_z;
                return;
            }
        }
        if (istrue(self.bwh_ok))
        {
            self.bwh_steps = self.bwh_steps + " but skin id " + (isdefined(self.bwh_skin_id) ? self.bwh_skin_id : "none") + " = refused";
        }
        self.bwh_bad_ref = self.bwh_try_ref;
    }
    self.bwh_try_ref = "";

    // Per-player models must never write the host's camera, head or arms dvars.
    if (self != level.bwh_p && self.bwh_is_custom && isdefined(self.bwh_pbody) && self.bwh_want_body == self.bwh_pbody)
    {
        self.bwh_model = self.bwh_want_body;
        if (!isdefined(self.model) || ("" + self.model) != self.bwh_model)
        {
            self detachall();
            self setmodel(self.bwh_model);
        }
        self.bwh_mode = "model";
        self.bwh_info = "BODY co-op " + self.bwh_model;
        self.bwh_busy = level.bwh_z;
        return;
    }
    // Other look-alikes and camera/arms controls remain host-only.
    if (self != level.bwh_p)
    {
        self.bwh_info = "NONE no usable BO7 skin for this player (a look-alike body is host only) - stock operator [" + self.bwh_steps + "]";
        self.bwh_busy = level.bwh_z;
        return;
    }
    // Route B: BO7 look-alike model (Forge play-as calls)
    if (self.bwh_want_body == "")
    {
        setdvar("bw_hero_path", "none");
        self.bwh_info = "NONE hero " + self.bwh_hid + " has no usable skin and no body - stock operator [" + self.bwh_steps + "]";
        self.bwh_busy = level.bwh_z;
        return;
    }
    if (self.bwh_mode == "skin" && isdefined(self.bwh_orig_ref) && isstring(self.bwh_orig_ref) && self.bwh_orig_ref != "")
    {
        // leaving a hero skin: put the player's own operator back first (its arms), then the model goes on top
        self.bwh_r_op = bwh_op_of(self.bwh_orig_ref);
        self operator::function_8a20b5520866f917(self.bwh_r_op, self.bwh_orig_ref);
        wait 0.25;
    }
    self.bwh_model = self.bwh_want_body;
    self.bwh_steps = self.bwh_steps + " | B body " + self.bwh_model;
    if (!isdefined(self.model) || ("" + self.model) != self.bwh_model)
    {
        self.bwh_info = "B: setmodel " + self.bwh_model;
        self detachall();
        self setmodel(self.bwh_model);
        self.bwh_steps = self.bwh_steps + " setmodel returned, model now " + (isdefined(self.model) ? ("" + self.model) : "undefined");
        // optional head for a body_c_* model: attach is not used by any linked BO7 script yet, so the arms file does it
        setdvar("bw_hero_head_want", "");
        if (getdvarint("bw_hero_head", level.bwh_z) >= 1 && bwh_body_rest(self.bwh_model))
        {
            setdvar("bw_hero_head_want", "head_c_" + level.bwh_rest);
        }
        level.bwh_dseq = getdvarint("bw_hero_detach_seq", level.bwh_z) + 1;
        setdvar("bw_hero_detach_seq", "" + level.bwh_dseq);
    }
    self.bwh_mode = "model";
    self bwh_cam(1);
    if (bwh_body_rest(self.bwh_model))
    {
        self bwh_arms("vm_c_" + level.bwh_rest);
    }
    else
    {
        self bwh_arms("");
    }
    setdvar("bw_hero_path", "body");
    self.bwh_info = "BODY " + self.bwh_model + " (third person; arms want '" + getdvar(@"bw_hero_arms_want", "") + "') [" + self.bwh_steps + "]";
    self.bwh_busy = level.bwh_z;
}

// back to the player's own BO7 operator (hero cleared, or bw_hero_gsc 0)
bwh_restore()
{
    self endon(#"disconnect");
    if (self.bwh_mode != "" && isdefined(self.bwh_orig_ref) && isstring(self.bwh_orig_ref) && self.bwh_orig_ref != "")
    {
        if (self function_41d9b8754a37a071(self.bwh_orig_ref))
        {
            self.bwh_r_op = bwh_op_of(self.bwh_orig_ref);
            self operator::function_8a20b5520866f917(self.bwh_r_op, self.bwh_orig_ref);
        }
    }
    if (self.bwh_cam3)
    {
        self setcamerathirdperson(level.bwh_z);
        self.bwh_cam3 = level.bwh_z;
    }
    if (self == level.bwh_p)
    {
        self bwh_arms("");
    }
    self.bwh_mode = "";
    self.bwh_model = "";
    self.bwh_info = "NONE no hero picked - stock BO7 operator";
    self.bwh_busy = level.bwh_z;
}
