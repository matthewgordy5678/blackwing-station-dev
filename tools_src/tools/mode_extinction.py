"""Blackwing Mode Maker — Call of Duty: Ghosts Extinction module (antigravity, 2026-12-25).

Conforms to staged/extinction_mode_1225/CONTRACT.md (Version 1, 2026-12-25).
Owns:
  * Complete Extinction catalogues (4 Classes 0-4 with numeric `bonus` dicts, `SLOT_LEVELS` & `PRICES` table,
    5 Loadout Slots using real BO7 weapon names, Cryptid tiers mapped to valid BO3 AI + 14 real BO7 enemies.json
    IDs, 8 Hive Challenges, Craftables, Wonder Weapons, Chaos Mode, all 10 Prestige Relics @ +20% each, and
    23 Armory Teeth upgrades with exact costs and `gsc` / `metadata_only` flags).
  * `validate(cfg)` -> list of dicts `{level, where, field, why, fix}`
  * `preview(cfg, hives=None)` -> hive-by-hive rows using exact CONTRACT section 7 formulas (+20% per Relic)
  * `resolve_map(map_name, map_profile='auto', ...)` -> strict `ghosts_native` (ERROR without checked_floor points),
    `auto` (points file if checked_floor else generic_fallback), `generic_fallback` (marked `sample: True`)
  * `wizard_template()` -> passes `validate()` with 0 errors, includes all 8 CONTRACT section 6 economy fields
  * `gen_extinction_lua()` -> front-end Lua using BLACKWING_MENU.api.getDvar/setDvar, kronos_bo6_var (bwext/bwteeth/bwextr,
    900-char guard), bw_ext_cmd (verb|a|b|seq), read-only bw_ext_st/lv/cl/aar, zero leaked globals.

Offline / staged only: never writes to cod25\\kronos.
"""
import copy
import importlib.util
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
WORKBENCH = os.path.dirname(HERE)
HOST_REGISTRY_JSON = os.path.join(WORKBENCH, "data", "host_map_registry.json")
CATALOG_JSON = os.path.join(WORKBENCH, "data", "extinction", "mode_extinction_catalog.json")
POINTS_DIR = os.path.join(WORKBENCH, "data", "extinction", "points")
STAGED_POINTS_DIR = os.path.join(WORKBENCH, "staged", "extinction_points_1225")
RULE_VAL_RE = re.compile(r"^[A-Za-z0-9._-]{1,24}$")

# --------------------------------------------------------------------------------------------- Core Enums (1-based order = CONTRACT section 1)
MAP_PROFILES = [
    ("auto", "Auto (Ghosts points file if checked_floor, else dynamic fallback)"),
    ("ghosts_native", "Ghosts Native (strict: requires checked_floor Ghosts points file)"),
    ("generic_fallback", "Generic Fallback (dynamic in-match anchors on any Zombies map)"),
]
MAP_PROFILE_KEYS = {k for k, _ in MAP_PROFILES}

DIFFICULTIES = [
    ("casual", "Casual (starts with 1 SP, forgiving damage)"),
    ("regular", "Regular (standard Extinction balance)"),
    ("hardcore", "Hardcore (no crosshairs, SP only on odd hives 1, 3, 5...)"),
]
DIFFICULTY_KEYS = {k for k, _ in DIFFICULTIES}

# --------------------------------------------------------------------------------------------- 4 Player Classes (0-4, CONTRACT section 7)
CLASSES = {
    "weapon_specialist": {
        "id": "weapon_specialist",
        "name": "Weapon Specialist",
        "summary": "+20%..35% bullet damage, fast reload at level 1+",
        "levels": [
            {"level": 0, "desc": "+20% bullet damage", "bonus": {"damage_pct": 20, "fast_reload": 0}},
            {"level": 1, "desc": "+22% bullet damage, fast reload", "bonus": {"damage_pct": 22, "fast_reload": 1}},
            {"level": 2, "desc": "+26% bullet damage, fast reload", "bonus": {"damage_pct": 26, "fast_reload": 1}},
            {"level": 3, "desc": "+30% bullet damage, fast reload", "bonus": {"damage_pct": 30, "fast_reload": 1}},
            {"level": 4, "desc": "+35% bullet damage, fast reload", "bonus": {"damage_pct": 35, "fast_reload": 1}},
        ],
    },
    "tank": {
        "id": "tank",
        "name": "Tank",
        "summary": "+25%..65% max health, melee damage, blast resist at level 3+",
        "levels": [
            {"level": 0, "desc": "+25% max health", "bonus": {"health_pct": 25, "melee_pct": 0, "blast_half": 0}},
            {"level": 1, "desc": "+30% max health, +25% melee", "bonus": {"health_pct": 30, "melee_pct": 25, "blast_half": 0}},
            {"level": 2, "desc": "+40% max health, +50% melee", "bonus": {"health_pct": 40, "melee_pct": 50, "blast_half": 0}},
            {"level": 3, "desc": "+50% max health, +100% melee, half blast damage", "bonus": {"health_pct": 50, "melee_pct": 100, "blast_half": 1}},
            {"level": 4, "desc": "+65% max health, +100% melee, half blast damage", "bonus": {"health_pct": 65, "melee_pct": 100, "blast_half": 1}},
        ],
    },
    "engineer": {
        "id": "engineer",
        "name": "Engineer",
        "summary": "Drill armor, extra cash, stronger traps, faster repair",
        "levels": [
            {"level": 0, "desc": "+25% drill armor, +15% cash, +25% trap", "bonus": {"drill_armor_pct": 25, "cash_pct": 15, "trap_pct": 25, "repair_pct": 0, "wallet_pct": 0, "trap_discount_pct": 0}},
            {"level": 1, "desc": "+35% drill armor, +15% cash, +25% trap, +20% repair", "bonus": {"drill_armor_pct": 35, "cash_pct": 15, "trap_pct": 25, "repair_pct": 20, "wallet_pct": 0, "trap_discount_pct": 0}},
            {"level": 2, "desc": "+35% drill armor, +20% cash, +35% trap, +20% repair", "bonus": {"drill_armor_pct": 35, "cash_pct": 20, "trap_pct": 35, "repair_pct": 20, "wallet_pct": 0, "trap_discount_pct": 0}},
            {"level": 3, "desc": "+55% drill armor, +20% cash, +50% trap, +20% repair", "bonus": {"drill_armor_pct": 55, "cash_pct": 20, "trap_pct": 50, "repair_pct": 20, "wallet_pct": 0, "trap_discount_pct": 0}},
            {"level": 4, "desc": "+75% drill armor, +20% cash, +50% trap, +20% repair, +25% wallet, -20% trap cost", "bonus": {"drill_armor_pct": 75, "cash_pct": 20, "trap_pct": 50, "repair_pct": 20, "wallet_pct": 25, "trap_discount_pct": 20}},
        ],
    },
    "medic": {
        "id": "medic",
        "name": "Medic",
        "summary": "Faster movement & revives, 3s revive safety at level 3+",
        "levels": [
            {"level": 0, "desc": "+12% speed, +40% revive speed", "bonus": {"speed_pct": 12, "revive_pct": 40, "revive_safe_s": 0}},
            {"level": 1, "desc": "+14% speed, +50% revive speed", "bonus": {"speed_pct": 14, "revive_pct": 50, "revive_safe_s": 0}},
            {"level": 2, "desc": "+16% speed, +50% revive speed", "bonus": {"speed_pct": 16, "revive_pct": 50, "revive_safe_s": 0}},
            {"level": 3, "desc": "+16% speed, +50% revive speed, 3s revive safety", "bonus": {"speed_pct": 16, "revive_pct": 50, "revive_safe_s": 3}},
            {"level": 4, "desc": "+20% speed, +100% revive speed, 3s revive safety", "bonus": {"speed_pct": 20, "revive_pct": 100, "revive_safe_s": 3}},
        ],
    },
}
CLASS_ORDER = ["weapon_specialist", "tank", "engineer", "medic"]

# --------------------------------------------------------------------------------------------- Slot Levels & Prices (CONTRACT section 7)
SLOT_LEVELS = {
    "pistol": [
        {"level": 0, "damage_pct": 0},
        {"level": 1, "damage_pct": 10},
        {"level": 2, "damage_pct": 20},
        {"level": 3, "damage_pct": 35},
        {"level": 4, "damage_pct": 50},
    ],
    "ammo": [
        {"level": 0, "uses": 4, "refill_pct": 40, "special_s": 45},
        {"level": 1, "uses": 4, "refill_pct": 50, "special_s": 55},
        {"level": 2, "uses": 5, "refill_pct": 60, "special_s": 65},
        {"level": 3, "uses": 6, "refill_pct": 80, "special_s": 80},
        {"level": 4, "uses": 8, "refill_pct": 100, "special_s": 100},
    ],
    "team_support": [
        {"level": 0, "uses": 4, "armor_pct": 50, "boost_s": 30},
        {"level": 1, "uses": 4, "armor_pct": 60, "boost_s": 40},
        {"level": 2, "uses": 5, "armor_pct": 75, "boost_s": 50},
        {"level": 3, "uses": 6, "armor_pct": 100, "boost_s": 65},
        {"level": 4, "uses": 8, "armor_pct": 100, "boost_s": 90},
    ],
    "strike_package": [
        {"level": 0, "ims_bombs": 4, "mortar_shells": 4, "rockets": 2, "sentry_s": 40, "vulture_s": 30},
        {"level": 1, "ims_bombs": 5, "mortar_shells": 5, "rockets": 2, "sentry_s": 50, "vulture_s": 40},
        {"level": 2, "ims_bombs": 6, "mortar_shells": 6, "rockets": 3, "sentry_s": 60, "vulture_s": 50},
        {"level": 3, "ims_bombs": 7, "mortar_shells": 8, "rockets": 4, "sentry_s": 75, "vulture_s": 60},
        {"level": 4, "ims_bombs": 8, "mortar_shells": 10, "rockets": 5, "sentry_s": 90, "vulture_s": 75},
    ],
    "equalizer": [
        {"level": 0, "duration_s": 40, "ammo_pct": 50},
        {"level": 1, "duration_s": 50, "ammo_pct": 60},
        {"level": 2, "duration_s": 60, "ammo_pct": 75},
        {"level": 3, "duration_s": 75, "ammo_pct": 90},
        {"level": 4, "duration_s": 90, "ammo_pct": 100},
    ],
}

PRICES = {
    "ammo": 1000,
    "team_support": 1000,
    "strike_package": 2000,
    "equalizer": 2500,
    "trap_electric_fence": 750,
    "trap_fire": 1000,
}

# --------------------------------------------------------------------------------------------- Loadout Slots (real BO7 names per review #7)
LOADOUT_SLOTS = {
    "pistol": [
        {"id": "p226", "name": "P226", "bo3_weapon": "pistol_standard", "bo7_weapon": "sat_pi_alcor"},
        {"id": "magnum_44", "name": ".44 Magnum", "bo3_weapon": "pistol_revolver38", "bo7_weapon": "sat_pi_handcannon"},
        {"id": "m9a1", "name": "M9A1", "bo3_weapon": "pistol_burst", "bo7_weapon": "sat_pi_orion"},
        {"id": "mp443_grach", "name": "MP-443 Grach", "bo3_weapon": "pistol_fullauto", "bo7_weapon": "sat_pi_atlas"},
    ],
    "ammo": [
        {"id": "regular", "name": "Regular Ammo", "deployable_crate": True, "charges": 4, "damage_mult": 1.0},
        {"id": "stun", "name": "Stun Ammo", "deployable_crate": True, "charges": 4, "stun_chance": 0.25},
        {"id": "incendiary", "name": "Incendiary Ammo", "deployable_crate": True, "charges": 4, "burn_dps": 35},
        {"id": "explosive", "name": "Explosive Ammo", "deployable_crate": True, "charges": 4, "splash_radius": 72},
        {"id": "armor_piercing", "name": "Armor-Piercing Ammo", "deployable_crate": True, "charges": 4, "armor_mult": 1.45},
        {"id": "cryptid_slayer", "name": "Cryptid Slayer Ammo", "deployable_crate": True, "charges": 4,
         "damage_mult": 1.5, "requires_armory": "cryptid_slayer_ammo"},
    ],
    "team_support": [
        {"id": "team_explosives", "name": "Team Explosives", "deployable_crate": True, "charges": 4},
        {"id": "body_armor", "name": "Body Armor", "deployable_crate": True, "charges": 4},
        {"id": "feral_instincts", "name": "Feral Instincts", "deployable_crate": True, "charges": 4},
        {"id": "team_booster", "name": "Team Booster", "deployable_crate": True, "charges": 4},
        {"id": "random_supplies", "name": "Random Supplies", "deployable_crate": True, "charges": 4},
    ],
    "strike_package": [
        {"id": "ims", "name": "I.M.S.", "deployable_crate": True, "charges": 1},
        {"id": "mortar_strike", "name": "Mortar Strike", "deployable_crate": True, "charges": 1},
        {"id": "trinity_rocket", "name": "Trinity Rocket / MAAWS", "deployable_crate": True, "charges": 1, "bo7_weapon": "sat_la_fang"},
        {"id": "sentry_gun", "name": "Sentry Gun", "deployable_crate": True, "charges": 1},
        {"id": "vulture", "name": "Vulture", "deployable_crate": True, "charges": 1},
    ],
    "equalizer": [
        {"id": "portable_minigun", "name": "Portable Minigun Turret", "bo3_weapon": "minigun", "bo7_weapon": "sat_lm_ztrondeathmachine_mp"},
        {"id": "grenade_turret", "name": "Grenade Turret", "bo3_weapon": "launcher_standard", "bo7_weapon": "sat_la_fang"},
        {"id": "crowd_control", "name": "Crowd Control (Push-Back Ring)", "bo3_weapon": "riotshield", "bo7_weapon": "",
         "note": "BO7 has no known riot shield asset: runs as our own radial push-back ring"},
        {"id": "death_machine", "name": "Death Machine", "bo3_weapon": "minigun", "bo7_weapon": "sat_lm_ztrondeathmachine_mp"},
        {"id": "mk32_launcher", "name": "MK32 Launcher", "bo3_weapon": "launcher_multi", "bo7_weapon": "sat_la_fang"},
    ],
}
SLOT_IDS = {slot: {item["id"] for item in items} for slot, items in LOADOUT_SLOTS.items()}

# --------------------------------------------------------------------------------------------- Cryptid Enemy Tiers (14 real BO7 enemies.json IDs)
CRYPTID_TIERS = {
    "early": [
        {"id": "scout", "name": "Scout", "role": "drill_attacker", "bo3_ai": "zombie", "bo7_enemy": "walker"},
        {"id": "hunter", "name": "Hunter", "role": "player_rusher", "bo3_ai": "zombie_dog", "bo7_enemy": "ravager_hound"},
        {"id": "seeker", "name": "Seeker", "role": "exploder", "bo3_ai": "zombie_dog", "bo7_enemy": "popper"},
        {"id": "scorpion", "name": "Scorpion", "role": "ranged_acid", "bo3_ai": "zombie", "bo7_enemy": "lava_fiend"},
        {"id": "leper", "name": "Leper", "role": "rare_fleeing_loot", "bo3_ai": "zombie", "bo7_enemy": "shade_stalker"},
    ],
    "heavy": [
        {"id": "rhino", "name": "Rhino", "role": "player_heavy", "bo3_ai": "mechz", "bo7_enemy": "heavy_brute"},
        {"id": "phantom", "name": "Phantom", "role": "teleporter", "bo3_ai": "zombie", "bo7_enemy": "shade_stalker"},
        {"id": "seeder", "name": "Seeder", "role": "turret_spawner", "bo3_ai": "zombie", "bo7_enemy": "scarecrow"},
        {"id": "bomber", "name": "Bomber", "role": "kamikaze", "bo3_ai": "zombie_dog", "bo7_enemy": "popper"},
        {"id": "gargoyle", "name": "Gargoyle", "role": "aerial_ranged", "bo3_ai": "zombie", "bo7_enemy": "lava_fiend"},
        {"id": "mammoth", "name": "Mammoth", "role": "armored_heavy", "bo3_ai": "mechz", "bo7_enemy": "armored_husk"},
    ],
    "boss": [
        {"id": "breeder", "name": "Breeder", "role": "apex_boss", "bo3_ai": "mechz", "bo7_enemy": "abomination"},
        {"id": "kraken", "name": "Kraken", "role": "apex_boss", "bo3_ai": "mechz", "bo7_enemy": "abomination"},
        {"id": "ancestor", "name": "Ancestor", "role": "apex_boss", "bo3_ai": "mechz", "bo7_enemy": "mangler_elite"},
    ],
}
BOSS_CRYPTID_IDS = {b["id"] for b in CRYPTID_TIERS["boss"]}

HIVE_CHALLENGES = [
    {"id": "melee_first_hive", "name": "Melee Only (First Hive)", "teeth_bonus": 1, "skill_point": 1},
    {"id": "no_damage", "name": "Take No Damage", "teeth_bonus": 1, "skill_point": 1},
    {"id": "accuracy_50", "name": "Maintain 50% Accuracy", "teeth_bonus": 1, "skill_point": 1},
    {"id": "accuracy_75", "name": "Maintain 75% Accuracy", "teeth_bonus": 2, "skill_point": 1},
    {"id": "no_last_stand", "name": "Do Not Go Into Last Stand", "teeth_bonus": 1, "skill_point": 1},
    {"id": "trap_turret_kills", "name": "Get 10 Trap / Turret Kills", "teeth_bonus": 1, "skill_point": 1},
    {"id": "kill_leper_30s", "name": "Kill the Leper Within 30 Seconds", "teeth_bonus": 2, "skill_point": 1},
    {"id": "no_reload_90s", "name": "No Reloading for 90 Seconds", "teeth_bonus": 2, "skill_point": 1},
]

CRAFTABLES = [
    {"id": "sticky_flare", "name": "Sticky Flare", "cost": 750},
    {"id": "pipe_bomb", "name": "Pipe Bomb", "cost": 1000},
    {"id": "hypno_trap", "name": "Hypno Trap", "cost": 1500},
    {"id": "tesla_trap", "name": "Tesla Trap", "cost": 1500},
    {"id": "venom_grenade", "name": "Venom / NX-1 Grenade", "cost": 1750},
]

WONDER_WEAPONS = [
    {"id": "venom_x", "name": "Venom-X (Acid / Fire / Shock / Freeze)", "damage_mult": 2.5},
    {"id": "nx1_disruptor", "name": "NX-1 Disruptor", "damage_mult": 2.8},
    {"id": "ark_barrel", "name": "Ark Barrel Attachment (+33% dmg & range)", "damage_mult": 1.33, "range_mult": 1.33},
]

CHAOS_MODE = {
    "combo_tiers": [1, 2, 4, 8, 16, 32],
    "combo_decay_s": 4.5,
    "combo_freezer_s": 10.0,
    "drop_in_perks": [
        {"id": "quick_draw", "name": "Quick Draw", "duration_s": 30},
        {"id": "sleight_of_hand", "name": "Sleight of Hand", "duration_s": 30},
        {"id": "speed_boost", "name": "Speed Boost", "duration_s": 25},
        {"id": "stopping_power", "name": "Stopping Power", "duration_s": 25},
        {"id": "armor_refill", "name": "Armor Refill", "duration_s": 0},
        {"id": "combo_freezer", "name": "Combo Freezer (10s pause)", "duration_s": 10},
    ],
}

# --------------------------------------------------------------------------------------------- All 10 Prestige Relics (bit = 2^(n-1), +20% each)
RELICS = [
    {"id": "take_more_damage", "bit": 1, "name": "Take More Damage", "pack": "base", "score_pct": 20, "teeth_pct": 20,
     "desc": "+25% incoming damage", "effect": {"damage_taken_mult": 1.25}},
    {"id": "pistols_only", "bit": 2, "name": "Pistols Only", "pack": "base", "score_pct": 20, "teeth_pct": 20,
     "desc": "No wall buys, lockers, or wonder weapons", "effect": {"pistols_only": True}},
    {"id": "smaller_wallet", "bit": 4, "name": "Smaller Wallet", "pack": "base", "score_pct": 20, "teeth_pct": 20,
     "desc": "$3,000 cap, 75% cash gain", "effect": {"wallet_cap": 3000, "cash_mult": 0.75}},
    {"id": "mortal", "bit": 8, "name": "Mortal", "pack": "base", "score_pct": 20, "teeth_pct": 20,
     "desc": "Disables player class", "effect": {"class_disabled": True}},
    {"id": "do_less_damage", "bit": 16, "name": "Do Less Damage", "pack": "base", "score_pct": 20, "teeth_pct": 20,
     "desc": "-33% outgoing damage", "effect": {"damage_out_mult": 0.67}},
    {"id": "fragile", "bit": 32, "name": "Fragile", "pack": "invasion", "score_pct": 20, "teeth_pct": 20,
     "desc": "Slow health regen, none while sprinting, fall damage on", "effect": {"slow_regen": True, "no_sprint_regen": True, "fall_damage": True}},
    {"id": "stand_your_ground", "bit": 64, "name": "Stand Your Ground", "pack": "invasion", "score_pct": 20, "teeth_pct": 20,
     "desc": "Slower speed, no sprint-reloading", "effect": {"speed_mult": 0.85, "no_sprint_reload": True}},
    {"id": "no_machines", "bit": 128, "name": "No Machines", "pack": "invasion", "score_pct": 20, "teeth_pct": 20,
     "desc": "Blocks Strike Packages & Equalizers", "effect": {"no_strike_packages": True, "no_equalizers": True}},
    {"id": "limited_ammo", "bit": 256, "name": "Limited Ammo", "pack": "invasion", "score_pct": 20, "teeth_pct": 20,
     "desc": "Ammo boxes restore 25%", "effect": {"ammo_box_pct": 25}},
    {"id": "earn_your_keep", "bit": 512, "name": "Earn Your Keep", "pack": "invasion", "score_pct": 20, "teeth_pct": 20,
     "desc": "Disables Ammo Types, Team Support, scavenging, crafting",
     "effect": {"no_ammo_types": True, "no_team_support": True, "no_scavenging": True, "no_crafting": True}},
]
RELIC_BY_ID = {r["id"]: r for r in RELICS}
RELIC_IDS = [r["id"] for r in RELICS]

# --------------------------------------------------------------------------------------------- 23 Armory Upgrades (exact CONTRACT order)
ARMORY_UPGRADES = [
    {"id": "double_class", "name": "Double Class", "cost_teeth": 1000, "gsc": True, "metadata_only": False,
     "desc": "Equip a 2nd Class slot in Create-a-Loadout"},
    {"id": "cryptid_slayer_ammo", "name": "Cryptid Slayer Ammo", "cost_teeth": 500, "gsc": True, "metadata_only": False,
     "desc": "Unlocks Cryptid Slayer Ammo (+50% Cryptid damage)"},
    {"id": "master_scavenger", "name": "Master Scavenger", "cost_teeth": 200, "gsc": True, "metadata_only": False,
     "desc": "Better loot from search piles"},
    {"id": "class_frequency_boost", "name": "Class Frequency Boost", "cost_teeth": 200, "gsc": False, "metadata_only": True,
     "desc": "Boosts class ability frequency (metadata_only)"},
    {"id": "pistol_ark", "name": "Pistol Ark", "cost_teeth": 125, "gsc": True, "metadata_only": False,
     "desc": "Starting pistol gains Ark barrel (+33% damage & range)"},
    {"id": "hypno_knife_rhino", "name": "Hypno-Knife Rhino", "cost_teeth": 50, "gsc": False, "metadata_only": True,
     "desc": "Hypno-Knife can convert Rhinos (metadata_only)"},
    {"id": "vulture_duration", "name": "Vulture Duration", "cost_teeth": 50, "gsc": False, "metadata_only": True,
     "desc": "Extends Vulture duration (metadata_only)"},
    {"id": "arcing_stun", "name": "Arcing Stun", "cost_teeth": 50, "gsc": False, "metadata_only": True,
     "desc": "Stun Ammo arcs between Cryptids (metadata_only)"},
    {"id": "locker_key", "name": "Locker Key", "cost_teeth": 40, "gsc": True, "metadata_only": False,
     "desc": "Spawn with 1 Armory Locker Key"},
    {"id": "sniper_deadeye", "name": "Sniper Deadeye", "cost_teeth": 40, "gsc": False, "metadata_only": True,
     "desc": "Bonus critical hit chance on sniper rifles (metadata_only)"},
    {"id": "electric_knife", "name": "Electric Knife", "cost_teeth": 30, "gsc": False, "metadata_only": True,
     "desc": "Melee attacks discharge stun lightning (metadata_only)"},
    {"id": "toughness", "name": "Toughness", "cost_teeth": 25, "gsc": True, "metadata_only": False,
     "desc": "Reduced flinch and +15 max health"},
    {"id": "extra_cash", "name": "Extra Cash", "cost_teeth": 20, "gsc": True, "metadata_only": False,
     "desc": "+$500 starting cash"},
    {"id": "extra_skill_point", "name": "Extra Skill Point", "cost_teeth": 20, "gsc": True, "metadata_only": False,
     "desc": "+1 starting Skill Point"},
    {"id": "flaming_shield", "name": "Flaming Shield", "cost_teeth": 20, "gsc": False, "metadata_only": True,
     "desc": "Crowd Control ignites attackers (metadata_only)"},
    {"id": "class_upgrade_weapon_specialist", "name": "Weapon Specialist Upgrade", "cost_teeth": 15, "gsc": True, "metadata_only": False,
     "desc": "Permanent Armory tier for Weapon Specialist"},
    {"id": "class_upgrade_tank", "name": "Tank Upgrade", "cost_teeth": 15, "gsc": True, "metadata_only": False,
     "desc": "Permanent Armory tier for Tank"},
    {"id": "class_upgrade_engineer", "name": "Engineer Upgrade", "cost_teeth": 15, "gsc": True, "metadata_only": False,
     "desc": "Permanent Armory tier for Engineer"},
    {"id": "class_upgrade_medic", "name": "Medic Upgrade", "cost_teeth": 15, "gsc": True, "metadata_only": False,
     "desc": "Permanent Armory tier for Medic"},
    {"id": "faster_drill_setup", "name": "Faster Drill Setup", "cost_teeth": 10, "gsc": True, "metadata_only": False,
     "desc": "Plant & repair drill 15% faster"},
    {"id": "longer_booster", "name": "Longer Team Booster", "cost_teeth": 8, "gsc": False, "metadata_only": True,
     "desc": "Team Booster lasts 25% longer (metadata_only)"},
    {"id": "extra_flare", "name": "Extra Flare", "cost_teeth": 5, "gsc": False, "metadata_only": True,
     "desc": "Carry +1 Sticky Flare (metadata_only)"},
    {"id": "quick_search", "name": "Quick Search", "cost_teeth": 2, "gsc": True, "metadata_only": False,
     "desc": "Search piles open 25% faster"},
]
ARMORY_BY_ID = {a["id"]: a for a in ARMORY_UPGRADES}


# --------------------------------------------------------------------------------------------- Helpers
def relic_mask(active_relics):
    mask = 0
    for rid in active_relics or []:
        if rid in RELIC_BY_ID:
            mask |= RELIC_BY_ID[rid]["bit"]
    return mask


def relic_multiplier(active_relics):
    """Return (score_mult, teeth_mult, bonus_pct, valid_ids) for active Relics (+20% each)."""
    seen = []
    for rid in active_relics or []:
        if rid in RELIC_BY_ID and rid not in seen:
            seen.append(rid)
    bonus_pct = 20 * len(seen)
    mult = round(1.0 + 0.20 * len(seen), 4)
    return mult, mult, bonus_pct, seen


def calculate_teeth_payout(escaped, hives_cleared, challenges_won, active_relics):
    """CONTRACT section 7: nothing paid before hive 1 is done; else ((4 if escaped else 1) + hives//3 + won) * (1 + 0.2*relics)."""
    _sm, teeth_mult, bonus_pct, valid = relic_multiplier(active_relics)
    hc = int(hives_cleared)
    if hc < 1:
        return {"base_teeth": 0, "relic_count": len(valid), "relic_bonus_pct": bonus_pct,
                "relic_mult": teeth_mult, "total_teeth": 0, "escaped": bool(escaped)}
    base = (4 if escaped else 1) + (hc // 3) + int(challenges_won)
    total = int(round(base * teeth_mult))
    return {
        "base_teeth": base,
        "relic_count": len(valid),
        "relic_bonus_pct": bonus_pct,
        "relic_mult": teeth_mult,
        "total_teeth": total,
        "escaped": bool(escaped),
    }


def armory_bank(earned_teeth, owned_upgrades):
    """CONTRACT section 2: bank = earned - sum(cost of owned upgrades)."""
    spent = sum(ARMORY_BY_ID[u]["cost_teeth"] for u in (owned_upgrades or []) if u in ARMORY_BY_ID)
    return int(earned_teeth) - spent


def armory_purchase(save, upgrade_id):
    """Apply an Armory purchase using CONTRACT's earned-based model (supports legacy teeth_balance too)."""
    u = ARMORY_BY_ID.get(upgrade_id)
    if not u:
        raise ValueError(f"unknown armory upgrade '{upgrade_id}'")
    owned = list(save.get("owned_upgrades") or [])
    if upgrade_id in owned:
        raise ValueError(f"already owned: '{upgrade_id}'")
    if "earned_teeth" in save:
        bal = armory_bank(save["earned_teeth"], owned)
    else:
        bal = int(save.get("teeth_balance", 0))
    if bal < u["cost_teeth"]:
        raise ValueError(f"need {u['cost_teeth']} Teeth, have {bal}")
    new_owned = owned + [upgrade_id]
    out = {"owned_upgrades": new_owned, "metadata_only": u["metadata_only"], "teeth_balance": bal - u["cost_teeth"]}
    if "earned_teeth" in save:
        out["earned_teeth"] = int(save["earned_teeth"])
    return out


# --------------------------------------------------------------------------------------------- Wizard Template (CONTRACT section 6)
def wizard_template(name="Extinction", map_profile="auto"):
    """Complete Extinction config matching CONTRACT section 6 (passes `validate()` with 0 errors)."""
    return {
        "id": "extinction",
        "name": name,
        "mode_kind": "extinction",
        "map_profile": map_profile,
        "difficulty": "regular",
        "chaos_mode": False,
        "hives": 5,
        "drill_hp": 1000,
        "drill_seconds": 55,
        "repair_s": 6,
        "intermission_s": 25,
        "extraction_s": 180,
        "cash_start": 500,
        "cash_kill": 50,
        "cash_heavy": 150,
        "cash_boss": 1000,
        "cash_hive": 300,
        "wallet_cap": 6000,
        "skill_points_per_hive": 1,
        "skill_points_per_challenge": 1,
        "challenges_on": True,
        "disable_zombies_clutter": True,
        "boss_cryptid": "breeder",
        "loadout": {
            "class": "weapon_specialist",
            "class2": "",
            "pistol": "p226",
            "ammo": "regular",
            "team_support": "body_armor",
            "strike_package": "sentry_gun",
            "equalizer": "portable_minigun",
        },
        "skill_levels": {
            "class": 0,
            "pistol": 0,
            "ammo": 0,
            "team_support": 0,
            "strike_package": 0,
            "equalizer": 0,
        },
        "relics": [],
        "armory_owned": [],
        "teeth_balance": 0,
    }


# --------------------------------------------------------------------------------------------- Two-Tier Map Resolver (CONTRACT section 8)
def _load_checked_points(map_key, points_dir=None):
    """Load real Ghosts points JSON (schema bw_ext_points_1) ONLY if checked_floor is strictly True.

    When `points_dir` is explicitly provided, only that directory is searched (no fallback to
    STAGED_POINTS_DIR or staged/extinction_points_1225/points.py).
    """
    clean = re.sub(r"^zm_bw_", "", map_key)
    bases = (points_dir,) if points_dir is not None else (POINTS_DIR, STAGED_POINTS_DIR)
    for base in bases:
        if not base or not os.path.isdir(base):
            continue
        for cand in (f"{map_key}.json", f"{clean}.json"):
            fp = os.path.join(base, cand)
            if not os.path.isfile(fp):
                continue
            try:
                with open(fp, encoding="utf-8-sig") as fh:
                    d = json.load(fh)
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and d.get("checked_floor") is True and d.get("hives"):
                return d
    if points_dir is not None:
        return None
    pp = os.path.join(STAGED_POINTS_DIR, "points.py")
    if os.path.isfile(pp):
        try:
            spec = importlib.util.spec_from_file_location("bw_ext_points", pp)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "resolve"):
                r = mod.resolve(clean, "ghosts_native")
                if isinstance(r, dict) and r.get("ok") and r.get("checked_floor") is True:
                    return r
        except Exception:
            pass
    return None


def resolve_map(map_name, map_profile="auto", points_dir=None, fallback_anchors=None):
    """CONTRACT section 8 two-tier resolver:
    - `ghosts_native`: requires a real points file with `checked_floor: true`; otherwise returns ERROR (`ok: False`).
    - `auto`: uses checked_floor points file when present, else falls back cleanly to `generic_fallback`.
    - `generic_fallback`: always succeeds; sample anchors in Python are explicitly tagged `sample: True`.
    """
    if map_profile not in MAP_PROFILE_KEYS:
        return {"ok": False, "tier": None, "map": map_name,
                "error": f"invalid map_profile '{map_profile}' (expected auto, ghosts_native, or generic_fallback)"}

    key = (map_name or "").strip().lower()
    pts = _load_checked_points(key, points_dir=points_dir) if map_profile in ("auto", "ghosts_native") else None

    if map_profile == "ghosts_native":
        if pts is None:
            return {
                "ok": False,
                "tier": None,
                "map": key,
                "error": (f"ghosts_native requires a checked_floor points file for '{map_name}' in "
                          f"data/extinction/points/ (no placeholder coordinates allowed in builds)"),
            }
        return {
            "ok": True,
            "tier": "ghosts_native",
            "checked_floor": True,
            "sample": False,
            "map": key,
            "start": pts.get("start") or pts.get("drill_spawn"),
            "drill_spawn": pts.get("start") or pts.get("drill_spawn"),
            "hives": pts["hives"],
            "barriers": pts.get("barriers", []),
            "crates": pts.get("crates", []),
            "traps": pts.get("traps", []),
            "piles": pts.get("piles") or pts.get("search_piles", []),
            "search_piles": pts.get("piles") or pts.get("search_piles", []),
            "boss": pts.get("boss"),
            "exfil": pts.get("exfil") or pts.get("extraction_zone"),
            "extraction_zone": pts.get("exfil") or pts.get("extraction_zone"),
        }

    if map_profile == "auto" and pts is not None:
        return {
            "ok": True,
            "tier": "ghosts_native",
            "checked_floor": True,
            "sample": False,
            "map": key,
            "start": pts.get("start") or pts.get("drill_spawn"),
            "drill_spawn": pts.get("start") or pts.get("drill_spawn"),
            "hives": pts["hives"],
            "barriers": pts.get("barriers", []),
            "crates": pts.get("crates", []),
            "traps": pts.get("traps", []),
            "piles": pts.get("piles") or pts.get("search_piles", []),
            "search_piles": pts.get("piles") or pts.get("search_piles", []),
            "boss": pts.get("boss"),
            "exfil": pts.get("exfil") or pts.get("extraction_zone"),
            "extraction_zone": pts.get("exfil") or pts.get("extraction_zone"),
        }

    anchors = fallback_anchors or {}
    spawn = list(anchors.get("spawn") or [0.0, 0.0, 0.0])
    perks = [list(p) for p in (anchors.get("perks") or [[320.0, 120.0, 0.0], [-360.0, 240.0, 0.0], [180.0, -420.0, 0.0]])]
    boxes = [list(p) for p in (anchors.get("boxes") or [[520.0, -180.0, 0.0]])]
    pap = list(anchors.get("pap") or [0.0, 640.0, 0.0])
    zones = [list(p) for p in (anchors.get("zones") or [[200.0, 150.0, 0.0], [-240.0, 190.0, 0.0], [120.0, -310.0, 0.0]])]

    hive_pts = perks[:3] + boxes[:1] + [pap]
    hives = []
    for idx, pt in enumerate(hive_pts, 1):
        src = "pap" if idx == len(hive_pts) else ("box" if idx == len(hive_pts) - 1 else "perk")
        h = {"id": f"fallback_hive_{idx}", "zone": f"dynamic_zone_{idx}", "pos": pt,
             "drill_s": 40 + idx * 8, "anchor_source": src, "sample": True}
        if idx == len(hive_pts):
            h["boss"] = "breeder"
        hives.append(h)

    piles = [{"id": f"fallback_pile_{i}", "zone": f"dynamic_zone_{i}", "pos": pt, "sample": True}
             for i, pt in enumerate(zones, 1)]
    exfil = {"pos": list(spawn), "radius": 240, "timer_s": 150, "anchor_source": "spawn_room", "sample": True}
    return {
        "ok": True,
        "tier": "generic_fallback",
        "checked_floor": False,
        "sample": True,
        "map": key or "any_zombies_map",
        "start": spawn,
        "drill_spawn": spawn,
        "hives": hives,
        "barriers": [],
        "crates": [],
        "traps": [],
        "piles": piles,
        "search_piles": piles,
        "boss": hives[-1]["pos"],
        "exfil": exfil,
        "extraction_zone": exfil,
    }


# --------------------------------------------------------------------------------------------- Validation (CONTRACT section 6)
INT_BOUNDS = {
    "hives": (0, 20, "objectives"),                 # 0 = all hives the map has (generic fallback: 5)
    "drill_hp": (100, 10000, "objectives"),
    "drill_seconds": (10, 300, "objectives"),
    "repair_s": (1, 30, "objectives"),
    "intermission_s": (5, 180, "objectives"),
    "extraction_s": (30, 600, "extraction"),
    "cash_start": (0, 10000, "economy"),
    "cash_kill": (0, 1000, "economy"),
    "cash_heavy": (0, 5000, "economy"),
    "cash_boss": (0, 20000, "economy"),
    "cash_hive": (0, 10000, "economy"),
    "wallet_cap": (500, 50000, "economy"),
    "skill_points_per_hive": (0, 5, "progression"),
    "skill_points_per_challenge": (0, 5, "progression"),
}


def validate(cfg):
    """Validate an Extinction config / rule-set block. Returns list of dicts: {level, where, field, why, fix}."""
    out = []

    def add(level, where, field, why, fix):
        out.append({"level": level, "where": where, "field": field, "why": why, "fix": fix})

    if not isinstance(cfg, dict):
        add("error", "extinction", "root", "config must be an object", "use wizard_template()")
        return out

    mp = cfg.get("map_profile", "auto")
    if mp not in MAP_PROFILE_KEYS:
        add("error", "lobby", "map_profile", f"unknown map_profile '{mp}'", "pick auto, ghosts_native, or generic_fallback")

    diff = cfg.get("difficulty", "regular")
    if diff not in DIFFICULTY_KEYS:
        add("error", "lobby", "difficulty", f"unknown difficulty '{diff}'", "pick casual, regular, or hardcore")

    for bf, where in (("chaos_mode", "lobby"), ("challenges_on", "objectives"), ("disable_zombies_clutter", "lobby")):
        if bf in cfg and not isinstance(cfg[bf], bool):
            add("error", where, bf, f"{bf} must be boolean true/false (got {cfg[bf]!r})", f"set {bf} to True or False")

    for field, (lo, hi, where) in INT_BOUNDS.items():
        if field in cfg:
            v = cfg[field]
            if not isinstance(v, int) or isinstance(v, bool) or not (lo <= v <= hi):
                add("error", where, field, f"{field} must be integer {lo}..{hi} (got {v!r})", f"set {field} between {lo} and {hi}")

    boss = cfg.get("boss_cryptid", "breeder")
    if boss not in BOSS_CRYPTID_IDS:
        add("error", "waves", "boss_cryptid", f"unknown boss_cryptid '{boss}'", f"pick one of {sorted(BOSS_CRYPTID_IDS)}")

    relics = cfg.get("relics") or []
    if not isinstance(relics, list):
        add("error", "relics", "relics", "relics must be a list of relic ids", "set relics to [] or valid ids")
        relics = []
    seen_r = set()
    for r in relics:
        if r not in RELIC_BY_ID:
            add("error", "relics", "relics", f"unknown relic '{r}'", f"pick from {RELIC_IDS}")
        elif r in seen_r:
            add("error", "relics", "relics", f"duplicate relic '{r}'", "remove the duplicate relic")
        seen_r.add(r)

    owned = cfg.get("armory_owned") or []
    if not isinstance(owned, list):
        add("error", "armory", "armory_owned", "armory_owned must be a list", "set armory_owned to []")
        owned = []
    for uid in owned:
        u = ARMORY_BY_ID.get(uid)
        if not u:
            add("error", "armory", "armory_owned", f"unknown armory upgrade '{uid}'", "remove unknown upgrade id")
        elif u["metadata_only"]:
            add("warn", "armory", uid, f"'{u['name']}' is metadata_only (no GSC hook yet; skipped safely in match)",
                "safe to keep for Armory UI; GSC ignores metadata_only upgrades")

    lo = cfg.get("loadout") or {}
    if not isinstance(lo, dict):
        add("error", "loadout", "loadout", "loadout must be an object", "use wizard_template()['loadout']")
        lo = {}
    c1 = lo.get("class", "weapon_specialist")
    if c1 not in CLASSES:
        add("error", "loadout", "class", f"unknown class '{c1}'", f"pick from {CLASS_ORDER}")
    c2 = lo.get("class2") or ""
    if c2:
        if c2 not in CLASSES:
            add("error", "loadout", "class2", f"unknown 2nd class '{c2}'", f"pick from {CLASS_ORDER}")
        elif c2 == c1:
            add("error", "loadout", "class2", "2nd class must differ from primary class", "pick a different 2nd class")
        elif "double_class" not in owned:
            add("error", "loadout", "class2", "2nd class requires Armory upgrade 'double_class' (1,000 Teeth)",
                "unlock double_class in Armory or clear class2")

    for slot in ("pistol", "ammo", "team_support", "strike_package", "equalizer"):
        val = lo.get(slot)
        if val not in SLOT_IDS[slot]:
            add("error", "loadout", slot, f"unknown {slot} '{val}'", f"pick from {sorted(SLOT_IDS[slot])}")
    if lo.get("ammo") == "cryptid_slayer" and "cryptid_slayer_ammo" not in owned:
        add("warn", "loadout", "ammo", "Cryptid Slayer Ammo requires Armory unlock (500 Teeth)",
            "unlock cryptid_slayer_ammo in Armory or pick another Ammo Type")

    sl = cfg.get("skill_levels") or {}
    if isinstance(sl, dict):
        for k, v in sl.items():
            if not isinstance(v, int) or isinstance(v, bool) or not (0 <= v <= 4):
                add("error", "skill_levels", k, f"skill level must be 0..4 (got {v!r})", "set between 0 and 4")

    if "earn_your_keep" in seen_r:
        add("warn", "relics", "earn_your_keep",
            "Earn Your Keep disables Ammo Types, Team Support, scavenging, and crafting during the match",
            "expected Relic behavior (+20% Score & Teeth)")
    if "no_machines" in seen_r:
        add("warn", "relics", "no_machines",
            "No Machines blocks Strike Packages and Equalizers during the match",
            "expected Relic behavior (+20% Score & Teeth)")

    return out


# --------------------------------------------------------------------------------------------- Preview (CONTRACT section 7)
def preview(cfg, hives=None):
    """Hive-by-hive estimate matching CONTRACT section 7 formulas (+20% per active Relic)."""
    raw_hives = hives if hives is not None else cfg.get("hives", 5)
    n_hives = 5 if int(raw_hives) == 0 else int(raw_hives)
    diff = cfg.get("difficulty", "regular")
    chaos = bool(cfg.get("chaos_mode", False))
    active_relics = cfg.get("relics") or []
    score_mult, teeth_mult, bonus_pct, valid_relics = relic_multiplier(active_relics)

    base_cap = int(cfg.get("wallet_cap", 6000))
    wallet_cap = min(base_cap, 3000) if "smaller_wallet" in valid_relics else base_cap
    cash_mult = 0.75 if "smaller_wallet" in valid_relics else 1.0
    cash_hive = int(cfg.get("cash_hive", 300))
    cash_kill = int(cfg.get("cash_kill", 50))
    sp_hive = int(cfg.get("skill_points_per_hive", 1))
    sp_chal = int(cfg.get("skill_points_per_challenge", 1))
    ch_on = bool(cfg.get("challenges_on", True))

    rows = []
    cash = int(cfg.get("cash_start", 500)) + (500 if "extra_cash" in (cfg.get("armory_owned") or []) else 0)
    cash = min(wallet_cap, cash)
    total_score = 0
    total_sp = (1 if diff == "casual" else 0) + (1 if "extra_skill_point" in (cfg.get("armory_owned") or []) else 0)
    challenges_won = 0

    for h in range(1, n_hives + 1):
        base_score = 1000 + 400 * h + (500 if ch_on else 0) + (3000 if h == n_hives else 0)
        if chaos:
            base_score = int(base_score * 1.25)
        score = int(round(base_score * score_mult))
        total_score += score

        est_kills = 12 + h * 4
        earned_cash = int(round((cash_hive + est_kills * cash_kill) * cash_mult))
        cash = min(wallet_cap, cash + earned_cash)

        if diff == "hardcore":
            sp_gain = sp_hive if (h % 2 == 1) else 0
            if ch_on:
                challenges_won += 1
        else:
            sp_gain = sp_hive
            if ch_on:
                challenges_won += 1
                sp_gain += sp_chal
        total_sp += sp_gain

        ev = [f"HIVE {h}/{n_hives}"]
        if h == n_hives:
            ev.append(f"BOSS: {cfg.get('boss_cryptid', 'breeder').upper()}")
            ev.append(f"EXTRACTION ({cfg.get('extraction_s', 180)}s)")
        rows.append({
            "hive": h,
            "base_score": base_score,
            "relic_count": len(valid_relics),
            "relic_bonus_pct": bonus_pct,
            "score_mult": score_mult,
            "score": score,
            "total_score": total_score,
            "cash": cash,
            "wallet_cap": wallet_cap,
            "skill_points": total_sp,
            "events": ", ".join(ev),
        })

    payout = calculate_teeth_payout(True, n_hives, challenges_won, valid_relics)
    if rows:
        rows[-1]["teeth_payout"] = payout["total_teeth"]
        rows[-1]["teeth_mult"] = teeth_mult
    return rows


# --------------------------------------------------------------------------------------------- Catalog Export
def catalog_dict():
    return {
        "schema": "blackwing_mode_extinction_catalog",
        "version": 2,
        "contract_version": 1,
        "map_profiles": [{"id": k, "label": v} for k, v in MAP_PROFILES],
        "difficulties": [{"id": k, "label": v} for k, v in DIFFICULTIES],
        "classes": [CLASSES[k] for k in CLASS_ORDER],
        "slot_levels": SLOT_LEVELS,
        "prices": PRICES,
        "loadout_slots": LOADOUT_SLOTS,
        "cryptid_tiers": CRYPTID_TIERS,
        "hive_challenges": HIVE_CHALLENGES,
        "craftables": CRAFTABLES,
        "wonder_weapons": WONDER_WEAPONS,
        "chaos_mode": CHAOS_MODE,
        "relics": RELICS,
        "armory_upgrades": ARMORY_UPGRADES,
    }


def export_catalog(path=None):
    p = path or CATALOG_JSON
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(catalog_dict(), fh, indent=2)
        fh.write("\n")
    return p


# --------------------------------------------------------------------------------------------- Front-End Menu Lua (CONTRACT v1)
def _lua_s(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def gen_extinction_lua(cfg=None, contract=None):
    """Generate CONTRACT v1 compliant Extinction front-end Lua (BLACKWING_MENU.TABS, zero new globals).

    Strictly follows CONTRACT sections 1-5:
      * Uses ONLY BLACKWING_MENU.api.getDvar / setDvar (never Engine.SetDvar/GetDvarString).
      * Lobby persistence via kronos_bo6_var: `bwext=...` (11 numbers), `bwteeth=<earned>.<23 bits>`, reads `bwextr=...`
        with 900-char limit and surgical key replacement preserving all other entries.
      * NEVER sets `bw_ext` or `bw_ext_mode` at load (only the Select Match card starts the mode).
      * In-match menu NEVER mutates `bw_ext_st`/`bw_ext_lv`/`bw_ext_sp`: sends `bw_ext_cmd` = `verb|a|b|seq`,
        then displays read-only `bw_ext_st`, `bw_ext_cl`, `bw_ext_lv`, `bw_ext_rdy`, `bw_ext_combo`, `bw_ext_aar`.
      * Shows "no match running" whenever `bw_ext_gsc ~= "running"`.
    """
    relic_rows = [
        f'    {{ id = {_lua_s(r["id"])}, bit = {r["bit"]}, name = {_lua_s(r["name"])}, desc = {_lua_s(r["desc"])} }},'
        for r in RELICS
    ]
    armory_rows = [
        f'    {{ id = {_lua_s(a["id"])}, idx = {i}, name = {_lua_s(a["name"])}, cost = {a["cost_teeth"]}, '
        f'meta_only = {"true" if a["metadata_only"] else "false"} }},'
        for i, a in enumerate(ARMORY_UPGRADES, 1)
    ]
    class_rows = [
        f'    {{ id = {_lua_s(k)}, name = {_lua_s(CLASSES[k]["name"])} }},'
        for k in CLASS_ORDER
    ]

    def slot_lua(slot_name):
        return [
            f'    {{ id = {_lua_s(it["id"])}, name = {_lua_s(it["name"])}, '
            f'req = {ARMORY_UPGRADES.index(ARMORY_BY_ID[it["requires_armory"]]) + 1 if it.get("requires_armory") else 0} }},'
            for it in LOADOUT_SLOTS[slot_name]
        ]

    return "\n".join([
        "-- Blackwing Station: Ghosts Extinction Menus (CONTRACT v1: Lobby, Loadout, Armory, In-Match, After-Action)",
        "-- GENERATED by tools\\mode_extinction.py. Hooks BLACKWING_MENU.TABS + BLACKWING_MENU.VIEW (F7) via KRONOS.onRequire,",
        "-- zero new globals, zero edits to blackwing_menu_post.lua.",
        "do",
        "  local G = _G",
        "  local K = rawget(G, \"KRONOS\")",
        "  local installed = false",
        "  local function install_extinction()",
        "    if installed then return true end",
        "    local M = rawget(G, \"BLACKWING_MENU\")",
        "    if type(M) ~= \"table\" or type(M.TABS) ~= \"table\" or type(M.api) ~= \"table\" then return false end",
        "    for _, tb in ipairs(M.TABS) do",
        "      if type(tb) == \"table\" and tb.name == \"EXTINCTION LOBBY\" then installed = true; return true end",
        "    end",
        "    local api = M.api",
        "    local function getD(k, def)",
        "      if type(api.getDvar) == \"function\" then",
        "        local ok, v = pcall(api.getDvar, k, def)",
        "        if ok and v ~= nil then return tostring(v) end",
        "      end",
        "      return tostring(def or \"\")",
        "    end",
        "    local function setD(k, v)",
        "      if type(api.setDvar) == \"function\" then pcall(api.setDvar, k, tostring(v)) end",
        "    end",
        "    local function status(msg)",
        "      if type(api.setStatus) == \"function\" then pcall(api.setStatus, tostring(msg)) end",
        "    end",
        "    -- kronos_bo6_var surgical key read/write (<= 900 chars, preserves ALL other parts including bare tokens without '=')",
        "    local function kv_get(key)",
        "      local raw = getD(\"kronos_bo6_var\", \"\")",
        "      for part in string.gmatch(raw, \"[^;]+\") do",
        "        local k, v = string.match(part, \"^([^=]+)=(.*)$\")",
        "        if k == key then return v end",
        "      end",
        "      return nil",
        "    end",
        "    local function kv_set(key, val)",
        "      val = tostring(val):gsub(\"[;=\\\"]\", \"\")",
        "      local raw = getD(\"kronos_bo6_var\", \"\")",
        "      local parts, replaced = {}, false",
        "      for part in string.gmatch(raw, \"[^;]+\") do",
        "        local k = string.match(part, \"^([^=]+)=\")",
        "        if k == key then",
        "          parts[#parts + 1] = key .. \"=\" .. val",
        "          replaced = true",
        "        elseif part ~= \"\" then",
        "          parts[#parts + 1] = part",
        "        end",
        "      end",
        "      if not replaced then parts[#parts + 1] = key .. \"=\" .. val end",
        "      local joined = table.concat(parts, \";\") .. \";\"",
        "      if #joined > 900 then status(\"kronos_bo6_var > 900 chars, not saved\"); return false end",
        "      setD(\"kronos_bo6_var\", joined)",
        "      return true",
        "    end",
        "    local function split_char(s, sep)",
        "      local out = {}",
        "      if not s or s == \"\" then return out end",
        "      local pos = 1",
        "      while pos <= #s do",
        "        local a, b = string.find(s, sep, pos, true)",
        "        if a then out[#out + 1] = string.sub(s, pos, a - 1); pos = b + 1",
        "        else out[#out + 1] = string.sub(s, pos); break end",
        "      end",
        "      return out",
        "    end",
        "    local RELICS = {",
        *relic_rows,
        "    }",
        "    local ARMORY = {",
        *armory_rows,
        "    }",
        "    local CLASSES = {",
        *class_rows,
        "    }",
        "    local SLOTS = {",
        "      pistol = {", *slot_lua("pistol"), "      },",
        "      ammo = {", *slot_lua("ammo"), "      },",
        "      team = {", *slot_lua("team_support"), "      },",
        "      strike = {", *slot_lua("strike_package"), "      },",
        "      eq = {", *slot_lua("equalizer"), "      },",
        "    }",
        "    local DIFF_NAMES = { \"Casual\", \"Regular\", \"Hardcore\" }",
        "    local PROF_NAMES = { [0] = \"Auto\", [1] = \"Ghosts Native\", [2] = \"Generic Fallback\" }",
        "    local PHASE_NAMES = { [0] = \"Off\", [1] = \"Carry Drill\", [2] = \"Drilling\", [3] = \"Drill Broken\", [4] = \"Intermission\", [5] = \"Boss\", [6] = \"Extraction\", [7] = \"Escaped\", [8] = \"Failed\" }",
        "    local PAGE_NAMES = { \"1/4 Lobby & Relics\", \"2/4 Create-a-Loadout\", \"3/4 Armory Store\", \"4/4 In-Match & Summary\" }",
        "    local cur_page = 1",
        "    local seq = 0",
        "    local pending_buy = 0",
        "    local cfg = { diff = 2, chaos = 0, prof = 0, relics = 0, class1 = 1, class2 = 0, pistol = 1, ammo = 1, team = 2, strike = 4, eq = 1 }",
        "    local function load_bwext()",
        "      local v = kv_get(\"bwext\")",
        "      if not v then return end",
        "      local p = split_char(v, \"-\")",
        "      if #p >= 11 then",
        "        cfg.diff = tonumber(p[1]) or 2; cfg.chaos = tonumber(p[2]) or 0; cfg.prof = tonumber(p[3]) or 0",
        "        cfg.relics = tonumber(p[4]) or 0; cfg.class1 = tonumber(p[5]) or 1; cfg.class2 = tonumber(p[6]) or 0",
        "        cfg.pistol = tonumber(p[7]) or 1; cfg.ammo = tonumber(p[8]) or 1; cfg.team = tonumber(p[9]) or 2",
        "        cfg.strike = tonumber(p[10]) or 4; cfg.eq = tonumber(p[11]) or 1",
        "      end",
        "    end",
        "    local function save_bwext()",
        "      local s = string.format(\"%d-%d-%d-%d-%d-%d-%d-%d-%d-%d-%d\", cfg.diff, cfg.chaos, cfg.prof, cfg.relics, cfg.class1, cfg.class2, cfg.pistol, cfg.ammo, cfg.team, cfg.strike, cfg.eq)",
        "      kv_set(\"bwext\", s)",
        "    end",
        "    local function has_bit(mask, bit)",
        "      return math.floor(mask / bit) % 2 == 1",
        "    end",
        "    local function toggle_bit(mask, bit)",
        "      if has_bit(mask, bit) then return mask - bit else return mask + bit end",
        "    end",
        "    local function relic_count()",
        "      local n = 0",
        "      for _, r in ipairs(RELICS) do if has_bit(cfg.relics, r.bit) then n = n + 1 end end",
        "      return n",
        "    end",
        "    local function relic_mult_text()",
        "      local n = relic_count()",
        "      return string.format(\"%d/10 (+%d%%, %.1fx)\", n, n * 20, 1.0 + n * 0.2)",
        "    end",
        "    local function read_teeth()",
        "      local raw = kv_get(\"bwteeth\") or \"0.00000000000000000000000\"",
        "      local dot = string.find(raw, \".\", 1, true)",
        "      local earned = tonumber(dot and string.sub(raw, 1, dot - 1) or raw) or 0",
        "      local bits = dot and string.sub(raw, dot + 1) or \"\"",
        "      if #bits < #ARMORY then bits = bits .. string.rep(\"0\", #ARMORY - #bits) end",
        "      local spent = 0",
        "      for i, a in ipairs(ARMORY) do",
        "        if string.sub(bits, i, i) == \"1\" then spent = spent + a.cost end",
        "      end",
        "      return earned, bits, earned - spent",
        "    end",
        "    local function is_owned(idx)",
        "      if idx <= 0 then return true end",
        "      local _, bits = read_teeth()",
        "      return string.sub(bits, idx, idx) == \"1\"",
        "    end",
        "    local function in_match()",
        "      return getD(\"bw_ext_gsc\", \"off\") == \"running\"",
        "    end",
        "    local function buy_armory(idx)",
        "      if in_match() then status(\"Armory purchases are lobby-only\"); return end",
        "      local a = ARMORY[idx]",
        "      local earned, bits, bank = read_teeth()",
        "      if string.sub(bits, idx, idx) == \"1\" then status(a.name .. \" already owned\"); return end",
        "      if bank < a.cost then pending_buy = 0; status(\"Need \" .. tostring(a.cost) .. \" Teeth (bank: \" .. tostring(bank) .. \")\"); return end",
        "      if pending_buy ~= idx then pending_buy = idx; status(\"Press again to buy \" .. a.name .. \" for \" .. tostring(a.cost) .. \" Teeth\"); return end",
        "      pending_buy = 0",
        "      local new_bits = string.sub(bits, 1, idx - 1) .. \"1\" .. string.sub(bits, idx + 1)",
        "      if kv_set(\"bwteeth\", tostring(earned) .. \".\" .. new_bits) then",
        "        status(\"Bought \" .. a.name .. \" (bank: \" .. tostring(bank - a.cost) .. \" Teeth)\")",
        "      end",
        "    end",
        "    local function send_cmd(verb, a, b)",
        "      if not in_match() then status(\"no match running\"); return end",
        "      seq = seq + 1",
        "      setD(\"bw_ext_cmd\", verb .. \"|\" .. tostring(a or 0) .. \"|\" .. tostring(b or 0) .. \"|\" .. tostring(seq))",
        "    end",
        "    local function read_levels()",
        "      if not in_match() then return nil end",
        "      local p = split_char(getD(\"bw_ext_lv\", \"0,0,0,0,0,0\"), \",\")",
        "      return { tonumber(p[1]) or 0, tonumber(p[2]) or 0, tonumber(p[3]) or 0, tonumber(p[4]) or 0, tonumber(p[5]) or 0, tonumber(p[6]) or 0 }",
        "    end",
        "    local function hud_summary()",
        "      if not in_match() then return \"no match running\" end",
        "      local p = split_char(getD(\"bw_ext_st\", \"\"), \"|\")",
        "      if #p < 12 then return \"running\" end",
        "      local ph = PHASE_NAMES[tonumber(p[1]) or 0] or \"?\"",
        "      return string.format(\"%s | Hive %s/%s | Drill %s%% | SP %s | $%s\", ph, p[2], p[3], p[4], p[6], p[7])",
        "    end",
        "    local function aar_summary()",
        "      local raw = in_match() and getD(\"bw_ext_aar\", \"\") or (kv_get(\"bwextr\") or \"\")",
        "      if raw == \"\" then return \"no finished match yet\" end",
        "      local p = split_char(raw, \"-\")",
        "      if #p < 9 then return raw end",
        "      local esc = (tonumber(p[1]) or 0) == 1 and \"ESCAPED\" or \"FAILED\"",
        "      local tail = p[10] and (\" | Bank \" .. p[10] .. \"T\") or \"\"",
        "      return string.format(\"%s | Hives %s/%s | Challenges %s/%s | %s%% | +%sT | %s kills | %ss%s\", esc, p[2], p[3], p[4], p[5], p[6], p[7], p[8], p[9], tail)",
        "    end",
        "    local function rdy_text(idx)",
        "      if not in_match() then return \"no match running\" end",
        "      local p = split_char(getD(\"bw_ext_rdy\", \"0,0,0,0\"), \",\")",
        "      local price = tonumber(p[idx]) or 0",
        "      if price <= 0 then return \"BLOCKED\" end",
        "      return \"$\" .. tostring(price)",
        "    end",
        "    local last_msg_id = 0",
        "    local function radio_text()",
        "      if not in_match() then return \"no match running\" end",
        "      local p = split_char(getD(\"bw_ext_msg\", \"\"), \"|\")",
        "      local n = tonumber(p[1]) or 0",
        "      if n > last_msg_id and p[2] then last_msg_id = n; status(p[2]) end",
        "      return p[2] or \"none\"",
        "    end",
        "    local function combo_text()",
        "      if not in_match() then return \"no match running\" end",
        "      local raw = getD(\"bw_ext_combo\", \"\")",
        "      if raw == \"\" then return \"off\" end",
        "      local p = split_char(raw, \"|\")",
        "      if #p < 2 then return raw end",
        "      return string.format(\"%sx (%sms) %s\", p[1], p[2], p[3] or \"\")",
        "    end",
        "    load_bwext()",
        "    local view_rows = {}",
        "    local function apply_page(p)",
        "      cur_page = ((p - 1) % #PAGE_NAMES) + 1",
        "      for _, r in ipairs(view_rows) do",
        "        if r._page ~= nil then r.lhide = (r._page ~= cur_page) end",
        "      end",
        "      M.sel = 1; M.scroll = 0; M.dirty = true",
        "    end",
        "    local page_item = {",
        "      label = \"Extinction Page\",",
        "      val = function() return PAGE_NAMES[cur_page] end,",
        "      act = function(d) apply_page(cur_page + ((d == -1) and -1 or 1)); status(\"Extinction: \" .. PAGE_NAMES[cur_page]) end,",
        "    }",
        "    -- 1. Pre-Game Extinction Lobby",
        "    local lobby_items = {",
        "      page_item,",
        "      { label = \"Mode (Extinction / Chaos)\", val = function() return cfg.chaos == 1 and \"Chaos Mode\" or \"Extinction\" end,",
        "        act = function() cfg.chaos = (cfg.chaos == 1) and 0 or 1; save_bwext(); status(\"Mode: \" .. (cfg.chaos == 1 and \"Chaos\" or \"Extinction\")) end },",
        "      { label = \"Difficulty\", val = function() return DIFF_NAMES[cfg.diff] or \"Regular\" end,",
        "        act = function(d) cfg.diff = ((cfg.diff - 1 + ((d == -1) and -1 or 1)) % 3) + 1; save_bwext(); status(\"Difficulty: \" .. (DIFF_NAMES[cfg.diff] or \"?\")) end },",
        "      { label = \"Map Profile\", val = function() return PROF_NAMES[cfg.prof] or \"Auto\" end,",
        "        act = function(d) cfg.prof = (cfg.prof + ((d == -1) and -1 or 1)) % 3; save_bwext(); status(\"Map Profile: \" .. (PROF_NAMES[cfg.prof] or \"?\")) end },",
        "      { label = \"Relic Multiplier\", val = relic_mult_text, act = function() status(relic_mult_text()) end },",
        "    }",
        "    for _, r in ipairs(RELICS) do",
        "      lobby_items[#lobby_items + 1] = {",
        "        label = \"Relic: \" .. r.name .. \" (+20%)\",",
        "        desc = r.desc,",
        "        val = function() return has_bit(cfg.relics, r.bit) and \"ON\" or \"OFF\" end,",
        "        act = function() cfg.relics = toggle_bit(cfg.relics, r.bit); save_bwext(); status(r.name .. \": \" .. (has_bit(cfg.relics, r.bit) and \"ON\" or \"OFF\") .. \" | \" .. relic_mult_text()) end,",
        "      }",
        "    end",
        "    -- 2. Create-a-Loadout",
        "    local function cycle_cfg(field, list, slot_idx, blocked_bit, blocked_msg, dir)",
        "      if blocked_bit and has_bit(cfg.relics, blocked_bit) then status(blocked_msg); return end",
        "      local cur = cfg[field] or 1",
        "      local step_dir = (dir == -1) and -1 or 1",
        "      for step = 1, #list do",
        "        local nxt = ((cur - 1 + step * step_dir) % #list) + 1",
        "        if is_owned(list[nxt].req) then",
        "          cfg[field] = nxt; save_bwext()",
        "          if in_match() then send_cmd(\"pick\", slot_idx, nxt) end",
        "          status(field .. \": \" .. list[nxt].name); return",
        "        end",
        "      end",
        "    end",
        "    local loadout_items = {",
        "      { label = \"Primary Class\", val = function() return has_bit(cfg.relics, 8) and \"DISABLED (Mortal)\" or (CLASSES[cfg.class1] and CLASSES[cfg.class1].name or \"?\") end,",
        "        act = function(d) if has_bit(cfg.relics, 8) then status(\"Disabled by Relic: Mortal\"); return end; cfg.class1 = ((cfg.class1 - 1 + ((d == -1) and -1 or 1)) % #CLASSES) + 1; if cfg.class2 == cfg.class1 then cfg.class2 = 0 end; save_bwext(); if in_match() then send_cmd(\"class\", cfg.class1, 0) end; status(\"Class: \" .. CLASSES[cfg.class1].name) end },",
        "      { label = \"2nd Class (Double Class)\", val = function() if not is_owned(1) then return \"LOCKED (1000T)\" end; return cfg.class2 > 0 and CLASSES[cfg.class2].name or \"None\" end,",
        "        act = function(d) if not is_owned(1) then status(\"Unlock Double Class in Armory (1,000 Teeth)\"); return end; local step = (d == -1) and -1 or 1; local n = (cfg.class2 + step) % (#CLASSES + 1); if n == cfg.class1 then n = (n + step) % (#CLASSES + 1) end; cfg.class2 = n; save_bwext(); if in_match() and n > 0 then send_cmd(\"class2\", n, 0) end; status(\"2nd Class: \" .. (n > 0 and CLASSES[n].name or \"None\")) end },",
        "      { label = \"Starting Pistol\", val = function() return SLOTS.pistol[cfg.pistol].name end, act = function(d) cycle_cfg(\"pistol\", SLOTS.pistol, 2, nil, nil, d) end },",
        "      { label = \"Ammo Type\", val = function() return has_bit(cfg.relics, 512) and \"DISABLED\" or SLOTS.ammo[cfg.ammo].name end, act = function(d) cycle_cfg(\"ammo\", SLOTS.ammo, 3, 512, \"Disabled by Earn Your Keep\", d) end },",
        "      { label = \"Team Support\", val = function() return has_bit(cfg.relics, 512) and \"DISABLED\" or SLOTS.team[cfg.team].name end, act = function(d) cycle_cfg(\"team\", SLOTS.team, 4, 512, \"Disabled by Earn Your Keep\", d) end },",
        "      { label = \"Strike Package\", val = function() return has_bit(cfg.relics, 128) and \"BLOCKED\" or SLOTS.strike[cfg.strike].name end, act = function(d) cycle_cfg(\"strike\", SLOTS.strike, 5, 128, \"Blocked by No Machines\", d) end },",
        "      { label = \"Equalizer\", val = function() return has_bit(cfg.relics, 128) and \"BLOCKED\" or SLOTS.eq[cfg.eq].name end, act = function(d) cycle_cfg(\"eq\", SLOTS.eq, 6, 128, \"Blocked by No Machines\", d) end },",
        "    }",
        "    -- 3. Armory Teeth Store (lobby-only, bank = earned - owned)",
        "    local armory_items = {",
        "      { label = \"Teeth Bank\", val = function() local e, _, b = read_teeth(); return tostring(b) .. \" Teeth (earned \" .. tostring(e) .. \")\" end, act = function() status(\"Earn Teeth from Hives, Challenges & Relics\") end },",
        "    }",
        "    for _, a in ipairs(ARMORY) do",
        "      armory_items[#armory_items + 1] = {",
        "        label = a.name .. (a.meta_only and \" [meta]\" or \"\"),",
        "        val = function() if is_owned(a.idx) then return \"OWNED\" end; if pending_buy == a.idx then return \"CONFIRM (\" .. tostring(a.cost) .. \"T)\" end; return tostring(a.cost) .. \" Teeth\" end,",
        "        act = function() buy_armory(a.idx) end,",
        "      }",
        "    end",
        "    -- 4. In-Match Upgrades (sends bw_ext_cmd only; displays GSC-owned bw_ext_st/lv) & 5. After-Action Summary",
        "    local function lv_text(slot_idx)",
        "      local lvs = read_levels()",
        "      if not lvs then return \"no match running\" end",
        "      return tostring(lvs[slot_idx] or 0) .. \"/4\"",
        "    end",
        "    local match_items = {",
        "      { label = \"HUD Status\", val = hud_summary, act = function() status(hud_summary()) end },",
        "      { label = \"Active Challenge\", val = function() return in_match() and getD(\"bw_ext_cl\", \"none\") or \"no match running\" end, act = function() status(in_match() and getD(\"bw_ext_cl\", \"none\") or \"no match running\") end },",
        "      { label = \"Chaos Combo\", val = combo_text, act = function() status(combo_text()) end },",
        "      { label = \"Radio\", val = radio_text, act = function() status(radio_text()) end },",
        "      { label = \"Upgrade Class\", val = function() return lv_text(1) end, act = function() send_cmd(\"up\", 1, 0) end },",
        "      { label = \"Upgrade Pistol\", val = function() return lv_text(2) end, act = function() send_cmd(\"up\", 2, 0) end },",
        "      { label = \"Upgrade Ammo\", val = function() return lv_text(3) end, act = function() send_cmd(\"up\", 3, 0) end },",
        "      { label = \"Upgrade Team Support\", val = function() return lv_text(4) end, act = function() send_cmd(\"up\", 4, 0) end },",
        "      { label = \"Upgrade Strike Package\", val = function() return lv_text(5) end, act = function() send_cmd(\"up\", 5, 0) end },",
        "      { label = \"Upgrade Equalizer\", val = function() return lv_text(6) end, act = function() send_cmd(\"up\", 6, 0) end },",
        "      { label = \"Deploy Ammo Crate\", val = function() return rdy_text(1) end, act = function() send_cmd(\"use\", 3, 0) end },",
        "      { label = \"Deploy Team Support\", val = function() return rdy_text(2) end, act = function() send_cmd(\"use\", 4, 0) end },",
        "      { label = \"Call Strike Package\", val = function() return rdy_text(3) end, act = function() send_cmd(\"use\", 5, 0) end },",
        "      { label = \"Deploy Equalizer\", val = function() return rdy_text(4) end, act = function() send_cmd(\"use\", 6, 0) end },",
        "      { label = \"Drop Cash ($500)\", val = function() return in_match() and \"$500\" or \"no match running\" end, act = function() send_cmd(\"cash\", 500, 0) end },",
        "      { label = \"Craft Sticky Flare\", val = function() return in_match() and \"$750\" or \"no match running\" end, act = function() send_cmd(\"craft\", 1, 0) end },",
        "      { label = \"Skip Intermission\", val = function() return in_match() and \"Ready\" or \"no match running\" end, act = function() send_cmd(\"skip\", 0, 0) end },",
        "      { label = \"After-Action Summary\", val = aar_summary, act = function() status(aar_summary()) end },",
        "    }",
        "    M.TABS[#M.TABS + 1] = { name = \"EXTINCTION LOBBY\", items = lobby_items }",
        "    M.TABS[#M.TABS + 1] = { name = \"EXT LOADOUT\", items = loadout_items }",
        "    M.TABS[#M.TABS + 1] = { name = \"EXT ARMORY\", items = armory_items }",
        "    M.TABS[#M.TABS + 1] = { name = \"EXT IN-MATCH\", items = match_items }",
        "    -- Build F7 M.VIEW rows pointing at our 4 M.TABS entries (1 tab = 8 total tabs <= 1600px, switcher cycles 4 pages)",
        "    view_rows[#view_rows + 1] = { \"EXTINCTION LOBBY\", \"Extinction Page\", \"Extinction Page\", \"Left / Right switches between Lobby & Relics, Loadout, Armory Store, and In-Match & Summary.\", \"cycle\", lhide = false }",
        "    local function add_view_rows(tab_name, list, page_idx, skip_first, default_desc, default_kind)",
        "      for i, it in ipairs(list) do",
        "        if not (skip_first and i == 1) then",
        "          view_rows[#view_rows + 1] = { tab_name, it.label, it.label, it.desc or default_desc, default_kind, _page = page_idx, lhide = (page_idx ~= cur_page) }",
        "        end",
        "      end",
        "    end",
        "    add_view_rows(\"EXTINCTION LOBBY\", lobby_items, 1, true, \"Pre-game Extinction lobby option or Prestige Relic (+20% Score & Teeth).\", \"toggle\")",
        "    add_view_rows(\"EXT LOADOUT\", loadout_items, 2, false, \"Create-a-Loadout slot (saved to kronos_bo6_var; in match sends bw_ext_cmd).\", \"cycle\")",
        "    add_view_rows(\"EXT ARMORY\", armory_items, 3, false, \"Permanent Teeth Armory upgrade (lobby-only, press twice to buy).\", \"button\")",
        "    add_view_rows(\"EXT IN-MATCH\", match_items, 4, false, \"Live Extinction match status, Skill Point upgrade, deployable, or summary.\", \"button\")",
        "    local ext_view_tab = { id = \"extinction\", title = \"EXTINCTION\", rows = view_rows }",
        "    local function attach_view()",
        "      if type(M.VIEW) ~= \"table\" then return end",
        "      for _, vt in ipairs(M.VIEW) do",
        "        if type(vt) == \"table\" and vt.id == \"extinction\" then return end",
        "      end",
        "      M.VIEW[#M.VIEW + 1] = ext_view_tab",
        "      if M.panel and type(M.drop) == \"function\" then pcall(M.drop) end",
        "      M.dirty = true",
        "    end",
        "    attach_view()",
        "    if type(M.applyLayout) == \"function\" and not M._extLayoutWrap then",
        "      local orig_layout = M.applyLayout",
        "      M._extLayoutWrap = true",
        "      M.applyLayout = function(...)",
        "        local ok = orig_layout(...)",
        "        attach_view()",
        "        return ok",
        "      end",
        "    end",
        "    -- Honour main menu EXTINCTION pick (_G.BLACKWING_EXTINCTION_PICK.active from staged/extinction_main_menu_1225)",
        "    local function focus_if_picked()",
        "      local pk = rawget(G, \"BLACKWING_EXTINCTION_PICK\")",
        "      if type(pk) == \"table\" and pk.active == true and type(M.VIEW) == \"table\" then",
        "        for i, vt in ipairs(M.VIEW) do",
        "          if type(vt) == \"table\" and vt.id == \"extinction\" then",
        "            M.tab = i; apply_page(in_match() and 4 or 1); break",
        "          end",
        "        end",
        "      end",
        "    end",
        "    if type(M.openFromTile) == \"function\" and not M._extOpenWrap then",
        "      local orig_open = M.openFromTile",
        "      M._extOpenWrap = true",
        "      M.openFromTile = function(...)",
        "        orig_open(...)",
        "        focus_if_picked()",
        "      end",
        "    end",
        "    if type(M.syncFromDvars) == \"function\" and not M._extSyncWrap then",
        "      local orig_sync = M.syncFromDvars",
        "      M._extSyncWrap = true",
        "      M.syncFromDvars = function(...)",
        "        orig_sync(...)",
        "        if M.open then focus_if_picked() end",
        "      end",
        "    end",
        "    installed = true",
        "    return true",
        "  end",
        "  local okI, done = pcall(install_extinction)",
        "  if not (okI and done) and type(K) == \"table\" and type(K.onRequire) == \"function\" then",
        "    K.onRequire(function() if not installed then pcall(install_extinction) end end)",
        "  end",
        "end",
        "",
    ])
