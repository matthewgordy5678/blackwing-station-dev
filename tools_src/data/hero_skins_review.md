# Hero -> BO7 operator skin (route A) review, 11-29

Made by tools/match_heroes_to_bo7_skins.py from the 105 real BO7 skin refs (game stringtables). Tags are from the
skin NAMES; check in game (pick the hero, or Phantom menu look). Fix a row in the Character Maker: BO7 operator skin.
The route-B body stays as the fallback when the game refuses a skin.

738 heroes: 735 with a skin, 3 creatures on their creature body, 85 skins used

| # | hero | BO7 skin | why | fallback body |
|---|---|---|---|---|
| 1 | LUKE SKYWALKER | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'luke') | c_sat_zmb_hornet_zombie_male_robe_brown |
| 2 | OBI-WAN KENOBI | sat_jpn_pl_scarlet_shepard_skin | jedi (name has 'obi-wan') | c_sat_zmb_scarab_zombie_male_hood_brown |
| 3 | MACE WINDU | sat_nzl_pl_rose_toa_skin | jedi (name has 'mace windu') | c_sat_zmb_hornet_zombie_male_robe_brown |
| 4 | AHSOKA TANO | sat_usa_pl_amber_magic_skin | jedi (name has 'ahsoka') | c_sat_zmb_hornet_zombie_fem_kimono |
| 5 | CAL KESTIS | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'cal kestis') | c_sat_zmb_scarab_zombie_male_hood_brown |
| 6 | KANAN JARRUS | sat_usa_pl_voss_cape_skin | jedi (name has 'kanan') | body_c_sat_rus_pl_weaver_rogue |
| 7 | PRINCESS LEIA | sat_ger_pl_blue_caesars_skin | noble (name has 'princess') | body_civ_amsterdam_girl_3_2 |
| 8 | EZRA BRIDGER | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'ezra') | body_c_sat_t10_rus_pl_weaver_rogue_clean |
| 9 | CHEWBACCA | sat_usa_pl_amber_alpine_bc_skin | wookiee (name has 'chewbacca') | c_sat_zmb_cosmo_zombie_spacesuit_male_2_tan |
| 10 | ANAKIN SKYWALKER | sat_jpn_pl_scarlet_shepard_skin | jedi (name has 'anakin') | c_sat_zmb_hornet_zombie_male_robe_brown |
| 11 | YODA | sat_nzl_pl_rose_toa_skin | hooded_small (name has 'yoda') | c_sat_zmb_dlc2_zombie_male_bowling_open_brown |
| 12 | DIN DJARIN | sat_ger_pl_blue_vein_skin | mando (name has 'din djarin') | body_c_sat_ger_pl_purple_proto |
| 13 | SABINE WREN | sat_ind_pl_azure_rhino_skin | mando (name has 'sabine') | body_c_sat_rus_pl_magenta_proto |
| 14 | HERA SYNDULLA | sat_usa_pl_raven_altitude_bc_skin | pilot (name has 'hera') | body_civ_amsterdam_girl_3_3 |
| 15 | HAN SOLO (HOTH) | sat_usa_pl_amber_alpine_bp_skin | snow (name has 'hoth') | body_civ_me_male_1_1 |
| 16 | ORGUS DIN (JEDI MASTER) | sat_usa_pl_amber_magic_skin | jedi (name has 'orgus') | c_sat_zmb_scarab_zombie_male_hood_brown |
| 17 | BO-KATAN KRYZE | sat_usa_pl_black_subject_bp_skin | mando (name has 'bo-katan') | body_c_sat_jpn_pl_scarlet_proto |
| 18 | PADME AMIDALA | sat_ger_pl_purple_fancy_skin | noble (name has 'padme') | body_civ_amsterdam_girl_3_2 |
| 19 | OBI-WAN KENOBI (2005) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'obi-wan') | c_sat_zmb_hornet_zombie_male_robe |
| 20 | BOBA FETT (2005) | sat_usa_pl_black_virus_skin | mando (name has 'boba fett') | body_c_sat_jpn_pl_scarlet_proto_hornet |
| 21 | CLONE TROOPER PHASE II (2017) | sat_ger_pl_purple_chemicals_bc_skin | trooper_white (name has 'clone') | c_sat_zmb_farm_zombie_overalls_male_heavy_white |
| 22 | CLONE COMMANDER (2005) | sat_ger_pl_purple_chemicals_skin | trooper_white (name has 'clone') | c_sat_zmb_hornet_zombie_male_gardener_masked |
| 23 | STORMTROOPER (2017) | sat_ger_pl_purple_cryo_bc_skin | trooper_white (name has 'stormtrooper') | body_c_sat_usa_pl_amber_proto |
| 24 | ARC TROOPER (2005) | sat_ger_pl_purple_cryo_skin | trooper_white (name has 'arc') | body_c_sat_usa_pl_silver_proto |
| 25 | SCOUT TROOPER (2017) | sat_usa_pl_white_karma_skin | trooper_white (name has 'scout trooper') | body_c_sat_usa_pl_silver_proto_neo |
| 26 | WAMPANOAG (1621) | sat_chn_pl_gold_blood_skin | operator (no keyword: default soldier operator) | c_sat_zmb_dlc2_zombie_male_longsleeve_brown |
| 27 | PILGRIM (1621) | sat_chn_pl_gold_force_skin | operator (no keyword: default soldier operator) | c_sat_zmb_hornet_zombie_male_robe_blue |
| 28 | DARK TROOPER (2005) | sat_usa_pl_black_bot_skin | robot (name has 'dark trooper') | body_c_sat_scorestreak_pl_juggerbot_base |
| 29 | B1 BATTLE DROID (2017) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'b1') | body_c_sat_scorestreak_pl_juggerbot_base_board_dst |
| 30 | MAGNAGUARD (2005) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'magnaguard') | body_c_sat_scorestreak_pl_juggerbot_base_upleg_dst |
| 31 | WOOKIEE WARRIOR (2005) | sat_usa_pl_amber_alpine_bc_skin | wookiee (name has 'wookiee') | c_sat_zmb_cosmo_zombie_spacesuit_male_2_tan |
| 32 | OBI-WAN KENOBI (2017) | sat_usa_pl_voss_cape_skin | jedi (name has 'obi-wan') | c_sat_zmb_scarab_zombie_male_hood |
| 33 | DEMPSEY (PRIMIS) | sat_chn_pl_gold_jungle_bc_skin | soldier (name has 'dempsey') | body_civ_me_male_1_1 |
| 34 | NIKOLAI (PRIMIS) | sat_chn_pl_gold_jungle_skin | soldier (name has 'nikolai') | body_civ_me_male_1_1 |
| 35 | NIKOLAI (PRIMIS, NO HAT) | sat_chn_pl_gold_milsim_skin | soldier (name has 'nikolai') | c_sat_zmb_cabin_zombie_hunter_male_bando |
| 36 | TAKEO (PRIMIS) | sat_chn_pl_gold_proto_skin | soldier (name has 'takeo') | c_sat_zmb_cabin_zombie_hunter_male_binoculars |
| 37 | TAKEO (PRIMIS, NO HAT) | sat_ger_pl_blue_active_skin | soldier (name has 'takeo') | c_sat_zmb_cabin_zombie_hunter_male_sack |
| 38 | DEMPSEY (ULTIMIS) | sat_ger_pl_blue_fire_skin | soldier (name has 'dempsey') | c_sat_zmb_diner_zombie_male_cook |
| 39 | NIKOLAI (ULTIMIS) | sat_ger_pl_blue_proto_skin | soldier (name has 'nikolai') | c_sat_zmb_diner_zombie_male_cook_2 |
| 40 | RICHTOFEN (ULTIMIS) | sat_ind_pl_azure_surgeon_bc_skin | scientist (name has 'richtofen') | c_sat_zmb_diner_zombie_male_cook_thin |
| 41 | TAKEO (ULTIMIS) | sat_ind_pl_azure_merc_skin | soldier (name has 'takeo') | c_sat_zmb_diner_zombie_male_tanktop |
| 42 | RUIN | sat_usa_pl_maroon_redacted_skin | heavy (name has 'ruin') | c_jup_zmb_mangler_armor_helmet |
| 43 | BATTERY | sat_ger_pl_blue_vein_skin | heavy (name has 'battery') | c_jup_zmb_mangler_armor_helmet_hvt |
| 44 | PROPHET | sat_ind_pl_azure_proto_skin | soldier (name has 'prophet') | c_jup_zmb_mangler_hvt |
| 45 | CAMPAIGN SOLDIER | sat_jpn_pl_scarlet_battle_skin | soldier (name has 'campaign') | body_c_sat_ger_pl_purple_proto |
| 46 | CAMPAIGN SOLDIER (FEMALE) | sat_jpn_pl_scarlet_fold_skin | soldier (name has 'campaign') | body_c_sat_jpn_pl_scarlet_proto |
| 47 | CLONE TROOPER (2005) | sat_usa_pl_white_legacy_bc_skin | trooper_white (name has 'clone') | body_c_sat_usa_pl_white_proto |
| 48 | REBEL PILOT (2005) | sat_usa_pl_raven_altitude_skin | pilot (name has 'pilot') | body_c_sat_jpn_pl_scarlet_proto_hornet |
| 49 | TIE FIGHTER PILOT (2005) | sat_usa_pl_raven_base_bc_skin | pilot (name has 'tie fighter') | body_c_sat_rus_pl_magenta_proto |
| 50 | SNOWTROOPER (2005) | sat_usa_pl_amber_alpine_bp_skin | snow (name has 'snowtrooper') | c_sat_zmb_farm_zombie_overalls_male_heavy_white |
| 51 | TUSKEN RAIDER (2005) | sat_rus_pl_magenta_wasteland_skin | desert (name has 'tusken') | c_sat_zmb_dlc2_zombie_male_bowling_open_brown |
| 52 | IMPERIAL OFFICER (2005) | sat_usa_pl_director_base_bc_skin | officer (name has 'officer') | body_c_sat_gbr_pl_grey_sable |
| 53 | CLONE JET TROOPER (2005) | sat_zaf_pl_peach_cryo_skin | trooper_white (name has 'clone') | c_sat_zmb_hornet_zombie_male_gardener_masked |
| 54 | CLONE TROOPER, PHASE I (2005) | sat_ger_pl_purple_chemicals_bc_skin | trooper_white (name has 'clone') | body_c_sat_usa_pl_amber_proto |
| 55 | HOTH REBEL TROOPER (2005) | sat_usa_pl_amber_alpine_bc_skin | snow (name has 'hoth') | body_c_sat_usa_pl_silver_proto |
| 56 | SHOCK TROOPER (2005) | sat_mex_pl_green_beta_skin | soldier (name has 'trooper') | body_c_sat_ger_pl_purple_proto |
| 57 | BOTHAN SPY (2005) | sat_mex_pl_green_phase_skin | soldier (name has 'spy') | c_sat_zmb_farm_zombie_overall_male_flannel |
| 58 | AT-AT DRIVER (2005) | sat_usa_pl_raven_base_skin | pilot (name has 'at-at driver') | body_sat_pl_juggerbot_ai_guild |
| 59 | CLONE SHARPSHOOTER (2005) | sat_ger_pl_purple_chemicals_skin | trooper_white (name has 'clone') | body_c_sat_usa_pl_silver_proto_neo |
| 60 | REBEL VANGUARD (2005) | sat_mex_pl_green_proto_skin | soldier (name has 'rebel') | body_c_sat_jpn_pl_scarlet_proto |
| 61 | CLONE HEAVY TROOPER (2005) | sat_ind_pl_azure_rhino_skin | heavy (name has 'heavy') | body_opforce_juggernaut_buttpads |
| 62 | REBEL FLEET TROOPER (2005) | sat_nzl_pl_rose_proto_skin | soldier (name has 'rebel') | body_c_sat_jpn_pl_scarlet_proto_hornet |
| 63 | JAWA (2005) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'jawa') | c_sat_zmb_dlc2_zombie_male_longsleeve_brown |
| 64 | DARTH VADER (2017) | sat_usa_pl_black_subject_bp_skin | heavy_black (name has 'darth vader') | body_opforce_juggernaut_neckguard |
| 65 | RICHTOFEN (PRIMIS) | sat_ind_pl_azure_surgeon_bp_skin | scientist (name has 'richtofen') | c_sat_zmb_farm_zombie_overall_male_flannel_green |
| 66 | NERO (SHADOWS) | sat_usa_pl_maroon_proto_skin | soldier (name has 'nero') | body_c_sat_usa_pl_black_bot |
| 67 | JESSICA (SHADOWS) | sat_usa_pl_maroon_shadow_bc_skin | soldier (name has 'jessica') | body_opforce_juggernaut_buttpads |
| 68 | JACK (SHADOWS) | sat_usa_pl_maroon_shadow_skin | soldier (name has 'jack') | body_opforce_juggernaut_neckguard |
| 69 | FLOYD (SHADOWS) | sat_usa_pl_maroon_proto_skin | soldier (name has 'floyd') | body_opforce_juggernaut_neutral |
| 70 | BX COMMANDO DROID (2017) | sat_usa_pl_black_bot_skin | robot (name has 'droid') | body_sat_pl_juggerbot_ai_guild |
| 71 | LUKE SKYWALKER (2005) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'luke') | c_sat_zmb_zombie_male_robed_hood |
| 72 | DARTH VADER (2005) | sat_usa_pl_black_virus_skin | heavy_black (name has 'darth vader') | body_opforce_juggernaut_neutral |
| 73 | DARTH MAUL (2005) | sat_chn_pl_gold_hooded_skin | sith (name has 'darth') | c_sat_zmb_hornet_zombie_male_robe_black |
| 74 | MACE WINDU (2005) | sat_nzl_pl_rose_toa_skin | jedi (name has 'mace windu') | c_sat_zmb_zombie_male_robed_sash |
| 75 | COUNT DOOKU (2005) | sat_ind_pl_violet_assassin_skin | sith (name has 'dooku') | c_sat_zmb_hornet_zombie_male_robe_black |
| 76 | EMPEROR PALPATINE (2005) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'emperor') | c_sat_zmb_robed_templar_black |
| 77 | ANAKIN SKYWALKER (2005) | sat_usa_pl_amber_magic_skin | jedi (name has 'anakin') | c_sat_zmb_zombie_male_robed_sash_hood |
| 78 | HAN SOLO (2005) | sat_mex_pl_indigo_heist_skin | smuggler (name has 'han solo') | c_sat_zmb_farm_zombie_overall_male_shirtless |
| 79 | PRINCESS LEIA (2005) | sat_usa_pl_amber_celtic_skin | noble (name has 'princess') | body_civ_amsterdam_girl_3_3 |
| 80 | YODA (2005) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'yoda') | c_sat_zmb_scarab_zombie_male_green |
| 81 | AAYLA SECURA (2005) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'aayla') | c_sat_zmb_hornet_zombie_fem_kimono_masked |
| 82 | KI-ADI-MUNDI (2005) | sat_usa_pl_voss_cape_skin | jedi (name has 'ki-adi') | c_sat_zmb_zombie_male_robed_shirtless |
| 83 | GENERAL GRIEVOUS (2005) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'grievous') | body_c_sat_scorestreak_pl_juggerbot_base |
| 84 | JANGO FETT (2005) | sat_usa_pl_maroon_redacted_skin | mando (name has 'jango fett') | body_c_sat_rus_pl_magenta_proto |
| 85 | B1 BATTLE DROID (2005) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'b1') | body_c_sat_scorestreak_pl_juggerbot_base_board_dst |
| 86 | SUPER BATTLE DROID (2005) | sat_usa_pl_black_bot_skin | robot (name has 'droid') | body_c_sat_scorestreak_pl_juggerbot_base_upleg_dst |
| 87 | BOSS (REPUBLIC COMMANDO) | sat_chn_pl_gold_jungle_bc_skin | forest (name has 'commando') | c_sat_zmb_dlc2_zombie_hazmat_shirtless_green |
| 88 | FIXER (REPUBLIC COMMANDO) | sat_chn_pl_gold_jungle_skin | forest (name has 'commando') | c_sat_zmb_dlc2_zombie_hazmat_shirtless_green |
| 89 | SCORCH (REPUBLIC COMMANDO) | sat_mex_pl_green_proto_skin | forest (name has 'commando') | body_c_sat_mex_pl_green_proto |
| 90 | SEV (REPUBLIC COMMANDO) | sat_chn_pl_gold_jungle_bc_skin | forest (name has 'commando') | c_sat_zmb_dlc2_zombie_hazmat_shirtless_green |
| 91 | CLONE TROOPER (REPUBLIC COMMANDO) | sat_ger_pl_purple_cryo_bc_skin | trooper_white (name has 'clone') | body_c_sat_mex_pl_green_proto |
| 92 | TRANDOSHAN MERCENARY (REPUBLIC COMMANDO) | sat_usa_pl_cyan_deadeye_skin | bounty (name has 'merc') | c_sat_zmb_scarab_zombie_male_green |
| 93 | KYLE KATARN (JEDI OUTCAST) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'jedi') | c_sat_zmb_zombie_male_robed_shirtless_melt |
| 94 | JAN ORS (JEDI OUTCAST) | sat_nzl_pl_rose_toa_skin | jedi (name has 'jedi') | body_c_sat_rus_pl_weaver_rogue |
| 95 | LUKE SKYWALKER (JEDI OUTCAST) | sat_usa_pl_amber_magic_skin | jedi (name has 'luke') | body_c_sat_t10_rus_pl_weaver_rogue_clean |
| 96 | LANDO CALRISSIAN (JEDI OUTCAST) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'jedi') | c_sat_zmb_hornet_zombie_male_robe_brown |
| 97 | DESANN (JEDI OUTCAST) | sat_usa_pl_voss_cape_skin | jedi (name has 'jedi') | c_sat_zmb_scarab_zombie_male_hood_brown |
| 98 | TAVION AXMIS (JEDI OUTCAST) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'jedi') | body_c_sat_zmb_npc_weaver_vietnam |
| 99 | GALAK FYYAR (JEDI OUTCAST) | sat_jpn_pl_scarlet_shepard_skin | jedi (name has 'jedi') | c_sat_zmb_hornet_zombie_male_robe_blue |
| 100 | MORGAN KATARN (JEDI OUTCAST) | sat_nzl_pl_rose_toa_skin | jedi (name has 'jedi') | c_sat_zmb_hornet_zombie_fem_kimono_purple |
| 101 | MON MOTHMA (JEDI OUTCAST) | sat_usa_pl_amber_magic_skin | jedi (name has 'jedi') | c_sat_zmb_hornet_zombie_fem_kimono_ripped |
| 102 | REELO BARUK (JEDI OUTCAST) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'jedi') | c_sat_zmb_hornet_zombie_male_robe_red |
| 103 | KYLE KATARN (DARK FORCES II) | sat_ind_pl_violet_techcult_skin | sith (data has 'sith') | c_sat_zmb_robed_templar_crest_black |
| 104 | JEREC (DARK FORCES II) | sat_ind_pl_violet_assassin_skin | sith (data has 'sith') | c_sat_zmb_robed_templar_shirtless_black |
| 105 | BOC (DARK FORCES II) | sat_ind_pl_violet_techcult_bc_skin | sith (data has 'sith') | c_sat_zmb_shade |
| 106 | SARISS (DARK FORCES II) | sat_ind_pl_violet_techcult_skin | sith (data has 'sith') | c_sat_zmb_shade_body_headless |
| 107 | YUN (DARK FORCES II) | sat_ind_pl_violet_assassin_skin | sith (data has 'sith') | c_sat_zmb_shade_dark |
| 108 | PIC (DARK FORCES II) | sat_ind_pl_violet_techcult_bc_skin | sith (data has 'sith') | c_sat_zmb_shade_eyeball |
| 109 | GORC (DARK FORCES II) | sat_ind_pl_violet_techcult_skin | sith (data has 'sith') | c_sat_zmb_shade_eyeball_dish |
| 110 | JAN ORS (DARK FORCES II) | sat_zaf_pl_peach_stargazer_skin | pilot (data has 'pilot') | c_sat_zmb_shade_locust_irradiated |
| 111 | MARA JADE (MYSTERIES OF THE SITH) | sat_chn_pl_gold_hooded_skin | sith (name has 'sith') | c_sat_zmb_hornet_zombie_fem_kimono_ripped_black |
| 112 | KYLE KATARN (MYSTERIES OF THE SITH) | sat_ind_pl_violet_assassin_skin | sith (name has 'sith') | c_sat_zmb_hornet_zombie_male_robe_black |
| 113 | DARTH REVAN (KOTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'darth') | c_sat_zmb_hornet_zombie_male_kimono_black |
| 114 | BASTILA SHAN (KOTOR) | sat_usa_pl_voss_cape_skin | jedi (name has 'bastila') | c_sat_zmb_hornet_zombie_male_kimono |
| 115 | CARTH ONASI (KOTOR) | sat_usa_pl_cyan_augment_skin | operator (no keyword: default soldier operator) | c_sat_zmb_scarab_zombie_male_hood_blue |
| 116 | MISSION VAO (KOTOR) | sat_usa_pl_cyan_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_robed_templar_black |
| 117 | ZAALBAR (KOTOR) | sat_usa_pl_amber_alpine_bp_skin | wookiee (name has 'zaalbar') | c_sat_zmb_security_guard_shortsleeve_tan |
| 118 | CANDEROUS ORDO (KOTOR) | sat_usa_pl_cyan_trained_skin | operator (no keyword: default soldier operator) | c_sat_zmb_scarab_zombie_male_hood_red |
| 119 | JOLEE BINDO (KOTOR) | sat_usa_pl_gray_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_scarab_zombie_male_robed_hood_grey |
| 120 | JUHANI (KOTOR) | sat_usa_pl_gray_slugger_skin | operator (no keyword: default soldier operator) | c_sat_zmb_zombie_male_robed_shirtless_melt_red |
| 121 | HK-47 (KOTOR) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'hk-4') | body_sat_pl_juggerbot_ai_guild |
| 122 | DARTH MALAK (KOTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'darth') | c_sat_zmb_robed_templar_crest_black |
| 123 | CALO NORD (KOTOR) | sat_usa_pl_orange_countermeasure_bc_skin | operator (no keyword: default soldier operator) | c_sat_zmb_zombie_male_robed_shirtless_red |
| 124 | DARTH BANDON (KOTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'darth') | c_sat_zmb_robed_templar_shirtless_black |
| 125 | ADMIRAL SAUL KARATH (KOTOR) | sat_usa_pl_director_base_skin | officer (name has 'admiral') | c_sat_zmb_farm_zombie_shirtless_male |
| 126 | SITH TROOPER (KOTOR) | sat_usa_pl_black_subject_bp_skin | heavy_black (name has 'sith trooper') | body_sp_opforce_aq_jugg_basebody |
| 127 | DARK JEDI (KOTOR) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'jedi') | c_sat_zmb_shade |
| 128 | MANDALORIAN (KOTOR) | sat_ger_pl_blue_vein_skin | mando (name has 'mandalor') | body_c_sat_usa_pl_amber_proto |
| 129 | GAMORREAN (KOTOR) | sat_ind_pl_azure_rhino_skin | heavy (name has 'gamorrean') | c_sat_zmb_cosmo_zombie_spacesuit_male_2_tan |
| 130 | RAKGHOUL (KOTOR) | - | creature, keeps its creature body | c_t10_zmb_ghoul_body |
| 131 | JANGO FETT (BOUNTY HUNTER) | sat_usa_pl_black_virus_skin | mando (name has 'jango fett') | body_c_sat_usa_pl_white_proto |
| 132 | ZAM WESELL (BOUNTY HUNTER) | sat_ind_pl_azure_merc_skin | bounty (name has 'bounty') | c_sat_zmb_diner_zombie_fem_heavy_flannel |
| 133 | MONTROSS (BOUNTY HUNTER) | sat_jpn_pl_scarlet_battle_skin | bounty (name has 'bounty') | body_sp_opforce_aq_jugg_helmet |
| 134 | KOMARI VOSA (BOUNTY HUNTER) | sat_usa_pl_cyan_deadeye_skin | bounty (name has 'bounty') | body_sp_opforce_aq_jugg_neckguard |
| 135 | ROZATTA (BOUNTY HUNTER) | sat_ind_pl_azure_merc_skin | bounty (name has 'bounty') | body_sp_opforce_aq_jugg_qamis |
| 136 | STARKILLER (FORCE UNLEASHED) | sat_ind_pl_violet_techcult_skin | sith (data has 'sith') | c_sat_zmb_scarab_zombie_male_hood_blue |
| 137 | RAHM KOTA (FORCE UNLEASHED) | sat_chn_pl_gold_hooded_skin | sith (data has 'sith') | c_sat_zmb_scarab_zombie_male_hood_red |
| 138 | JUNO ECLIPSE (FORCE UNLEASHED) | sat_zaf_pl_peach_xo_bc_skin | pilot (data has 'pilot') | c_sat_zmb_scarab_zombie_male_robed_hood_grey |
| 139 | PROXY (FORCE UNLEASHED) | sat_usa_pl_gray_robot_bp_skin | robot (data has 'droid') | c_sat_zmb_zombie_male_robed_shirtless_melt_red |
| 140 | MARIS BROOD (FORCE UNLEASHED) | sat_ind_pl_violet_assassin_skin | sith (data has 'sith') | c_sat_zmb_zombie_male_robed_shirtless_red |
| 141 | SHAAK TI (FORCE UNLEASHED) | sat_jpn_pl_scarlet_shepard_skin | jedi (name has 'shaak ti') | c_sat_zmb_hornet_zombie_male_kimono_masked |
| 142 | DARTH VADER (FORCE UNLEASHED) | sat_usa_pl_maroon_redacted_skin | heavy_black (name has 'darth vader') | c_sat_zmb_farm_zombie_overalls_male_heavy |
| 143 | EMPEROR PALPATINE (FORCE UNLEASHED) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'emperor') | c_sat_zmb_shade_body_headless |
| 144 | STORMTROOPER (FORCE UNLEASHED) | sat_ger_pl_purple_cryo_skin | trooper_white (name has 'stormtrooper') | c_sat_zmb_farm_zombie_overalls_male_heavy_white |
| 145 | JADEN KORR (JEDI ACADEMY) | sat_nzl_pl_rose_toa_skin | jedi (name has 'jedi') | c_sat_zmb_hornet_zombie_male_robe |
| 146 | KYLE KATARN (JEDI ACADEMY) | sat_usa_pl_amber_magic_skin | jedi (name has 'jedi') | c_sat_zmb_scarab_zombie_male_hood |
| 147 | LUKE SKYWALKER (JEDI ACADEMY) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'luke') | c_sat_zmb_zombie_male_robed_hood |
| 148 | ROSH PENIN (JEDI ACADEMY) | sat_usa_pl_voss_cape_skin | jedi (name has 'jedi') | c_sat_zmb_zombie_male_robed_sash |
| 149 | TAVION AXMIS (JEDI ACADEMY) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'jedi') | c_sat_zmb_zombie_male_robed_sash_hood |
| 150 | ALORA (JEDI ACADEMY) | sat_jpn_pl_scarlet_shepard_skin | jedi (name has 'jedi') | c_sat_zmb_zombie_male_robed_shirtless |
| 151 | KOTHOS TWINS (JEDI ACADEMY) | sat_nzl_pl_rose_toa_skin | jedi (name has 'jedi') | c_sat_zmb_zombie_male_robed_shirtless_melt |
| 152 | CHEWBACCA (JEDI ACADEMY) | sat_usa_pl_amber_alpine_bc_skin | wookiee (name has 'chewbacca') | c_sat_zmb_dlc2_zombie_male_longsleeve_brown |
| 153 | BOBA FETT (JEDI ACADEMY) | sat_ger_pl_blue_vein_skin | mando (name has 'boba fett') | c_sat_zmb_farm_zombie_overalls_male_heavy_brown |
| 154 | RAX JORIS (JEDI ACADEMY) | sat_usa_pl_amber_magic_skin | jedi (name has 'jedi') | body_c_sat_rus_pl_weaver_rogue |
| 155 | DARTH SION (KOTOR II) | sat_ind_pl_violet_techcult_skin | sith (name has 'darth') | c_sat_zmb_shade_dark |
| 156 | DARTH NIHILUS (KOTOR II) | sat_chn_pl_gold_hooded_skin | sith (name has 'darth') | c_sat_zmb_shade_eyeball |
| 157 | KREIA (KOTOR II) | sat_ind_pl_violet_assassin_skin | sith (name has 'kreia') | c_sat_zmb_hornet_zombie_fem_kimono_ripped_black |
| 158 | HK-47 (KOTOR II) | sat_usa_pl_black_bot_skin | robot (name has 'hk-4') | body_c_sat_zmb_npc_pops_humanoid |
| 159 | SITH TROOPER (KOTOR II) | sat_usa_pl_black_subject_bp_skin | heavy_black (name has 'sith trooper') | c_sat_zmb_farm_zombie_overalls_male_heavy_yellow |
| 160 | DARTH MALAK (KOTOR II) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'darth') | c_sat_zmb_shade_eyeball_dish |
| 161 | DARTH REVAN (KOTOR II) | sat_ind_pl_violet_techcult_skin | sith (name has 'darth') | c_sat_zmb_hornet_zombie_male_kimono_black |
| 162 | BASTILA SHAN (KOTOR II) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'bastila') | c_sat_zmb_hornet_zombie_male_kimono_yellow |
| 163 | DARK JEDI (KOTOR II) | sat_usa_pl_voss_cape_skin | jedi (name has 'jedi') | c_sat_zmb_shade_locust_irradiated |
| 164 | ATTON RAND (KOTOR II) | sat_chn_pl_gold_hooded_skin | sith (data has 'sith') | c_sat_zmb_hornet_zombie_male_robe |
| 165 | BAO-DUR (KOTOR II) | sat_ind_pl_violet_assassin_skin | sith (data has 'sith') | c_jup_zmb_mimic_hvt |
| 166 | VISAS MARR (KOTOR II) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'marr') | c_sat_zmb_hornet_zombie_fem_kimono_ripped_black |
| 167 | MIRA (KOTOR II) | sat_ind_pl_violet_techcult_skin | sith (data has 'sith') | c_sat_zmb_hornet_zombie_fem_kimono_ripped_black |
| 168 | THE HANDMAIDEN (KOTOR II) | sat_usa_pl_raven_altitude_bc_skin | pilot (name has 'iden') | c_sat_zmb_hornet_zombie_male_kimono_black |
| 169 | MANDALORE (KOTOR II) | sat_ind_pl_azure_rhino_skin | mando (name has 'mandalor') | c_sat_zmb_dlc2_zombie_hazmat_1 |
| 170 | THE DISCIPLE (KOTOR II) | sat_chn_pl_gold_hooded_skin | sith (data has 'sith') | c_sat_zmb_scarab_zombie_male_hood |
| 171 | HANHARR (KOTOR II) | sat_ind_pl_violet_assassin_skin | sith (data has 'sith') | c_sat_zmb_zombie_male_robed_hood |
| 172 | ATRIS (KOTOR II) | sat_ind_pl_violet_techcult_bc_skin | sith (data has 'sith') | c_sat_zmb_zombie_male_robed_sash |
| 173 | DARTH TRAYA (KOTOR II) | sat_ind_pl_violet_techcult_skin | sith (name has 'darth') | c_sat_zmb_hornet_zombie_male_kimono_black |
| 174 | KIRA CARSEN (SWTOR) | sat_jpn_pl_scarlet_samurai_skin | jedi (data has 'jedi') | c_sat_zmb_hornet_zombie_fem_kimono_green |
| 175 | DOC (SWTOR) | sat_jpn_pl_scarlet_shepard_skin | jedi (data has 'jedi') | c_sat_zmb_zombie_male_robed_sash_hood |
| 176 | LORD SCOURGE (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'scourge') | c_jup_zmb_mimic_hvt_emp |
| 177 | MAKO (SWTOR) | sat_jpn_pl_scarlet_battle_skin | bounty (name has 'mako') | body_c_sat_vip_pl_fukusama_proto |
| 178 | TORIAN CADERA (SWTOR) | sat_usa_pl_black_virus_skin | mando (name has 'torian') | body_opforce_london_terrorist_1_2 |
| 179 | CORSO RIGGS (SWTOR) | sat_mex_pl_indigo_pirate_skin | smuggler (data has 'smuggler') | c_sat_zmb_zombie_male_saloon_duster_1 |
| 180 | RISHA DRAYEN (SWTOR) | sat_rus_pl_magenta_handler_bc_skin | smuggler (data has 'smuggler') | c_sat_zmb_zombie_male_saloon_duster_red |
| 181 | ELARA DORNE (SWTOR) | sat_usa_pl_orange_countermeasure_skin | operator (no keyword: default soldier operator) | body_c_jup_sp_hero_price_urban |
| 182 | ARIC JORGAN (SWTOR) | sat_usa_pl_director_vector_bc_skin | officer (name has 'jorgan') | body_c_sat_usa_pl_cyan_proto_igc |
| 183 | VETTE (SWTOR) | sat_usa_pl_director_vector_skin | officer (name has 'vette') | c_sat_zmb_hornet_zombie_fem_kimono_red |
| 184 | MALAVAI QUINN (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (data has 'sith') | c_sat_zmb_zombie_male_robed_shirtless |
| 185 | JAESA WILLSAAM (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'jaesa') | c_sat_zmb_zombie_fem_robed_hood_blue |
| 186 | KALIYO DJANNIS (SWTOR) | sat_usa_pl_orange_emea_skin | soldier (data has 'spy') | c_sat_zmb_zombie_male_robed_shirtless_melt |
| 187 | ANDRONIKOS REVEL (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (data has 'sith') | c_sat_zmb_robed_templar_black |
| 188 | QYZEN FESS (SWTOR) | sat_nzl_pl_rose_toa_skin | jedi (data has 'jedi') | c_sat_zmb_farm_zombie_shirtless_male_brown |
| 189 | IMPERIAL TROOPER (SWTOR) | sat_usa_pl_orange_proto_skin | soldier (name has 'trooper') | c_sat_zmb_dlc2_zombie_hazmat_2 |
| 190 | REPUBLIC TROOPER (SWTOR) | sat_usa_pl_red_beta_skin | soldier (name has 'trooper') | c_sat_zmb_dlc2_zombie_hazmat_shirtless |
| 191 | REVANITE ZEALOT (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'reva') | c_sat_zmb_zombie_fem_robed |
| 192 | SITH ACOLYTE (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (name has 'sith') | c_sat_zmb_hornet_zombie_male_robe_black |
| 193 | WHITE MAW PIRATE (SWTOR) | sat_mex_pl_indigo_heist_skin | smuggler (name has 'pirate') | c_sat_zmb_zombie_frost_2 |
| 194 | SATELE SHAN (SWTOR) | sat_usa_pl_amber_magic_skin | jedi (name has 'satele') | c_sat_zmb_zombie_fem_robed_hood |
| 195 | THERON SHAN (SWTOR) | sat_usa_pl_red_proto_skin | operator (no keyword: default soldier operator) | body_c_sat_phl_pl_maya_rogue_mld |
| 196 | LANA BENIKO (SWTOR) | sat_usa_pl_red_urban_bc_skin | operator (no keyword: default soldier operator) | c_t10_pl_base_female_viewlegs |
| 197 | DARTH MALGUS (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'darth') | c_sat_zmb_robed_templar_black |
| 198 | DARTH MARR (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'darth') | c_sat_zmb_robed_templar_crest_black |
| 199 | REVAN (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'reva') | c_sat_zmb_hornet_zombie_fem_kimono_ripped_black |
| 200 | ARCANN (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (name has 'arcann') | body_c_sat_usa_pl_carver_infiltration |
| 201 | VAYLIN (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'vaylin') | c_sat_zmb_dlc2_zombie_fem_apron_purple |
| 202 | KOTH VORTENA (SWTOR) | sat_zaf_pl_peach_proto_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_carver_infiltration_clean |
| 203 | SENYA TIRALL (SWTOR) | sat_chn_pl_gold_blood_skin | operator (no keyword: default soldier operator) | c_sat_zmb_dlc2_zombie_fem_cheer |
| 204 | JACE MALCOM (SWTOR) | sat_chn_pl_gold_force_skin | operator (no keyword: default soldier operator) | c_sat_zmb_robed_templar_crest_black |
| 205 | DARTH BARAS (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'darth') | c_sat_zmb_robed_templar_shirtless_black |
| 206 | DARTH JADUS (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'darth') | c_sat_zmb_shade |
| 207 | SHAE VIZLA (SWTOR) | sat_chn_pl_gold_milsim_skin | operator (no keyword: default soldier operator) | c_t10_pl_base_female_viewlegs |
| 208 | STORMTROOPER (2005) | sat_usa_pl_white_karma_skin | trooper_white (name has 'stormtrooper') | c_sat_zmb_dlc3_zombie_light_armor_helmet |
| 209 | SCOUT TROOPER (2005) | sat_usa_pl_white_legacy_bc_skin | trooper_white (name has 'scout trooper') | c_sat_zmb_hornet_npc_ghost_accomplice |
| 210 | IMPERIAL ENGINEER (2005) | sat_chn_pl_gold_proto_skin | soldier (name has 'engineer') | c_sat_ava_opforce_robot_guild_adv_body_2 |
| 211 | REBEL ENGINEER (2005) | sat_ger_pl_blue_active_skin | soldier (name has 'rebel') | c_sat_ava_opforce_robot_guild_body_1 |
| 212 | REBEL MARKSMAN (2005) | sat_ger_pl_blue_fire_skin | soldier (name has 'rebel') | c_sat_ava_opforce_robot_guild_body_1_ingame |
| 213 | CLONE ENGINEER (2005) | sat_zaf_pl_peach_cryo_skin | trooper_white (name has 'clone') | c_sat_zmb_hornet_npc_ghost_fox |
| 214 | CLONE PILOT (2005) | sat_ger_pl_purple_chemicals_bc_skin | trooper_white (name has 'clone') | c_sat_zmb_hornet_npc_ghost_fox_mask |
| 215 | JADEN KORR, FEMALE (JEDI ACADEMY) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'jedi') | c_sat_zmb_hornet_zombie_fem_kimono_green |
| 216 | KEL DOR JEDI (JEDI ACADEMY) | sat_usa_pl_voss_cape_skin | jedi (name has 'jedi') | body_c_sat_t10_rus_pl_weaver_rogue_clean |
| 217 | JAN ORS (JEDI ACADEMY) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'jedi') | c_sat_zmb_hornet_zombie_male_robe_brown |
| 218 | REBORN (JEDI ACADEMY) | sat_jpn_pl_scarlet_shepard_skin | jedi (name has 'jedi') | c_sat_zmb_scarab_zombie_male_hood_brown |
| 219 | REBORN TWIN (JEDI ACADEMY) | sat_nzl_pl_rose_toa_skin | jedi (name has 'jedi') | c_sat_zmb_robed_templar |
| 220 | SHADOWTROOPER (JEDI OUTCAST) | sat_usa_pl_amber_magic_skin | jedi (name has 'jedi') | body_c_sat_usa_pl_amber_proto |
| 221 | CHISS MERCENARY (JEDI ACADEMY) | sat_usa_pl_cyan_deadeye_skin | bounty (name has 'merc') | body_c_sat_usa_pl_amber_super |
| 222 | LEGO STORMTROOPER (LEGO STAR WARS) | sat_ger_pl_purple_chemicals_skin | trooper_white (name has 'stormtrooper') | c_sat_zmb_hornet_npc_ghost_samurai_cannon |
| 223 | UTHAR WYNN (KOTOR) | sat_ind_pl_violet_assassin_skin | sith (data has 'sith') | c_sat_zmb_robed_templar_shirtless_black |
| 224 | YUTHURA BAN (KOTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (data has 'sith') | c_sat_zmb_shade |
| 225 | JORAK ULN (KOTOR) | sat_ind_pl_violet_techcult_skin | sith (data has 'sith') | c_jup_zmb_zod_hellhound |
| 226 | DAVIK KANG (KOTOR) | sat_ger_pl_blue_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_farm_zombie_suspenders_male_body_brown |
| 227 | BREJIK (KOTOR) | sat_ind_pl_azure_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_hornet_zombie_male_gardener_brown |
| 228 | TRASK ULGO (KOTOR) | sat_jpn_pl_scarlet_fold_skin | operator (no keyword: default soldier operator) | c_sat_zmb_callisto |
| 229 | MASTER VROOK (KOTOR) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'master') | c_sat_zmb_robed_templar_crest |
| 230 | MASTER ZHAR (KOTOR) | sat_usa_pl_voss_cape_skin | jedi (name has 'master') | c_sat_zmb_robed_templar_shirtless |
| 231 | MASTER DORAK (KOTOR) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'master') | body_c_sat_zmb_npc_weaver_vietnam |
| 232 | ADMIRAL DODONNA (KOTOR) | sat_usa_pl_overlord_base_alt_skin | officer (name has 'admiral') | c_sat_zmb_farm_zombie_shirtless_male_brown |
| 233 | MASTER VANDAR (KOTOR) | sat_jpn_pl_scarlet_shepard_skin | jedi (name has 'master') | c_sat_zmb_hornet_zombie_male_robe_blue |
| 234 | RAKATAN WARRIOR (KOTOR) | sat_mex_pl_green_beta_skin | operator (no keyword: default soldier operator) | c_sat_zmb_callisto_body |
| 235 | MASTER KAVAR (KOTOR II) | sat_nzl_pl_rose_toa_skin | jedi (name has 'master') | c_sat_zmb_hornet_zombie_male_robe_red |
| 236 | MASTER VROOK (KOTOR II) | sat_usa_pl_amber_magic_skin | jedi (name has 'master') | c_sat_zmb_scarab_zombie_male_hood_blue |
| 237 | ZEZ-KAI ELL (KOTOR II) | sat_chn_pl_gold_hooded_skin | sith (data has 'sith') | c_sat_zmb_shade_body_headless |
| 238 | SITH ASSASSIN (KOTOR II) | sat_ind_pl_violet_assassin_skin | sith (name has 'sith') | c_sat_zmb_shade_body_headless |
| 239 | SITH COMMANDO (KOTOR II) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'sith') | body_c_sat_usa_pl_black_proto |
| 240 | SITH APPRENTICE (KOTOR II) | sat_ind_pl_violet_techcult_skin | sith (name has 'sith') | c_sat_zmb_shade_dark |
| 241 | HK-50 (KOTOR II) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'hk-5') | body_c_sat_scorestreak_pl_juggerbot_base |
| 242 | FORCE ZOMBIE (KOTOR II) | - | creature, keeps its creature body | c_sat_zmb_zombie_toxic_body |
| 243 | EWOK (2005) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'ewok') | c_sat_zmb_cosmo_zombie_spacesuit_male_2 |
| 244 | GAMORREAN GUARD (2005) | sat_usa_pl_maroon_redacted_skin | heavy (name has 'gamorrean') | c_sat_zmb_dlc2_burned_husk_male |
| 245 | JEDI TEMPLE GUARD (2005) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'jedi') | body_c_sat_zaf_pl_peach_proto |
| 246 | NABOO GUARD (2005) | sat_mex_pl_green_phase_skin | soldier (name has 'guard') | c_sat_zmb_hornet_npc_ghost_samurai_rifle |
| 247 | QUEEN AMIDALA (2005) | sat_ger_pl_blue_caesars_skin | noble (name has 'queen') | body_civ_amsterdam_girl_3_2 |
| 248 | GEONOSIAN (2005) | sat_nzl_pl_rose_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_dlc2_zombie_male_bowler_closed |
| 249 | GUNGAN WARRIOR (2005) | sat_usa_pl_cyan_augment_skin | operator (no keyword: default soldier operator) | c_sat_zmb_dlc2_zombie_male_bowling_open |
| 250 | WAMPA (2005) | - | creature, keeps its creature body | c_sat_zmb_zombie_frost |
| 251 | KASHYYYK WOOKIEE WARRIOR (2005) | sat_usa_pl_amber_alpine_bp_skin | wookiee (name has 'wookiee') | c_sat_zmb_dlc2_zombie_letterman_green |
| 252 | KIT FISTO (CLASSIC COLLECTION) | sat_usa_pl_voss_cape_skin | jedi (name has 'kit fisto') | c_sat_zmb_scarab_zombie_male_hood_red |
| 253 | ASAJJ VENTRESS (CLASSIC COLLECTION) | sat_chn_pl_gold_hooded_skin | sith (name has 'ventress') | c_sat_zmb_hornet_zombie_male_kimono_black |
| 254 | R2-D2 (2005) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'r2-') | body_c_sat_scorestreak_pl_juggerbot_base_board_dst |
| 255 | IMPERIAL PROBE DROID (2005) | sat_usa_pl_black_bot_skin | robot (name has 'probe') | body_c_sat_scorestreak_pl_juggerbot_base_upleg_dst |
| 256 | DROIDEKA (2005) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'droid') | body_sat_pl_juggerbot_ai_guild |
| 257 | REBEL SOLDIER (2005) | sat_usa_pl_cyan_proto_skin | soldier (name has 'rebel') | c_sat_zmb_hornet_npc_ghost_shogun |
| 258 | AT-AT COMMANDER (2005) | sat_usa_pl_voss_base_bc_skin | officer (name has 'commander') | c_sat_zmb_farm_zombie_shirtless_male_jeans |
| 259 | HOTH REBEL MARKSMAN (2005) | sat_usa_pl_amber_alpine_bc_skin | snow (name has 'hoth') | c_sat_zmb_zombie_frost |
| 260 | STARKILLER (FORCE UNLEASHED II) | sat_usa_pl_black_subject_bp_skin | heavy_black (data has 'vader') | c_sat_zmb_scarab_zombie_male_robed_hood_grey |
| 261 | DARK APPRENTICE (FORCE UNLEASHED II) | sat_ger_pl_purple_cryo_bc_skin | trooper_white (data has 'clone') | c_sat_zmb_shade_eyeball |
| 262 | DARTH VADER (FORCE UNLEASHED II) | sat_usa_pl_black_virus_skin | heavy_black (name has 'darth vader') | c_sat_zmb_zombie_male_mechanic_heavy |
| 263 | RAHM KOTA (FORCE UNLEASHED II) | sat_usa_pl_voss_base_skin | officer (data has 'general') | c_sat_zmb_zombie_male_robed_shirtless_melt_red |
| 264 | JUNO ECLIPSE (FORCE UNLEASHED II) | sat_usa_pl_cyan_trained_skin | operator (no keyword: default soldier operator) | c_sat_zmb_zombie_male_robed_shirtless_red |
| 265 | PROXY (FORCE UNLEASHED II) | sat_usa_pl_gray_robot_bp_skin | robot (data has 'droid') | c_sat_zmb_hornet_zombie_male_robe |
| 266 | YODA (FORCE UNLEASHED II) | sat_nzl_pl_rose_toa_skin | hooded_small (name has 'yoda') | c_sat_zmb_hornet_zombie_noble_green |
| 267 | BOBA FETT (FORCE UNLEASHED II) | sat_ger_pl_blue_vein_skin | mando (name has 'boba fett') | c_sat_zmb_hornet_npc_ghost_suspect |
| 268 | BARON TARKO (FORCE UNLEASHED II) | sat_usa_pl_gray_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_scarab_zombie_male_hood |
| 269 | TERROR TROOPER (FORCE UNLEASHED II) | sat_usa_pl_gray_slugger_skin | soldier (name has 'trooper') | c_sat_zmb_hornet_zombie_shirtless_masked |
| 270 | SABER GUARD (FORCE UNLEASHED II) | sat_usa_pl_maroon_shadow_bc_skin | soldier (name has 'guard') | c_sat_zmb_orion_armor_mask |
| 271 | SITH ACOLYTE (FORCE UNLEASHED II) | sat_ind_pl_violet_assassin_skin | sith (name has 'sith') | c_sat_zmb_shade_eyeball_dish |
| 272 | ROYAL GUARD (FORCE UNLEASHED II) | sat_usa_pl_maroon_redacted_skin | heavy (name has 'royal guard') | body_c_sat_jpn_pl_scarlet_proto |
| 273 | PRINCESS LEIA (FORCE UNLEASHED II) | sat_ger_pl_purple_fancy_skin | noble (name has 'princess') | c_sat_zmb_hornet_zombie_fem_kimono_red |
| 274 | ADMIRAL ACKBAR (FORCE UNLEASHED II) | sat_usa_pl_director_base_bc_skin | officer (name has 'admiral') | c_sat_zmb_dlc2_zombie_male_longsleeve |
| 275 | WOOKIEE WARRIOR (FORCE UNLEASHED II) | sat_usa_pl_amber_alpine_bp_skin | wookiee (name has 'wookiee') | c_sat_zmb_dlc2_zombie_male_longsleeve_yellow |
| 276 | AHSOKA TANO (REPUBLIC HEROES) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'ahsoka') | c_sat_zmb_zombie_fem_robed_hood_blue |
| 277 | ANAKIN SKYWALKER (REPUBLIC HEROES) | sat_usa_pl_amber_magic_skin | jedi (name has 'anakin') | c_sat_zmb_zombie_male_robed_hood |
| 278 | OBI-WAN KENOBI (REPUBLIC HEROES) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'obi-wan') | c_sat_zmb_zombie_male_robed_sash |
| 279 | MACE WINDU (REPUBLIC HEROES) | sat_usa_pl_voss_cape_skin | jedi (name has 'mace windu') | c_sat_zmb_zombie_male_robed_sash_hood |
| 280 | YODA (REPUBLIC HEROES) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'yoda') | c_sat_zmb_scarab_zombie_male_green |
| 281 | KIT FISTO (REPUBLIC HEROES) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'kit fisto') | c_sat_zmb_zombie_male_robed_shirtless |
| 282 | PLO KOON (REPUBLIC HEROES) | sat_nzl_pl_rose_toa_skin | jedi (name has 'plo koon') | c_sat_zmb_zombie_male_robed_shirtless_melt |
| 283 | AAYLA SECURA (REPUBLIC HEROES) | sat_usa_pl_amber_magic_skin | jedi (name has 'aayla') | c_sat_zmb_zombie_fem_robed_red |
| 284 | LUMINARA UNDULI (REPUBLIC HEROES) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'luminara') | c_sat_zmb_hornet_zombie_fem_kimono |
| 285 | CAPTAIN REX (REPUBLIC HEROES) | sat_ger_pl_purple_cryo_skin | trooper_white (name has 'captain rex') | c_t10_zmb_zombie_hazmat_suit_1_blue |
| 286 | COMMANDER CODY (REPUBLIC HEROES) | sat_usa_pl_white_karma_skin | trooper_white (name has 'commander cody') | c_t10_zmb_dlc3_hazmat_suit_2_orange |
| 287 | ASAJJ VENTRESS (REPUBLIC HEROES) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'ventress') | c_sat_zmb_hornet_zombie_fem_kimono_masked |
| 288 | CAD BANE (REPUBLIC HEROES) | sat_ind_pl_azure_merc_skin | bounty (name has 'cad bane') | c_sat_zmb_scarab_hose_ee_mask |
| 289 | COUNT DOOKU (REPUBLIC HEROES) | sat_ind_pl_violet_techcult_skin | sith (name has 'dooku') | c_sat_zmb_shade_locust_irradiated |
| 290 | KUL TESKA (REPUBLIC HEROES) | sat_usa_pl_white_legacy_bc_skin | trooper_white (data has 'clone') | c_sat_zmb_hornet_zombie_male_gardener_masked |
| 291 | PADME AMIDALA (REPUBLIC HEROES) | sat_usa_pl_amber_celtic_skin | noble (name has 'padme') | body_civ_amsterdam_girl_3_3 |
| 292 | MAGNAGUARD (REPUBLIC HEROES) | sat_usa_pl_black_bot_skin | robot (name has 'magnaguard') | c_sat_zmb_galileo_drone |
| 293 | BOSSK (DARK FORCES II) | sat_jpn_pl_scarlet_battle_skin | bounty (name has 'bossk') | c_sat_zmb_dark_heart |
| 294 | ABRON MAR (MYSTERIES OF THE SITH) | sat_ind_pl_violet_assassin_skin | sith (name has 'sith') | c_sat_zmb_hornet_zombie_male_robe_black |
| 295 | NEW REPUBLIC COMMANDO (MYSTERIES OF THE SITH) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'sith') | body_c_sat_usa_pl_black_proto |
| 296 | LUKE SKYWALKER (2004) | sat_usa_pl_voss_cape_skin | jedi (name has 'luke') | c_sat_zmb_farm_zombie_suspenders_male_body_brown |
| 297 | REBEL SOLDIER (2004) | sat_usa_pl_maroon_shadow_skin | soldier (name has 'rebel') | c_sat_zmb_scarab_twins_ee_mask |
| 298 | REBEL MARKSMAN (2004) | sat_usa_pl_orange_countermeasure_bc_skin | soldier (name has 'rebel') | c_sat_zmb_zombie_male_saloon_shirtless |
| 299 | HOTH REBEL MARKSMAN (2004) | sat_usa_pl_amber_alpine_bc_skin | snow (name has 'hoth') | c_sat_zmb_zombie_male_technician_shirtless |
| 300 | REBEL PILOT (2004) | sat_usa_pl_raven_altitude_skin | pilot (name has 'pilot') | c_sat_zmb_scarab_zombie_light_armor_helmet |
| 301 | REBEL FLEET TROOPER (2004) | sat_usa_pl_orange_countermeasure_skin | soldier (name has 'rebel') | c_sat_zmb_virgil_armor_pecs |
| 302 | WOOKIEE WARRIOR (2004) | sat_usa_pl_amber_alpine_bp_skin | wookiee (name has 'wookiee') | c_sat_zmb_scarab_zombie_male |
| 303 | DARTH VADER (2004) | sat_usa_pl_black_subject_bp_skin | heavy_black (name has 'darth vader') | body_opforce_juggernaut_buttpads |
| 304 | TIE FIGHTER PILOT (2004) | sat_usa_pl_raven_base_bc_skin | pilot (name has 'tie fighter') | c_t10_zmb_triton_bicep_armor_lt |
| 305 | AT-AT DRIVER (2004) | sat_usa_pl_raven_base_skin | pilot (name has 'at-at driver') | body_c_sat_usa_pl_gray_proto |
| 306 | AT-ST PILOT (2004) | sat_zaf_pl_peach_stargazer_skin | pilot (name has 'at-st') | c_t10_zmb_triton_bicep_armor_rt |
| 307 | SNOWTROOPER (2004) | sat_usa_pl_amber_alpine_bc_skin | snow (name has 'snowtrooper') | c_t10_zmb_viper_boss_helmet_wearable |
| 308 | MACE WINDU (2004) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'mace windu') | c_sat_zmb_hornet_zombie_male_gardener_brown |
| 309 | TRANDOSHAN SLAVER (REPUBLIC COMMANDO) | sat_chn_pl_gold_jungle_skin | forest (name has 'commando') | c_sat_zmb_scarab_zombie_male_cage |
| 310 | TRANDOSHAN HEAVY (REPUBLIC COMMANDO) | sat_ind_pl_azure_rhino_skin | heavy (name has 'heavy') | body_opforce_juggernaut_neckguard |
| 311 | GEONOSIAN WARRIOR (REPUBLIC COMMANDO) | sat_mex_pl_green_proto_skin | forest (name has 'commando') | c_sat_zmb_zombie_male_guard_longsleeve |
| 312 | GEONOSIAN ELITE (REPUBLIC COMMANDO) | sat_chn_pl_gold_jungle_bc_skin | forest (name has 'commando') | c_sat_zmb_zombie_male_guard_shortsleeve |
| 313 | KAMINOAN (REPUBLIC COMMANDO) | sat_chn_pl_gold_jungle_skin | forest (name has 'commando') | c_sat_zmb_farm_zombie_overalls_male_heavy_blue |
| 314 | JEDI KNIGHT (BATTLEFRONT II 2005) | sat_jpn_pl_scarlet_shepard_skin | jedi (name has 'jedi') | c_sat_zmb_robed_templar_black |
| 315 | SITH (BATTLEFRONT II 2005) | sat_ind_pl_violet_techcult_skin | sith (name has 'sith') | c_sat_zmb_robed_templar_crest_black |
| 316 | CHEWBACCA (BATTLEFRONT II 2005) | sat_usa_pl_amber_alpine_bp_skin | wookiee (name has 'chewbacca') | c_sat_zmb_zombie_male_labcoat_body |
| 317 | ASHARA ZAVROS (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (data has 'sith') | c_sat_zmb_shade_dark |
| 318 | XALEK (SWTOR) | sat_usa_pl_orange_emea_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_jack_base |
| 319 | LIEUTENANT PIERCE (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (data has 'sith') | c_sat_zmb_shade_eyeball |
| 320 | DOCTOR LOKIN (SWTOR) | sat_usa_pl_maroon_medic_bp_skin | scientist (name has 'doctor') | body_c_sat_usa_pl_jill_base |
| 321 | SKADGE (SWTOR) | sat_usa_pl_orange_proto_skin | operator (no keyword: default soldier operator) | body_c_t10_gbr_pl_stone_sable |
| 322 | GAULT RENNOW (SWTOR) | sat_usa_pl_cyan_deadeye_skin | bounty (data has 'bounty') | body_c_sat_usa_pl_silver_proto |
| 323 | AKAAVI SPAR (SWTOR) | sat_mex_pl_indigo_pirate_skin | smuggler (data has 'smuggler') | c_t10_zmb_zombie_male_technician |
| 324 | GUSS TUNO (SWTOR) | sat_usa_pl_red_beta_skin | operator (no keyword: default soldier operator) | body_c_t10_npc_pilot_chopper |
| 325 | THARAN CEDRAX (SWTOR) | sat_nzl_pl_rose_toa_skin | jedi (data has 'jedi') | c_sat_zmb_zombie_male_technician_shirtless_tan |
| 326 | HOLIDAY (SWTOR) | sat_usa_pl_amber_magic_skin | jedi (data has 'jedi') | body_c_sat_rus_pl_weaver_rogue |
| 327 | ZENITH (SWTOR) | sat_usa_pl_red_proto_skin | operator (no keyword: default soldier operator) | body_c_t10_phl_pl_maya_rogue |
| 328 | NADIA GRELL (SWTOR) | sat_usa_pl_voss_cape_bc_skin | jedi (data has 'jedi') | body_c_sat_t10_rus_pl_weaver_rogue_clean |
| 329 | FELIX IRESSO (SWTOR) | sat_usa_pl_voss_cape_skin | jedi (data has 'jedi') | c_sat_zmb_hornet_zombie_male_robe_brown |
| 330 | YUUN (SWTOR) | sat_usa_pl_red_urban_bc_skin | soldier (data has 'trooper') | body_c_sat_usa_pl_maroon_proto |
| 331 | TANNO VIK (SWTOR) | sat_zaf_pl_peach_proto_skin | operator (no keyword: default soldier operator) | body_c_t10_phl_pl_maya_rogue_mld |
| 332 | SERGEANT RUSK (SWTOR) | sat_chn_pl_gold_blood_skin | operator (no keyword: default soldier operator) | body_c_t10_usa_pl_bravo_infiltration |
| 333 | RAINA TEMPLE (SWTOR) | sat_chn_pl_gold_force_skin | soldier (data has 'spy') | c_t10_zmb_zombie_male_technician_shirtless |
| 334 | NICO OKARR (SWTOR) | sat_chn_pl_gold_milsim_skin | operator (no keyword: default soldier operator) | body_c_t10_usa_pl_carver_infiltration |
| 335 | HYLO VISZ (SWTOR) | sat_chn_pl_gold_proto_skin | operator (no keyword: default soldier operator) | body_ctsfo_2 |
| 336 | DARTH ZASH (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (name has 'darth') | c_sat_zmb_robed_templar_shirtless_black |
| 337 | DARTH THANATON (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'darth') | c_sat_zmb_shade |
| 338 | DARTH ANGRAL (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'darth') | c_sat_zmb_shade_body_headless |
| 339 | GRAND MOFF KILRAN (SWTOR) | sat_usa_pl_director_base_skin | officer (name has 'grand') | c_sat_zmb_farm_zombie_suspenders_male_body |
| 340 | TOL BRAGA (SWTOR) | sat_jpn_pl_scarlet_samurai_skin | jedi (data has 'jedi') | c_sat_zmb_scarab_zombie_male_hood_brown |
| 341 | NOMEN KARR (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (data has 'sith') | c_sat_zmb_shade_eyeball_dish |
| 342 | DARTH ARKOUS (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (name has 'darth') | c_sat_zmb_shade_dark |
| 343 | VALKORION (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'valkorion') | c_sat_zmb_shade_eyeball |
| 344 | DREAD MASTER BRONTES (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'dread master') | c_sat_zmb_hornet_zombie_male_gardener_masked |
| 345 | DREAD MASTER STYRAK (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'dread master') | body_c_sat_ger_pl_purple_proto |
| 346 | DARTH VOWRAWN (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (name has 'darth') | c_sat_zmb_shade_eyeball_dish |
| 347 | KHEM VAL (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'khem val') | c_sat_ava_opforce_robot_guild_body_1_rozar |
| 348 | HK-51 (SWTOR) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'hk-5') | c_sat_zmb_galileo_drone_fx_holo |
| 349 | SCORPIO (SWTOR) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'scorpio') | c_sat_gbl_ability_robot_jsoc_body_1 |
| 350 | BOWDAAR (SWTOR) | sat_rus_pl_magenta_handler_bc_skin | smuggler (data has 'smuggler') | c_sat_zmb_galileo_drone |
| 351 | M1-4X (SWTOR) | sat_ger_pl_blue_active_skin | operator (no keyword: default soldier operator) | c_sat_zmb_galileo_drone_fx_holo |
| 352 | T7-O1 (SWTOR) | sat_ger_pl_blue_fire_skin | operator (no keyword: default soldier operator) | c_sat_zmb_galileo_drone_mq_prototype |
| 353 | BROONMARK (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (data has 'sith') | c_sat_zmb_galileo_drone_no_scripable |
| 354 | BLIZZ (SWTOR) | sat_ind_pl_azure_merc_skin | bounty (data has 'bounty') | c_sat_zmb_hermes_humanoid_body |
| 355 | TREEK (SWTOR) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'treek') | c_t10_zmb_dlc4_male_labcoat |
| 356 | HK-55 (SWTOR) | sat_usa_pl_black_bot_skin | robot (name has 'hk-5') | c_sat_zmb_galileo_drone_mq_prototype |
| 357 | TALOS DRELLIK (SWTOR) | sat_ger_pl_blue_proto_skin | operator (no keyword: default soldier operator) | body_mp_default |
| 358 | VECTOR HYLLUS (SWTOR) | sat_ind_pl_azure_proto_skin | soldier (data has 'spy') | body_usmc_ar_invisible |
| 359 | VITIATE (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'vitiate') | c_sat_zmb_shade_locust_irradiated |
| 360 | TENEBRAE (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (name has 'tenebrae') | body_c_sat_chn_pl_gold_hooded |
| 361 | EMPRESS ACINA (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (data has 'darth') | c_sat_zmb_shade_locust_irradiated |
| 362 | DARTH HEXID (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'darth') | c_sat_zmb_zombie_male_saloon_duster_dark |
| 363 | MASTER RANOS (SWTOR) | sat_nzl_pl_rose_toa_skin | jedi (name has 'master') | c_sat_zmb_zombie_male_technician_shirtless_tan |
| 364 | GNOST-DURAL (SWTOR) | sat_jpn_pl_scarlet_fold_skin | operator (no keyword: default soldier operator) | c_sat_zmb_robed_templar |
| 365 | LEONTYNE SARESH (SWTOR) | sat_mex_pl_green_beta_skin | operator (no keyword: default soldier operator) | c_t10_pl_base_male_viewlegs |
| 366 | DARTH RAVAGE (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'darth') | body_c_sat_rus_pl_weaver_rogue |
| 367 | LUKE SKYWALKER (BATTLEFRONT II 2017) | sat_usa_pl_amber_magic_skin | jedi (name has 'luke') | body_c_sat_t10_rus_pl_weaver_rogue_clean |
| 368 | HAN SOLO (BATTLEFRONT II 2017) | sat_rus_pl_magenta_wasteland_skin | smuggler (name has 'han solo') | c_sat_zmb_hornet_zombie_male_gardener |
| 369 | LEIA ORGANA (BATTLEFRONT II 2017) | sat_ger_pl_blue_caesars_skin | noble (name has 'leia') | c_sat_zmb_cabin_zombie_hiker_fem_pack_body |
| 370 | BOBA FETT (BATTLEFRONT II 2017) | sat_ger_pl_blue_vein_skin | mando (name has 'boba fett') | body_c_sat_jpn_pl_scarlet_proto_hornet |
| 371 | DARTH MAUL (BATTLEFRONT II 2017) | sat_ind_pl_violet_assassin_skin | sith (name has 'darth') | c_sat_zmb_hornet_zombie_male_robe_red |
| 372 | YODA (BATTLEFRONT II 2017) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'yoda') | c_sat_zmb_dlc2_zombie_letterman_green |
| 373 | EMPEROR PALPATINE (BATTLEFRONT II 2017) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'emperor') | c_sat_zmb_hornet_zombie_male_robe_black |
| 374 | ANAKIN SKYWALKER (BATTLEFRONT II 2017) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'anakin') | c_sat_zmb_hornet_zombie_male_robe_brown |
| 375 | GENERAL GRIEVOUS (BATTLEFRONT II 2017) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'grievous') | c_sat_zmb_galileo_drone_no_scripable |
| 376 | COUNT DOOKU (BATTLEFRONT II 2017) | sat_ind_pl_violet_techcult_skin | sith (name has 'dooku') | c_sat_zmb_zombie_frost_2_cloak |
| 377 | KYLO REN (BATTLEFRONT II 2017) | sat_ind_pl_violet_assassin_skin | sith (name has 'kylo') | c_sat_zmb_robed_templar |
| 378 | REY (BATTLEFRONT II 2017) | sat_usa_pl_voss_cape_skin | jedi (name has 'rey') | c_sat_zmb_hornet_zombie_fem_kimono_purple |
| 379 | FINN (BATTLEFRONT II 2017) | sat_mex_pl_green_phase_skin | soldier (name has 'finn') | c_sat_zmb_hornet_zombie_male_gardener_blue_ripped |
| 380 | CAPTAIN PHASMA (BATTLEFRONT II 2017) | sat_zaf_pl_peach_cryo_skin | trooper_white (name has 'phasma') | c_sat_zmb_diner_zombie_fem_waitress_heavy |
| 381 | IDEN VERSIO (BATTLEFRONT II 2017) | sat_zaf_pl_peach_xo_bc_skin | pilot (name has 'iden') | c_t10_pl_base_female_viewlegs |
| 382 | LANDO CALRISSIAN (BATTLEFRONT II 2017) | sat_mex_pl_indigo_heist_skin | smuggler (name has 'lando') | c_sat_zmb_hornet_zombie_male_gardener_green |
| 383 | BOSSK (BATTLEFRONT II 2017) | sat_jpn_pl_scarlet_battle_skin | bounty (name has 'bossk') | c_sat_zmb_security_guard_shortsleeve_tan |
| 384 | CHEWBACCA (BATTLEFRONT II 2017) | sat_usa_pl_amber_alpine_bc_skin | wookiee (name has 'chewbacca') | c_sat_zmb_cosmo_zombie_spacesuit_male_2_tan |
| 385 | DEATH TROOPER (BATTLEFRONT II 2017) | sat_usa_pl_black_virus_skin | heavy_black (name has 'death trooper') | body_opforce_juggernaut_neutral |
| 386 | ARC TROOPER (BATTLEFRONT II 2017) | sat_ger_pl_purple_chemicals_bc_skin | trooper_white (name has 'arc') | body_c_sat_usa_pl_silver_proto |
| 387 | FIRST ORDER STORMTROOPER (BATTLEFRONT II 2017) | sat_ger_pl_purple_chemicals_skin | trooper_white (name has 'stormtrooper') | body_c_sat_usa_pl_silver_proto_neo |
| 388 | SITH TROOPER (BATTLEFRONT II 2017) | sat_usa_pl_maroon_redacted_skin | heavy_black (name has 'sith trooper') | body_sp_opforce_aq_jugg_basebody |
| 389 | SNOWTROOPER (BATTLEFRONT II 2017) | sat_usa_pl_amber_alpine_bp_skin | snow (name has 'snowtrooper') | body_c_sat_usa_pl_white_proto |
| 390 | CLONE COMMANDO (BATTLEFRONT II 2017) | sat_ger_pl_purple_cryo_bc_skin | trooper_white (name has 'clone') | c_sat_zmb_dlc2_zombie_hazmat_shirtless_green |
| 391 | WOOKIEE WARRIOR (BATTLEFRONT II 2017) | sat_usa_pl_amber_alpine_bc_skin | wookiee (name has 'wookiee') | c_sat_zmb_dlc2_zombie_male_bowling_open_brown |
| 392 | R5-D4 (BATTLEFRONT II 2017) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'r5-') | c_sat_zmb_npc_diana_humanoid_fb |
| 393 | R2-D2 (BATTLEFRONT II 2017) | sat_usa_pl_black_bot_skin | robot (name has 'r2-') | c_sat_zmb_hermes_humanoid_body |
| 394 | GNK POWER DROID (BATTLEFRONT II 2017) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'gnk') | c_sat_zmb_npc_diana_humanoid_fb |
| 395 | BB-8 (BATTLEFRONT II 2017) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'bb-8') | c_sat_zmb_npc_diana_humanoid_powerup |
| 396 | BB-9E (BATTLEFRONT II 2017) | sat_nzl_pl_rose_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_npc_diana_humanoid_powerup |
| 397 | DEL MEEKO (BATTLEFRONT II 2017) | sat_usa_pl_raven_altitude_bc_skin | pilot (name has 'del meeko') | body_c_sat_usa_pl_silver_proto_neo |
| 398 | GIDEON HASK (BATTLEFRONT II 2017) | sat_usa_pl_cyan_augment_skin | operator (no keyword: default soldier operator) | c_sat_zmb_cosmo_zombie_technician_blue |
| 399 | ZAY VERSIO (BATTLEFRONT II 2017) | sat_usa_pl_cyan_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_scarab_zombie_fem_dress_rope |
| 400 | SHRIV SUURGAV (BATTLEFRONT II 2017) | sat_usa_pl_cyan_trained_skin | operator (no keyword: default soldier operator) | c_t10_usa_pl_poodle_turd_gem_blue |
| 401 | IMPERIAL OFFICER (BATTLEFRONT II 2017) | sat_usa_pl_director_vector_bc_skin | officer (name has 'officer') | body_c_sat_gbr_pl_grey_sable_gearless |
| 402 | ISB AGENT (BATTLEFRONT II 2017) | sat_usa_pl_director_vector_skin | officer (name has 'agent') | c_sat_zmb_hornet_zombie_male_gardener_ripped |
| 403 | ALDERAAN HONOR GUARD (BATTLEFRONT II 2017) | sat_usa_pl_gray_proto_skin | soldier (name has 'guard') | body_c_sat_rus_pl_magenta_proto |
| 404 | ROCKET TROOPER (BATTLEFRONT II 2017) | sat_usa_pl_gray_slugger_skin | soldier (name has 'trooper') | body_sp_opforce_aq_jugg_helmet |
| 405 | REBEL PILOT (BATTLEFRONT II 2017) | sat_usa_pl_raven_altitude_skin | pilot (name has 'pilot') | body_sp_opforce_aq_jugg_neckguard |
| 406 | RESISTANCE SPY (BATTLEFRONT II 2017) | sat_usa_pl_maroon_proto_skin | soldier (name has 'resistance') | c_sat_zmb_hornet_zombie_male_gardener_yellow_ripped |
| 407 | GUNNER (BATTLEFRONT II 2017) | sat_usa_pl_raven_base_bc_skin | pilot (name has 'gunner') | body_sp_opforce_aq_jugg_qamis |
| 408 | GLEB (BATTLEFRONT II 2017) | sat_usa_pl_maroon_shadow_bc_skin | operator (no keyword: default soldier operator) | c_t10_usa_pl_poodle_turd_gem_pink |
| 409 | C-3PO (BATTLEFRONT II 2017) | sat_usa_pl_black_bot_skin | robot (name has 'c-3po') | body_c_sat_chn_pl_gold_droid |
| 410 | FIRST ORDER JUMP TROOPER (BATTLEFRONT II 2017) | sat_usa_pl_maroon_shadow_skin | soldier (name has 'trooper') | c_sat_zmb_dlc2_zombie_hazmat_1 |
| 411 | GAMORREAN GUARD (BATTLEFRONT II 2017) | sat_ind_pl_azure_rhino_skin | heavy (name has 'gamorrean') | c_sat_zmb_dlc2_zombie_male_longsleeve_brown |
| 412 | JAWA (BATTLEFRONT II 2017) | sat_nzl_pl_rose_toa_skin | hooded_small (name has 'jawa') | body_c_sat_zmb_dlc2_npc_sister_skeletal |
| 413 | KAMINOAN (BATTLEFRONT II 2017) | sat_usa_pl_orange_countermeasure_bc_skin | operator (no keyword: default soldier operator) | c_t10_usa_pl_poodle_turd_gem_blue |
| 414 | EWOK (BATTLEFRONT II 2017) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'ewok') | body_c_sat_zmb_dlc2_npc_sister_spectral |
| 415 | FIRST ORDER FLAMETROOPER (BATTLEFRONT II 2017) | sat_usa_pl_orange_countermeasure_skin | soldier (name has 'trooper') | c_sat_zmb_dlc2_zombie_hazmat_2 |
| 416 | FIRST ORDER SNOWTROOPER (BATTLEFRONT II 2017) | sat_usa_pl_amber_alpine_bp_skin | snow (name has 'snowtrooper') | c_sat_zmb_farm_zombie_overalls_male_heavy_white |
| 417 | DARTH VADER (LEGO) | sat_usa_pl_black_subject_bp_skin | heavy_black (name has 'darth vader') | c_sat_zmb_farm_zombie_overalls_male_heavy |
| 418 | YODA (LEGO) | sat_nzl_pl_rose_toa_skin | hooded_small (name has 'yoda') | c_sat_zmb_hornet_zombie_noble_green |
| 419 | CHEWBACCA (LEGO) | sat_usa_pl_amber_alpine_bc_skin | wookiee (name has 'chewbacca') | body_c_sat_zmb_npc_von_list |
| 420 | BOBA FETT (LEGO) | sat_ger_pl_blue_vein_skin | mando (name has 'boba fett') | c_sat_zmb_dlc2_zombie_hazmat_shirtless |
| 421 | CLONE TROOPER (LEGO) | sat_ger_pl_purple_cryo_skin | trooper_white (name has 'clone') | c_sat_zmb_dlc3_zombie_light_armor_helmet |
| 422 | LUKE SKYWALKER, JEDI (LEGO) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'luke') | c_sat_zmb_scarab_zombie_male_hood_brown |
| 423 | HAN SOLO (LEGO) | sat_mex_pl_indigo_pirate_skin | smuggler (name has 'han solo') | c_sat_zmb_scarab_zombie_male_shirtless |
| 424 | PRINCESS LEIA (LEGO) | sat_ger_pl_purple_fancy_skin | noble (name has 'princess') | c_sat_zmb_diner_zombie_fem_patron |
| 425 | OBI-WAN KENOBI (LEGO) | sat_usa_pl_amber_magic_skin | jedi (name has 'obi-wan') | c_sat_zmb_robed_templar_crest |
| 426 | DARTH MAUL (LEGO) | sat_chn_pl_gold_hooded_skin | sith (name has 'darth') | c_sat_zmb_scarab_zombie_male_hood_red |
| 427 | MACE WINDU (LEGO) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'mace windu') | c_sat_zmb_robed_templar_shirtless |
| 428 | COUNT DOOKU (LEGO) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'dooku') | body_c_sat_rus_pl_weaver_bloodstone |
| 429 | SNOWTROOPER (LEGO) | sat_usa_pl_amber_alpine_bp_skin | snow (name has 'snowtrooper') | c_sat_zmb_hornet_npc_ghost_accomplice |
| 430 | C-3PO (LEGO) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'c-3po') | body_c_sat_chn_pl_gold_droid |
| 431 | JANGO FETT (LEGO) | sat_ind_pl_azure_rhino_skin | mando (name has 'jango fett') | c_sat_zmb_hornet_npc_ghost_fox |
| 432 | ANAKIN SKYWALKER, JEDI (LEGO) | sat_usa_pl_voss_cape_skin | jedi (name has 'anakin') | body_c_sat_rus_pl_weaver_drained |
| 433 | QUI-GON JINN (LEGO) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'qui-gon') | body_c_sat_rus_pl_weaver_quest |
| 434 | LANDO CALRISSIAN (LEGO) | sat_rus_pl_magenta_handler_bc_skin | smuggler (name has 'lando') | c_sat_zmb_zombie_male_mechanic_sleeveless |
| 435 | ADMIRAL ACKBAR (LEGO) | sat_usa_pl_overlord_base_alt_skin | officer (name has 'admiral') | body_c_t10_zmb_npc_raptor1 |
| 436 | TUSKEN RAIDER (LEGO) | sat_zaf_pl_peach_mud_skin | desert (name has 'tusken') | body_c_t10_zmb_npc_strauss |
| 437 | EMPEROR PALPATINE (LEGO) | sat_ind_pl_violet_techcult_skin | sith (name has 'emperor') | body_c_sat_rus_pl_weaver_super |
| 438 | BOSSK (LEGO) | sat_usa_pl_cyan_deadeye_skin | bounty (name has 'bossk') | c_sat_zmb_dlc2_zombie_male_bowler_closed_red |
| 439 | DENGAR (LEGO) | sat_ind_pl_azure_merc_skin | bounty (name has 'dengar') | c_sat_zmb_dlc2_zombie_male_longsleeve_blue |
| 440 | 4-LOM (LEGO) | sat_jpn_pl_scarlet_battle_skin | bounty (name has '4-lom') | c_sat_zmb_scarab_zombie_male_red |
| 441 | GENERAL VEERS (LEGO) | sat_usa_pl_voss_base_bc_skin | officer (name has 'general') | c_sat_zmb_zombie_male_saloon_blacksmith_1 |
| 442 | GRAND MOFF TARKIN (LEGO) | sat_usa_pl_voss_base_skin | officer (name has 'grand') | body_c_t10_gbr_pl_grey_sable |
| 443 | IMPERIAL ROYAL GUARD (LEGO) | sat_usa_pl_maroon_redacted_skin | heavy (name has 'royal guard') | body_c_sat_jpn_pl_scarlet_super |
| 444 | WICKET THE EWOK (LEGO) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'wicket') | c_sat_zmb_zombie_male_labcoat_body_blue |
| 445 | JAWA (LEGO) | sat_nzl_pl_rose_toa_skin | hooded_small (name has 'jawa') | c_sat_zmb_cosmo_zombie_spacesuit_male_1 |
| 446 | GAMORREAN GUARD (LEGO) | sat_usa_pl_black_virus_skin | heavy (name has 'gamorrean') | c_sat_zmb_cosmo_zombie_spacesuit_male_2 |
| 447 | BIB FORTUNA (LEGO) | sat_usa_pl_orange_emea_skin | operator (no keyword: default soldier operator) | c_t10_usa_pl_poodle_turd_gem_purple |
| 448 | SANDTROOPER (LEGO) | sat_usa_pl_white_karma_skin | trooper_white (name has 'sandtrooper') | c_sat_zmb_farm_zombie_overalls_male_heavy_brown |
| 449 | SCOUT TROOPER (LEGO) | sat_usa_pl_white_legacy_bc_skin | trooper_white (name has 'scout trooper') | c_sat_zmb_hornet_npc_ghost_fox_mask |
| 450 | TIE FIGHTER PILOT (LEGO) | sat_usa_pl_raven_base_skin | pilot (name has 'tie fighter') | c_sat_zmb_hornet_npc_ghost_samurai_cannon |
| 451 | HAN SOLO, HOTH (LEGO) | sat_usa_pl_amber_alpine_bc_skin | snow (name has 'hoth') | c_sat_zmb_zombie_male_saloon_blacksmith_2 |
| 452 | NIEN NUNB (LEGO) | sat_zaf_pl_peach_mud_skin | desert (name has 'nien nunb') | c_sat_zmb_dlc2_burned_husk_male |
| 453 | KIT FISTO (LEGO) | sat_usa_pl_amber_magic_skin | jedi (name has 'kit fisto') | body_c_sat_zmb_npc_weaver_vietnam |
| 454 | PLO KOON (LEGO) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'plo koon') | body_c_t10_rus_pl_weaver_rogue_dlc3 |
| 455 | AAYLA SECURA (LEGO) | sat_usa_pl_voss_cape_skin | jedi (name has 'aayla') | c_sat_zmb_hornet_zombie_fem_kimono_ripped |
| 456 | JAR JAR BINKS (LEGO) | sat_usa_pl_orange_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_dlc2_zombie_male_bowler_closed |
| 457 | LUKE SKYWALKER, HOTH (LEGO) | sat_usa_pl_amber_alpine_bp_skin | snow (name has 'hoth') | c_sat_zmb_zombie_frost_2_cloak |
| 458 | REBEL PILOT (LEGO) | sat_zaf_pl_peach_stargazer_skin | pilot (name has 'pilot') | c_sat_zmb_hornet_npc_ghost_samurai_rifle |
| 459 | CLONE PILOT (LEGO) | sat_zaf_pl_peach_cryo_skin | trooper_white (name has 'clone') | c_sat_zmb_hornet_npc_ghost_shogun |
| 460 | LUMINARA UNDULI (LEGO) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'luminara') | c_sat_zmb_hornet_zombie_male_kimono |
| 461 | PADME AMIDALA (LEGO) | sat_usa_pl_amber_celtic_skin | noble (name has 'padme') | c_sat_zmb_diner_zombie_fem_patron_tanktop |
| 462 | IMPERIAL OFFICER (LEGO) | sat_usa_pl_director_base_bc_skin | officer (name has 'officer') | body_c_sat_gbr_pl_grey_sable |
| 463 | LOBOT (LEGO) | sat_usa_pl_red_beta_skin | operator (no keyword: default soldier operator) | c_t10_usa_pl_poodle_turd_gem_red |
| 464 | ZAM WESELL (LEGO) | sat_usa_pl_red_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_diner_zombie_fem_heavy_flannel |
| 465 | ANAKIN SKYWALKER, PADAWAN (LEGO) | sat_usa_pl_amber_magic_skin | jedi (name has 'anakin') | c_sat_zmb_hornet_zombie_male_robe_blue |
| 466 | OBI-WAN KENOBI, EPISODE III (LEGO) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'obi-wan') | c_sat_zmb_scarab_zombie_male_hood_blue |
| 467 | GREEDO (LEGO) | sat_usa_pl_cyan_deadeye_skin | bounty (name has 'greedo') | c_sat_zmb_dlc2_zombie_male_bowling_open |
| 468 | CAPTAIN PANAKA (LEGO) | sat_usa_pl_director_base_skin | officer (name has 'captain') | c_sat_zmb_zombie_male_saloon_duster_1 |
| 469 | NABOO ROYAL GUARD (LEGO) | sat_usa_pl_maroon_redacted_skin | heavy (name has 'royal guard') | body_c_sat_nzl_pl_rose_proto |
| 470 | SHAAK TI (LEGO) | sat_usa_pl_voss_cape_skin | jedi (name has 'shaak ti') | c_sat_zmb_hornet_zombie_male_kimono_masked |
| 471 | UGNAUGHT (LEGO) | sat_usa_pl_red_urban_bc_skin | operator (no keyword: default soldier operator) | c_sat_zmb_dlc2_zombie_male_hawaiian |
| 472 | IG-88 (LEGO) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'ig-8') | c_sat_zmb_npc_pops_humanoid_powerup |
| 473 | 2-1B MEDICAL DROID (LEGO) | sat_usa_pl_black_bot_skin | robot (name has '2-1b') | body_c_sat_zmb_npc_pops_humanoid |
| 474 | BATTLE DROID (LEGO) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'droid') | body_c_sat_scorestreak_pl_juggerbot_base |
| 475 | SUPER BATTLE DROID (LEGO) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'droid') | body_c_sat_scorestreak_pl_juggerbot_base_board_dst |
| 476 | R2-D2 (LEGO) | sat_usa_pl_black_bot_skin | robot (name has 'r2-') | body_c_sat_scorestreak_pl_juggerbot_base_upleg_dst |
| 477 | TYBER ZANN (FORCES OF CORRUPTION) | sat_zaf_pl_peach_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_scarab_zombie_male_robed_hood_grey |
| 478 | URAI FEN (FORCES OF CORRUPTION) | sat_chn_pl_gold_blood_skin | operator (no keyword: default soldier operator) | c_sat_zmb_zombie_male_robed_shirtless_melt_red |
| 479 | SILRI (FORCES OF CORRUPTION) | sat_chn_pl_gold_force_skin | operator (no keyword: default soldier operator) | c_sat_zmb_zombie_male_robed_shirtless_red |
| 480 | NIGHTSISTER (FORCES OF CORRUPTION) | sat_ind_pl_violet_assassin_skin | sith (name has 'nightsister') | c_sat_zmb_hornet_zombie_male_kimono_yellow |
| 481 | DARK TROOPER PHASE I (FORCES OF CORRUPTION) | sat_usa_pl_black_bot_skin | robot (name has 'dark trooper') | body_c_sat_usa_pl_black_bot |
| 482 | DARK TROOPER PHASE II (FORCES OF CORRUPTION) | sat_usa_pl_black_bot_skin | robot (name has 'dark trooper') | body_c_sat_usa_pl_black_bot |
| 483 | DARK TROOPER PHASE III (FORCES OF CORRUPTION) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'dark trooper') | body_c_sat_usa_pl_black_bot |
| 484 | BOSSK (FORCES OF CORRUPTION) | sat_ind_pl_azure_merc_skin | bounty (name has 'bossk') | c_sat_zmb_dlc2_zombie_male_longsleeve |
| 485 | IG-88 (FORCES OF CORRUPTION) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'ig-8') | body_sat_pl_juggerbot_ai_guild |
| 486 | ZANN CONSORTIUM MERCENARY (FORCES OF CORRUPTION) | sat_jpn_pl_scarlet_battle_skin | bounty (name has 'merc') | c_sat_zmb_hornet_npc_ghost_suspect |
| 487 | DISRUPTOR (FORCES OF CORRUPTION) | sat_chn_pl_gold_milsim_skin | operator (no keyword: default soldier operator) | c_sat_zmb_hornet_zombie_male_robe |
| 488 | SABOTEUR (FORCES OF CORRUPTION) | sat_chn_pl_gold_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_scarab_zombie_male_hood |
| 489 | EWOK HANDLER (FORCES OF CORRUPTION) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'ewok') | c_sat_zmb_dlc2_zombie_male_longsleeve_yellow |
| 490 | PRINCE XIZOR (EMPIRE AT WAR) | sat_ger_pl_blue_active_skin | operator (no keyword: default soldier operator) | body_c_jup_sp_hero_price_urban |
| 491 | DARK SIDE ADEPT (FORCES OF CORRUPTION) | sat_usa_pl_maroon_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_zombie_male_robed_hood |
| 492 | MANDALORIAN WARRIOR (FORCES OF CORRUPTION) | sat_ger_pl_blue_vein_skin | mando (name has 'mandalor') | c_sat_zmb_hornet_zombie_shirtless_masked |
| 493 | MARA JADE (EMPIRE AT WAR) | sat_ger_pl_blue_fire_skin | operator (no keyword: default soldier operator) | body_c_sat_gbr_pl_grey_sable_gearless |
| 494 | KYLE KATARN (EMPIRE AT WAR) | sat_ger_pl_blue_proto_skin | operator (no keyword: default soldier operator) | body_c_sat_phl_pl_maya_rogue_mld |
| 495 | DARTH VADER (EMPIRE AT WAR) | sat_usa_pl_black_subject_bp_skin | heavy_black (name has 'darth vader') | c_sat_zmb_farm_zombie_overalls_male_heavy_yellow |
| 496 | EMPEROR PALPATINE (EMPIRE AT WAR) | sat_chn_pl_gold_hooded_skin | sith (name has 'emperor') | c_sat_zmb_zombie_male_robed_sash |
| 497 | OBI-WAN KENOBI (EMPIRE AT WAR) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'obi-wan') | c_sat_zmb_zombie_male_robed_sash_hood |
| 498 | HAN SOLO (EMPIRE AT WAR) | sat_rus_pl_magenta_wasteland_skin | smuggler (name has 'han solo') | c_sat_zmb_zombie_male_saloon_duster_red |
| 499 | CHEWBACCA (EMPIRE AT WAR) | sat_usa_pl_amber_alpine_bc_skin | wookiee (name has 'chewbacca') | c_sat_zmb_scarab_zombie_male |
| 500 | BOBA FETT (EMPIRE AT WAR) | sat_ind_pl_azure_rhino_skin | mando (name has 'boba fett') | c_sat_zmb_orion_armor_mask |
| 501 | LUKE SKYWALKER (EMPIRE AT WAR) | sat_nzl_pl_rose_toa_skin | jedi (name has 'luke') | c_sat_zmb_zombie_male_robed_shirtless |
| 502 | LUKE SKYWALKER, JEDI (FORCES OF CORRUPTION) | sat_usa_pl_amber_magic_skin | jedi (name has 'luke') | c_sat_zmb_zombie_male_robed_shirtless_melt |
| 503 | PRINCESS LEIA (EMPIRE AT WAR) | sat_ger_pl_blue_caesars_skin | noble (name has 'princess') | c_sat_zmb_diner_zombie_fem_patron_tanktop_blue |
| 504 | YODA (FORCES OF CORRUPTION) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'yoda') | c_sat_zmb_scarab_zombie_male_green |
| 505 | STORMTROOPER (EMPIRE AT WAR) | sat_ger_pl_purple_chemicals_bc_skin | trooper_white (name has 'stormtrooper') | c_sat_zmb_scarab_hose_ee_mask |
| 506 | SNOWTROOPER (EMPIRE AT WAR) | sat_usa_pl_amber_alpine_bp_skin | snow (name has 'snowtrooper') | c_sat_zmb_scarab_twins_ee_mask |
| 507 | SANDTROOPER (EMPIRE AT WAR) | sat_ger_pl_purple_chemicals_skin | trooper_white (name has 'sandtrooper') | body_c_sat_usa_pl_amber_proto |
| 508 | IMPERIAL NAVY TROOPER (EMPIRE AT WAR) | sat_ind_pl_azure_proto_skin | soldier (name has 'trooper') | c_sat_zmb_scarab_zombie_light_armor_helmet |
| 509 | IMPERIAL ROYAL GUARD (EMPIRE AT WAR) | sat_usa_pl_maroon_redacted_skin | heavy (name has 'royal guard') | body_c_sat_usa_pl_maroon_mask |
| 510 | SCOUT TROOPER (EMPIRE AT WAR) | sat_ger_pl_purple_cryo_bc_skin | trooper_white (name has 'scout trooper') | c_sat_zmb_virgil_armor_pecs |
| 511 | IMPERIAL FIELD COMMANDER (EMPIRE AT WAR) | sat_usa_pl_director_vector_bc_skin | officer (name has 'commander') | c_sat_zmb_zombie_male_saloon_shirtless |
| 512 | REBEL INFANTRY (EMPIRE AT WAR) | sat_jpn_pl_scarlet_fold_skin | soldier (name has 'rebel') | c_sat_zmb_robed_templar_crest |
| 513 | REBEL INFANTRY, HOTH (EMPIRE AT WAR) | sat_usa_pl_amber_alpine_bc_skin | snow (name has 'hoth') | c_sat_zmb_zombie_frost_2_cloak |
| 514 | REBEL INFILTRATOR (EMPIRE AT WAR) | sat_mex_pl_green_beta_skin | soldier (name has 'rebel') | body_c_sat_usa_pl_carver_infiltration |
| 515 | REBEL PILOT (EMPIRE AT WAR) | sat_zaf_pl_peach_xo_bc_skin | pilot (name has 'pilot') | c_t10_zmb_dlc3_hazmat_suit_2_orange |
| 516 | REBEL FIELD COMMANDER (EMPIRE AT WAR) | sat_usa_pl_director_vector_skin | officer (name has 'commander') | c_sat_zmb_zombie_male_technician_shirtless |
| 517 | C-3PO (EMPIRE AT WAR) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'c-3po') | body_c_sat_chn_pl_gold_droid |
| 518 | NOGHRI ASSASSIN (FORCES OF CORRUPTION) | sat_mex_pl_green_phase_skin | operator (no keyword: default soldier operator) | c_sat_zmb_farm_zombie_shirtless_male_brown |
| 519 | MUSTAFARIAN (FORCES OF CORRUPTION) | sat_mex_pl_green_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_farm_zombie_suspenders_male_body_brown |
| 520 | BOTHAN CIVILIAN (EMPIRE AT WAR) | sat_nzl_pl_rose_proto_skin | operator (no keyword: default soldier operator) | c_t10_zmb_zombie_male_technician |
| 521 | EWOK HUNTER (EMPIRE AT WAR) | sat_usa_pl_cyan_deadeye_skin | bounty (name has 'hunter') | c_sat_zmb_scarab_zombie_male_cage |
| 522 | JAWA SCOUT (EMPIRE AT WAR) | sat_nzl_pl_rose_toa_skin | hooded_small (name has 'jawa') | c_sat_zmb_zombie_male_guard_longsleeve |
| 523 | GEONOSIAN (EMPIRE AT WAR) | sat_usa_pl_cyan_augment_skin | operator (no keyword: default soldier operator) | c_sat_zmb_zombie_male_guard_shortsleeve |
| 524 | GUNGAN WARRIOR (EMPIRE AT WAR) | sat_usa_pl_cyan_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_zombie_male_labcoat_body |
| 525 | SULLUSTAN CIVILIAN (EMPIRE AT WAR) | sat_usa_pl_cyan_trained_skin | operator (no keyword: default soldier operator) | c_t10_zmb_zombie_male_technician_shirtless |
| 526 | MON CALAMARI CIVILIAN (EMPIRE AT WAR) | sat_usa_pl_gray_proto_skin | operator (no keyword: default soldier operator) | c_t10_zmb_dlc4_male_labcoat |
| 527 | TWILEK CIVILIAN (EMPIRE AT WAR) | sat_usa_pl_gray_slugger_skin | operator (no keyword: default soldier operator) | c_t10_pl_base_male_viewlegs |
| 528 | TUSKEN RAIDER (EMPIRE AT WAR) | sat_zaf_pl_peach_mud_skin | desert (name has 'tusken') | c_sat_zmb_security_guard_shortsleeve_tan |
| 529 | TANI ABYLA (EMPIRE AT WAR) | sat_usa_pl_maroon_shadow_bc_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_carver_infiltration_clean |
| 530 | PYNGANI WARRIOR (EMPIRE AT WAR) | sat_usa_pl_maroon_shadow_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_jack_base |
| 531 | HUMAN CIVILIAN (EMPIRE AT WAR) | sat_usa_pl_orange_countermeasure_bc_skin | operator (no keyword: default soldier operator) | body_civ_me_male_1_1 |
| 532 | DESERT CIVILIAN (EMPIRE AT WAR) | sat_usa_pl_orange_countermeasure_skin | operator (no keyword: default soldier operator) | c_sat_zmb_hornet_zombie_male_gardener_brown |
| 533 | SNOW CIVILIAN (EMPIRE AT WAR) | sat_ger_pl_purple_cryo_skin | operator (no keyword: default soldier operator) | c_sat_zmb_cabin_zombie_hunter_male_bando |
| 534 | SWAMP CIVILIAN (EMPIRE AT WAR) | sat_usa_pl_orange_emea_skin | operator (no keyword: default soldier operator) | c_sat_zmb_cabin_zombie_hunter_male_binoculars |
| 535 | PIRATE SOLDIER (EMPIRE AT WAR) | sat_mex_pl_indigo_heist_skin | smuggler (name has 'pirate') | c_t10_zmb_triton_bicep_armor_lt |
| 536 | WOOKIEE WARRIOR (EMPIRE AT WAR) | sat_usa_pl_amber_alpine_bp_skin | wookiee (name has 'wookiee') | c_sat_zmb_cosmo_zombie_spacesuit_male_2_tan |
| 537 | MINISTER LORMAN (SWTOR) | sat_usa_pl_orange_proto_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_jill_base |
| 538 | KAI ZYKKEN (SWTOR) | sat_mex_pl_indigo_pirate_skin | smuggler (data has 'scoundrel') | c_sat_zmb_diner_zombie_patron_flannel |
| 539 | MASTER RANIAH (SWTOR) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'master') | c_sat_zmb_zombie_male_technician_shirtless_tan |
| 540 | EMPEROR'S GUARD (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'emperor') | c_t10_zmb_triton_bicep_armor_rt |
| 541 | ADMIRAL AYGO (SWTOR) | sat_usa_pl_overlord_base_alt_skin | officer (name has 'admiral') | c_sat_zmb_cabin_zombie_hunter_male_sack |
| 542 | DARTH MALORA (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'darth') | c_sat_zmb_robed_templar_black |
| 543 | DARTH LACHRIS (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'darth') | c_sat_zmb_robed_templar_crest_black |
| 544 | LORD DRAAHG (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (data has 'sith') | c_sat_zmb_zombie_male_saloon_duster_dark |
| 545 | LORD GRATHAN (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (data has 'sith') | c_sat_zmb_hornet_zombie_male_robe_black |
| 546 | MANDALORE THE VINDICATED (SWTOR) | sat_usa_pl_black_virus_skin | mando (name has 'mandalor') | c_t10_zmb_viper_boss_helmet_wearable |
| 547 | THE HUNTER (SWTOR) | sat_ind_pl_azure_merc_skin | bounty (name has 'hunter') | body_c_sat_mex_pl_green_proto |
| 548 | GALENA RANS (SWTOR) | sat_usa_pl_red_beta_skin | operator (no keyword: default soldier operator) | body_c_t10_gbr_pl_grey_sable |
| 549 | DARTH VENGEAN (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'darth') | c_sat_zmb_robed_templar_shirtless_black |
| 550 | SHARA JENN (SWTOR) | sat_usa_pl_voss_base_bc_skin | officer (data has 'agent') | c_sat_zmb_diner_zombie_patron_flannel_blue |
| 551 | LORD CYTHARAT (SWTOR) | sat_usa_pl_red_proto_skin | operator (no keyword: default soldier operator) | body_c_t10_gbr_pl_stone_sable |
| 552 | LORD KANOTH (SWTOR) | sat_usa_pl_red_urban_bc_skin | operator (no keyword: default soldier operator) | body_c_t10_npc_pilot_chopper |
| 553 | HESKAL (SWTOR) | sat_zaf_pl_peach_proto_skin | operator (no keyword: default soldier operator) | body_c_t10_phl_pl_maya_rogue |
| 554 | WATCHER THREE (SWTOR) | sat_chn_pl_gold_blood_skin | soldier (data has 'spy') | c_sat_zmb_diner_zombie_patron_flannel_green |
| 555 | RANE KOVACH (SWTOR) | sat_chn_pl_gold_force_skin | operator (no keyword: default soldier operator) | c_sat_zmb_diner_zombie_patron_trucker |
| 556 | DARMAS POLLARAN (SWTOR) | sat_rus_pl_magenta_handler_bc_skin | smuggler (data has 'smuggler') | c_sat_zmb_diner_zombie_patron_trucker_quest |
| 557 | ARYN LENEER (SWTOR) | sat_chn_pl_gold_jungle_bc_skin | operator (no keyword: default soldier operator) | body_c_t10_phl_pl_maya_rogue_mld |
| 558 | MOFF PYRON (SWTOR) | sat_usa_pl_voss_base_skin | officer (name has 'moff') | c_sat_zmb_diner_zombie_male_cook |
| 559 | COLONEL DAROK (SWTOR) | sat_chn_pl_gold_jungle_skin | operator (no keyword: default soldier operator) | body_c_t10_usa_pl_bravo_infiltration |
| 560 | LIEUTENANT ISRIC (SWTOR) | sat_chn_pl_gold_milsim_skin | operator (no keyword: default soldier operator) | body_c_t10_usa_pl_carver_infiltration |
| 561 | GENERAL EDIKAR (SWTOR) | sat_usa_pl_director_base_bc_skin | officer (name has 'general') | c_sat_zmb_diner_zombie_male_cook_2 |
| 562 | ADMIRAL IVERNUS (SWTOR) | sat_usa_pl_director_base_skin | officer (name has 'admiral') | c_sat_zmb_diner_zombie_male_cook_thin |
| 563 | LORD RATHARI (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (data has 'sith') | c_sat_zmb_robed_templar_shirtless |
| 564 | MASTER ORIC (SWTOR) | sat_usa_pl_voss_cape_skin | jedi (name has 'master') | body_c_sat_rus_pl_weaver_rogue |
| 565 | KEPHESS (SWTOR) | sat_chn_pl_gold_proto_skin | operator (no keyword: default soldier operator) | body_ctsfo_2 |
| 566 | COMMANDER GHULIL (SWTOR) | sat_usa_pl_director_vector_bc_skin | officer (name has 'commander') | c_sat_zmb_diner_zombie_male_tanktop |
| 567 | SANDTROOPER (BATTLEFRONT II 2017) | sat_usa_pl_white_karma_skin | trooper_white (name has 'sandtrooper') | body_c_sat_usa_pl_amber_super |
| 568 | CLONE SCOUT TROOPER (BATTLEFRONT II 2017) | sat_usa_pl_white_legacy_bc_skin | trooper_white (name has 'clone') | body_c_sat_ger_pl_purple_super |
| 569 | REBEL TROOPER (BATTLEFRONT II 2017) | sat_ger_pl_blue_active_skin | soldier (name has 'rebel') | c_t10_zmb_zombie_hazmat_suit_1_blue |
| 570 | IMPERIAL NAVY CREWMAN (BATTLEFRONT II 2017) | sat_ger_pl_blue_fire_skin | operator (no keyword: default soldier operator) | body_mp_default |
| 571 | CIVILIAN (BATTLEFRONT II 2017) | sat_ger_pl_blue_proto_skin | operator (no keyword: default soldier operator) | c_sat_zmb_farm_zombie_overall_male_flannel |
| 572 | GLEB GANG (BATTLEFRONT II 2017) | sat_ind_pl_azure_proto_skin | operator (no keyword: default soldier operator) | body_sp_opforce_aq_jugg_basebody |
| 573 | MESSENGER DROID (BATTLEFRONT II 2017) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'droid') | c_sat_zmb_galileo_drone |
| 574 | RODIAN REBEL (BATTLEFRONT II 2017) | sat_jpn_pl_scarlet_fold_skin | soldier (name has 'rebel') | body_usmc_ar_invisible |
| 575 | TWILEK REBEL (BATTLEFRONT II 2017) | sat_mex_pl_green_beta_skin | soldier (name has 'rebel') | c_t10_pl_base_male_viewlegs |
| 576 | ZABRAK REBEL (BATTLEFRONT II 2017) | sat_mex_pl_green_phase_skin | soldier (name has 'rebel') | body_c_sat_usa_pl_cdl_male_away_base |
| 577 | NIKTO REBEL (BATTLEFRONT II 2017) | sat_rus_pl_magenta_wasteland_skin | smuggler (name has 'nikto') | c_sat_zmb_dlc2_zombie_male_bowling_open_brown |
| 578 | QUARREN REBEL (BATTLEFRONT II 2017) | sat_mex_pl_green_proto_skin | soldier (name has 'rebel') | body_c_sat_chn_pl_gold_nm |
| 579 | SULLUSTAN REBEL (BATTLEFRONT II 2017) | sat_nzl_pl_rose_proto_skin | soldier (name has 'rebel') | body_c_sat_usa_pl_cdl_male_away_breach |
| 580 | WEEQUAY REBEL (BATTLEFRONT II 2017) | sat_zaf_pl_peach_mud_skin | desert (name has 'weequay') | c_sat_zmb_dlc2_zombie_male_longsleeve_brown |
| 581 | MIRIALAN REBEL (BATTLEFRONT II 2017) | sat_usa_pl_cyan_augment_skin | soldier (name has 'rebel') | body_c_sat_usa_pl_cdl_male_away_cloud9 |
| 582 | ABEDNEDO REBEL (BATTLEFRONT II 2017) | sat_usa_pl_cyan_proto_skin | soldier (name has 'rebel') | body_c_sat_usa_pl_cdl_male_away_falcons |
| 583 | AQUALISH REBEL (BATTLEFRONT II 2017) | sat_usa_pl_cyan_trained_skin | soldier (name has 'rebel') | body_c_sat_usa_pl_cdl_male_away_faze |
| 584 | DRESSELLIAN REBEL (BATTLEFRONT II 2017) | sat_usa_pl_gray_proto_skin | soldier (name has 'rebel') | body_c_sat_usa_pl_cdl_male_away_heretics |
| 585 | ISHI TIB REBEL (BATTLEFRONT II 2017) | sat_usa_pl_gray_slugger_skin | soldier (name has 'rebel') | body_c_sat_usa_pl_cdl_male_away_koi |
| 586 | DUROS REBEL (BATTLEFRONT II 2017) | sat_usa_pl_maroon_proto_skin | soldier (name has 'rebel') | body_c_sat_usa_pl_cdl_male_away_m8s |
| 587 | DIO (BATTLEFRONT II 2017) | sat_usa_pl_maroon_shadow_bc_skin | operator (no keyword: default soldier operator) | c_sat_zmb_npc_pops_humanoid_powerup |
| 588 | MOUSE DROID (BATTLEFRONT II 2017) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'droid') | c_sat_zmb_galileo_drone_fx_holo |
| 589 | VIPER PROBE DROID (BATTLEFRONT II 2017) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'probe') | c_sat_zmb_galileo_drone_mq_prototype |
| 590 | INTERROGATION DROID (BATTLEFRONT II 2017) | sat_usa_pl_black_bot_skin | robot (name has 'droid') | c_sat_zmb_galileo_drone_no_scripable |
| 591 | FIRST ORDER INTERROGATION DROID (BATTLEFRONT II 2017) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'droid') | c_sat_zmb_hermes_humanoid_body |
| 592 | FIRST ORDER PATROL DROID (BATTLEFRONT II 2017) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'droid') | c_sat_zmb_npc_diana_humanoid_fb |
| 593 | FIRST ORDER SENTRY DROID (BATTLEFRONT II 2017) | sat_usa_pl_black_bot_skin | robot (name has 'droid') | c_sat_zmb_npc_diana_humanoid_powerup |
| 594 | PATROL DROID (BATTLEFRONT II 2017) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'droid') | c_sat_zmb_npc_pops_humanoid_powerup |
| 595 | WED TREADWELL DROID (BATTLEFRONT II 2017) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'treadwell') | body_c_sat_usa_pl_gray_robot_bc |
| 596 | CHANCELLOR PALPATINE (LEGO) | sat_ind_pl_violet_assassin_skin | sith (name has 'palpatine') | c_sat_zmb_shade |
| 597 | BATTLE DROID, SECURITY (LEGO) | sat_usa_pl_black_bot_skin | robot (name has 'droid') | body_c_sat_usa_pl_gray_robot_bp |
| 598 | BATTLE DROID, COMMANDER (LEGO) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'droid') | body_c_sat_zmb_npc_pops_humanoid |
| 599 | BATTLE DROID, GEONOSIS (LEGO) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'droid') | body_sat_juggerbot_ai_guild_bongo |
| 600 | QUEEN AMIDALA (LEGO) | sat_ger_pl_purple_fancy_skin | noble (name has 'queen') | c_sat_zmb_diner_zombie_fem_waitress_1 |
| 601 | DARTH SIDIOUS (LEGO) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'darth') | c_sat_zmb_shade_body_headless |
| 602 | ANAKIN SKYWALKER, BOY (LEGO) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'anakin') | body_c_sat_t10_rus_pl_weaver_rogue_clean |
| 603 | YOUNG BOBA FETT (LEGO) | sat_ger_pl_blue_vein_skin | mando (name has 'boba fett') | body_c_sat_chn_pl_gold_milsim |
| 604 | BOSS NASS (LEGO) | sat_usa_pl_maroon_shadow_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_mp_ranked_1 |
| 605 | CAPTAIN TARPALS (LEGO) | sat_usa_pl_director_vector_skin | officer (name has 'captain') | c_sat_zmb_farm_zombie_overall_male_flannel_green |
| 606 | GUNGAN SOLDIER (LEGO) | sat_usa_pl_orange_countermeasure_bc_skin | soldier (name has 'soldier') | c_jup_zmb_abomination_crawler |
| 607 | WOOKIEE WARRIOR (LEGO) | sat_usa_pl_amber_alpine_bc_skin | wookiee (name has 'wookiee') | c_jup_zmb_abomination_megabomb_body_ob |
| 608 | CLONE TROOPER, EPISODE II (LEGO) | sat_zaf_pl_peach_cryo_skin | trooper_white (name has 'clone') | body_c_sat_ind_pl_violet_proto |
| 609 | CLONE TROOPER, SAND (LEGO) | sat_ger_pl_purple_chemicals_bc_skin | trooper_white (name has 'clone') | body_c_sat_zaf_pl_peach_proto |
| 610 | CLONE TROOPER, SWAMP (LEGO) | sat_ger_pl_purple_chemicals_skin | trooper_white (name has 'clone') | body_c_sat_ind_pl_violet_proto_ingame |
| 611 | DISGUISED CLONE (LEGO) | sat_ger_pl_purple_cryo_bc_skin | trooper_white (name has 'clone') | body_c_sat_ind_pl_violet_soldier |
| 612 | DR. EVAZAN (LEGO) | sat_ind_pl_azure_surgeon_bc_skin | scientist (name has 'dr.') | body_c_sat_rus_pl_weaver_bloodstone |
| 613 | PONDA BABA (LEGO) | sat_usa_pl_orange_countermeasure_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_mp_ranked_250 |
| 614 | EWOK (LEGO) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'ewok') | c_jup_zmb_disciple_1_fb |
| 615 | GEONOSIAN (LEGO) | sat_usa_pl_orange_emea_skin | operator (no keyword: default soldier operator) | c_jup_zmb_disciple_body |
| 616 | IMPERIAL SPY (LEGO) | sat_usa_pl_orange_proto_skin | soldier (name has 'spy') | c_sat_zmb_farm_zombie_overall_male_shirtless |
| 617 | IMPERIAL SHUTTLE PILOT (LEGO) | sat_usa_pl_raven_altitude_bc_skin | pilot (name has 'pilot') | c_jup_zmb_disciple_exposed_1 |
| 618 | DEATH STAR TROOPER (LEGO) | sat_ger_pl_purple_cryo_skin | trooper_white (name has 'death star trooper') | body_c_sat_chn_pl_gold_proto |
| 619 | BEACH TROOPER (LEGO) | sat_usa_pl_white_karma_skin | trooper_white (name has 'beach trooper') | body_c_sat_chn_pl_gold_tactical |
| 620 | IMPERIAL ENGINEER (LEGO) | sat_usa_pl_red_beta_skin | soldier (name has 'engineer') | body_c_sat_usa_pl_white_proto |
| 621 | AT-AT DRIVER (LEGO) | sat_usa_pl_raven_altitude_skin | pilot (name has 'at-at driver') | body_c_sat_ger_pl_purple_proto |
| 622 | BESPIN GUARD (LEGO) | sat_usa_pl_red_proto_skin | soldier (name has 'guard') | body_c_sat_usa_pl_orange_proto |
| 623 | TEN NUMB (LEGO) | sat_usa_pl_red_urban_bc_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_mp_ranked_base |
| 624 | REBEL TROOPER (LEGO) | sat_zaf_pl_peach_proto_skin | soldier (name has 'rebel') | body_c_sat_gbr_pl_grey_super |
| 625 | HOTH REBEL TROOPER (LEGO) | sat_usa_pl_amber_alpine_bp_skin | snow (name has 'hoth') | body_c_sat_phl_pl_maya_super |
| 626 | CAPTAIN ANTILLES (LEGO) | sat_usa_pl_overlord_base_alt_skin | officer (name has 'captain') | c_sat_zmb_farm_zombie_shirtless_male |
| 627 | SKIFF GUARD (LEGO) | sat_chn_pl_gold_blood_skin | soldier (name has 'guard') | body_c_sat_ger_pl_blue_proto |
| 628 | JABBA'S PALACE GUARD (LEGO) | sat_chn_pl_gold_force_skin | soldier (name has 'guard') | c_jup_zmb_disciple_exposed_2 |
| 629 | INDIANA JONES (LEGO) | sat_chn_pl_gold_jungle_bc_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_mp_ranked_crimson |
| 630 | HAN SOLO, ENDOR (LEGO) | sat_chn_pl_gold_jungle_skin | forest (name has 'endor') | c_sat_zmb_hornet_zombie_male_gardener_green |
| 631 | HAN SOLO, SKIFF (LEGO) | sat_mex_pl_indigo_heist_skin | smuggler (name has 'han solo') | c_sat_zmb_farm_zombie_shirtless_male_jeans |
| 632 | HAN SOLO, STORMTROOPER DISGUISE (LEGO) | sat_usa_pl_white_legacy_bc_skin | trooper_white (name has 'stormtrooper') | body_c_sat_rus_pl_magenta_super |
| 633 | HAN SOLO, BESPIN (LEGO) | sat_mex_pl_indigo_pirate_skin | smuggler (name has 'han solo') | body_c_sat_chn_pl_gold_cute |
| 634 | LUKE SKYWALKER, TATOOINE (LEGO) | sat_usa_pl_amber_magic_skin | jedi (name has 'luke') | c_sat_zmb_hornet_zombie_male_robe_brown |
| 635 | LUKE SKYWALKER, PILOT (LEGO) | sat_usa_pl_raven_base_bc_skin | pilot (name has 'pilot') | c_sat_zmb_farm_zombie_overalls_male_heavy_brown |
| 636 | LUKE SKYWALKER, STORMTROOPER DISGUISE (LEGO) | sat_zaf_pl_peach_cryo_skin | trooper_white (name has 'stormtrooper') | body_c_sat_usa_pl_amber_proto |
| 637 | LUKE SKYWALKER, DAGOBAH (LEGO) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'luke') | c_sat_zmb_scarab_zombie_male_hood_brown |
| 638 | LUKE SKYWALKER, BESPIN (LEGO) | sat_usa_pl_voss_cape_skin | jedi (name has 'luke') | body_c_sat_chn_pl_gold_hooded |
| 639 | LUKE SKYWALKER, ENDOR (LEGO) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'luke') | c_t10_usa_pl_poodle_turd_gem_green |
| 640 | PRINCESS LEIA, BESPIN (LEGO) | sat_usa_pl_amber_celtic_skin | noble (name has 'princess') | c_sat_zmb_farm_zombie_flannel_fem_orange |
| 641 | PRINCESS LEIA, ENDOR (LEGO) | sat_mex_pl_green_proto_skin | forest (name has 'endor') | c_sat_zmb_farm_zombie_fem_hoodie_up_brown |
| 642 | PRINCESS LEIA, HOTH (LEGO) | sat_usa_pl_amber_alpine_bc_skin | snow (name has 'hoth') | c_sat_zmb_diner_zombie_fem_waitress_2 |
| 643 | PRINCESS LEIA, JABBA'S PRISONER (LEGO) | sat_ger_pl_blue_caesars_skin | noble (name has 'princess') | c_sat_zmb_dlc2_zombie_fem_apron |
| 644 | LANDO CALRISSIAN, PALACE GUARD (LEGO) | sat_rus_pl_magenta_handler_bc_skin | smuggler (name has 'lando') | body_c_sat_ind_pl_azure_proto |
| 645 | PADME AMIDALA, BATTLE (LEGO) | sat_ger_pl_purple_fancy_skin | noble (name has 'padme') | c_sat_zmb_dlc2_zombie_fem_dress |
| 646 | HK-47 (SWTOR) | sat_usa_pl_black_bot_skin | robot (name has 'hk-4') | body_sat_juggerbot_ai_guild_ob |
| 647 | Z0-0M (SWTOR) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'z0-0m') | c_saw_ava_opforce_robot_guild_body_1_bongo |
| 648 | LORD KALLIG (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'kallig') | body_c_sat_rus_pl_weaver_drained |
| 649 | DARTH ZHORRID (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'darth') | c_sat_zmb_shade_dark |
| 650 | DARTH MORTIS (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (name has 'darth') | c_sat_zmb_shade_eyeball |
| 651 | SUPREME CHANCELLOR JANARUS (SWTOR) | sat_chn_pl_gold_milsim_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_mp_ranked_diamond |
| 652 | SUPREME COMMANDER RANS (SWTOR) | sat_usa_pl_voss_base_bc_skin | officer (name has 'commander') | c_sat_zmb_farm_zombie_suspenders_male_body |
| 653 | RASS ORDO (SWTOR) | sat_chn_pl_gold_proto_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_mp_ranked_gold |
| 654 | DREAD MASTER BESTIA (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'dread master') | body_c_sat_mex_pl_indigo_grunt |
| 655 | DREAD MASTER CALPHAYUS (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'dread master') | body_c_sat_mex_pl_indigo_proto |
| 656 | DREAD MASTER RAPTUS (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'dread master') | body_c_sat_usa_pl_carver_super |
| 657 | DREAD MASTER TYRANS (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (name has 'dread master') | body_c_sat_usa_pl_cyan_proto |
| 658 | DARTH SKOTIA (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'darth') | c_sat_zmb_shade_eyeball_dish |
| 659 | DARTH TORMEN (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'darth') | c_sat_zmb_shade_locust_irradiated |
| 660 | TARRO BLOOD (SWTOR) | sat_jpn_pl_scarlet_battle_skin | bounty (data has 'bounty') | body_c_sat_rus_pl_magenta_proto |
| 661 | JUN SEROS (SWTOR) | sat_usa_pl_cyan_deadeye_skin | bounty (data has 'bounty') | body_sp_opforce_aq_jugg_helmet |
| 662 | BRADEN (SWTOR) | sat_ind_pl_azure_merc_skin | bounty (data has 'bounty') | c_sat_zmb_cat |
| 663 | JICOLN CADERA (SWTOR) | sat_jpn_pl_scarlet_battle_skin | bounty (name has 'cadera') | body_sp_opforce_aq_jugg_neckguard |
| 664 | ROGUN THE BUTCHER (SWTOR) | sat_rus_pl_magenta_wasteland_skin | smuggler (data has 'smuggler') | c_sat_zmb_dlc3_zombie_shirtless_body |
| 665 | SKAVAK (SWTOR) | sat_mex_pl_indigo_heist_skin | smuggler (data has 'smuggler') | c_sat_zmb_dlc3_zombie_tanktop_1_body |
| 666 | NOK DRAYEN (SWTOR) | sat_mex_pl_indigo_pirate_skin | smuggler (data has 'smuggler') | c_sat_zmb_dlc3_zombie_tanktop_2_body |
| 667 | HARRON TAVUS (SWTOR) | sat_usa_pl_voss_base_skin | officer (name has 'tavus') | body_c_sat_usa_pl_maroon_proto_sp_merged_base |
| 668 | GENERAL GARZA (SWTOR) | sat_zaf_pl_peach_xo_bc_skin | officer (name has 'general') | c_sat_zmb_hornet_zombie_male_gardener |
| 669 | GENERAL RAKTON (SWTOR) | sat_usa_pl_director_base_bc_skin | officer (name has 'general') | c_sat_zmb_hornet_zombie_male_gardener_blue_ripped |
| 670 | ARDUN KOTHE (SWTOR) | sat_ger_pl_blue_active_skin | soldier (data has 'spy') | c_sat_zmb_hornet_zombie_shirtless |
| 671 | KEEPER (SWTOR) | sat_ger_pl_blue_fire_skin | soldier (data has 'spy') | c_sat_zmb_hornet_zombie_shirtless_2 |
| 672 | WATCHER TWO (SWTOR) | sat_ger_pl_blue_proto_skin | soldier (data has 'spy') | body_civ_me_male_1_1 |
| 673 | OVERSEER TREMEL (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'tremel') | body_c_sat_rus_pl_weaver_quest |
| 674 | MASTER YONLACH (SWTOR) | sat_nzl_pl_rose_toa_skin | jedi (name has 'master') | c_sat_zmb_robed_templar |
| 675 | LORD PRAVEN (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (name has 'praven') | body_c_sat_rus_pl_weaver_super |
| 676 | ORGUS DIN (SWTOR) | sat_usa_pl_amber_magic_skin | jedi (name has 'orgus') | body_c_sat_zmb_npc_weaver_vietnam |
| 677 | BELA KIWIIKS (SWTOR) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'bela kiwiiks') | body_c_t10_rus_pl_weaver_rogue_dlc3 |
| 678 | VAR SUTHRA (SWTOR) | sat_usa_pl_voss_cape_skin | jedi (name has 'var suthra') | c_sat_zmb_cosmo_zombie_technician_tan |
| 679 | LORD VIVICAR (SWTOR) | sat_jpn_pl_scarlet_samurai_skin | jedi (data has 'jedi') | c_sat_zmb_hornet_zombie_male_robe_blue |
| 680 | SYO BAKARN (SWTOR) | sat_jpn_pl_scarlet_shepard_skin | jedi (data has 'jedi') | c_sat_zmb_hornet_zombie_male_robe_red |
| 681 | YUON PAR (SWTOR) | sat_nzl_pl_rose_toa_skin | jedi (data has 'jedi') | c_sat_zmb_scarab_zombie_male_hood_blue |
| 682 | MASTER RAJIVARI (SWTOR) | sat_usa_pl_amber_magic_skin | jedi (name has 'master') | c_sat_zmb_robed_templar_crest |
| 683 | DARTH DECIMUS (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'darth') | c_sat_zmb_zombie_male_saloon_duster_dark |
| 684 | DARTH ARHO (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'darth') | c_sat_zmb_hornet_zombie_male_robe_black |
| 685 | GENERAL HESKER (SWTOR) | sat_usa_pl_director_base_skin | officer (name has 'general') | c_sat_zmb_hornet_zombie_male_gardener_ripped |
| 686 | MAJOR ANRI (SWTOR) | sat_ind_pl_azure_proto_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_mp_ranked_iridescent |
| 687 | SANA-RAE (SWTOR) | sat_jpn_pl_scarlet_fold_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_mp_ranked_platinum |
| 688 | TORA (SWTOR) | sat_mex_pl_green_beta_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_optic |
| 689 | LANE VIZLA (SWTOR) | sat_mex_pl_green_phase_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_ravens |
| 690 | HETA KOL (SWTOR) | sat_nzl_pl_rose_proto_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_rokkr |
| 691 | DARTH NUL (SWTOR) | sat_chn_pl_gold_hooded_skin | sith (name has 'darth') | c_sat_zmb_robed_templar_shirtless |
| 692 | DARTH RIVIX (SWTOR) | sat_ind_pl_violet_assassin_skin | sith (name has 'darth') | body_c_sat_rus_pl_weaver_bloodstone |
| 693 | DARTH NOROK (SWTOR) | sat_ind_pl_violet_techcult_bc_skin | sith (name has 'darth') | body_c_sat_rus_pl_weaver_drained |
| 694 | LORD DRAMATH (SWTOR) | sat_usa_pl_cyan_augment_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_surge |
| 695 | KNIGHT OF ZAKUUL (SWTOR) | sat_ind_pl_violet_techcult_skin | sith (name has 'zakuul') | body_c_sat_rus_pl_weaver_quest |
| 696 | R2-Q5 (LEGO) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'r2-') | body_c_sat_scorestreak_pl_juggerbot_base |
| 697 | R4-P17 (LEGO) | sat_usa_pl_black_bot_skin | robot (name has 'r4-') | body_c_sat_usa_pl_gray_robot_bc |
| 698 | GONK DROID (LEGO) | sat_usa_pl_gray_robot_bc_skin | robot (name has 'droid') | body_c_sat_scorestreak_pl_juggerbot_base_board_dst |
| 699 | PK DROID (LEGO) | sat_usa_pl_gray_robot_bp_skin | robot (name has 'droid') | body_c_sat_scorestreak_pl_juggerbot_base_upleg_dst |
| 700 | TC-14 (LEGO) | sat_usa_pl_black_bot_skin | robot (name has 'tc-1') | body_c_sat_usa_pl_gray_robot_bp |
| 701 | MON CALAMARI OFFICER (LEGO) | sat_usa_pl_director_vector_bc_skin | officer (name has 'officer') | c_jup_zmb_mangler |
| 702 | TAUN WE (LEGO) | sat_usa_pl_cyan_proto_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_away_thieves |
| 703 | LAMA SU (LEGO) | sat_usa_pl_cyan_trained_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_home_base |
| 704 | KAMINOAN (LEGO) | sat_usa_pl_gray_proto_skin | operator (no keyword: default soldier operator) | c_t10_usa_pl_poodle_turd_gem_blue |
| 705 | DEXTER JETTSTER (LEGO) | sat_usa_pl_gray_slugger_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_home_breach |
| 706 | WATTO (LEGO) | sat_usa_pl_maroon_proto_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_home_cloud9 |
| 707 | MAWHONIC (LEGO) | sat_usa_pl_maroon_shadow_bc_skin | soldier (data has 'guard') | body_c_sat_usa_pl_red_proto |
| 708 | OBI-WAN KENOBI, EPISODE I (LEGO) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'obi-wan') | body_c_sat_rus_pl_weaver_super |
| 709 | OBI-WAN KENOBI, JEDI MASTER (LEGO) | sat_usa_pl_voss_cape_skin | jedi (name has 'obi-wan') | body_c_sat_zmb_npc_weaver_vietnam |
| 710 | ANAKIN SKYWALKER, SCARRED (LEGO) | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'anakin') | c_sat_zmb_hornet_zombie_male_robe_red |
| 711 | DARTH VADER, CLOAKED (LEGO) | sat_usa_pl_black_subject_bp_skin | heavy_black (name has 'darth vader') | c_sat_zmb_zombie_male_mechanic_heavy |
| 712 | ANAKIN SKYWALKER, GHOST (LEGO) | sat_jpn_pl_scarlet_shepard_skin | jedi (name has 'anakin') | c_sat_zmb_zombie_frost_2_cloak |
| 713 | BEN KENOBI, GHOST (LEGO) | sat_nzl_pl_rose_toa_skin | jedi (name has 'kenobi') | c_sat_zmb_zombie_frost_2_cloak |
| 714 | YODA, GHOST (LEGO) | sat_jpn_pl_scarlet_shepard_skin | hooded_small (name has 'yoda') | c_sat_zmb_zombie_frost |
| 715 | PRINCESS LEIA, PRISONER (LEGO) | sat_usa_pl_amber_celtic_skin | noble (name has 'princess') | c_sat_zmb_dlc2_zombie_fem_dress_blue |
| 716 | PADME AMIDALA, CLAWED (LEGO) | sat_ger_pl_blue_caesars_skin | noble (name has 'padme') | c_sat_zmb_dlc2_zombie_fem_dress_red |
| 717 | PADME AMIDALA, GEONOSIS (LEGO) | sat_ger_pl_purple_fancy_skin | noble (name has 'padme') | c_sat_zmb_farm_zombie_fem_hoodie_up |
| 718 | PADME AMIDALA, PILOT (LEGO) | sat_usa_pl_raven_base_skin | pilot (name has 'pilot') | c_sat_zmb_diner_zombie_fem_waitress_heavy |
| 719 | PADME AMIDALA, EPISODE III (LEGO) | sat_usa_pl_amber_celtic_skin | noble (name has 'padme') | c_sat_zmb_farm_zombie_fem_hoodie_up_blue |
| 720 | PADME AMIDALA, MUSTAFAR (LEGO) | sat_ger_pl_blue_caesars_skin | noble (name has 'padme') | c_sat_zmb_farm_zombie_flannel_fem |
| 721 | LUKE SKYWALKER, CEREMONY (LEGO) | sat_usa_pl_amber_magic_skin | jedi (name has 'luke') | c_sat_zmb_zombie_fem_robed |
| 722 | LUKE SKYWALKER, PYJAMAS (LEGO) | sat_usa_pl_voss_cape_bc_skin | jedi (name has 'luke') | body_c_t10_rus_pl_weaver_rogue_dlc3 |
| 723 | LANDO CALRISSIAN, GENERAL (LEGO) | sat_usa_pl_director_vector_skin | officer (name has 'general') | c_sat_zmb_hornet_zombie_male_gardener_yellow_ripped |
| 724 | LANDO CALRISSIAN, WAISTCOAT (LEGO) | sat_rus_pl_magenta_handler_bc_skin | smuggler (name has 'lando') | c_sat_zmb_scarab_zombie_male_shirtless |
| 725 | REBEL FRIEND (LEGO) | sat_usa_pl_maroon_shadow_skin | soldier (name has 'rebel') | body_c_sat_usa_pl_cdl_male_home_falcons |
| 726 | REBEL ENGINEER (LEGO) | sat_usa_pl_orange_countermeasure_bc_skin | soldier (name has 'rebel') | body_c_sat_usa_pl_cdl_male_home_faze |
| 727 | REBEL GENERAL (LEGO) | sat_usa_pl_overlord_base_alt_skin | officer (name has 'general') | c_sat_zmb_zombie_male_mechanic_sleeveless |
| 728 | CLONE WALKER PILOT (LEGO) | sat_ger_pl_purple_chemicals_bc_skin | trooper_white (name has 'clone') | body_c_sat_usa_pl_valkyrie_proto |
| 729 | MACE WINDU, EPISODE II (LEGO) | sat_usa_pl_voss_cape_skin | jedi (name has 'mace windu') | c_sat_zmb_cosmo_zombie_technician_tan |
| 730 | CANTINA BARMAN (LEGO) | sat_usa_pl_orange_countermeasure_skin | operator (no keyword: default soldier operator) | body_c_sat_usa_pl_cdl_male_home_heretics |
| 731 | EWOK SCOUT (LEGO) | sat_nzl_pl_rose_toa_skin | hooded_small (name has 'ewok') | c_jup_zmb_mangler_armor_cannon |
| 732 | REBEL MEDIC (LEGO) | sat_ind_pl_azure_surgeon_bp_skin | scientist (name has 'medic') | body_c_sat_usa_pl_cdl_male_home_koi |
| 733 | JAR JAR BINKS, SENATOR (LEGO) | sat_ger_pl_purple_fancy_skin | noble (name has 'senator') | c_jup_zmb_mangler_armor_cannon_hvt |
| 734 | REBEL SCUM (LEGO) | sat_usa_pl_orange_emea_skin | soldier (name has 'rebel') | c_sat_zmb_farm_zombie_overalls_male_heavy_blue |
| 735 | CASSIAN ANDOR | sat_usa_pl_orange_proto_skin | soldier (name has 'cassian') | c_sat_zmb_zombie_male_saloon_blacksmith_1 |
| 736 | JYN ERSO | sat_usa_pl_red_beta_skin | soldier (name has 'jyn') | c_sat_zmb_scarab_zombie_fem_dress |
| 737 | POE DAMERON | sat_zaf_pl_peach_stargazer_skin | pilot (name has 'poe dameron') | c_sat_zmb_zombie_male_saloon_blacksmith_2 |
| 738 | REY | sat_jpn_pl_scarlet_samurai_skin | jedi (name has 'rey') | c_sat_zmb_zombie_fem_robed_hood |

## Skin use

- sat_chn_pl_gold_hooded_skin: 28
- sat_ind_pl_violet_assassin_skin: 28
- sat_ind_pl_violet_techcult_bc_skin: 28
- sat_ind_pl_violet_techcult_skin: 28
- sat_jpn_pl_scarlet_samurai_skin: 23
- sat_jpn_pl_scarlet_shepard_skin: 23
- sat_nzl_pl_rose_toa_skin: 23
- sat_usa_pl_amber_magic_skin: 22
- sat_usa_pl_voss_cape_bc_skin: 22
- sat_usa_pl_voss_cape_skin: 22
- sat_usa_pl_black_bot_skin: 19
- sat_usa_pl_gray_robot_bc_skin: 18
- sat_usa_pl_gray_robot_bp_skin: 18
- sat_usa_pl_amber_alpine_bc_skin: 15
- sat_usa_pl_amber_alpine_bp_skin: 14
- sat_ger_pl_blue_vein_skin: 9
- sat_usa_pl_black_subject_bp_skin: 9
- sat_ind_pl_azure_merc_skin: 9
- sat_usa_pl_maroon_redacted_skin: 9
- sat_jpn_pl_scarlet_battle_skin: 9
- sat_ind_pl_azure_rhino_skin: 8
- sat_usa_pl_black_virus_skin: 8
- sat_usa_pl_cyan_deadeye_skin: 8
- sat_ger_pl_blue_caesars_skin: 7
- sat_ger_pl_purple_fancy_skin: 7
- sat_ger_pl_purple_chemicals_bc_skin: 7
- sat_ger_pl_purple_chemicals_skin: 6
- sat_ger_pl_purple_cryo_bc_skin: 6
- sat_ger_pl_purple_cryo_skin: 6
- sat_usa_pl_white_karma_skin: 6
- sat_chn_pl_gold_blood_skin: 6
- sat_chn_pl_gold_force_skin: 6
- sat_chn_pl_gold_jungle_bc_skin: 6
- sat_chn_pl_gold_jungle_skin: 6
- sat_chn_pl_gold_milsim_skin: 6
- sat_chn_pl_gold_proto_skin: 6
- sat_ger_pl_blue_active_skin: 6
- sat_ger_pl_blue_fire_skin: 6
- sat_ger_pl_blue_proto_skin: 6
- sat_ind_pl_azure_proto_skin: 6
- sat_jpn_pl_scarlet_fold_skin: 6
- sat_usa_pl_white_legacy_bc_skin: 6
- sat_zaf_pl_peach_cryo_skin: 6
- sat_mex_pl_green_beta_skin: 6
- sat_mex_pl_green_phase_skin: 6
- sat_mex_pl_green_proto_skin: 6
- sat_nzl_pl_rose_proto_skin: 6
- sat_usa_pl_maroon_proto_skin: 6
- sat_usa_pl_maroon_shadow_bc_skin: 6
- sat_usa_pl_maroon_shadow_skin: 6
- sat_mex_pl_indigo_heist_skin: 6
- sat_usa_pl_amber_celtic_skin: 6
- sat_usa_pl_cyan_augment_skin: 6
- sat_usa_pl_cyan_proto_skin: 6
- sat_usa_pl_cyan_trained_skin: 6
- sat_usa_pl_gray_proto_skin: 6
- sat_usa_pl_gray_slugger_skin: 6
- sat_usa_pl_orange_countermeasure_bc_skin: 6
- sat_mex_pl_indigo_pirate_skin: 6
- sat_rus_pl_magenta_handler_bc_skin: 6
- sat_usa_pl_orange_countermeasure_skin: 6
- sat_usa_pl_orange_emea_skin: 6
- sat_usa_pl_orange_proto_skin: 6
- sat_usa_pl_red_beta_skin: 6
- sat_rus_pl_magenta_wasteland_skin: 5
- sat_usa_pl_director_base_bc_skin: 5
- sat_usa_pl_director_base_skin: 5
- sat_usa_pl_director_vector_bc_skin: 5
- sat_usa_pl_director_vector_skin: 5
- sat_usa_pl_red_proto_skin: 5
- sat_usa_pl_red_urban_bc_skin: 5
- sat_zaf_pl_peach_proto_skin: 5
- sat_usa_pl_overlord_base_alt_skin: 5
- sat_usa_pl_raven_altitude_bc_skin: 4
- sat_usa_pl_raven_altitude_skin: 4
- sat_usa_pl_raven_base_bc_skin: 4
- sat_usa_pl_raven_base_skin: 4
- sat_zaf_pl_peach_stargazer_skin: 4
- sat_zaf_pl_peach_xo_bc_skin: 4
- sat_usa_pl_voss_base_bc_skin: 4
- sat_usa_pl_voss_base_skin: 4
- sat_zaf_pl_peach_mud_skin: 4
- sat_ind_pl_azure_surgeon_bc_skin: 2
- sat_ind_pl_azure_surgeon_bp_skin: 2
- sat_usa_pl_maroon_medic_bp_skin: 1
