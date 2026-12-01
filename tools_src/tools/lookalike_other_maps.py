"""Landmarks + hand picks for Kino, Origins, Naboo, Tantive -- Blackwing Station look-alike.

Standalone data module for tools/lookalike.py (dev repo, main branch, commits
c2f86e7 + 700d62e). It does NOT edit lookalike.py: main-pc Claude merges the
tables in PALETTES_ADD / LANDMARKS_ADD / PROP_PICKS_ADD / MAP_THEMES_ADD by
hand -- see INTEGRATION.md. Do not apply anything here automatically.

What this does NOT do: it does NOT make BO7 load BO3 models, characters or
weapons in-game. Kronos v1.42 cannot load new models, materials, zones or
world textures. The look-alike only places BO7 models that Kronos can already
load as stand-ins for BO3 shapes. That still needs a supported model loader
(Kronos / Hina / official tools) and is out of scope here.

How the tables work (Giant / Harvest pattern, lookalike.py):
- LANDMARKS: (rank, kind, label, BO3 name regex, cluster join, BO7 picks,
  min parts, door flag). Matched against GrayWolf export placements
  (gw_placements). Ranks 1-3 are machine re-skins (not used here); 4 =
  teleporters / mainframe, 5 = power, 6 = doors, 7 = big structures,
  8 = signature props. First loadable pick wins (loadable_pick).
- PROP_PICKS: (BO3 name regex, BO7 models in preference order). A hand pick
  beats the best shape score in kitbash_props. Matched against source props
  (room.json exports, or GrayWolf signature props when a GrayWolf export
  exists -- landmark placements are excluded there, so a name listed in both
  tables never double-spawns).
- PALETTES: walls / pillar model lists. Every wall / pillar name here is
  already used in lookalike.py, EXCEPT me_pillar_stone_ornate_corinthian_01
  (Naboo pillar: verified in bo7_props_all.json, ruby-loadable only).
- MAP_THEMES: prop_match theme weights, set with PM.MAP_THEMES.setdefault
  next to the existing "giant" line.

Verification status -- read this before trusting a rule:
- NABOO + TANTIVE rules whose regex matches a name in VERIFIED are grounded
  in real repo data (map projects tools_src/data/maps/imp_naboo_temple.json
  and imp_tantive.json / imp_swbf_tan1.json: rooms, prop lists, named doors).
  See bo7_pick_evidence.json for the exact evidence.
- KINO + ORIGINS: NO map project, room list, GrayWolf export or prop list
  for either map exists in the public dev repo or the public release repo
  (full tree listings checked 2026-12-01). Every Kino / Origins rule is
  PROPOSED-NOT-VERIFIED: the regexes use the BO3 map codes (Kino =
  zm_theater, Origins = zm_tomb) and the maps' well-known features, and the
  BO7 picks are checked against the repo BO7 catalogs, but no rule has been
  matched against a real Kino / Origins export. They must be checked against
  the v13 test bundle / GrayWolf export on Matthew's PC before they are
  trusted in game.
- Every BO7 pick in this file exists in tools_src/data/prop_match/
  bo7_props_all.json (49 picks, all present) with the box size and the hosts
  it is loadable on recorded in bo7_pick_evidence.json. "Loadable on" is
  per the bo7_candidates_zm_sat_<host>.json sets in the repo. Naboo and
  Tantive run on zm_sat_mantis; Kino / Origins hosts are unknown (not in
  the repo), so their picks list every host they are loadable on.
- Two known loadability gaps on the maps' own host (zm_sat_mantis):
  1. Naboo pillars: neither pillar model is mantis-loadable (corinthian =
     ruby only, jup pillar = hornet only). The pillar landmark reports
     "no loadable BO7 look-alike on zm_sat_mantis" and the pillar hand pick
     falls back to auto-match. A mantis-loadable stone pillar is needed.
  2. Tantive tech-bottles shaft: uk_gas_tank_thin_cylinder is firefly /
     locust only, not mantis. Same report on mantis.
  Several Kino / Origins first picks are firefly-only (jumppads machines,
  bunker projector, moviescreen, generator / turbine models): they only
  spawn if that map runs on a host whose loadable set contains them.

Offline only. No anti-tamper bypass, no injection, no BO7 launch, no game
assets published. Run the tests with:  python3 -m unittest discover -s tests -v
"""

import json
import os
import re

# ---------------------------------------------------------------------------
# The same junk filter lookalike.py applies to hand picks (kitbash_props):
# a hand pick must be loadable on the host AND not match LOOK_JUNK.
# (Landmark picks only need to be loadable; they bypass LOOK_JUNK.)
LOOK_JUNK = re.compile(r"execution|emote|crafting|default|axis_guide|createfx|_s\d+_f\d+|"
                       r"inflatable|airport|golden|_dmg|_dest|loot|_phys|_ghost|_relic")

# Host short names used in bo7_pick_evidence.json.
HOSTS = ("firefly", "hornet", "locust", "mantis", "ruby", "scarab")

# ---------------------------------------------------------------------------
# Palettes. Wall / pillar names are all already used in lookalike.py except
# me_pillar_stone_ornate_corinthian_01 (Naboo pillar, new name, catalog-verified).
# Theme strings become PALETTES[pal]["theme"] and the THEME_BAN / MAP_THEMES key.
PALETTES_ADD = {
    # Kino Der Toten (BO3 zm_theater): 1960s Berlin theatre -- plaster /
    # stone walls, wood stage and seating. Wall lists mirror Giant's.
    "kino": {"theme": "kino", "default": "stone", "room_kind": "stone",
             "walls": {"stone": ["ee_wall_precast_concrete_02",
                                 "t10_barrier_concrete_barricade_t_rail_extended_01",
                                 "me_corrugated_metal4x8"],
                       "metal": ["wall_mounted_pipes_01", "fence_garden_metal_06",
                                 "door_metal_roller_01_closed_large_03", "me_corrugated_metal4x8"],
                       "wood": ["barrier_wooden_slats_02_woodslats_kit_128x128_damaged_01",
                                "sat_construction_wall_farm_shed_swatch_01", "me_corrugated_metal4x8"],
                       "fence": ["barrier_chain_link_fence_96_01_b", "me_corrugated_metal4x8"]},
             "pillar": ["pillar_metal_support_ship_deck_arch", "building_support_wood_beam_05"]},
    # Origins (BO3 zm_tomb): WWI northern France -- stone, timber, trench
    # works. Wall lists mirror Giant's; pillars mirror Harvest's.
    "origins": {"theme": "origins", "default": "stone", "room_kind": "stone",
                "walls": {"stone": ["ee_wall_precast_concrete_02",
                                    "t10_barrier_concrete_barricade_t_rail_extended_01",
                                    "me_corrugated_metal4x8"],
                          "metal": ["wall_mounted_pipes_01", "fence_garden_metal_06",
                                    "door_metal_roller_01_closed_large_03", "me_corrugated_metal4x8"],
                          "wood": ["barrier_wooden_slats_02_woodslats_kit_128x128_damaged_01",
                                   "sat_construction_wall_farm_shed_swatch_01", "me_corrugated_metal4x8"],
                          "fence": ["barrier_chain_link_fence_96_01_b", "me_corrugated_metal4x8"]},
                "pillar": ["building_support_wood_beam_05", "jup_pillar_stone_ornate_24x24x128"]},
    # Naboo Jedi Temple (Kyber BF3, imp_naboo_temple on zm_sat_mantis):
    # polished stone temple. Stone walls mirror Harvest's stone list; metal
    # mirrors Blackwing's (clean modern panels). Pillars are the two ornate
    # stone pillars in the BO7 catalog -- NEITHER is mantis-loadable (known gap).
    # merge 12-01 (claude-muse-b2): default kind METAL, not stone - the stone list scored 83.2 vs 96.0 before on
    # imp_naboo_temple_v2 / mantis (short concrete panels covered 38% of the 264 in walls, 2x the pieces); metal 95.9.
    "naboo": {"theme": "naboo", "default": "metal", "room_kind": "metal",
              "walls": {"stone": ["ee_wall_precast_concrete_02", "sat_zm_volcano_wall_float_02",
                                  "me_corrugated_metal4x8"],
                        "metal": ["sat_zm_platform_door_metal_02", "sat_zm_ashwood_door_metal_01",
                                  "door_metal_roller_01_closed_large_03", "vent_metal_wall_large_01",
                                  "me_corrugated_metal4x8"]},
              "pillar": ["me_pillar_stone_ornate_corinthian_01", "jup_pillar_stone_ornate_24x24x128"]},
    # Tantive IV (Battlefront II 2005 tan1, imp_tantive_lf on zm_sat_mantis):
    # starship interior -- metal panels, server consoles as pillars.
    # Wall / pillar lists mirror Blackwing's.
    "tantive": {"theme": "tantive", "default": "metal", "room_kind": "metal",
                "walls": {"metal": ["sat_zm_platform_door_metal_02", "sat_zm_ashwood_door_metal_01",
                                    "door_metal_roller_01_closed_large_03", "vent_metal_wall_large_01",
                                    "me_corrugated_metal4x8"],
                          "stone": ["ee_wall_precast_concrete_02", "me_corrugated_metal4x8"],
                          "rock": ["me_rock_cave_wall_01_dark", "me_corrugated_metal4x8"]},
                "pillar": ["electrical_server_machine_01", "electronics_code_decryption_console_server",
                           "sat_electronics_server_console_resort_01"]},
}

# Theme weights for prop_match (PM.MAP_THEMES.setdefault, next to "giant").
# Values follow the existing entries: + likes, - dislikes, None bans the theme.
MAP_THEMES_ADD = {
    # 1960s theatre: period military / modern, no farm, no Star Wars.
    "kino": {"military": 0.5, "modern": 0.4, "scifi": 0.2, "farm": -0.3, "starwars": None},
    # WWI France: military first, modern penalised, no Star Wars.
    "origins": {"military": 0.7, "modern": -0.5, "scifi": 0.2, "farm": -0.3, "starwars": None},
    # Jedi temple: Star Wars first, farm banned outright.
    "naboo": {"starwars": 1.0, "scifi": 0.6, "military": -0.5, "modern": -0.2, "farm": -1.0},
    # Rebel blockade runner: Star Wars / sci-fi, farm banned outright.
    "tantive": {"starwars": 1.0, "scifi": 0.8, "military": 0.3, "modern": 0.0, "farm": -1.0},
}

# ---------------------------------------------------------------------------
# Landmarks. Tuple: (rank, kind, label, BO3 name regex, cluster join,
#                   BO7 picks, min parts, door flag) -- as in lookalike.py.
# VERIFIED (below) records the repo evidence per rule, or "proposed" where
# no repo data exists. A rule with picks == [] is documented but has no
# BO7 stand-in (same as Giant's boxcar / crane): the coverage report shows
# it as "no BO7 model of this kind" instead of silently skipping it.
LANDMARKS_ADD = {
    # -- Kino Der Toten: ALL PROPOSED-NOT-VERIFIED (no Kino data in the repo).
    # Map code BO3 zm_theater. Layout (public map guides): lobby (spawn,
    # mainframe link pad, 115 meteorite), stage (power switch behind the
    # teleporter, curtain, turret trap), projector room above the theatre
    # (Pack-a-Punch + film projector), dressing room (mannequins, mirror),
    # foyer, alley. Teleporter links to the lobby mainframe, then carries
    # the player to the projector room for ~30 s.
    "kino": [
        (4, "mainframe", "Mainframe (teleporter link pad, lobby)", r"mainframe|teleporter_mf_",
         420, ["sat_zm_jumppads_machine_main+sat_zm_jumppads_machine_sub"], 1, False),
        (4, "teleporter", "Teleporter (stage)", r"teleporter(?!_mf_)(?!.*mainframe)",
         260, ["sat_zm_jumppads_machine_main+sat_zm_jumppads_machine_sub",
               "sat_zm_jumppads_machine_main"], 3, False),
        (5, "power", "Power switch (stage, behind teleporter)", r"switch_box|power_switch",
         120, ["t10_zm_power_switch", "sat_zm_power_switch_main"], 1, False),
        (7, "projector", "Film projector (projector room)", r"projector",
         120, ["t10_electronics_bunker_projector"], 1, False),
        (7, "screen", "Theatre screen", r"moviescreen|movie_screen|theat(?:er|re)_screen|cinema_screen",
         200, ["sat_zm_firefly_moviescreen_01", "sat_zm_firefly_moviescreen_remake"], 1, False),
        (7, "meteorite", "Element 115 meteorite (lobby)", r"meteor|element_115|115.*(rock|meteor|stone|crystal)",
         120, ["sat_zm_meteor_crystal_01", "sat_zm_meteor_lava_01"], 1, False),
        (7, "curtain", "Stage curtain", r"curtain|stage_curtain|theat(?:er|re)_curtain",
         200, [], 1, False),
        (7, "mannequin", "Dressing-room mannequin", r"mannequin|manikin",
         120, [], 1, False),
        (8, "mirror", "Dressing-room mirror", r"dressing.*mirror|mirror.*dressing|theat(?:er|re).*mirror",
         120, ["sat_zm_mirror_forgotten"], 1, False),
        (8, "doll", "Samantha doll", r"teddy|samantha.*doll|doll",
         90, [], 1, False),
    ],
    # -- Origins: ALL PROPOSED-NOT-VERIFIED (no Origins data in the repo).
    # Map code BO3 zm_tomb. Layout (public map guides): spawn, 6 generators,
    # Workshop, No Man's Land, Excavation Site / mound (Pack-a-Punch on
    # top), Church, Tank Station, 4 staff tunnels to the Crazy Place.
    # Transport: Mark IV tank loop (Church <-> Tank Station) and gramophone
    # portals. Three giant robots walk the map (Thor / Odin / Freya).
    # Dig sites are dirt / bone piles dug with a shovel.
    "origins": [
        (4, "tank", "Mark IV Tank", r"mark_?iv|tomb_tank|origins_tank",
         300, [], 1, False),
        (4, "teleporter", "Teleporter (gramophone portal)", r"teleporter|portal",
         260, ["sat_zm_jumppads_machine_main+sat_zm_jumppads_machine_sub",
               "sat_zm_jumppads_machine_main"], 1, False),
        (5, "generator", "Generator", r"generator",
         150, ["ee_electrical_turbinecp_a", "jup_machinery_reactor_pipeline_pump_03",
               "me_electric_generator_01", "sat_electronics_server_console_resort_01"], 1, False),
        (7, "robot", "Giant robot (Thor / Odin / Freya)", r"giant_robot|robot_(thor|odin|freya)|tomb_robot",
         400, [], 1, False),
        (7, "mound", "Excavation Site mound", r"excavation|mound",
         300, ["jup_terrain_dirt_pile_01", "terrain_dirt_pile_03"], 1, False),
        (7, "staffpedestal", "Elemental staff pedestal (Crazy Place)",
         r"staff.*pedestal|pedestal.*staff|elemental.*pedestal",
         120, ["sat_zm_scarab_trap_pedestal_01", "sat_zm_necrofluid_pedestal"], 1, False),
        (7, "gramophone", "Gramophone", r"gramophone|phonograph",
         120, [], 1, False),
        # The church is a whole building ([] picks: the walls stand in for
        # it). The (?!.*table) guard keeps a building table that happens to
        # sit in the church (e.g. building_table_church) from being claimed
        # by this rule instead of the workbench rule below.
        (7, "church", "Church", r"^(?!.*table).*church",
         400, [], 1, False),
        (7, "workbench", "Building table / workbench", r"workbench|build.*table|craft.*table",
         120, ["uk_garage_workbench_02", "sat_zm_wood_crafting_table",
               "ee_furniture_table_metal_industrial"], 1, False),
        # Same rank as the mound on purpose: a dig site within 300 of the
        # mound is part of it (landmarks() skips same-rank groups that close);
        # scattered dig sites still get their own dirt pile.
        (7, "digsite", "Dig site (dirt / bone pile)", r"dig|bone_pile|dirt_pile",
         60, ["terrain_dirt_pile_03", "jup_terrain_dirt_pile_01"], 1, False),
    ],
    # -- Naboo Jedi Temple: VERIFIED source names (see VERIFIED below).
    # Source is a Kyber BF3 OBJ, not a BO3 map: there is no GrayWolf export
    # for it in the repo, so these rules only fire if one exists on the PC.
    # The same three names are also PROP_PICKS (fallback path via room.json
    # source props when no GrayWolf export exists -- no double-spawn: the
    # GrayWolf path excludes landmark placements from kitbash props).
    "naboo": [
        # statuedecorative_01_mesh, r05, 56.6 x 58.4 x 149.1, 1 placement.
        # Only statues in the BO7 catalog are the lion-dog pair (plus a
        # flamingo and small statuettes): thematically wrong for a Jedi
        # temple, but the right kind and size. Matthew to judge in game.
        (7, "statue", "Decorative statue", r"statuedecorative|statue",
         120, ["sat_zm_lion_dog_statue_02", "sat_zm_lion_dog_statue_01"], 1, False),
        # o_nab_pillar_03_mesh, r05, 25.2 x 25.4 x 75.7, 1 placement.
        # KNOWN GAP: neither pillar is mantis-loadable (corinthian = ruby
        # only, jup = hornet only) -- on mantis this reports "no loadable
        # BO7 look-alike" until a mantis-loadable stone pillar exists.
        (7, "pillar", "Temple pillar", r"o_nab_pillar|pillar",
         120, ["me_pillar_stone_ornate_corinthian_01", "jup_pillar_stone_ornate_24x24x128"], 1, False),
        # deskthrone_01_mesh, r06, 152.1 x 99.2 x 14.7, 1 placement.
        (7, "thronedesk", "Throne desk", r"deskthrone|throne.*desk|desk.*throne",
         120, ["sat_furniture_meeting_room_table_01"], 1, False),
    ],
    # -- Tantive IV: VERIFIED source names (see VERIFIED below).
    # Same GrayWolf caveat as Naboo: source is the SWBF tan1 OBJ. The
    # mainframe / console / shaft names are also PROP_PICKS (fallback path).
    "tantive": [
        # mainframe01 + mainframe02, r20, ~68 x 78 x 111.7 each, 2 placements
        # ~120 apart -- join 260 clusters them into one computer core.
        # Current auto-match gave a lion-dog statue (0.5003) for mainframe02:
        # wrong kind, replaced here by server consoles.
        (7, "mainframe", "Ship mainframe (computer core)", r"mainframe",
         260, ["sat_electronics_server_console_resort_01", "jup_electronics_server_console_resort_01",
               "electrical_server_machine_01", "electronics_code_decryption_console_server"], 1, False),
        # tan4_prop_Console, 9 placements in r02/r06/r45/r74/r76/r78,
        # 71.7 x 37.4 x 111.7. Capital C in the source name -- the regex
        # matches both cases. Current auto-match gave a satellite dish
        # (0.731): wrong kind, replaced here by consoles.
        (7, "console", "Ship console", r"[Cc]onsole",
         200, ["sat_electronics_server_console_resort_01", "jup_electronics_server_console_resort_01",
               "electronics_control_console_01"], 1, False),
        # tan4_bldg_techbottles_shaft, 6 placements in r04, 17.2 x 9.8 x 78.8
        # (tall thin shaft). KNOWN GAP: the thin-cylinder stand-in is
        # firefly / locust only, not mantis -- on mantis this reports
        # "no loadable BO7 look-alike".
        (7, "techshaft", "Tech-bottles shaft", r"techbottles|tech.*shaft",
         120, ["uk_gas_tank_thin_cylinder"], 1, False),
        # Door marker "blastdoor" (imp_tantive door_new3). Door flag stays
        # False, as in Giant's rolldoor / metaldoor rules: the door_fills
        # mechanism fills the doorway itself. Claude to confirm whether the
        # stand-in should vanish with its named door (see INTEGRATION.md).
        (6, "blastdoor", "Blast door", r"blastdoor",
         160, ["door_metal_roller_01_closed_large_03", "t10_zm_door_metal_gate_01"], 1, False),
        # Door markers tan4_prop_door1 / door4 / door5 / door_minus_darkside
        # (imp_tantive door_new1/2/4; imp_swbf_tan1 door_new3/5/11).
        (6, "shipdoor", "Ship door", r"tan4_prop_door",
         160, ["door_metal_roller_01_closed_large_03", "t10_zm_door_metal_gate_01"], 1, False),
    ],
}

# ---------------------------------------------------------------------------
# Hand picks. (BO3 name regex, BO7 models in preference order.)
# Naboo / Tantive: every regex matches a real source name in the repo.
# Kino / Origins: proposed-not-verified (no repo source names exist).
# NOTE on the Origins shovel: the BO7 catalog HAS prop_sat_golden_shovel_
# execution (the Golden Shovel), but lookalike.py's LOOK_JUNK filter
# (execution / golden) drops it from hand picks, so the usable stand-in is
# tool_rake_shovel_01. Same filter drops sat_zm_wood_crafting_table
# ("crafting") from PROP_PICKS -- it stays usable only as a landmark pick.
PROP_PICKS_ADD = {
    "kino": [
        (r"seat|chair|bench",
         ["furniture_bench_leather_tufted_01", "jup_furniture_chair_dining_round_01",
          "furniture_bench_wooden_outdoor_01"]),
        (r"crate_wood|box_wood",
         ["t10_storage_crate_wood_shipping_01_large_squ_01", "military_crate_large_stackable_02"]),
        (r"barrel",
         ["sat_storage_steel_drum_rusted_01", "decor_barrel_metal_rusty_01"]),
    ],
    "origins": [
        (r"shovel", ["tool_rake_shovel_01"]),
        (r"sandbag_stack|sandbag",
         ["t10_barrier_concrete_barricade_k_rail_01", "barrier_traffic_concrete_block_01_painted"]),
        (r"crate_wood|box_wood",
         ["t10_storage_crate_wood_shipping_01_large_squ_01", "military_crate_large_stackable_02"]),
        (r"barrel",
         ["sat_storage_steel_drum_rusted_01", "decor_barrel_metal_rusty_01"]),
        (r"wagon|cart|wheelbarrow|hand_cart",
         ["decor_wheelbarrow_01", "decor_hand_cart_01"]),
        (r"barbed|barbwire", ["decor_barbed_wire_razor_64_01"]),
    ],
    "naboo": [
        # Same three names as the landmarks (fallback path, see above).
        (r"statuedecorative|statue",
         ["sat_zm_lion_dog_statue_02", "sat_zm_lion_dog_statue_01"]),
        (r"o_nab_pillar|pillar",
         ["me_pillar_stone_ornate_corinthian_01", "jup_pillar_stone_ornate_24x24x128"]),
        (r"deskthrone|throne.*desk", ["sat_furniture_meeting_room_table_01"]),
        # box_m_03_mesh, r06, 43.4 x 19.7 x 25.2. Replaces the auto pick
        # sat_accessory_magic_box_bunny (0.7671) -- a joke model.
        (r"box_m_03",
         ["military_crate_large_stackable_02", "t10_storage_crate_wood_shipping_01_large_squ_01"]),
        # container_03_s_combined_2x2x1_mesh, r06, 25.5 x 39.3 x 50.3.
        # Steel drum first; the current auto pick (trash can) stays as fallback.
        (r"container_03",
         ["sat_storage_steel_drum_rusted_01", "trash_modern_container_round"]),
        # cratehangar_04_mesh, r06, 84.8 x 84.8 x 65.5. Wood shipping crate
        # first; the current auto pick (ammo crate) is deliberately NOT
        # listed -- an ammo crate in a Jedi temple hangar is the wrong kind.
        (r"cratehangar_04",
         ["t10_storage_crate_wood_shipping_01_large_squ_01", "military_crate_large_stackable_02"]),
    ],
    "tantive": [
        # Same names as the landmarks (fallback path, see above).
        (r"mainframe",
         ["sat_electronics_server_console_resort_01", "jup_electronics_server_console_resort_01",
          "electrical_server_machine_01", "electronics_code_decryption_console_server"]),
        (r"[Cc]onsole",
         ["sat_electronics_server_console_resort_01", "jup_electronics_server_console_resort_01",
          "electronics_control_console_01"]),
        (r"techbottles", ["uk_gas_tank_thin_cylinder"]),
        # tan4_prop_barrel_01/7/8/9/15/16/17, 31.5 x 31.5 x 57.7.
        # Metal drums first (starship hold); the current auto pick (plastic
        # barrel) stays as last fallback.
        (r"tan4_prop_barrel|prop_barrel",
         ["sat_storage_steel_drum_rusted_01", "decor_barrel_metal_rusty_01",
          "container_barrel_plastic_01_closed"]),
        # hoth_prop_crate_2/14/15/16/17/18/19, 53.5 x 60.0 x 39.5.
        (r"hoth_prop_crate|prop_crate",
         ["sat_zm_large_ammo_crate", "military_crate_large_stackable_02",
          "t10_storage_crate_wood_shipping_01_large_squ_01"]),
    ],
}

# ---------------------------------------------------------------------------
# Verification record. "verified" = the rule's BO3-side regex matches a name
# in the repo file listed; "proposed" = no repo data exists for that map.
# Evidence detail lives in bo7_pick_evidence.json.
VERIFIED = {
    "naboo": {
        "repo_file": "tools_src/data/maps/imp_naboo_temple.json",
        "title": "Naboo Jedi Temple (Kyber BF3)", "host": "zm_sat_mantis",
        "rooms": 24, "props_in_project": 6, "doors": 0, "pads": 3,
        "status": "verified",
        "rules": {
            "statue": "statuedecorative_01_mesh, r05, 1 placement",
            "pillar": "o_nab_pillar_03_mesh, r05, 1 placement",
            "thronedesk": "deskthrone_01_mesh, r06, 1 placement",
            "box_m_03": "box_m_03_mesh, r06, 1 placement",
            "container_03": "container_03_s_combined_2x2x1_mesh, r06, 1 placement",
            "cratehangar_04": "cratehangar_04_mesh, r06, 1 placement",
        },
    },
    "tantive": {
        "repo_file": "tools_src/data/maps/imp_tantive.json (+ imp_swbf_tan1.json, same tan1 source)",
        "title": "Tantive IV (Battlefront II 2005)", "host": "zm_sat_mantis",
        "rooms": 107, "props_in_project": 15, "doors": 18, "pads": 6,
        "status": "verified",
        "rules": {
            "mainframe": "mainframe01 + mainframe02, r20, 2 placements",
            "console": "tan4_prop_Console, 9 placements (imp_swbf_tan1.json)",
            "techshaft": "tan4_bldg_techbottles_shaft, r04, 6 placements (imp_swbf_tan1.json)",
            "blastdoor": 'door marker "blastdoor" (door_new3)',
            "shipdoor": 'door markers tan4_prop_door1 / door5 / door_minus_darkside',
            "tan4_prop_barrel": "tan4_prop_barrel_7/8/9/15/16/17, 6 placements (+ barrel_01 x17 in tan1)",
            "hoth_prop_crate": "hoth_prop_crate_2/14/15/16/17/18/19, 7 placements (+ crate_2 x13 in tan1)",
        },
    },
    "kino": {
        "repo_file": None,
        "title": "Kino Der Toten (BO3 zm_theater)",
        "host": "unknown (v13 test bundle is not in the public repos)",
        "rooms": None, "props_in_project": 0, "doors": None, "pads": None,
        "status": "proposed-not-verified",
        "rules": {kind: "proposed-not-verified: no Kino data in the public repos"
                  for (_, kind, _, _, _, _, _, _) in LANDMARKS_ADD["kino"]},
    },
    "origins": {
        "repo_file": None,
        "title": "Origins (BO3 zm_tomb)",
        "host": "unknown (v13 test bundle is not in the public repos)",
        "rooms": None, "props_in_project": 0, "doors": None, "pads": None,
        "status": "proposed-not-verified",
        "rules": {kind: "proposed-not-verified: no Origins data in the public repos"
                  for (_, kind, _, _, _, _, _, _) in LANDMARKS_ADD["origins"]},
    },
}

# Before / after counts, measured from lookalike.py at commits c2f86e7 + 700d62e.
# Before: LANDMARKS has 1 palette (giant, 20 rules); PROP_PICKS has 2 palettes
# (giant 6, harvest 15). After: +4 palettes, +28 landmark rules, +20 hand picks.
BEFORE = {"landmark_palettes": 1, "landmark_rules": 20,
          "pick_palettes": 2, "pick_rules": 21}
AFTER = {"landmark_palettes": BEFORE["landmark_palettes"] + len(LANDMARKS_ADD),
         "landmark_rules": BEFORE["landmark_rules"] + sum(len(v) for v in LANDMARKS_ADD.values()),
         "pick_palettes": BEFORE["pick_palettes"] + len(PROP_PICKS_ADD),
         "pick_rules": BEFORE["pick_rules"] + sum(len(v) for v in PROP_PICKS_ADD.values())}


# ---------------------------------------------------------------------------
# Helpers (mirror lookalike.py semantics; used by the tests + coverage report).
def loadable_pick(picks, ok):
    """First pick whose every model is in the host loadable set (lookalike.py)."""
    for p in picks:
        if all(n in ok for n in p.split("+")):
            return p.split("+")
    return None


def effective_landmark_pick(rule, loadable):
    """(rank, kind, label, rx, join, picks, minp, door) -> first loadable pick or None."""
    return loadable_pick(rule[5], loadable)


def effective_prop_pick(rule, loadable):
    """(rx, names) -> first pick that survives the LOOK_JUNK hand-pick filter, or None."""
    names = [n for n in rule[1] if n in loadable and not LOOK_JUNK.search(n)]
    return names[0] if names else None


def load_evidence():
    # merged 12-01 (claude-muse-b2): evidence lives in data\lookalike_other_maps_evidence.json
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data",
                     "lookalike_other_maps_evidence.json")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def coverage_report():
    """Per-map coverage: rules present, verified vs proposed, effective first
    pick on each map's own host (mantis for Naboo / Tantive; all hosts shown
    for Kino / Origins, whose host is unknown). Returns the text."""
    ev = load_evidence()
    picks = ev["bo7_picks"]
    lines = []
    lines.append("LANDMARKS + HAND PICKS COVERAGE -- Kino / Origins / Naboo / Tantive")
    lines.append("before: %d landmark palettes / %d rules; %d pick palettes / %d rules"
                 % (BEFORE["landmark_palettes"], BEFORE["landmark_rules"],
                    BEFORE["pick_palettes"], BEFORE["pick_rules"]))
    lines.append("after:  %d landmark palettes / %d rules; %d pick palettes / %d rules"
                 % (AFTER["landmark_palettes"], AFTER["landmark_rules"],
                    AFTER["pick_palettes"], AFTER["pick_rules"]))
    for pal in ("kino", "origins", "naboo", "tantive"):
        v = VERIFIED[pal]
        lm = LANDMARKS_ADD[pal]
        pp = PROP_PICKS_ADD[pal]
        lines.append("")
        lines.append("%s -- %s [%s]" % (pal.upper(), v["title"], v["status"]))
        lines.append("  repo: %s | host: %s | rooms: %s | project props: %s"
                     % (v["repo_file"] or "NONE IN PUBLIC REPOS", v["host"],
                        v["rooms"], v["props_in_project"]))
        lines.append("  landmarks: %d rules (%d with a BO7 pick, %d documented with no model)"
                     % (len(lm), sum(1 for r in lm if r[5]), sum(1 for r in lm if not r[5])))
        host = v["host"].replace("zm_sat_", "") if v["host"].startswith("zm_sat_") else None
        for r in lm:
            rank, kind, label, rx, join, rule_picks, minp, door = r
            if host:
                loadable = {n for n, d in picks.items() if host in d["loadable_on"]}
                eff = effective_landmark_pick(r, loadable)
                first = "+".join(eff) if eff else ("NONE (no pick loadable on %s)" % host
                                                   if rule_picks else "NONE (no BO7 model of this kind)")
            else:
                # Host unknown: show the first loadable pick per host.
                first = "; ".join(
                    "%s: %s" % (h, "+".join(loadable_pick(rule_picks,
                                                          {m for m, d in picks.items()
                                                           if h in d["loadable_on"]}) or ["-"]))
                    for h in HOSTS) if rule_picks else "NONE (no BO7 model of this kind)"
            lines.append("    [%d %-12s] %-42s -> %s   (%s)"
                         % (rank, kind, label, first, v["rules"].get(kind, v["status"])))
        lines.append("  hand picks: %d rules" % len(pp))
        for rx, names in pp:
            if host:
                loadable = {n for n, d in picks.items() if host in d["loadable_on"]}
                eff = effective_prop_pick((rx, names), loadable)
                first = eff or "NONE loadable on %s (falls back to auto-match)" % host
            else:
                first = "; ".join("%s: %s" % (h, effective_prop_pick(
                    (rx, names), {m for m, d in picks.items() if h in d["loadable_on"]}) or "-")
                    for h in HOSTS)
            lines.append("    %-38s -> %s" % (rx, first))
    return "\n".join(lines)


if __name__ == "__main__":
    print(coverage_report())
