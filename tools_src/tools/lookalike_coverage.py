"""lookalike_coverage.py - Mustafar + Blackwing look-alike coverage (upgrade, 2026-12-01).

The most important tool-level gap found by the full read of the big files:
``lookalike.py`` LANDMARKS only has a "giant" key and PROP_PICKS only has
"giant" and "harvest", so Mustafar and Blackwing -- the two biggest maps --
get NO tier-2 landmarks and NO hand picks. Their in-game look (the only
look Kronos v1.42 can load: BO7 stock props kitbashed to resemble BO3) is
generic. This module adds both, plus theme bans for both maps, plus crash
hardening for the paths it touches.

OFFLINE ONLY. It does NOT load anything into BO7, does not touch BO7,
Kronos, game memory, fastfiles or anti-tamper. It is not an injector,
loader, patcher or bypass of any kind. Nothing here makes BO7 load a BO3
model -- that still waits for a supported loader (Kronos / Hina /
official tools).

HOW EVERY PICK WAS GROUNDED (2026-12-01, public dev repo, main):
- BO3 model names + placement counts: tools_src/data/prop_match/
  bo3_catalog_mustafar.json (44 models) and bo3_catalog_blackwing.json
  (141 models). Landmark regexes were checked against those names.
- BO7 model existence: tools_src/data/prop_match/bo7_props_all.json
  (every pick below is in it -- checked 2026-12-01).
- BO7 loadability: tools_src/data/prop_match/bo7_candidates_<host>.json
  for all six hosts. A pick is "verified" only if it is in the
  candidates of at least one host the map actually uses:
  Mustafar projects use zm_sat_mantis + zm_sat_firefly
  (imp_mustafar_m_lf.json / imp_mustafar_lf.json "bo7map"); Blackwing
  uses zm_sat_firefly + zm_sat_hornet (imp_blackwing_lf.json /
  imp_blackwing.json "bo7map"). VERIFIED_HOSTS below is that check,
  frozen on 2026-12-01. A pick that is only loadable on ONE host is
  listed with that host, and every pick list ends with an all-host
  fallback where one exists.
- Fitted picks already in the repo were reused where they score well:
  mustafar_on_zm_sat_hornet.json and blackwing_on_zm_sat_ruby.json
  (prop_match --match output), and LOOK_HAND in prop_match.py.
- "proposed" means: the BO7 model exists and loads on a host, but the
  BO3 -> BO7 resemblance is a judgement call (no in-game screenshot
  yet) -- Matthew / main-pc Claude must verify it in game. Nothing
  labelled "proposed" is presented as verified. Picks with an empty
  list ([]) follow the Giant boxcar/crane pattern: the landmark is
  recorded in coverage, but no BO7 stand-in exists, so the walls
  stand in for it.

TABLE SHAPE (same as lookalike.py, so Claude can merge by update):
LANDMARKS_ADD[palette] = list of
  (rank, kind, label, bo3_name_regex, join_distance, bo7_picks,
   min_parts, is_door)
  rank 4 = teleporters/mainframe, 5 = power, 6 = doors, 7 = big
  structures, 8 = signature props (same RANK_NAMES as lookalike.py).
PROP_PICKS_ADD[palette] = list of (bo3_name_regex, [bo7 models...])
  -- first loadable wins (lookalike.loadable_pick).
THEME_BAN_ADD[theme] = compiled regex on BO7 model names.
THEME_LIKE[theme] = compiled regex: a candidate counts as "like" the
  theme; the ban is only applied when a like candidate survives it
  (same guard as FARM_LIKE for harvest -- a ban must never leave a
  map with nothing to match against).
MAP_THEMES_ADD: the "giant" entry prop_match.MAP_THEMES is missing
  (lookalike.py only setdefault()s it at import, so
  `prop_match.py match --map giant --theme giant` applies NO theme
  bans at all). Mustafar and Blackwing already have entries in
  prop_match.MAP_THEMES; ensure_theme_maps() adds giant and leaves
  the others alone.

CRASH HARDENING (each returns/raises a NAMED error, never a raw
traceback, never a silent empty result):
- check_wall_kinds(): plan()/seg_walls() did sorted(usable)[0] --
  IndexError when NO wall model loads on the host. Now
  LookalikeDataError naming the palette and host.
- checked_door_opens(): door_fills() did d["opens"][0] unguarded --
  IndexError when a door has no opens list. Now returns the room or a
  named reason, and door_fills records it as a coverage row.
- handoff_door_boxes_checked(): handoff_door_boxes() silently
  returned {} when entities.json was absent or unreadable, so door
  fills quietly fell back to project slabs. Now returns
  (boxes, status, detail) with status ok / missing / unreadable.
- check_giant_exports() / check_bo3_catalog(): look_giant_usage()
  opened the Giant GLB / .map_ents unguarded, and cmd_lookalike()
  opened bo3_catalog_<map>.json unguarded -- FileNotFoundError with
  a raw traceback. Now a named list of problems first.

USAGE (standalone, stdlib only):
  python3 lookalike_coverage.py report [--json]
  python3 lookalike_coverage.py check  [--json]
  from lookalike_coverage import LANDMARKS_ADD, PROP_PICKS_ADD, ...
  merged_landmarks(lookalike.LANDMARKS)  # etc. -- see INTEGRATION.md
"""
import argparse
import json
import os
import re
import sys

VERSION = "1"


class LookalikeDataError(Exception):
    """A named, user-facing error: missing data, no loadable model, or a
    malformed door/project -- never a raw traceback from these paths."""


# ---------------------------------------------------------------------------
# Verified BO7 loadability, frozen 2026-12-01 from the public dev repo:
# tools_src/data/prop_match/bo7_candidates_<host>.json (all six hosts)
# + bo7_props_all.json (existence). Only models used by the new tables
# below are listed. "all" = all six hosts.
# ---------------------------------------------------------------------------
VERIFIED_HOSTS = {
    # Mustafar landmarks
    "jup_military_uav_tower_short_01": ["all"],
    "sat_zm_clock_tower_broken": ["zm_sat_firefly"],
    "sat_zm_meteor_lava_01": ["all"],
    "sat_zm_meteor_lava_02": ["zm_sat_hornet", "zm_sat_mantis", "zm_sat_ruby"],
    "t10_ava_machinery_elevator_dbl_01_int_set": ["all"],
    "sat_zm_shipping_container": ["zm_sat_firefly"],
    "door_metal_roller_01_closed_large_03": ["all"],
    "sat_electronics_server_console_resort_01": ["all"],
    "sat_electronics_server_console_resort_03": ["all"],
    "electronics_control_console_01": ["zm_sat_firefly"],
    "pillar_metal_support_ship_deck_arch": ["zm_sat_firefly"],
    "floor_grate_catwalk_metal_02": ["zm_sat_firefly", "zm_sat_scarab"],
    "sat_furniture_meeting_room_table_01": ["all"],
    # Blackwing landmarks
    "ee_electrical_turbinecp_a": ["zm_sat_firefly"],
    "jup_machinery_reactor_pipeline_pump_03": ["zm_sat_firefly"],
    "me_electric_generator_01": ["zm_sat_firefly"],
    "t10_storage_service_tank_01_sml": ["all"],
    "sat_zm_perfusion_machine_container": ["zm_sat_ruby"],
    "t10_zm_sdg_machine_canister": ["all"],
    "decor_gas_storage_tank_01": ["zm_sat_firefly", "zm_sat_locust"],
    "sat_zm_vials_flask_super_aether_shroud": ["zm_sat_firefly", "zm_sat_hornet", "zm_sat_mantis", "zm_sat_ruby"],
    "sat_storage_crate_commercial_tech_03": ["all"],
    "un_electronics_atm_machine": ["zm_sat_firefly"],
    "military_purchase_kiosk_01": ["all"],
    "sat_zm_large_ammo_crate": ["all"],
    "sat_zm_power_switch_main_small": ["zm_sat_firefly"],
    "t10_zm_power_switch": ["all"],
    "sat_us_street_light_01": ["zm_sat_firefly"],
    "construction_hatch_metal_80x80": ["zm_sat_firefly"],
    "me_corrugated_metal4x8": ["all"],
    # Mustafar / Blackwing hand picks (also in VERIFIED_HOSTS via landmarks)
    "t10_zm_crate_chest_world_01_lrg_gold": ["all"],
    "sat_electronics_bubble_cyclinder": ["zm_sat_hornet"],
    "decor_int_rustic_wood_beam_broken_01": ["zm_sat_hornet"],
    "military_crate_large_stackable_02": ["all"],
    "t10_storage_crate_wood_shipping_01_large_squ_01": ["all"],
    "jup_furniture_chair_dining_round_01": ["all"],
    "decor_barrel_wood_01": ["zm_sat_firefly", "zm_sat_hornet"],
    "decor_barrel_metal_rusty_01": ["all"],
    "as_decor_vase_02": ["zm_sat_hornet", "zm_sat_ruby"],
    "t10_zm_dna_freezer": ["zm_sat_ruby"],
    "west_ammo_crate_model": [],  # BO3 model name, NOT a BO7 model -- never a pick (see notes)
}

# Hosts each map's import projects actually use (from imp_*_lf.json
# "bo7map" in the public repo, 2026-12-01).
MAP_HOSTS = {
    "mustafar": ["zm_sat_mantis", "zm_sat_firefly"],
    "blackwing": ["zm_sat_firefly", "zm_sat_hornet"],
}

ALL_HOSTS = ["zm_sat_firefly", "zm_sat_hornet", "zm_sat_locust",
             "zm_sat_mantis", "zm_sat_ruby", "zm_sat_scarab"]


def hosts_of(model):
    """Candidate hosts for a BO7 model, expanded ("all" -> all six)."""
    hs = VERIFIED_HOSTS.get(model)
    if hs is None:
        return []
    if hs == ["all"]:
        return list(ALL_HOSTS)
    return list(hs)


def loadable_on_map(model, palette):
    """True if the model is a candidate on at least one host this map uses."""
    return bool(set(hosts_of(model)) & set(MAP_HOSTS.get(palette, [])))


# ---------------------------------------------------------------------------
# LANDMARKS_ADD -- same tuple shape as lookalike.LANDMARKS.
# Status per (palette, kind): "verified" = every pick in the list is in
# bo7_props_all.json AND loads on a host the map uses (checked above);
# "proposed" = the pick loads somewhere, but the BO3->BO7 resemblance
# is a judgement call, no in-game screenshot yet; "none" = picks [] --
# no BO7 stand-in exists, the walls stand in (Giant boxcar pattern).
# ---------------------------------------------------------------------------
LANDMARKS_ADD = {
    "mustafar": [
        # The antenna tower is Mustafar's tallest structure (zm_mus_bldg_antenna
        # 6 placements + antenna walkways 4+4, one cluster at join 420).
        (7, "antenna", "Mustafar antenna tower", r"zm_mus_bldg_antenna", 420,
         ["jup_military_uav_tower_short_01", "sat_zm_clock_tower_broken"], 1, False),
        # Lava: no BO7 lava pool exists, but sat_zm_meteor_lava_01 IS a lava
        # rock, loadable on all six hosts (bo7_props_all size ~99x57x62).
        (7, "lava", "Lava pool / lava structure", r"zm_mus_bldg_lava", 300,
         ["sat_zm_meteor_lava_01", "sat_zm_meteor_lava_02"], 1, False),
        # The collection facility: the biggest Mustafar building after the
        # world shells (bottom/roof/top/miniwalkway/ramp/struts).
        (7, "collection", "Collection facility", r"zm_mus_bldg_collection", 420,
         ["t10_ava_machinery_elevator_dbl_01_int_set", "sat_zm_shipping_container"], 1, False),
        # Hangar hall: a big door reads as the hangar mouth.
        (7, "hangar", "Hangar", r"zm_mus_bldg_hanger", 300,
         ["door_metal_roller_01_closed_large_03"], 1, False),
        # Control rooms (control / control02 / control_middle).
        (7, "control", "Control room", r"zm_mus_bldg_control", 260,
         ["sat_electronics_server_console_resort_01", "electronics_control_console_01"], 1, False),
        # Walkways / miniwalkways: the gantry that joins the antenna.
        (7, "walkway", "Walkway / gantry", r"zm_mus_bldg_(walkway|miniwalkway)", 260,
         ["pillar_metal_support_ship_deck_arch", "floor_grate_catwalk_metal_02"], 1, False),
        # World shells are building shells (up to 19,000 in across): no
        # stand-in, the walls stand in -- same as Giant boxcar/crane.
        (7, "world", "World shell", r"zm_mus_bldg_world", 600, [], 1, False),
        # Holotable: 2 placements, 237x118x51 -- already a LOOK_HAND med pick.
        (8, "holotable", "Holotable", r"zm_mus_prop_holotable", 120,
         ["sat_furniture_meeting_room_table_01"], 1, False),
        # Mustafar console prop.
        (8, "console", "Mustafar console", r"zm_mus_prop_console", 120,
         ["sat_electronics_server_console_resort_01", "sat_electronics_server_console_resort_03"], 1, False),
    ],
    "blackwing": [
        # The Star Destroyer control-panel wall: 24 placements, the most
        # repeated Blackwing signature after the kiosk and the console.
        (7, "controlwall", "Star Destroyer control-panel wall", r"controlpanelwall", 300,
         ["sat_electronics_server_console_resort_01", "electronics_control_console_01"], 1, False),
        # Little reactor: already a LOOK_HAND med pick (aether generator
        # is mod-spawned, not in the catalogs, so the turbine/pump/
        # generator list below is the loadable replacement).
        (7, "reactor", "Little reactor", r"custom_littlereactor_sw", 160,
         ["ee_electrical_turbinecp_a", "jup_machinery_reactor_pipeline_pump_03",
          "me_electric_generator_01", "t10_storage_service_tank_01_sml"], 1, False),
        # Tatooine machines (generator / _m / _l): 24 + 21 + 15 placements.
        (7, "machine", "Tatooine machine", r"swbf2_tat_machine(generator|_m|_l)", 220,
         ["sat_zm_perfusion_machine_container", "ee_electrical_turbinecp_a",
          "t10_zm_sdg_machine_canister"], 1, False),
        # Water tank: 12 placements, 100 tall -- a tall tank reads as it.
        (7, "watertank", "Water tank", r"swbf2_tat_watertank", 140,
         ["decor_gas_storage_tank_01", "t10_storage_service_tank_01_sml"], 1, False),
        # Tech-bottles tower: 15 placements, 134 tall, glass.
        (7, "techbottles", "Tech-bottles tower", r"zm_tsp_tan4_bldg_techbottles", 140,
         ["sat_zm_vials_flask_super_aether_shroud", "t10_zm_sdg_machine_canister"], 1, False),
        # Sci-fi containers / cargo: 18 + 33 placements.
        (7, "container", "Sci-fi container", r"custom_container_0[2345]_sw|custom_cargo_sw", 260,
         ["sat_storage_crate_commercial_tech_03"], 1, False),
        # Interactive kiosk: 94 placements -- the single most-placed
        # Blackwing model. ATM-style kiosk first, ammo crate as the
        # all-host fallback (a kiosk is a box with a screen; the crate
        # is only the fallback, never the first choice).
        (8, "kiosk", "Interactive kiosk", r"p7_cai_sign_inteactive_kiosk", 200,
         ["un_electronics_atm_machine", "military_purchase_kiosk_01", "sat_zm_large_ammo_crate"], 1, False),
        # GONK droid: 14 placements -- a boxy power unit reads as it.
        (8, "gonk", "GONK droid", r"custom_gonk_sw", 90,
         ["sat_zm_power_switch_main_small", "t10_zm_power_switch"], 1, False),
        # Torch / brazier: 17 placements -- a tall street light reads as it.
        (8, "torch", "Torch / brazier", r"swbf2_tat_torch", 90,
         ["sat_us_street_light_01", "t10_zm_power_switch"], 1, False),
        # Command post: 32 placements, flat (47x47x16) -- a metal hatch.
        (8, "commandpost", "Command post", r"custom_commandpost_sw", 120,
         ["construction_hatch_metal_80x80", "me_corrugated_metal4x8"], 1, False),
    ],
}

LANDMARK_STATUS = {
    ("mustafar", "antenna"): ("verified", "UAV tower loads on all 6 hosts; clock tower firefly only."),
    ("mustafar", "lava"): ("verified", "sat_zm_meteor_lava_01 is a real lava rock, all 6 hosts; resemblance is the rock, not a pool -- verify in game."),
    ("mustafar", "collection"): ("proposed", "Elevator machinery reads as the facility; no in-game screenshot yet."),
    ("mustafar", "hangar"): ("verified", "Roller door loads on all 6 hosts; it is the hangar mouth, not the hall."),
    ("mustafar", "control"): ("verified", "Server console loads on all 6 hosts."),
    ("mustafar", "walkway"): ("proposed", "Deck arch + catwalk grate read as a gantry; verify in game."),
    ("mustafar", "world"): ("none", "No BO7 stand-in: building shell, the walls stand in (Giant boxcar pattern)."),
    ("mustafar", "holotable"): ("verified", "Meeting table, all 6 hosts; already a LOOK_HAND med pick."),
    ("mustafar", "console"): ("verified", "Server console, all 6 hosts."),
    ("blackwing", "controlwall"): ("proposed", "Server console reads as a control panel; the BO3 piece is a wall, the BO7 piece is a console -- verify in game."),
    ("blackwing", "reactor"): ("proposed", "Turbine/pump/generator are firefly-only; tank is the all-host fallback. LOOK_HAND's aether generator is mod-spawned, not in the catalogs."),
    ("blackwing", "machine"): ("proposed", "Perfusion container is ruby-only; canister is the all-host fallback. Verify in game."),
    ("blackwing", "watertank"): ("proposed", "Gas tank reads as a water tank; verify in game."),
    ("blackwing", "techbottles"): ("proposed", "Vials flask is tiny (5 in) vs the 134-in tower -- it reads as bottles, not a tower; verify in game."),
    ("blackwing", "container"): ("verified", "Tech crate, all 6 hosts; already a LOOK_HAND med pick."),
    ("blackwing", "kiosk"): ("proposed", "ATM kiosk is firefly-only; purchase kiosk loads on all 6 hosts. Verify which reads better in game."),
    ("blackwing", "gonk"): ("proposed", "Boxy power unit reads as a GONK; verify in game."),
    ("blackwing", "torch"): ("proposed", "Street light reads as a torch; verify in game."),
    ("blackwing", "commandpost"): ("proposed", "Metal hatch reads as a flat command post; verify in game."),
}

# ---------------------------------------------------------------------------
# PROP_PICKS_ADD -- same shape as lookalike.PROP_PICKS: (bo3 regex, [bo7...]).
# Grounded in the fitted picks of mustafar_on_zm_sat_hornet.json and
# blackwing_on_zm_sat_ruby.json (prop_match --match output) and in
# LOOK_HAND. "proposed" = fitted score was low / the pick is a judgement
# call; "verified" = fitted score >= 0.74 or an existing LOOK_HAND pick.
# ---------------------------------------------------------------------------
PROP_PICKS_ADD = {
    "mustafar": [
        (r"zm_mus_prop_crate", ["t10_zm_crate_chest_world_01_lrg_gold", "sat_storage_crate_commercial_tech_03"]),
        (r"p7_crate_plastic_tech_0[12]", ["sat_zm_large_ammo_crate", "sat_storage_crate_commercial_tech_03"]),
        (r"custom_console4_sw|zm_mus_prop_console", ["sat_electronics_server_console_resort_01", "sat_electronics_server_console_resort_03"]),
        (r"p7_computer_mobile_military_open|p7_zm_der_handheld_radio", ["sat_electronics_server_console_resort_03", "sat_electronics_server_console_resort_01"]),
        (r"zm_mus_prop_holotable", ["sat_furniture_meeting_room_table_01"]),
        (r"p7_cai_sign_inteactive_kiosk", ["military_purchase_kiosk_01", "un_electronics_atm_machine"]),
        (r"zm_mus_prop_beam", ["decor_int_rustic_wood_beam_broken_01", "me_corrugated_metal4x8"]),
    ],
    "blackwing": [
        (r"custom_crate_sw|swbf2_tat_cratemetal|zm_dsp_dea1_prop_crate", ["military_crate_large_stackable_02", "t10_storage_crate_wood_shipping_01_large_squ_01"]),
        (r"custom_cargo_sw|custom_container_0[2345]_sw", ["sat_storage_crate_commercial_tech_03"]),
        (r"custom_console4_sw|zm_tsp_tan4_prop_console", ["sat_electronics_server_console_resort_01", "sat_electronics_server_console_resort_03"]),
        (r"swbf2_tat_machine(generator|_m|_l)", ["sat_zm_perfusion_machine_container", "t10_zm_sdg_machine_canister"]),
        (r"custom_chair_sw|swbf2_tat_chair", ["jup_furniture_chair_dining_round_01"]),
        (r"zm_tsp_tan4_prop_barrel_01", ["decor_barrel_wood_01", "decor_barrel_metal_rusty_01"]),
        (r"west_ammo_crate_model|p7_crate_plastic_tech_0[12]", ["sat_zm_large_ammo_crate", "sat_storage_crate_commercial_tech_03"]),
        (r"swbf2_tat_vase", ["as_decor_vase_02"]),
        (r"custom_gonk_sw", ["t10_zm_dna_freezer", "sat_zm_power_switch_main_small"]),
        (r"swbf2_tat_torch", ["sat_us_street_light_01", "t10_zm_power_switch"]),
        (r"swbf2_tat_watertank", ["decor_gas_storage_tank_01", "t10_storage_service_tank_01_sml"]),
        (r"custom_commandpost_sw", ["construction_hatch_metal_80x80", "me_corrugated_metal4x8"]),
    ],
}

PICK_STATUS = {
    ("mustafar", r"zm_mus_prop_crate"): ("verified", "Fitted 0.79 in mustafar_on_zm_sat_hornet.json."),
    ("mustafar", r"p7_crate_plastic_tech_0[12]"): ("verified", "Fitted 0.82 in mustafar_on_zm_sat_hornet.json."),
    ("mustafar", r"custom_console4_sw|zm_mus_prop_console"): ("verified", "Fitted 0.84 (console4) in mustafar_on_zm_sat_hornet.json."),
    ("mustafar", r"p7_computer_mobile_military_open|p7_zm_der_handheld_radio"): ("verified", "Fitted 0.79 in mustafar_on_zm_sat_hornet.json."),
    ("mustafar", r"zm_mus_prop_holotable"): ("proposed", "Fitted pick was a punji barrier (0.70) -- wrong kind of object; meeting table is a judgement call."),
    ("mustafar", r"p7_cai_sign_inteactive_kiosk"): ("proposed", "Fitted 0.55 to a purchase kiosk; verify in game."),
    ("mustafar", r"zm_mus_prop_beam"): ("proposed", "Fitted 0.71 to a broken wood beam; verify in game."),
    ("blackwing", r"custom_crate_sw|swbf2_tat_cratemetal|zm_dsp_dea1_prop_crate"): ("verified", "Fitted 0.85 (custom_crate_sw) in blackwing_on_zm_sat_ruby.json."),
    ("blackwing", r"custom_cargo_sw|custom_container_0[2345]_sw"): ("verified", "Already a LOOK_HAND med pick (tech crate)."),
    ("blackwing", r"custom_console4_sw|zm_tsp_tan4_prop_console"): ("verified", "Fitted 0.85-0.86 in blackwing_on_zm_sat_ruby.json."),
    ("blackwing", r"swbf2_tat_machine(generator|_m|_l)"): ("verified", "Fitted 0.85 (machine_m) in blackwing_on_zm_sat_ruby.json."),
    ("blackwing", r"custom_chair_sw|swbf2_tat_chair"): ("verified", "Fitted 0.82 (custom_chair_sw) in blackwing_on_zm_sat_ruby.json."),
    ("blackwing", r"zm_tsp_tan4_prop_barrel_01"): ("proposed", "Wooden barrel is a judgement call for a Tantive barrel; verify in game."),
    ("blackwing", r"west_ammo_crate_model|p7_crate_plastic_tech_0[12]"): ("verified", "Fitted 0.82 in blackwing_on_zm_sat_ruby.json."),
    ("blackwing", r"swbf2_tat_vase"): ("verified", "Fitted 0.86-0.87 in blackwing_on_zm_sat_ruby.json."),
    ("blackwing", r"custom_gonk_sw"): ("proposed", "Fitted 0.84 to a DNA freezer, but it only loads on ruby -- not a Blackwing host. Power unit is the fallback; verify in game."),
    ("blackwing", r"swbf2_tat_torch"): ("proposed", "Street light reads as a torch; verify in game."),
    ("blackwing", r"swbf2_tat_watertank"): ("proposed", "Already a LOOK_HAND low pick (turbine cabinet); gas tank reads better as a tank -- verify in game."),
    ("blackwing", r"custom_commandpost_sw"): ("proposed", "Already a LOOK_HAND low pick (metal hatch); verify in game."),
}

# ---------------------------------------------------------------------------
# THEME_BAN_ADD + THEME_LIKE -- same shape as lookalike.THEME_BAN /
# FARM_LIKE. Mustafar is a lava industrial Star Wars facility and
# Blackwing is a sci-fi metal Star Wars ship: farm / domestic-modern
# props never belong there. Military is NOT banned for either (ammo
# crates are legitimate picks on both), and tech/server is NOT banned
# (both maps are full of consoles and machines). The ban is only
# applied when a theme-like candidate survives it -- see
# apply_theme_ban().
# ---------------------------------------------------------------------------
THEME_BAN_ADD = {
    # Farm + domestic-modern words. "mall" is deliberately NOT in the
    # ban: it also matches "small" (sat_zm_power_switch_main_small is
    # a GONK pick). "shopping" covers the mall case. "atm" is not in
    # the Mustafar ban either: the kiosk pick (military_purchase_kiosk_01)
    # does not contain it, and the ATM pick is firefly-only anyway.
    "mustafar": re.compile(r"farm|barn|hay|straw|pumpkin|corn|wicker|basket|"
                           r"medieval|scarecrow|lantern|candle|saloon|western|"
                           r"ranch|village|church|pew|clay|pottery|sushi|koi|"
                           r"bamboo|stone_lantern|inflatable|golden|plastic|"
                           r"office|cafe|diner|neon|motel|shopping|"
                           r"toilet|bathroom|sofa|couch|fridge|vending"),
    # Same farm/domestic ban, plus barricade/sandbag clutter (a ship
    # interior has no sandbags). Military and tech are NOT banned.
    # "mall" is not in the ban (it also matches "small" in
    # sat_zm_power_switch_main_small, a GONK pick); "shopping" covers it.
    "blackwing": re.compile(r"farm|barn|hay|straw|pumpkin|corn|wicker|basket|"
                            r"medieval|scarecrow|lantern|candle|saloon|western|"
                            r"ranch|village|church|pew|clay|pottery|sushi|koi|"
                            r"bamboo|stone_lantern|inflatable|golden|plastic|"
                            r"office|cafe|diner|neon|motel|shopping|"
                            r"toilet|bathroom|sofa|couch|fridge|vending|"
                            r"barricade|barrier|punji|sandbag"),
}

THEME_LIKE = {
    "mustafar": re.compile(r"lava|tech|server|console|electronic|computer|"
                           r"machine|turbine|generator|metal|industrial|"
                           r"crate|container|reactor|antenna|rock|cave"),
    "blackwing": re.compile(r"tech|server|console|electronic|computer|"
                            r"machine|crate|container|metal|scifi|space|"
                            r"holo|reactor|droid|starwars"),
}

# The "giant" entry prop_match.MAP_THEMES is missing (lookalike.py only
# setdefault()s it at import, so `prop_match.py match --map giant
# --theme giant` applies no theme bans at all).
MAP_THEMES_ADD = {
    "giant": {"military": 0.6, "modern": 0.3, "scifi": 0.2, "farm": -0.3, "starwars": None},
}


# ---------------------------------------------------------------------------
# Merge helpers -- Claude merges these into lookalike.py / prop_match.py
# (see INTEGRATION.md). Each takes the repo's existing table and returns
# a NEW table with the additions; the repo tables are never mutated.
# ---------------------------------------------------------------------------

def merged_landmarks(base):
    out = dict(base)
    for pal, rows in LANDMARKS_ADD.items():
        out.setdefault(pal, [])
        have = {(r[1], r[3]) for r in out[pal]}
        for r in rows:
            if (r[1], r[3]) not in have:
                out[pal].append(r)
    return out


def merged_prop_picks(base):
    out = dict(base)
    for pal, rows in PROP_PICKS_ADD.items():
        out.setdefault(pal, [])
        have = {r[0] for r in out[pal]}
        for r in rows:
            if r[0] not in have:
                out[pal].append(r)
    return out


def merged_theme_ban(base):
    out = dict(base)
    out.update(THEME_BAN_ADD)
    return out


def ensure_theme_maps(map_themes):
    """Add the missing "giant" MAP_THEMES entry (and mustafar/blackwing
    if a caller has an older table). Returns a new dict; the input is
    not mutated. This is the fix for `prop_match.py match --map giant
    --theme giant` applying no theme bans: prop_match.MAP_THEMES has
    no "giant" key, and lookalike.py only setdefault()s it at import.
    """
    out = dict(map_themes)
    for k, v in MAP_THEMES_ADD.items():
        out.setdefault(k, v)
    return out


def apply_theme_ban(theme, bo7_names, theme_ban=None, theme_like=None):
    """Apply the theme ban to a list of BO7 model names.

    Returns (kept, banned). The ban is only applied when at least one
    theme-like candidate survives it -- the same guard lookalike.py
    uses for harvest (FARM_LIKE): a ban must never leave a map with
    nothing to match against. When no like candidate survives, the
    original list is returned unchanged and banned is empty.
    """
    ban = (theme_ban or {}).get(theme) or THEME_BAN_ADD.get(theme)
    like = (theme_like or {}).get(theme) or THEME_LIKE.get(theme)
    if ban is None or like is None:
        return list(bo7_names), []
    kept = [n for n in bo7_names if not ban.search(n)]
    banned = [n for n in bo7_names if ban.search(n)]
    if not any(like.search(n) for n in kept):
        return list(bo7_names), []
    return kept, banned


# ---------------------------------------------------------------------------
# Crash hardening -- named errors, never raw tracebacks, never silent empties.
# ---------------------------------------------------------------------------

def check_wall_kinds(palette, walls, loadable):
    """plan()/seg_walls() did sorted(usable)[0] -- IndexError when NO
    wall model loads on the host. Raise a named error instead.

    walls: the palette's wall dict {kind: [models...]} (lookalike.py
    seg_walls() "walls" after the loadable filter). loadable: the
    host's loadable model set. Returns the usable kinds.
    """
    usable = {k: [m for m in vs if m in loadable] for k, vs in walls.items()}
    usable = {k: vs for k, vs in usable.items() if vs}
    if not usable:
        raise LookalikeDataError(
            "no loadable wall model for palette %r -- check "
            "bo7_candidates_<host>.json for the host this plan is for; "
            "nothing in palette %r loads there" % (palette, palette))
    return usable


def checked_door_opens(door, wall=None):
    """door_fills() did d["opens"][0] unguarded -- IndexError when a
    door has no opens list. Returns (room, opens). Raises
    LookalikeDataError when the door has neither opens nor a door
    slab to fall back on, naming the door.
    """
    opens = door.get("opens") or []
    if opens:
        return opens[0].get("room") if isinstance(opens[0], dict) else opens[0], opens
    if wall:
        room = wall.get("room") or wall.get("at") or "?"
        return room, []
    raise LookalikeDataError(
        "door %r has no opens list and no door slab to fall back on -- "
        "check the project's doors in data\\maps\\<map>.json" % (door.get("id") or door.get("name") or door))


def handoff_door_boxes_checked(proj, handoff_dir=None, key=None):
    """handoff_door_boxes() silently returned {} when entities.json was
    absent or unreadable, so door fills quietly fell back to project
    slabs. Returns (boxes, status, detail) with status one of:
    "ok" / "missing" / "unreadable". Callers must log the detail when
    status is not "ok" -- a missing handoff is a warning, not silence.
    handoff_dir is the handoff root (lookalike.py passes HANDOFF);
    key is the handoff folder name (lookalike.py passes map_key(proj),
    defaulting to proj["map"]).
    """
    if handoff_dir is None:
        handoff_dir = os.path.join("tools_src", "data", "maps")
    if key is None:
        key = proj.get("map", "")
    path = os.path.join(handoff_dir, key, "entities.json")
    if not os.path.isfile(path):
        return {}, "missing", "handoff entities.json not found: %s (door fills use project door slabs)" % path
    try:
        with open(path, encoding="utf-8") as fh:
            boxes = json.load(fh)
    except (OSError, ValueError) as exc:
        return {}, "unreadable", "handoff entities.json unreadable: %s (%s) -- door fills use project door slabs" % (path, exc)
    if not isinstance(boxes, dict):
        return {}, "unreadable", "handoff entities.json is not a dict: %s -- door fills use project door slabs" % path
    return boxes, "ok", "handoff entities.json: %d door boxes" % len(boxes)


def check_giant_exports(glb_path, ents_path):
    """look_giant_usage() opened the Giant GLB / .map_ents unguarded --
    FileNotFoundError with a raw traceback when either is absent.
    Returns a list of problem strings (empty = both present and
    readable). Callers raise LookalikeDataError with these before
    opening anything.
    """
    problems = []
    for path, what in ((glb_path, "Giant GLB"), (ents_path, "Giant .map_ents")):
        if not path:
            problems.append("%s path is not set" % what)
        elif not os.path.isfile(path):
            problems.append("%s not found: %s -- run prop_match.py export first" % (what, path))
        elif not os.access(path, os.R_OK):
            problems.append("%s not readable: %s" % (what, path))
    return problems


def check_bo3_catalog(path):
    """cmd_lookalike() opened bo3_catalog_<map>.json unguarded.
    Returns a problem string or None."""
    if not os.path.isfile(path):
        return "BO3 catalog not found: %s -- run prop_match.py bo3cat first" % path
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        return "BO3 catalog unreadable: %s (%s)" % (path, exc)
    if not isinstance(data, dict) or not data.get("models"):
        return "BO3 catalog has no models: %s" % path
    return None


# ---------------------------------------------------------------------------
# Coverage report -- before/after per map.
# BEFORE counts were read from the repo source 2026-12-01:
#   lookalike.py LANDMARKS: giant 20 rules, harvest/mustafar/blackwing 0.
#   lookalike.py PROP_PICKS: giant 6, harvest 15, mustafar/blackwing 0.
#   lookalike.py THEME_BAN: harvest only.
# The "score" is a SYNTHETIC coverage proxy, NOT lookalike.score():
# lookalike.score() needs a full project + visual bundle and cannot run
# offline here. Proxy = 100 * (0.40 * min(1, landmarks/12)
#                          + 0.35 * min(1, picks/12)
#                          + 0.25 * (1 if a theme ban exists else 0)).
# It measures how much of the look-alike machinery now covers a map,
# nothing about how good the look is in game.
# ---------------------------------------------------------------------------

BEFORE_COUNTS = {
    "giant": dict(landmarks=20, picks=6, theme_ban=False),
    "harvest": dict(landmarks=0, picks=15, theme_ban=True),
    "mustafar": dict(landmarks=0, picks=0, theme_ban=False),
    "blackwing": dict(landmarks=0, picks=0, theme_ban=False),
}


def coverage_score(landmarks, picks, theme_ban):
    return round(100 * (0.40 * min(1.0, landmarks / 12.0)
                        + 0.35 * min(1.0, picks / 12.0)
                        + 0.25 * (1.0 if theme_ban else 0.0)), 1)


def coverage_report():
    """Per-map before/after coverage. Returns a dict; see report()."""
    after_landmarks = merged_landmarks({"giant": [None] * 20, "harvest": []})
    after_picks = merged_prop_picks({"giant": [None] * 6, "harvest": [None] * 15})
    after_ban = merged_theme_ban({"harvest": True})
    rows = {}
    for pal in ("giant", "harvest", "mustafar", "blackwing"):
        b = BEFORE_COUNTS[pal]
        lm = len(after_landmarks.get(pal, []))
        pk = len(after_picks.get(pal, []))
        ban = pal in after_ban
        lm_status = {}
        for r in LANDMARKS_ADD.get(pal, []):
            lm_status[r[1]] = LANDMARK_STATUS[(pal, r[1])][0]
        pk_status = {}
        for rx, _ in PROP_PICKS_ADD.get(pal, []):
            pk_status[rx] = PICK_STATUS[(pal, rx)][0]
        rows[pal] = {
            "landmarks_before": b["landmarks"], "landmarks_after": lm,
            "picks_before": b["picks"], "picks_after": pk,
            "theme_ban_before": b["theme_ban"], "theme_ban_after": ban,
            "score_before": coverage_score(b["landmarks"], b["picks"], b["theme_ban"]),
            "score_after": coverage_score(lm, pk, ban),
            "landmark_status": lm_status,
            "pick_status": pk_status,
            "proposed_landmarks": sorted(k for k, v in lm_status.items() if v == "proposed"),
            "proposed_picks": sorted(rx for rx, v in pk_status.items() if v == "proposed"),
            "verified_picks_loadable_on_map_hosts": sum(
                1 for rx, picks in PROP_PICKS_ADD.get(pal, [])
                if any(loadable_on_map(p, pal) for p in picks)),
            "picks_with_no_loadable_on_map_hosts": [
                rx for rx, picks in PROP_PICKS_ADD.get(pal, [])
                if not any(loadable_on_map(p, pal) for p in picks)],
        }
    return {"version": VERSION, "maps": rows,
            "note": "Scores are a synthetic coverage proxy (see module docstring), "
                    "NOT lookalike.score(). Landmark/pick counts are from the "
                    "merged tables; before counts were read from lookalike.py "
                    "2026-12-01 (commits c2f86e7 + 700d62e)."}


def report(as_json=False):
    rep = coverage_report()
    if as_json:
        print(json.dumps(rep, indent=1, sort_keys=True))
        return rep
    print("Look-alike coverage -- before / after (synthetic coverage proxy, NOT lookalike.score())")
    print("%-10s %6s %6s %6s %6s %6s %8s %8s" % ("map", "lm b", "lm a", "pk b", "pk a", "ban a", "score b", "score a"))
    for pal, r in rep["maps"].items():
        print("%-10s %6d %6d %6d %6d %6s %8.1f %8.1f" % (
            pal, r["landmarks_before"], r["landmarks_after"], r["picks_before"],
            r["picks_after"], "yes" if r["theme_ban_after"] else "no",
            r["score_before"], r["score_after"]))
        if r["proposed_landmarks"]:
            print("  proposed landmarks (verify in game): %s" % ", ".join(r["proposed_landmarks"]))
        if r["proposed_picks"]:
            print("  proposed picks (verify in game): %d" % len(r["proposed_picks"]))
        if r["picks_with_no_loadable_on_map_hosts"]:
            print("  WARNING picks with nothing loadable on this map's hosts: %s"
                  % ", ".join(r["picks_with_no_loadable_on_map_hosts"]))
    return rep


def check(as_json=False):
    """Validate the new tables without BO7 or the repo: every regex
    compiles, every pick exists in VERIFIED_HOSTS, every pick list has
    at least one model loadable on the map's hosts, no pick is banned
    by its own map's theme ban, and every landmark status is recorded.
    Returns (problems, warnings)."""
    problems, warnings = [], []
    for pal, rows in LANDMARKS_ADD.items():
        for r in rows:
            try:
                re.compile(r[3])
            except re.error as exc:
                problems.append("landmark %s/%s: bad regex %r (%s)" % (pal, r[1], r[3], exc))
            if (pal, r[1]) not in LANDMARK_STATUS:
                problems.append("landmark %s/%s: no LANDMARK_STATUS entry" % (pal, r[1]))
            for p in r[5]:
                if p not in VERIFIED_HOSTS:
                    problems.append("landmark %s/%s: pick %s not in VERIFIED_HOSTS" % (pal, r[1], p))
                elif not loadable_on_map(p, pal) and not hosts_of(p):
                    problems.append("landmark %s/%s: pick %s loads on no host at all" % (pal, r[1], p))
            if r[5] and not any(loadable_on_map(p, pal) for p in r[5]):
                problems.append("landmark %s/%s: no pick loads on this map's hosts %s" % (pal, r[1], MAP_HOSTS[pal]))
    for pal, rows in PROP_PICKS_ADD.items():
        for rx, picks in rows:
            try:
                re.compile(rx)
            except re.error as exc:
                problems.append("pick %s/%s: bad regex (%s)" % (pal, rx, exc))
            if (pal, rx) not in PICK_STATUS:
                problems.append("pick %s/%s: no PICK_STATUS entry" % (pal, rx))
            for p in picks:
                if p not in VERIFIED_HOSTS:
                    problems.append("pick %s/%s: %s not in VERIFIED_HOSTS" % (pal, rx, p))
            if not any(loadable_on_map(p, pal) for p in picks):
                problems.append("pick %s/%s: no pick loads on this map's hosts %s" % (pal, rx, MAP_HOSTS[pal]))
            ban = THEME_BAN_ADD.get(pal)
            if ban:
                hit = [p for p in picks if ban.search(p)]
                if hit:
                    problems.append("pick %s/%s: %s banned by its own map's theme ban" % (pal, rx, hit))
    for pal, rows in LANDMARKS_ADD.items():
        ban = THEME_BAN_ADD.get(pal)
        if ban:
            for r in rows:
                hit = [p for p in r[5] if ban.search(p)]
                if hit:
                    problems.append("landmark %s/%s: %s banned by its own map's theme ban" % (pal, r[1], hit))
    for pal, rows in LANDMARKS_ADD.items():
        for r in rows:
            if r[5]:
                first = r[5][0]
                if not loadable_on_map(first, pal):
                    warnings.append("landmark %s/%s: first pick %s does not load on this map's hosts "
                                    "(a later fallback does)" % (pal, r[1], first))
    if as_json:
        print(json.dumps({"problems": problems, "warnings": warnings}, indent=1))
    else:
        for p in problems:
            print("PROBLEM " + p)
        for w in warnings:
            print("WARNING " + w)
        print("check: %d problems, %d warnings" % (len(problems), len(warnings)))
    return problems, warnings


def main(argv=None):
    ap = argparse.ArgumentParser(description="Mustafar + Blackwing look-alike coverage")
    ap.add_argument("cmd", choices=["report", "check"])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "report":
        report(a.json)
        return 0
    problems, _warnings = check(a.json)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
