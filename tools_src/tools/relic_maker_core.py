"""Blackwing RELIC MAKER - data side (main pc helper RELIC MAKER, 11-29). The window is relic_maker.pyw.

data\\relics\\relics.json is the one source of truth for the relics the Relic Maker owns. "Write to mod" turns it into
  mods\\blackwing_menu\\scripts\\zm_blackwing_relics.gsc      data-driven effects of the EQUIPPED relics. Always in the mod,
                                                            but it does nothing until it is switched on (see SWITCH).
  data\\relics\\build\\blackwing_relicmaker_post.lua          the picker rows (BLACKWING_RELICMAKER.sections, the
                                                            native-page sharedRows shape). Copied into mods\\...\\lua only
                                                            while the switch is ON ("Test in BO7"), removed when OFF.
What a relic is (BO3 "relics" / holocrons / curses = BO6/BO7-style difficulty modifiers): id, name, map, points
(Grim 1 / Sinister 2 / Wicked 3; an easier one may be 0 = Blessing), description, how to unlock (EE step or challenge;
an EE Maker step id from data\\ee\\ when that folder exists), the effect when equipped (one of EFFECTS below, which the GSC
really does), icon (bare image name from mods\\blackwing_menu\\images), owner-voice video note (later).
Owners: "relic_maker" rows are applied by zm_blackwing_relics.gsc (dvar bw_rm_<id> 1 = equipped). "holocrons" rows are
the 39 Cursed Holocrons, already applied by zm_blackwing_parity_holocrons.gsc (dvar outbreak_relic_<id>): listed here
so the catalog is complete, never generated twice. "modes" rows are the 3 F7 relics in zm_blackwing_modes.gsc.
Owner rule (11-28): nothing is locked. "How to unlock" is the challenge text shown to players; every relic can be
equipped freely.

SWITCH (zm_blackwing_relics.gsc, first that applies): dvar bw_relics "1" on / "0" off (the RELIC MAKER row in BO7
Settings), else the store file cod25\\kronos\\blackwing_relics\\settings.json values.run = 1. Default = OFF.

Command line:
  py -3.12 relic_maker_core.py --seed          (re)make data\\relics\\relics.json from the live catalog (only if missing,
                                               or with --force)
  py -3.12 relic_maker_core.py --check         validate + stage + lupa + acts compile, change nothing
  py -3.12 relic_maker_core.py --write         the same, then back up and write the GSC into the mod
  py -3.12 relic_maker_core.py on|off|status   the in-game switch (store file + picker Lua in the mod)
"""
import copy
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import bw_paths
    KRONOS = bw_paths.kronos()
    WORKBENCH = bw_paths.workbench()
    BACKUP_ROOT = os.environ.get("BW_RELICMAKER_BACKUP") or bw_paths.backups()
    ACTS = bw_paths.acts()
    BO3 = bw_paths.bo3_project() if hasattr(bw_paths, "bo3_project") else None
except ImportError:  # pragma: no cover
    bw_paths = None
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
    WORKBENCH = os.path.dirname(HERE)
    BACKUP_ROOT = os.environ.get("BW_RELICMAKER_BACKUP") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups")
    ACTS = os.path.join(KRONOS, "tools", "acts.exe")
    BO3 = None
if not BO3:
    BO3 = os.path.join(os.path.expanduser("~"), "Desktop", "zm_battlefront_outbreak", "zm_battlefront_outbreak")

MOD = os.path.join(KRONOS, "mods", "blackwing_menu")
GSC = os.path.join(MOD, "gsc_src", "zm_blackwing_relics.gsc")  # GSC 64 LIMIT: sources, gsc_bundle.py bundles them
LUA_NAME = "blackwing_relicmaker_post.lua"
LUA_LIVE = os.path.join(MOD, "lua", LUA_NAME)
LUA_CATALOG = os.path.join(MOD, "lua", "blackwing_relic_catalog_post.lua")
LUA_MENU = os.path.join(MOD, "lua", "blackwing_menu_post.lua")
LUA_PAGES = os.path.join(MOD, "lua", "blackwing_native_pages_post.lua")
IMAGES = os.path.join(MOD, "images")
RELIC_DIR = os.path.join(WORKBENCH, "data", "relics")
RELICS_JSON = os.path.join(RELIC_DIR, "relics.json")
BUILD_DIR = os.path.join(RELIC_DIR, "build")
LUA_BUILD = os.path.join(BUILD_DIR, LUA_NAME)
EE_DIR = os.path.join(WORKBENCH, "data", "ee")
STORE_DIR = os.path.join(KRONOS, "blackwing_relics")
STORE = os.path.join(STORE_DIR, "settings.json")
LOG = os.path.join(os.path.dirname(KRONOS), "poi_reg.log")
SHARED_GLOBAL = "BLACKWING_RELICMAKER"

TIERS = {0: "Blessing", 1: "Grim", 2: "Sinister", 3: "Wicked"}   # BO7's own (stock) relic classes
DIFFICULTY_RGB = {"easy": "#4ade80", "medium": "#fbbf24", "hard": "#f87171"}
STOCK_TIER_DIFFICULTY = {0: "easy", 1: "medium", 2: "medium", 3: "hard"}
STOCK_TIER_RGB = {points: DIFFICULTY_RGB[band] for points, band in STOCK_TIER_DIFFICULTY.items()}
# CUSTOM CURSE TIERS (12-01, claude-relic-tiers): the owner's own tiers after Wicked, kept in relics.json "tiers":
#   {"id", "num" (4..99, the order), "name", "color" "#rrggbb", "icon" (an image that is already in
#    mods\blackwing_menu\images - the 512 image budget: never a new one), "points" (1..20, what a relic in it counts),
#    "difficulty": {"zombie_health" x, "zombie_damage" x, "zombie_speed" "" | "sprint" | "super_sprint"},
#    "reward": {"points" x, "xp" x, "salvage" x}, "note"}
# A relic joins one with "tier": <id> (only owner relic_maker: the holocrons' points live in their own GSC + Lua); its
# "points" are then kept equal to the tier's. BO7's own tier math (ZMRELIC, omnvar ui_zm_relic_tier 0..3, see
# docs\relic_custom_tiers.md) is never changed: custom tiers are ours, applied by zm_blackwing_relics.gsc.
SPEEDS = ("", "sprint", "super_sprint")
SPEED_LABEL = {"": "stock speed", "sprint": "every zombie sprints", "super_sprint": "every zombie super-sprints"}
TIER_DIFF = {"zombie_health": ("Zombie health x", 0.25, 10.0), "zombie_damage": ("Zombie hits on you x", 0.1, 10.0)}
TIER_REWARD = {"points": ("Points (Essence) x", 0.1, 10.0), "xp": ("Rank XP x", 1.0, 10.0),
               "salvage": ("Salvage x", 0.1, 10.0)}
MAX_CUSTOM_TIERS = 12
TIER_ICON_PREFIXES = ("bw_tier_", "bw_holo_")
OWNERS = ("relic_maker", "holocrons", "modes")
UNLOCK_TYPES = ("challenge", "ee_step", "trial", "free")

# effect type -> what it means. value: "flag" (always 1), "mult" (x, 0.05..5), "int" (lo..hi), "pct" (1..90).
# gsc False = shown in the menu as a preview only (the GSC hook lives in another file / does not exist yet).
EFFECTS = {
    "zombie_damage_mult":   dict(label="Zombies take x damage", value="mult", gsc=True,
                                 help="0.8 = zombies take 20% less damage (harder); 1.25 = 25% more (easier)"),
    "headshot_only":        dict(label="Bullets only hurt on the head", value="flag", gsc=True, help="body shots do nothing"),
    "melee_no_damage":      dict(label="Knife / melee does no damage", value="flag", gsc=True, help=""),
    "explosive_damage_mult": dict(label="Fire + explosions do x damage", value="mult", gsc=True, help="0.5 = half"),
    "points_mult":          dict(label="Points earned x", value="mult", gsc=True,
                                 help="0.75 = 25% fewer (paid back at the next round start); 1.5 = 50% more"),
    "start_no_points":      dict(label="The match starts with no points", value="flag", gsc=True, help=""),
    "bonus_start_points":   dict(label="Extra points at the start", value="int", lo=1, hi=100000, gsc=True,
                                 help="easier: given once at the first round"),
    "max_health_cap":       dict(label="Max health at most", value="int", lo=10, hi=1000, gsc=True,
                                 help="health is held at this number or less"),
    "player_damage_mult":   dict(label="Zombie hits do x damage to you", value="mult", gsc=True,
                                 help="2 = double (harder); 0.5 = half (easier). Measured from health drops."),
    "zombies_sprint":       dict(label="Every zombie sprints", value="flag", gsc=True, help=""),
    "no_powerups":          dict(label="No power-ups", value="flag", gsc=True, help="every dropped power-up is removed"),
    "no_jump":              dict(label="No jumping", value="flag", gsc=True, help="Force Jump (bw_force_jump) wins"),
    "no_mystery_box":       dict(label="No Mystery Box", value="flag", gsc=True, help="boxes hidden at the first round"),
    "extra_ammo_per_shot":  dict(label="Each shot uses n more bullets", value="int", lo=1, hi=5, gsc=True, help=""),
    "round_points_tax":     dict(label="Pay n% of your points each round", value="pct", gsc=True, help=""),
    "max_ammo_each_round":  dict(label="Max Ammo at every round start", value="flag", gsc=True, help="easier"),
    "free_perk_at_start":   dict(label="One free random perk at the start", value="flag", gsc=True, help="easier"),
    "still_health_drain":   dict(label="Standing still costs n health", value="int", lo=1, hi=50, gsc=True,
                                 help="after 2 s still, n health every half second (never below 10)"),
    "move_speed_mult":      dict(label="Move speed x", value="mult", gsc=True,
                                 help="0.95 = you move 5% slower, on top of perk speed"),
    "perk_cap":             dict(label="Perks at most", value="int", lo=1, hi=20, gsc=True,
                                 help="the lowest limit wins (relic, holocron, PERK LIMIT row)"),
    "zombie_spawn_rate":    dict(label="Zombies spawn faster x", value="mult", gsc=True,
                                 help="1.4 = 40% faster"),
    # 12-03: the 66 hunt relics have one type each (data\relics\hunt.json). text = the card text, {v} = the number; it has to fit
    # two lines of 31 letters. bo7_only = no BO3 version (relic_bo3_export.py leaves these relics out).
    "armor_melt": dict(label="A hit burns all armor", value="flag", gsc=True, bo7_only=True, default=1,
        text="Any hit burns off all the armor you have", help=""),
    "blackout": dict(label="Every n seconds your screen goes black for 2 seconds", value="int", lo=20, hi=600, gsc=True, bo7_only=True, default=60,
        text="Every {v} seconds your screen goes black for 2 seconds", help="seconds between two"),
    "perk_sick": dict(label="A new perk leaves n health", value="int", lo=1, hi=100, gsc=True, bo7_only=True, default=20,
        text="Every new perk makes you sick and leaves you with {v} health", help="health that is left"),
    "slow_backwards": dict(label="Walking backwards is very slow", value="flag", gsc=True, bo7_only=True, default=1,
        text="Walking backwards is very slow", help=""),
    "door_toll": dict(label="Opening a door also takes n% of the points you have left", value="pct", gsc=True, bo7_only=True, default=50,
        text="Opening a door also takes {v}% of the points you have left", help="percent of the points left"),
    "buy_hurts": dict(label="Everything you buy also costs n health", value="int", lo=1, hi=90, gsc=True, bo7_only=True, default=40,
        text="Everything you buy also costs {v} health", help="health (never below 10)"),
    "gun_overheat": dict(label="Fire for over 2 seconds and your gun jams for n seconds", value="int", lo=1, hi=10, gsc=True, bo7_only=True, default=3,
        text="Fire for over 2 seconds and your gun jams for {v} seconds", help="seconds the gun is jammed"),
    "down_team_broke": dict(label="When a player goes down, the whole team loses all points", value="flag", gsc=True, bo7_only=True, default=1,
        text="When a player goes down, the whole team loses all points", help=""),
    "one_spare_mag": dict(label="Your guns hold only one spare magazine", value="flag", gsc=True, bo7_only=True, default=1,
        text="Your guns hold only one spare magazine", help=""),
    "gun_burns_up": dict(label="A gun is ash after n shots. The last gun only loses ammo", value="int", lo=60, hi=5000, gsc=True, bo7_only=True, default=350,
        text="A gun is ash after {v} shots. The last gun only loses ammo", help="shots one gun can fire"),
    "kill_costs_health": dict(label="Every kill costs you n health", value="int", lo=1, hi=50, gsc=True, bo7_only=True, default=8,
        text="Every kill costs you {v} health", help="health (never below 10)"),
    "ads_blur": dict(label="Aiming makes everything blurry", value="flag", gsc=True, bo7_only=True, default=1,
        text="Aiming makes everything blurry", help=""),
    "no_early_points": dict(label="No points in the first n seconds of every round", value="int", lo=5, hi=120, gsc=True, bo7_only=True, default=20,
        text="No points in the first {v} seconds of every round", help="seconds"),
    "landing_stop": dict(label="After a jump you can hardly walk for n second", value="int", lo=1, hi=5, gsc=True, bo7_only=True, default=1,
        text="After a jump you can hardly walk for {v} second", help="seconds"),
    "spin_around": dict(label="Every n seconds you are turned around", value="int", lo=10, hi=600, gsc=True, bo7_only=True, default=30,
        text="Every {v} seconds you are turned around", help="seconds between two"),
    "sprint_costs_health": dict(label="Sprinting costs n health a second", value="int", lo=1, hi=20, gsc=True, bo7_only=True, default=3,
        text="Sprinting costs {v} health a second", help="health a second (never below 20)"),
    "coin_flip": dict(label="Each round flips a coin: win n points or lose half", value="int", lo=100, hi=5000, gsc=True, bo7_only=True, default=500,
        text="Each round flips a coin: win {v} points or lose half", help="points you can win"),
    "far_immune": dict(label="Zombies more than n meters away take no damage", value="int", lo=3, hi=50, gsc=True, bo7_only=True, default=10,
        text="Zombies more than {v} meters away take no damage", help="meters"),
    "comet": dict(label="Every n seconds a comet falls on you: move or lose 80 health", value="int", lo=10, hi=600, gsc=True, bo7_only=True, default=45,
        text="Every {v} seconds a comet falls on you: move or lose 80 health", help="seconds between two. 2 seconds to move away, 80 health, never kills"),
    "unwatched_zombies": dict(label="Zombies that nobody looks at run at full speed", value="flag", gsc=True, bo7_only=True, default=1,
        text="Zombies that nobody looks at run at full speed", help=""),
    "lift_off": dict(label="Every n seconds you fly up and cannot shoot until you land", value="int", lo=5, hi=600, gsc=True, bo7_only=True, default=15,
        text="Every {v} seconds you fly up and cannot shoot until you land", help="seconds between two"),
    "shrinking_health": dict(label="Every hit lowers your max health by n, down to 40", value="int", lo=1, hi=50, gsc=True, bo7_only=True, default=10,
        text="Every hit lowers your max health by {v}, down to 40", help="health a hit, for the rest of the match"),
    "reload_pause": dict(label="After a reload you cannot shoot for n second", value="int", lo=1, hi=5, gsc=True, bo7_only=True, default=1,
        text="After a reload you cannot shoot for {v} second", help="seconds"),
    "new_gun_no_ammo": dict(label="Every new gun comes with no spare ammo", value="flag", gsc=True, bo7_only=True, default=1,
        text="Every new gun comes with no spare ammo", help=""),
    "swap_dump": dict(label="Swapping guns empties the magazine of the old gun", value="flag", gsc=True, bo7_only=True, default=1,
        text="Swapping guns empties the magazine of the old gun", help=""),
    "pay_later": dict(label="You get the points you earn when the next round starts", value="flag", gsc=True, bo7_only=True, default=1,
        text="You get the points you earn when the next round starts", help=""),
    "red_light": dict(label="Every n seconds: stand still for 3 seconds or lose 30 health", value="int", lo=10, hi=600, gsc=True, bo7_only=True, default=30,
        text="Every {v} seconds: stand still for 3 seconds or lose 30 health", help="seconds between two (never kills)"),
    "echo_hit": dict(label="Every hit comes back n seconds later for half the damage", value="int", lo=1, hi=30, gsc=True, bo7_only=True, default=3,
        text="Every hit comes back {v} seconds later for half the damage", help="seconds later (never kills)"),
    "kill_tempo": dict(label="You do half damage if you have no kill in the last n seconds", value="int", lo=1, hi=60, gsc=True, bo7_only=True, default=5,
        text="You do half damage if you have no kill in the last {v} seconds", help="seconds"),
    "rewind": dict(label="Every n seconds you go back to where you were 10 seconds ago", value="int", lo=20, hi=600, gsc=True, bo7_only=True, default=60,
        text="Every {v} seconds you go back to where you were 10 seconds ago", help="seconds between two"),
    "zombie_radiation": dict(label="A zombie closer than 2.5 meters costs n health a second", value="int", lo=1, hi=50, gsc=True, bo7_only=True, default=5,
        text="A zombie closer than 2.5 meters costs {v} health a second", help="health a second (never kills)"),
    "round_clock": dict(label="n seconds into a round you start to lose 5 health a second", value="int", lo=20, hi=900, gsc=True, bo7_only=True, default=90,
        text="{v} seconds into a round you start to lose 5 health a second", help="seconds before it starts (never below 10)"),
    "third_hit_heals": dict(label="Every 3rd hit heals the zombie instead of hurting it", value="int", lo=2, hi=10, gsc=True, bo7_only=True, default=3,
        text="Every 3rd hit heals the zombie instead of hurting it", help="every how many hits"),
    "no_slide": dict(label="You cannot slide", value="flag", gsc=True, bo7_only=True, default=1,
        text="You cannot slide", help=""),
    "whistle_sprint": dict(label="Every n seconds all zombies sprint for 8 seconds", value="int", lo=15, hi=600, gsc=True, bo7_only=True, default=60,
        text="Every {v} seconds all zombies sprint for 8 seconds", help="seconds between two"),
    "misfire": dict(label="1 bullet in n does nothing", value="int", lo=2, hi=20, gsc=True, bo7_only=True, default=6,
        text="1 bullet in {v} does nothing", help="1 in how many"),
    "no_ads": dict(label="You cannot aim down the sights", value="flag", gsc=True, bo7_only=True, default=1,
        text="You cannot aim down the sights", help=""),
    "kill_fee": dict(label="Every 10th kill costs you n points", value="int", lo=10, hi=5000, gsc=True, bo7_only=True, default=300,
        text="Every 10th kill costs you {v} points", help="points"),
    "round_ammo_loss": dict(label="Every round one of your guns loses all its spare ammo", value="flag", gsc=True, bo7_only=True, default=1,
        text="Every round one of your guns loses all its spare ammo", help=""),
    "hurt_weak": dict(label="The less health you have, the less damage you do", value="flag", gsc=True, bo7_only=True, default=1,
        text="The less health you have, the less damage you do", help=""),
    "bell_no_shoot": dict(label="Every n seconds a bell rings: nobody can shoot for 4 seconds", value="int", lo=10, hi=600, gsc=True, bo7_only=True, default=45,
        text="Every {v} seconds a bell rings: nobody can shoot for 4 seconds", help="seconds between two"),
    "perk_rot": dict(label="Every n rounds one of your perks rots away", value="int", lo=1, hi=20, gsc=True, bo7_only=True, default=3,
        text="Every {v} rounds one of your perks rots away", help="every how many rounds"),
    "three_hits_down": dict(label="3 hits within n seconds and you go down", value="int", lo=1, hi=30, gsc=True, bo7_only=True, default=5,
        text="3 hits within {v} seconds and you go down", help="seconds"),
    "killed_twice": dict(label="Every zombie has to be killed twice", value="flag", gsc=True, bo7_only=True, default=1,
        text="Every zombie has to be killed twice", help=""),
    "first_hit": dict(label="The first hit of every round leaves you with n health", value="int", lo=1, hi=100, gsc=True, bo7_only=True, default=10,
        text="The first hit of every round leaves you with {v} health", help="health that is left"),
    "points_leak": dict(label="Over 500 points you lose n points every second", value="int", lo=1, hi=500, gsc=True, bo7_only=True, default=5,
        text="Over 500 points you lose {v} points every second", help="points a second"),
    "limbs_immune": dict(label="Bullets in the arms and legs do nothing", value="flag", gsc=True, bo7_only=True, default=1,
        text="Bullets in the arms and legs do nothing", help=""),
    "invisible_zombies": dict(label="1 zombie in n is invisible", value="int", lo=2, hi=50, gsc=True, bo7_only=True, default=5,
        text="1 zombie in {v} is invisible", help="1 in how many"),
    "start_debt": dict(label="The first n points you earn go to the temple", value="int", lo=100, hi=100000, gsc=True, bo7_only=True, default=3000,
        text="The first {v} points you earn go to the temple", help="points"),
    "mag_dump": dict(label="A reload throws away the bullets left in the magazine", value="flag", gsc=True, bo7_only=True, default=1,
        text="A reload throws away the bullets left in the magazine", help=""),
    "oni_zombies": dict(label="1 zombie in n is an Oni: fast, 4x health, 200 extra points", value="int", lo=2, hi=50, gsc=True, bo7_only=True, default=8,
        text="1 zombie in {v} is an Oni: fast, 4x health, 200 extra points", help="1 in how many"),
    "crouch_reload": dict(label="You can only reload while you crouch or lie down", value="flag", gsc=True, bo7_only=True, default=1,
        text="You can only reload while you crouch or lie down", help=""),
    "bleed_until_kill": dict(label="After a hit you lose n health a second until you get a kill", value="int", lo=1, hi=30, gsc=True, bo7_only=True, default=3,
        text="After a hit you lose {v} health a second until you get a kill", help="health a second (never kills)"),
    "back_hits": dict(label="A hit from behind leaves you with 1 health", value="flag", gsc=True, bo7_only=True, default=1,
        text="A hit from behind leaves you with 1 health", help=""),
    "fear_no_shoot": dict(label="You cannot shoot while n zombies are within 3 meters", value="int", lo=1, hi=20, gsc=True, bo7_only=True, default=3,
        text="You cannot shoot while {v} zombies are within 3 meters", help="zombies"),
    "first_bullet_nothing": dict(label="The first hit on every zombie does nothing", value="flag", gsc=True, bo7_only=True, default=1,
        text="The first hit on every zombie does nothing", help=""),
    "powerup_slow": dict(label="Picking up a power-up makes you slow for n seconds", value="int", lo=1, hi=30, gsc=True, bo7_only=True, default=5,
        text="Picking up a power-up makes you slow for {v} seconds", help="seconds"),
    "points_max": dict(label="You cannot hold more than n points", value="int", lo=1000, hi=1000000, gsc=True, bo7_only=True, default=15000,
        text="You cannot hold more than {v} points", help="points"),
    "heavy_points": dict(label="With more than n points on you, you are slow", value="int", lo=500, hi=1000000, gsc=True, bo7_only=True, default=5000,
        text="With more than {v} points on you, you are slow", help="points"),
    "hit_freeze": dict(label="A hit makes you half as fast for n seconds", value="int", lo=1, hi=15, gsc=True, bo7_only=True, default=3,
        text="A hit makes you half as fast for {v} seconds", help="seconds"),
    "price_up": dict(label="Everything you buy costs n% more", value="pct", gsc=True, bo7_only=True, default=25,
        text="Everything you buy costs {v}% more", help="percent"),
    "shot_costs_health": dict(label="Every shot costs you n health", value="int", lo=1, hi=20, gsc=True, bo7_only=True, default=1,
        text="Every shot costs you {v} health", help="health a shot (never below 10)"),
    "pack_guard": dict(label="Zombies next to another zombie take a third of the damage", value="flag", gsc=True, bo7_only=True, default=1,
        text="Zombies next to another zombie take a third of the damage", help=""),
    "tomb_spawn": dict(label="For every n zombies you kill, a new one climbs out right there", value="int", lo=2, hi=50, gsc=True, bo7_only=True, default=4,
        text="For every {v} zombies you kill, a new one climbs out right there", help="kills"),
    "still_to_shoot": dict(label="Bullets only hurt zombies while you stand still", value="flag", gsc=True, bo7_only=True, default=1,
        text="Bullets only hurt zombies while you stand still", help=""),
    "old_zombies": dict(label="After n seconds a zombie is bulletproof: use knife or bombs", value="int", lo=5, hi=600, gsc=True, bo7_only=True, default=30,
        text="After {v} seconds a zombie is bulletproof: use knife or bombs", help="seconds (not while the knife is off too)"),
    "custom":               dict(label="Custom (another script does it)", value="none", gsc=False, help=""),
}

# the stock catalog's 18 texts -> effect (blackwing_relic_catalog_post.lua)
STOCK_DESC = {
    "Zombies take 10% less damage": ("zombie_damage_mult", 0.9),
    "Zombies take 20% less damage": ("zombie_damage_mult", 0.8),
    "10% fewer points": ("points_mult", 0.9),
    "25% fewer points": ("points_mult", 0.75),
    "You move 5% slower": ("move_speed_mult", 0.95),
    "No power-ups drop from kills": ("no_powerups", 1),
    "Every zombie sprints": ("zombies_sprint", 1),
    "Bullets only hurt zombies on the head": ("headshot_only", 1),
    "Zombie hits do 50% more damage": ("player_damage_mult", 1.5),
    "Zombie hits do 100% more damage": ("player_damage_mult", 2.0),
    "125 max health": ("max_health_cap", 125),
    "75 max health": ("max_health_cap", 75),
    "Your knife does no damage": ("melee_no_damage", 1),
    "The match starts with no points": ("start_no_points", 1),
    "Zombies spawn 40% faster": ("zombie_spawn_rate", 1.4),
    "Zombies spawn 60% faster": ("zombie_spawn_rate", 1.6),
    "4 perks at most": ("perk_cap", 4),
    "2 perks at most": ("perk_cap", 2),
}
# the holocrons the parity GSC applies -> the nearest effect type (documentation only; owner = holocrons)
HOLO_EFFECT = {
    "fracture": ("headshot_only", 1), "dragon_wings": ("no_powerups", 1), "bolt": ("perk_cap", 4),
    "jawa_tax": ("points_mult", 0.9), "blockade": ("no_mystery_box", 1), "bantha": ("move_speed_mult", 0.95),
    "hutt_debt": ("round_points_tax", 10), "tusken": ("zombie_damage_mult", 0.9), "sith_wound": ("max_health_cap", 75),
    "executor": ("zombie_damage_mult", 0.5), "mouse_droid": ("start_no_points", 1),
    "darksaber": ("zombie_damage_mult", 0.75), "starkiller": ("points_mult", 0.5), "dagobah": ("move_speed_mult", 0.85),
    "malachor": ("perk_cap", 2), "rancor": ("melee_no_damage", 1), "sith_eternal": ("zombies_sprint", 1),
    "vader_grip": ("max_health_cap", 50), "burnt_pie": ("explosive_damage_mult", 0.5),
    "frostbite": ("still_health_drain", 3), "full_belly": ("no_jump", 1), "uninvited_guests": ("zombie_spawn_rate", 2.0),
}


def card_text(k, v):
    """the card text of a 12-03 effect type with its number, "" for the older types"""
    v = int(v) if isinstance(v, (int, float)) and v == int(v) else v
    return EFFECTS.get(k, {}).get("text", "").replace("{v}", str(v))


def card_lines(s, limit=31):
    """the lines the relic page makes of a text (it shows the first two)"""
    out, cur = [], ""
    for w in str(s).split():
        if cur and len(cur) + len(w) + 1 > limit:
            out.append(cur)
            cur = ""
        cur = (cur + " " + w) if cur else w
    return out + [cur] if cur else out


BO3_MAP = {1: "Blackwing Station", 2: "Mustafar", 3: "Harvest of the Dead", 4: "Christmas (Yule Market)",
           5: "A later Star Wars map"}


def sha(p):
    try:
        with open(p, "rb") as fh:
            return hashlib.sha1(fh.read()).hexdigest()
    except OSError:
        return None


def read(p):
    with open(p, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def write(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".rmtmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, p)


def run(cmd, cwd=None, timeout=300):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, timeout=timeout, errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


# ------------------------------------------------------------------------------------------------ EE Maker link
def ee_steps():
    """[(step_id, label)] from data\\ee\\*.json (EE Maker) if that folder exists; tolerant of its shape"""
    out = []
    if not os.path.isdir(EE_DIR):
        return out

    def walk(o, mapname):
        if isinstance(o, dict):
            sid = o.get("step_id") or o.get("id")
            if sid and any(k in o for k in ("step", "steps_text", "text", "name", "title", "desc", "description")) \
                    and not isinstance(o.get("steps"), list):
                out.append((str(sid), "%s: %s" % (mapname, o.get("name") or o.get("title") or o.get("text") or sid)))
            for k, v in o.items():
                walk(v, o.get("map") or o.get("name") if k == "steps" else mapname)
        elif isinstance(o, list):
            for v in o:
                walk(v, mapname)

    for fn in sorted(os.listdir(EE_DIR)):
        if fn.lower().endswith(".json"):
            try:
                with open(os.path.join(EE_DIR, fn), encoding="utf-8-sig") as fh:
                    walk(json.load(fh), os.path.splitext(fn)[0])
            except (OSError, ValueError):
                pass
    seen, uniq = set(), []
    for sid, lab in out:
        if sid not in seen:
            seen.add(sid)
            uniq.append((sid, lab))
    return uniq


def image_names():
    try:
        art = os.path.join(RELIC_DIR, "art")        # drawn here, copied into the mod by relic_hunt_core write
        return {os.path.splitext(f)[0].lower() for d in (IMAGES, art) if os.path.isdir(d) for f in os.listdir(d)}
    except OSError:
        return set()


# ------------------------------------------------------------------------------------------------ seed from the live mod
def seed():
    """the catalog as it is today: 171 stock-map relics (blackwing_relic_catalog_post.lua, preview only until now ->
    owner relic_maker), 39 Cursed Holocrons (owner holocrons) and the 3 F7 relics (owner modes)"""
    relics = []
    cat = read(LUA_CATALOG)
    group = None
    for line in cat.splitlines():
        m = re.match(r'\s*\{ name="([^"]+)", items=\{', line)
        if m:
            group = m.group(1)
            continue
        m = re.match(r'\s*\{ id="([^"]+)", name="([^"]+)", desc="([^"]+)", pts=(\d), deed="([^"]+)", art="([^"]+)" \},', line)
        if not m:
            continue
        rid, name, desc, pts, deed, art = m.groups()
        etype, val = STOCK_DESC.get(desc, ("custom", None))
        ee = "Easter egg" in deed
        relics.append(dict(
            id=rid, name=name.title(), map=group.title() if group != "ANY OTHER MAP" else "Any other map",
            points=int(pts), description=desc,
            unlock=dict(type="ee_step" if ee else "challenge", text=deed, ee_step=""),
            effect=dict(type=etype, value=val), icon="bw_holo_" + art, owner="relic_maker", enabled=True,
            video=dict(status="later", voice="owner", note="")))
    # holocrons: names/descs from the BO7 menu, map from BO3 outbreak_cursed.gsc relics() column 5
    bo3_map = {}
    p = os.path.join(BO3, "scripts", "zm", "outbreak_cursed.gsc")
    if os.path.isfile(p):
        for m in re.finditer(r'array\("([a-z0-9_]+)", "[^"]*", (\d), (\d+), (\d)\)', read(p)):
            bo3_map[m.group(1)] = (int(m.group(3)), int(m.group(4)))
    menu = read(LUA_MENU)
    for m in re.finditer(r'\{ id="([a-z0-9_]+)", name="([^"]+)", desc="([^"]+)", pts=(\d), kind=(\d+) \}', menu):
        rid, name, desc, pts, kind = m.groups()
        kind = int(kind)
        row, mapno = bo3_map.get(rid, (kind, 1))
        trial = (10 * row) if row <= 10 else (10 * (row - 10))
        mapname = BO3_MAP.get(mapno, "Blackwing Station")
        etype, val = HOLO_EFFECT.get(rid, ("custom", None))
        relics.append(dict(
            id=rid, name=name, map=mapname, points=int(pts), description=desc,
            unlock=dict(type="trial", ee_step="",
                        text="Finish the %s Easter egg, then in a CURSED match reach round %d (trial row %d)"
                             % (mapname, trial, row)),
            effect=dict(type=etype, value=val), icon="bw_holo_" + rid, owner="holocrons", enabled=True,
            video=dict(status="later", voice="owner",
                       note="script in BO3 docs\\relic_video_scripts.md" if mapno == 3 else "")))
    for rid, name, desc, et, v in (("broke", "Start Broke", "The match starts with no points", "start_no_points", 1),
                                   ("lowhp", "Glass Cannon", "75 max health", "max_health_cap", 75),
                                   ("slow", "Heavy Boots", "You move at 0.85x speed", "move_speed_mult", 0.85)):
        relics.append(dict(
            id="f7_" + rid, name=name, map="Any map", points=1, description=desc + " (+1x XP)",
            unlock=dict(type="free", text="Always available (F7 > RELICS)", ee_step=""),
            effect=dict(type=et, value=v), icon="", owner="modes", enabled=True,
            video=dict(status="later", voice="owner", note="dvar bw_relic_" + rid)))
    return {"version": 1,
            "note": "Relic Maker data (tools\\relic_maker.pyw). owner relic_maker = applied by zm_blackwing_relics.gsc "
                    "(dvar bw_rm_<id>); holocrons / modes = applied by their own GSC, listed for the catalog only.",
            "relics": relics}


def load():
    with open(RELICS_JSON, encoding="utf-8-sig") as fh:
        return json.load(fh)


def save(D):
    sync_points(D)
    write(RELICS_JSON, json.dumps(D, indent=1, ensure_ascii=False) + "\n")


# ------------------------------------------------------------------------------------------------ custom curse tiers
def custom_tiers(D):
    """the custom tiers, in their 'num' order"""
    ts = [t for t in (D.get("tiers") or []) if isinstance(t, dict)]
    return sorted(ts, key=lambda t: (t.get("num") if isinstance(t.get("num"), int) else 999, str(t.get("id"))))


def tier_map(D):
    return {t.get("id"): t for t in custom_tiers(D)}


def relic_tier(D, r):
    """the custom tier dict of a relic, or None (stock tier = its points)"""
    tid = r.get("tier")
    return tier_map(D).get(tid) if tid else None


def relic_points(D, r):
    t = relic_tier(D, r)
    if t is not None and isinstance(t.get("points"), int):
        return t["points"]
    return r.get("points", 1)


def tier_name(D, r):
    t = relic_tier(D, r)
    return t.get("name", "?") if t is not None else TIERS.get(r.get("points"), "?")


def tier_color(D, r):
    band = str(r.get("difficulty_band", "")).strip().lower()
    if band in DIFFICULTY_RGB:
        return DIFFICULTY_RGB[band]
    t = relic_tier(D, r)
    return t.get("color", "#ffffff") if t is not None else STOCK_TIER_RGB.get(r.get("points"), "#ffffff")


def sync_points(D):
    """a relic in a custom tier counts the tier's points (kept in 'points' too, for every other reader)"""
    tm = tier_map(D)
    for r in D.get("relics") or []:
        t = tm.get(r.get("tier")) if r.get("tier") else None
        if t is not None and isinstance(t.get("points"), int):
            r["points"] = t["points"]
    return D


def new_tier(D, name=None):
    """a new custom tier after the last one (not saved)"""
    ts = custom_tiers(D)
    num = max([3] + [t.get("num", 3) for t in ts if isinstance(t.get("num"), int)]) + 1
    tid = "tier%d" % num
    k = 2
    while tid in tier_map(D):
        tid = "tier%d_%d" % (num, k)
        k += 1
    t = dict(id=tid, num=num, name=name or ("Tier %d" % num), color="#ff3b3b", icon="bw_tier_champion",
             points=num, difficulty=dict(zombie_health=1.25, zombie_damage=1.25, zombie_speed=""),
             reward=dict(points=1.25, xp=1.5, salvage=1.5), note="")
    D.setdefault("tiers", []).append(t)
    return t


def tier_effect_text(t):
    """one line: what the tier does (the menu + BO3 README use it)"""
    d, w = t.get("difficulty") or {}, t.get("reward") or {}
    hard, good = [], []
    if d.get("zombie_health", 1) != 1:
        hard.append("zombie health x%s" % d["zombie_health"])
    if d.get("zombie_damage", 1) != 1:
        hard.append("zombie hits x%s" % d["zombie_damage"])
    if d.get("zombie_speed"):
        hard.append(SPEED_LABEL.get(d["zombie_speed"], d["zombie_speed"]))
    for k, lab in (("points", "points"), ("xp", "XP"), ("salvage", "salvage")):
        if w.get(k, 1) != 1:
            good.append("%s x%s" % (lab, w[k]))
    return "Harder: %s. Rewards: %s." % (", ".join(hard) or "nothing", ", ".join(good) or "none")


def validate_tiers(D, imgs=None):
    """-> (errors, warnings) for D['tiers']"""
    errs, warns = [], []
    raw = D.get("tiers", [])
    if not isinstance(raw, list):
        return ["'tiers' must be a list"], warns
    if len(raw) > MAX_CUSTOM_TIERS:
        errs.append("at most %d custom tiers (there are %d)" % (MAX_CUSTOM_TIERS, len(raw)))
    imgs = image_names() if imgs is None else imgs
    ids, nums, names = set(), set(), {v.lower() for v in TIERS.values()}
    for i, t in enumerate(raw):
        tag = "tier %d (%s)" % (i + 1, (t or {}).get("name") or (t or {}).get("id") or "?") if isinstance(t, dict) else "tier %d" % (i + 1)
        if not isinstance(t, dict):
            errs.append(tag + ": not an object")
            continue
        tid = t.get("id")
        if not isinstance(tid, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,23}", tid):
            errs.append(tag + ": id must be 2-24 small letters / digits / _ and start with a letter")
        elif tid in ids:
            errs.append(tag + ": id used twice")
        ids.add(tid)
        num = t.get("num")
        if isinstance(num, bool) or not isinstance(num, int) or not 4 <= num <= 99:
            errs.append(tag + ": number must be 4..99 (0-3 are BO7's Blessing / Grim / Sinister / Wicked)")
        elif num in nums:
            errs.append(tag + ": number %d used twice" % num)
        nums.add(num)
        nm = t.get("name")
        if not isinstance(nm, str) or not nm.strip() or len(nm) > 24:
            errs.append(tag + ": name must be 1-24 characters")
        elif '"' in nm or "\\" in nm or "\n" in nm or "|" in nm:
            errs.append(tag + ": name may not hold \" \\ | or a line break")
        elif nm.strip().lower() in names:
            errs.append(tag + ": name '%s' is already a tier" % nm)
        else:
            names.add(nm.strip().lower())
        if not isinstance(t.get("color"), str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", t["color"]):
            errs.append(tag + ": colour must be #rrggbb")
        icon = t.get("icon") or ""
        if not isinstance(icon, str) or not icon.lower().startswith(TIER_ICON_PREFIXES):
            errs.append(tag + ": icon must be an existing bw_tier_* or bw_holo_* image")
        elif imgs and icon.lower() not in imgs:
            errs.append(tag + ": icon %s is not in mods\\blackwing_menu\\images (existing images only: 512 budget)" % icon)
        pts = t.get("points")
        if isinstance(pts, bool) or not isinstance(pts, int) or not 1 <= pts <= 20:
            errs.append(tag + ": points must be a whole number 1..20")
        d, w = t.get("difficulty") or {}, t.get("reward") or {}
        if not isinstance(d, dict) or not isinstance(w, dict):
            errs.append(tag + ": difficulty / reward must be objects")
            continue
        for grp, spec in ((d, TIER_DIFF), (w, TIER_REWARD)):
            for k, (lab, lo, hi) in spec.items():
                v = grp.get(k, 1)
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                    errs.append(tag + ": %s must be %s..%s" % (lab, lo, hi))
            bad = set(grp) - set(spec) - ({"zombie_speed"} if grp is d else set())
            if bad:
                errs.append(tag + ": unknown field(s) " + ", ".join(sorted(bad)))
        if (d.get("zombie_speed") or "") not in SPEEDS:
            errs.append(tag + ": zombie speed must be one of: stock, sprint, super_sprint")
        if all(d.get(k, 1) == 1 for k in TIER_DIFF) and not d.get("zombie_speed"):
            warns.append(tag + ": makes nothing harder")
    return errs, warns


# ------------------------------------------------------------------------------------------------ validate
def validate(D):
    """-> (errors, warnings)"""
    errs, warns = [], []
    if not isinstance(D, dict) or not isinstance(D.get("relics"), list):
        return ["relics.json has no 'relics' list"], warns
    imgs = image_names()
    steps = {s for s, _l in ee_steps()}
    seen = set()
    errs, warns = validate_tiers(D, imgs)
    tmap = tier_map(D)
    for i, r in enumerate(D["relics"]):
        tag = "relic %d (%s)" % (i + 1, r.get("id") or r.get("name") or "?")
        rid = r.get("id")
        if not isinstance(rid, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", rid):
            errs.append(tag + ": id must be 2-31 small letters / digits / _ and start with a letter")
        elif rid in seen:
            errs.append(tag + ": id used twice")
        seen.add(rid)
        for k in ("name", "map", "description"):
            v = r.get(k)
            if not isinstance(v, str) or not v.strip():
                errs.append(tag + ": %s is empty" % k)
            elif '"' in v or "\\" in v or "\n" in v:
                errs.append(tag + ": %s may not hold \" or \\ or a line break" % k)
        if r.get("tier"):
            t = tmap.get(r["tier"])
            if t is None:
                errs.append(tag + ": custom tier '%s' does not exist" % r["tier"])
            elif r.get("owner") != "relic_maker":
                errs.append(tag + ": only Relic Maker relics can be in a custom tier (the %s keep their own points)"
                            % r.get("owner"))
            elif r.get("points") != t.get("points"):
                errs.append(tag + ": points %s are not the tier's %s (Save fixes this)" % (r.get("points"), t.get("points")))
        elif r.get("points") not in (0, 1, 2, 3):
            errs.append(tag + ": points must be 0 (Blessing), 1 (Grim), 2 (Sinister) or 3 (Wicked)")
        if r.get("owner") not in OWNERS:
            errs.append(tag + ": owner must be one of " + ", ".join(OWNERS))
        u = r.get("unlock") or {}
        if u.get("type") not in UNLOCK_TYPES:
            errs.append(tag + ": unlock type must be one of " + ", ".join(UNLOCK_TYPES))
        if u.get("type") == "ee_step" and u.get("ee_step") and steps and u["ee_step"] not in steps:
            warns.append(tag + ": EE step '%s' is not in data\\ee" % u["ee_step"])
        e = r.get("effect") or {}
        spec = EFFECTS.get(e.get("type"))
        if not spec:
            errs.append(tag + ": unknown effect type %r" % e.get("type"))
        else:
            v = e.get("value")
            kind = spec["value"]
            if kind == "flag" and v != 1:
                errs.append(tag + ": %s takes value 1" % e["type"])
            elif kind == "mult" and not (isinstance(v, (int, float)) and 0.05 <= v <= 5 and v != 1):
                errs.append(tag + ": %s needs a multiplier 0.05..5 (not 1)" % e["type"])
            elif kind == "int" and not (isinstance(v, int) and spec["lo"] <= v <= spec["hi"]):
                errs.append(tag + ": %s needs a whole number %d..%d" % (e["type"], spec["lo"], spec["hi"]))
            elif kind == "pct" and not (isinstance(v, int) and 1 <= v <= 90):
                errs.append(tag + ": %s needs a percent 1..90" % e["type"])
            if r.get("owner") == "relic_maker" and r.get("enabled", True) and not spec["gsc"]:
                warns.append(tag + ": effect %s is preview only (no GSC hook yet)" % e["type"])
        icon = r.get("icon") or ""
        if icon and imgs and icon.lower() not in imgs:
            warns.append(tag + ": icon %s is not in mods\\blackwing_menu\\images" % icon)
    return errs, warns


def gsc_relics(D):
    return [r for r in D["relics"] if r.get("owner") == "relic_maker" and r.get("enabled", True)
            and EFFECTS.get((r.get("effect") or {}).get("type"), {}).get("gsc")]


def menu_relics(D):
    return [r for r in D["relics"] if r.get("owner") == "relic_maker" and r.get("enabled", True)]


# ------------------------------------------------------------------------------------------------ GSC
def gfloat(v):
    """a GSC float literal for a multiplier (validated >= 0.1, so never a zero)"""
    v = float(v)
    if v <= 0:
        return 'int("0")'
    s = ("%.4f" % v).rstrip("0")
    return s + "0" if s.endswith(".") else s


def gnum(v):
    """a GSC number literal that is never a bare 0 (GetZero)"""
    if isinstance(v, bool) or v is None:
        v = 1
    if isinstance(v, int) or (isinstance(v, float) and float(v).is_integer() and abs(v) >= 1):
        v = int(v)
        if v == 0:
            return 'int("0")'
        return str(v)
    s = ("%.4f" % float(v)).rstrip("0")
    if s.endswith("."):
        s += "0"
    return s


def gsc_text(D):
    rows = gsc_relics(D)
    used = {r.get("tier") for r in rows if r.get("tier")}
    tl = [t for t in custom_tiers(D) if t["id"] in used]
    block = ["    // ---- RELIC MAKER DATA (generated by tools\\relic_maker_core.py from data\\relics\\relics.json; %d relics, "
             "%d custom tiers)" % (len(rows), len(tl))]
    for t in tl:
        d, w = t.get("difficulty") or {}, t.get("reward") or {}
        block.append('    bw_rm_tier("%s", %s, %s, %s, %s, %s, %s, %s);' % (
            t["id"], gnum(t["points"]), gfloat(d.get("zombie_health", 1)), gfloat(d.get("zombie_damage", 1)),
            gnum(SPEEDS.index(d.get("zombie_speed") or "") + 1), gfloat(w.get("points", 1)), gfloat(w.get("xp", 1)),
            gfloat(w.get("salvage", 1))))
    for r in rows:
        e = r["effect"]
        block.append('    bw_rm_add("%s", "%s", %s, %s, "%s");' % (r["id"], e["type"], gnum(e.get("value", 1)),
                                                                   gnum(relic_points(D, r)), r.get("tier") or ""))
    block.append("    // ---- END RELIC MAKER DATA")
    return GSC_TEMPLATE.replace("@@DATA@@", "\n".join(block)).replace("@@COUNT@@", str(len(rows)))


GSC_TEMPLATE = r'''#using scripts\common\utility;
#using scripts\common\callbacks;
#using scripts\common\ai\aitypes\shared\zombie\zombie_utils;
#using scripts\mp\zm\zm_utility;
#using scripts\common\status_effects\effect_slow;
#using scripts\mp\currency;
#using scripts\mp\armor;
#using scripts\mp\mp_agent;
#using scripts\mp\common\utility\game_utility;
#using scripts\mp\magicbox;
#using scripts\mp\common\perks\zombie\zombie_perks;

// Blackwing Station: Outbreak - RELIC MAKER effects (BO7 Kronos), 11-29, main pc helper RELIC MAKER.
// GENERATED by tools\relic_maker_core.py from data\relics\relics.json (edit there with tools\relic_maker.pyw, then
// "Write to mod"). Our own code; the hooks are the ones zm_blackwing_parity_holocrons.gsc already proved.
// A relic is EQUIPPED when dvar bw_rm_<id> is 1 (the RELIC MAKER rows in BO7 Settings, lua blackwing_relicmaker_post.lua).
// OFF BY DEFAULT. SWITCH (first that applies): dvar bw_relics "1" on / "0" off, else the store file
//   cod25\kronos\blackwing_relics\settings.json values.run = 1 (py -3 tools\relic_maker_core.py on|off|status).
// bw_enabled 0 = off too. The 39 Cursed Holocrons stay in zm_blackwing_parity_holocrons.gsc (never here).
// Effects (type, value): zombie_damage_mult x | headshot_only | melee_no_damage | explosive_damage_mult x |
//   points_mult x (less: paid at the next round start, more: added at once) | start_no_points | bonus_start_points n |
//   max_health_cap n | player_damage_mult x (measured from health drops every 0.05 s) | zombies_sprint | no_powerups |
//   no_jump | no_mystery_box | extra_ammo_per_shot n | round_points_tax % | max_ammo_each_round | free_perk_at_start |
//   still_health_drain n | move_speed_mult x | perk_cap n | zombie_spawn_rate x (published as dvars bw_rmk_speed_mult /
//   bw_rmk_perk_cap / bw_rmk_spawn_rate, done by zm_blackwing_perks.gsc and zm_blackwing_parity2_qol.gsc). Several relics stack (multipliers multiply, caps take the lowest, n values add).
// CUSTOM CURSE TIERS (12-01, claude-relic-tiers): the owner's own tiers past BO7's 0 Blessing / 1 Grim / 2 Sinister /
//   3 Wicked (Relic Maker > Tiers). A relic in a custom tier counts the tier's points. While at least one equipped
//   relic is in a tier, that tier's effects run ONCE (not per relic): zombie health x (zombies take damage / x),
//   zombie hits on you x (the health-drop way above), zombie speed (sprint / super sprint, speed stack key
//   bw_rmk_speed), points x (the Essence hook above), salvage x (zm_blackwing_weapons.gsc's own per-player counter
//   self.bw_salv, read + topped up here), XP x (published as level.bw_rmk_xm + dvar bw_rm_xp_mult for
//   zm_blackwing_menu.gsc's rank-XP loop). Several tiers: multipliers multiply, the fastest speed wins.
// 12-03: the 66 relics of data\relics\hunt.json have one effect type each: all bw_rmk_* functions below (level.bw_rmk_fx).
// Debug dvars: bw_rm_gsc "loaded", bw_rm_status "<on|off> <n> equipped <p> pts tiers <k>", bw_rm_dbg = last step,
//   bw_rm_tiers "<tier ids on, comma>" (the menu's green / red check), bw_rm_xp_mult.
// KRONOS RULES: no literal 0 (level.bw_rmz = int("0")), no array literals, state on level / entity fields only,
// index loops, no calls into another mod file. 12-01: every field is bw_rmk_* - the old bw_rm_* level fields were
// shared with the Round Maker in zm_blackwing_enemies.gsc (bw_rm_z its zero, bw_rm_cap, bw_rm_pts, bw_rm_dv ...).

autoexec bw_rm_init()
{
    level thread bw_rm_main();
}

bw_rm_main()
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
    level.bw_rmz = int("0");
    level.bw_rmk_ids = [];
    level.bw_rmk_type = [];
    level.bw_rmk_val = [];
    level.bw_rmk_pts = [];
    level.bw_rmk_rt = [];
    level.bw_rmk_tid = [];
    level.bw_rmk_tpt = [];
    level.bw_rmk_thm = [];
    level.bw_rmk_tdm = [];
    level.bw_rmk_tsp = [];
    level.bw_rmk_tpm = [];
    level.bw_rmk_txm = [];
    level.bw_rmk_tsm = [];
    level.bw_rmk_ton = [];
    level.bw_rmk_xm = 1.0;
    level.bw_rmk_sm = 1.0;
    level.bw_rmk_nt = level.bw_rmz;
    level.bw_rmk_last_tiers = "-";
    level.bw_rmk_round = level.bw_rmz;
    level.bw_rmk_first = undefined;
    level.bw_rmk_box_done = undefined;
    level.bw_rmk_last_status = "";
    level.bw_rmk_fx = [];
    level.bw_rmk_fxn = level.bw_rmz;
    level.bw_rmk_tm = [];
    level.bw_rmk_tbn = level.bw_rmz;
    level.bw_rmk_tbk = level.bw_rmz;
    level.bw_rmk_fx_boom = loadfxasset("vfx_jup_ob_gameplay_zm_weapons_perk_pdh_explo_med");
    level.bw_rmk_fx_glow = loadfxasset("vfx_jup_ob_gameplay_zm_rampage_inducer_despawn");
@@DATA@@
    level.bw_rmk_file_on = level.bw_rmz;
    level.bw_rmk_fs = nengine_store_load("blackwing_relics", "settings");
    if (isdefined(level.bw_rmk_fs) && level.bw_rmk_fs)
    {
        level.bw_rmk_fv = nengine_store_get("blackwing_relics", "run");
        if (isdefined(level.bw_rmk_fv) && ("" + level.bw_rmk_fv) == "1")
        {
            level.bw_rmk_file_on = 1;
        }
    }
    bw_rm_refresh();
    setdvar("bw_rm_gsc", "loaded");
    setdvar("bw_rm_dbg", "main: @@COUNT@@ relics, switch file " + level.bw_rmk_file_on);
    level zombie_utils::register_zombie_agent_damage_callback(&bw_rm_on_damage);
    level callback::add("currency_add", &bw_rm_on_currency);
    level callback::add(#"player_spawned", &bw_rm_player_spawned);
    level callback::add("currency_sub", &bw_rmk_on_spend);
    level callback::add("doorbuy_bought", &bw_rmk_on_door);
    level callback::add(#"on_ai_killed", &bw_rmk_on_killed);
    level callback::add(#"player_powerup", &bw_rmk_on_powerup);
    level callback::add(#"player_laststand_pre_enter", &bw_rmk_on_down);
    level thread bw_rm_drop_watch();
    level thread bw_rm_level_loop();
}

bw_rm_add(id, type, value, pts, tier)
{
    level.bw_rmk_ids[level.bw_rmk_ids.size] = id;
    level.bw_rmk_type[level.bw_rmk_type.size] = type;
    level.bw_rmk_val[level.bw_rmk_val.size] = value;
    level.bw_rmk_pts[level.bw_rmk_pts.size] = pts;
    level.bw_rmk_rt[level.bw_rmk_rt.size] = tier;
}

// a custom curse tier: id, points, zombie health x, zombie hits x, speed (1 stock / 2 sprint / 3 super sprint),
// points x, XP x, salvage x
bw_rm_tier(id, pts, hm, dm, spd, pm, xm, sm)
{
    level.bw_rmk_tid[level.bw_rmk_tid.size] = id;
    level.bw_rmk_tpt[level.bw_rmk_tpt.size] = pts;
    level.bw_rmk_thm[level.bw_rmk_thm.size] = hm;
    level.bw_rmk_tdm[level.bw_rmk_tdm.size] = dm;
    level.bw_rmk_tsp[level.bw_rmk_tsp.size] = spd;
    level.bw_rmk_tpm[level.bw_rmk_tpm.size] = pm;
    level.bw_rmk_txm[level.bw_rmk_txm.size] = xm;
    level.bw_rmk_tsm[level.bw_rmk_tsm.size] = sm;
    level.bw_rmk_ton[level.bw_rmk_ton.size] = level.bw_rmz;
}

bw_rm_is_cursed()
{
    // 12-23 owner: relics only in Cursed, no switch around it any more
    level.bw_rmk_gt = getdvar("g_gametype", "");
    if (!isdefined(level.bw_rmk_gt) || level.bw_rmk_gt == "")
    {
        level.bw_rmk_gt = getdvar("ui_gametype", "");
    }
    if (!isdefined(level.bw_rmk_gt))
    {
        return level.bw_rmz;
    }
    if (level.bw_rmk_gt == "zm_rb_r_mod" || level.bw_rmk_gt == "zm_rb_r_mod_survival" || level.bw_rmk_gt == "zm_rb_rh_mod")
    {
        return 1;
    }
    return level.bw_rmz;
}

bw_rm_wanted()
{
    if (getdvarint("bw_enabled", 1) < 1)
    {
        return level.bw_rmz;
    }
    if (bw_rm_is_cursed() < 1)
    {
        return level.bw_rmz;
    }
    level.bw_rmk_dv = getdvar("bw_relics");
    if (!isdefined(level.bw_rmk_dv))
    {
        level.bw_rmk_dv = "";
    }
    if (level.bw_rmk_dv == "1")
    {
        return 1;
    }
    if (level.bw_rmk_dv == "0")
    {
        return level.bw_rmz;
    }
    return level.bw_rmk_file_on;
}

// ---------------------------------------------------------------- equipped relics -> level totals (every 0.5 s)
bw_rm_refresh()
{
    level.bw_rmk_live = bw_rm_wanted() >= 1;
    level.bw_rmk_n = level.bw_rmz;
    level.bw_rmk_p = level.bw_rmz;
    level.bw_rmk_zd = 1.0;
    level.bw_rmk_ex = 1.0;
    level.bw_rmk_pm = 1.0;
    level.bw_rmk_pd = 1.0;
    level.bw_rmk_hs = level.bw_rmz;
    level.bw_rmk_mel = level.bw_rmz;
    level.bw_rmk_broke = level.bw_rmz;
    level.bw_rmk_bonus = level.bw_rmz;
    level.bw_rmk_cap = level.bw_rmz;
    level.bw_rmk_spr = level.bw_rmz;
    level.bw_rmk_nopu = level.bw_rmz;
    level.bw_rmk_nojump = level.bw_rmz;
    level.bw_rmk_nobox = level.bw_rmz;
    level.bw_rmk_ammo = level.bw_rmz;
    level.bw_rmk_tax = level.bw_rmz;
    level.bw_rmk_maxammo = level.bw_rmz;
    level.bw_rmk_freeperk = level.bw_rmz;
    level.bw_rmk_drain = level.bw_rmz;
    level.bw_rmk_mv = 1.0;
    level.bw_rmk_pcap = level.bw_rmz;
    level.bw_rmk_srate = 1.0;
    level.bw_rmk_xm = 1.0;
    level.bw_rmk_sm = 1.0;
    level.bw_rmk_nt = level.bw_rmz;
    level.bw_rmk_tiers = "";
    level.bw_rmk_fx = [];
    level.bw_rmk_fxn = level.bw_rmz;
    for (level.bw_rmk_ti = level.bw_rmz; level.bw_rmk_ti < level.bw_rmk_tid.size; level.bw_rmk_ti++)
    {
        level.bw_rmk_ton[level.bw_rmk_ti] = level.bw_rmz;
    }
    if (level.bw_rmk_live)
    {
        for (level.bw_rmk_i = level.bw_rmz; level.bw_rmk_i < level.bw_rmk_ids.size; level.bw_rmk_i++)
        {
            if (getdvarint("bw_rm_" + level.bw_rmk_ids[level.bw_rmk_i], level.bw_rmz) < 1)
            {
                continue;
            }
            level.bw_rmk_n = level.bw_rmk_n + 1;
            level.bw_rmk_p = level.bw_rmk_p + level.bw_rmk_pts[level.bw_rmk_i];
            if (level.bw_rmk_rt[level.bw_rmk_i] != "")
            {
                for (level.bw_rmk_ti = level.bw_rmz; level.bw_rmk_ti < level.bw_rmk_tid.size; level.bw_rmk_ti++)
                {
                    if (level.bw_rmk_tid[level.bw_rmk_ti] == level.bw_rmk_rt[level.bw_rmk_i])
                    {
                        level.bw_rmk_ton[level.bw_rmk_ti] = 1;
                    }
                }
            }
            level.bw_rmk_t = level.bw_rmk_type[level.bw_rmk_i];
            level.bw_rmk_v = level.bw_rmk_val[level.bw_rmk_i];
            if (level.bw_rmk_t == "zombie_damage_mult")
            {
                level.bw_rmk_zd = level.bw_rmk_zd * level.bw_rmk_v;
            }
            else if (level.bw_rmk_t == "explosive_damage_mult")
            {
                level.bw_rmk_ex = level.bw_rmk_ex * level.bw_rmk_v;
            }
            else if (level.bw_rmk_t == "points_mult")
            {
                level.bw_rmk_pm = level.bw_rmk_pm * level.bw_rmk_v;
            }
            else if (level.bw_rmk_t == "player_damage_mult")
            {
                level.bw_rmk_pd = level.bw_rmk_pd * level.bw_rmk_v;
            }
            else if (level.bw_rmk_t == "headshot_only")
            {
                level.bw_rmk_hs = 1;
            }
            else if (level.bw_rmk_t == "melee_no_damage")
            {
                level.bw_rmk_mel = 1;
            }
            else if (level.bw_rmk_t == "start_no_points")
            {
                level.bw_rmk_broke = 1;
            }
            else if (level.bw_rmk_t == "bonus_start_points")
            {
                level.bw_rmk_bonus = level.bw_rmk_bonus + level.bw_rmk_v;
            }
            else if (level.bw_rmk_t == "max_health_cap")
            {
                if (level.bw_rmk_cap < 1 || level.bw_rmk_v < level.bw_rmk_cap)
                {
                    level.bw_rmk_cap = level.bw_rmk_v;
                }
            }
            else if (level.bw_rmk_t == "zombies_sprint")
            {
                if (level.bw_rmk_spr < 2)
                {
                    level.bw_rmk_spr = 2;
                }
            }
            else if (level.bw_rmk_t == "no_powerups")
            {
                level.bw_rmk_nopu = 1;
            }
            else if (level.bw_rmk_t == "no_jump")
            {
                level.bw_rmk_nojump = 1;
            }
            else if (level.bw_rmk_t == "no_mystery_box")
            {
                level.bw_rmk_nobox = 1;
            }
            else if (level.bw_rmk_t == "extra_ammo_per_shot")
            {
                level.bw_rmk_ammo = level.bw_rmk_ammo + level.bw_rmk_v;
            }
            else if (level.bw_rmk_t == "round_points_tax")
            {
                level.bw_rmk_tax = level.bw_rmk_tax + level.bw_rmk_v;
            }
            else if (level.bw_rmk_t == "max_ammo_each_round")
            {
                level.bw_rmk_maxammo = 1;
            }
            else if (level.bw_rmk_t == "free_perk_at_start")
            {
                level.bw_rmk_freeperk = 1;
            }
            else if (level.bw_rmk_t == "still_health_drain")
            {
                level.bw_rmk_drain = level.bw_rmk_drain + level.bw_rmk_v;
            }
            else if (level.bw_rmk_t == "move_speed_mult")
            {
                level.bw_rmk_mv = level.bw_rmk_mv * level.bw_rmk_v;
            }
            else if (level.bw_rmk_t == "perk_cap")
            {
                if (level.bw_rmk_pcap < 1 || level.bw_rmk_v < level.bw_rmk_pcap)
                {
                    level.bw_rmk_pcap = int(level.bw_rmk_v);
                }
            }
            else if (level.bw_rmk_t == "zombie_spawn_rate")
            {
                level.bw_rmk_srate = level.bw_rmk_srate * level.bw_rmk_v;
            }
            else
            {
                level.bw_rmk_fx[level.bw_rmk_t] = level.bw_rmk_v;
                level.bw_rmk_fxn = level.bw_rmk_fxn + 1;
            }
        }
    }
    // custom curse tiers with at least one equipped relic: their effects once each
    for (level.bw_rmk_ti = level.bw_rmz; level.bw_rmk_ti < level.bw_rmk_tid.size; level.bw_rmk_ti++)
    {
        if (level.bw_rmk_ton[level.bw_rmk_ti] < 1)
        {
            continue;
        }
        level.bw_rmk_nt = level.bw_rmk_nt + 1;
        if (level.bw_rmk_tiers != "")
        {
            level.bw_rmk_tiers = level.bw_rmk_tiers + ",";
        }
        level.bw_rmk_tiers = level.bw_rmk_tiers + level.bw_rmk_tid[level.bw_rmk_ti];
        if (level.bw_rmk_thm[level.bw_rmk_ti] > 0.01)
        {
            level.bw_rmk_zd = level.bw_rmk_zd / level.bw_rmk_thm[level.bw_rmk_ti];
        }
        level.bw_rmk_pd = level.bw_rmk_pd * level.bw_rmk_tdm[level.bw_rmk_ti];
        level.bw_rmk_pm = level.bw_rmk_pm * level.bw_rmk_tpm[level.bw_rmk_ti];
        level.bw_rmk_xm = level.bw_rmk_xm * level.bw_rmk_txm[level.bw_rmk_ti];
        level.bw_rmk_sm = level.bw_rmk_sm * level.bw_rmk_tsm[level.bw_rmk_ti];
        if (level.bw_rmk_tsp[level.bw_rmk_ti] > level.bw_rmk_spr)
        {
            level.bw_rmk_spr = level.bw_rmk_tsp[level.bw_rmk_ti];
        }
    }
    if (level.bw_rmk_tax > 90)
    {
        level.bw_rmk_tax = 90;
    }
    // 12-03: three effects other scripts do: move speed + perk limit (zm_blackwing_perks.gsc), spawn speed (parity2_qol)
    level.bw_rmk_pub = level.bw_rmk_mv + " " + level.bw_rmk_pcap + " " + level.bw_rmk_srate;
    if (!isdefined(level.bw_rmk_last_pub) || level.bw_rmk_pub != level.bw_rmk_last_pub)
    {
        level.bw_rmk_last_pub = level.bw_rmk_pub;
        setdvar("bw_rmk_speed_mult", "" + level.bw_rmk_mv);
        setdvar("bw_rmk_perk_cap", "" + level.bw_rmk_pcap);
        setdvar("bw_rmk_spawn_rate", "" + level.bw_rmk_srate);
    }
    level.bw_rmk_status = (level.bw_rmk_live ? "on " : "off ") + level.bw_rmk_n + " equipped " + level.bw_rmk_p + " pts tiers " + level.bw_rmk_nt;
    if (level.bw_rmk_status != level.bw_rmk_last_status)
    {
        level.bw_rmk_last_status = level.bw_rmk_status;
        setdvar("bw_rm_status", level.bw_rmk_status);
    }
    if (level.bw_rmk_tiers != level.bw_rmk_last_tiers)
    {
        level.bw_rmk_last_tiers = level.bw_rmk_tiers;
        setdvar("bw_rm_tiers", level.bw_rmk_tiers);
        setdvar("bw_rm_xp_mult", "" + level.bw_rmk_xm);
        if (level.bw_rmk_tiers != "")
        {
            setdvar("bw_rm_dbg", "tiers on: " + level.bw_rmk_tiers + " (" + level.bw_rmk_status + ")");
        }
    }
}

// ---------------------------------------------------------------- level loop: refresh, rounds, players, zombie speed
bw_rm_level_loop()
{
    for (;;)
    {
        wait 0.5;
        bw_rm_refresh();
        if (isdefined(level.players))
        {
            for (level.bw_rmk_pi = level.bw_rmz; level.bw_rmk_pi < level.players.size; level.bw_rmk_pi++)
            {
                level.bw_rmk_pp = level.players[level.bw_rmk_pi];
                if (isdefined(level.bw_rmk_pp) && isplayer(level.bw_rmk_pp) && !isdefined(level.bw_rmk_pp.bw_rmk_running))
                {
                    level.bw_rmk_pp.bw_rmk_running = 1;
                    level.bw_rmk_pp thread bw_rm_player_loop();
                    level.bw_rmk_pp thread bw_rm_fire_watch();
                }
            }
        }
        level.bw_rmk_rn = zm_utility::get_round_number();
        if (isdefined(level.bw_rmk_rn) && level.bw_rmk_rn >= 1 && level.bw_rmk_rn != level.bw_rmk_round)
        {
            level.bw_rmk_round = level.bw_rmk_rn;
            level.bw_rmk_rst = gettime();
            level bw_rm_round_start();
        }
        level bw_rmk_level_fx();
        level bw_rm_speed();
    }
}

bw_rm_speed()
{
    level.bw_rmk_zl = getaiarray(zm_utility::get_zombie_team());
    if (!isdefined(level.bw_rmk_zl))
    {
        return;
    }
    level.bw_rmk_tbn = level.bw_rmz;
    for (level.bw_rmk_zi = level.bw_rmz; level.bw_rmk_zi < level.bw_rmk_zl.size; level.bw_rmk_zi++)
    {
        level.bw_rmk_z = level.bw_rmk_zl[level.bw_rmk_zi];
        if (!isdefined(level.bw_rmk_z) || !isalive(level.bw_rmk_z) || !(level.bw_rmk_z.aicategory === "normal"))
        {
            continue;
        }
        level.bw_rmk_zw = level.bw_rmk_spr;
        if (level.bw_rmk_zw < 2 && isdefined(level.bw_rmk_wht) && gettime() < level.bw_rmk_wht && bw_rmk_v("whistle_sprint") >= 1)
        {
            level.bw_rmk_zw = 2;
        }
        if (level.bw_rmk_fxn >= 1 || isdefined(level.bw_rmk_z.bw_rmk_inv))
        {
            level.bw_rmk_z bw_rmk_zombie();
        }
        if (level.bw_rmk_zw >= 2)
        {
            if (!isdefined(level.bw_rmk_z.bw_rmk_spd) || level.bw_rmk_z.bw_rmk_spd != level.bw_rmk_zw)
            {
                level.bw_rmk_z.bw_rmk_spd = level.bw_rmk_zw;
                if (level.bw_rmk_zw >= 3)
                {
                    level.bw_rmk_z zombie_utils::function_a8ce00e0448cb6f0("super_sprint", "bw_rmk_speed", 190);
                }
                else
                {
                    level.bw_rmk_z zombie_utils::function_a8ce00e0448cb6f0("sprint", "bw_rmk_speed", 190);
                }
            }
        }
        else if (isdefined(level.bw_rmk_z.bw_rmk_spd))
        {
            level.bw_rmk_z.bw_rmk_spd = undefined;
            level.bw_rmk_z zombie_utils::function_a8ce00e0448cb6f0(undefined, "bw_rmk_speed");
        }
    }
}

// no_powerups: every dropped power-up is removed while it is equipped
bw_rm_drop_watch()
{
    for (;;)
    {
        level waittill(#"powerup_dropped", e_pu);
        level.bw_rmk_dp = e_pu;
        if (level.bw_rmk_live && level.bw_rmk_nopu >= 1 && isdefined(level.bw_rmk_dp))
        {
            level.bw_rmk_dp delete();
            setdvar("bw_rm_dbg", "power-up removed (no_powerups)");
        }
    }
}

// ---------------------------------------------------------------- each new round
bw_rm_round_start()
{
    level.bw_rmk_firstround = !isdefined(level.bw_rmk_first);
    level.bw_rmk_first = 1;
    setdvar("bw_rm_dbg", "round " + level.bw_rmk_round + " " + level.bw_rmk_status);
    if (!level.bw_rmk_live)
    {
        return;
    }
    if (level.bw_rmk_nobox >= 1 && !isdefined(level.bw_rmk_box_done) && isdefined(level.a_s_magicboxes))
    {
        level.bw_rmk_box_done = 1;
        for (level.bw_rmk_bi = level.bw_rmz; level.bw_rmk_bi < level.a_s_magicboxes.size; level.bw_rmk_bi++)
        {
            level.bw_rmk_bs = level.a_s_magicboxes[level.bw_rmk_bi];
            if (isdefined(level.bw_rmk_bs))
            {
                level.bw_rmk_bs magicbox::hide_magicbox(1);
            }
        }
    }
    if (!isdefined(level.players))
    {
        return;
    }
    for (level.bw_rmk_ri = level.bw_rmz; level.bw_rmk_ri < level.players.size; level.bw_rmk_ri++)
    {
        level.bw_rmk_rp = level.players[level.bw_rmk_ri];
        if (isdefined(level.bw_rmk_rp) && isplayer(level.bw_rmk_rp))
        {
            level.bw_rmk_rp bw_rmk_round_fx();
            level.bw_rmk_rp bw_rm_player_round();
        }
    }
}

// self = player, at a round start
bw_rm_player_round()
{
    self.bw_rmk_have = self currency::get_currency_amount(#"essence");
    if (!isdefined(self.bw_rmk_have))
    {
        return;
    }
    if (level.bw_rmk_broke >= 1 && level.bw_rmk_firstround && !isdefined(self.bw_rmk_isbroke))
    {
        self.bw_rmk_isbroke = 1;
        self currency::set_currency_amount(#"essence", level.bw_rmz);
        self.bw_rmk_have = level.bw_rmz;
        self iprintln("RELICS: you start with no Essence");
    }
    if (level.bw_rmk_bonus >= 1 && !isdefined(self.bw_rmk_gotbonus))
    {
        self.bw_rmk_gotbonus = 1;
        self currency::add_currency_amount(#"essence", int(level.bw_rmk_bonus), #"bw_rm_bonus");
        self.bw_rmk_have = self.bw_rmk_have + int(level.bw_rmk_bonus);
        self iprintln("RELICS: +" + int(level.bw_rmk_bonus) + " Essence");
    }
    self.bw_rmk_pay = level.bw_rmz;
    if (isdefined(self.bw_rmk_debt) && self.bw_rmk_debt >= 1)
    {
        self.bw_rmk_pay = int(self.bw_rmk_debt);
    }
    self.bw_rmk_debt = level.bw_rmz;
    if (level.bw_rmk_tax >= 1)
    {
        self.bw_rmk_pay = self.bw_rmk_pay + int((self.bw_rmk_have - self.bw_rmk_pay) * level.bw_rmk_tax / 100);
    }
    if (self.bw_rmk_pay > self.bw_rmk_have)
    {
        self.bw_rmk_pay = self.bw_rmk_have;
    }
    if (self.bw_rmk_pay >= 1)
    {
        self.bw_rmk_own = self.bw_rmk_pay;
        self.bw_rmk_ownt = gettime();
        self currency::sub_currency_amount(#"essence", self.bw_rmk_pay);
        self iprintln("RELICS: -" + self.bw_rmk_pay + " Essence");
    }
    if (level.bw_rmk_maxammo >= 1 && isalive(self))
    {
        self.bw_rmk_wl = self getweaponslistprimaries();
        if (isdefined(self.bw_rmk_wl))
        {
            for (self.bw_rmk_wi = level.bw_rmz; self.bw_rmk_wi < self.bw_rmk_wl.size; self.bw_rmk_wi++)
            {
                self givemaxammo(self.bw_rmk_wl[self.bw_rmk_wi]);
            }
        }
    }
    if (level.bw_rmk_freeperk >= 1 && !isdefined(self.bw_rmk_gotperk) && isalive(self))
    {
        self.bw_rmk_gotperk = 1;
        // 11-30 PERK QUEUE (zm_blackwing_perks.gsc): a random perk through the shared per-player queue
        if (isdefined(level.bw_pq_add))
        {
            self [[ level.bw_pq_add ]]("random", "random", "relic");
        }
        else
        {
            self zombie_perks::give_random_new_perk(undefined, undefined, undefined, 1);
        }
        self iprintln("RELICS: a free perk");
    }
}

// ---------------------------------------------------------------- damage to zombies (self = zombie)
bw_rm_on_damage(dmg_struct)
{
    self.bw_rmk_ds = dmg_struct;
    if (!isdefined(self.bw_rmk_ds) || !isdefined(self.bw_rmk_ds.idamage))
    {
        return -1;
    }
    if (!level.bw_rmk_live)
    {
        return self.bw_rmk_ds.idamage;
    }
    self.bw_rmk_atk = self.bw_rmk_ds.eattacker;
    if (isdefined(self.bw_rmk_atk) && !isplayer(self.bw_rmk_atk) && isdefined(self.bw_rmk_atk.owner) && isplayer(self.bw_rmk_atk.owner))
    {
        self.bw_rmk_atk = self.bw_rmk_atk.owner;
    }
    if (!isdefined(self.bw_rmk_atk) || !isplayer(self.bw_rmk_atk))
    {
        return self.bw_rmk_ds.idamage;
    }
    self.bw_rmk_mod = self.bw_rmk_ds.smeansofdeath;
    if (!isdefined(self.bw_rmk_mod))
    {
        self.bw_rmk_mod = "MOD_UNKNOWN";
    }
    if (level.bw_rmk_mel >= 1 && self.bw_rmk_mod == "MOD_MELEE")
    {
        return level.bw_rmz;
    }
    if (level.bw_rmk_hs >= 1 && self.bw_rmk_mod != "MOD_MELEE" && utility::isbulletdamage(self.bw_rmk_mod))
    {
        self.bw_rmk_loc = self.bw_rmk_ds.shitloc;
        if (!isdefined(self.bw_rmk_loc) || !(self.bw_rmk_loc == "head" || self.bw_rmk_loc == "helmet" || self.bw_rmk_loc == "neck"))
        {
            return level.bw_rmz;
        }
    }
    self.bw_rmk_m = level.bw_rmk_zd;
    if (level.bw_rmk_fxn >= 1)
    {
        self.bw_rmk_fr = self bw_rmk_damage_fx();
        if (self.bw_rmk_fr < 0.01)
        {
            return level.bw_rmz;
        }
        self.bw_rmk_m = self.bw_rmk_m * self.bw_rmk_fr;
    }
    if (level.bw_rmk_ex != 1.0 && (self.bw_rmk_mod == "MOD_BURNED" || self.bw_rmk_mod == "MOD_GRENADE" || self.bw_rmk_mod == "MOD_GRENADE_SPLASH" || self.bw_rmk_mod == "MOD_EXPLOSIVE" || self.bw_rmk_mod == "MOD_PROJECTILE_SPLASH" || self.bw_rmk_mod == "MOD_FIRE"))
    {
        self.bw_rmk_m = self.bw_rmk_m * level.bw_rmk_ex;
    }
    if (self.bw_rmk_m == 1.0)
    {
        return self bw_rmk_twice(self.bw_rmk_ds.idamage);
    }
    self.bw_rmk_out = int(self.bw_rmk_ds.idamage * self.bw_rmk_m);
    if (self.bw_rmk_out < 1)
    {
        self.bw_rmk_out = 1;
    }
    return self bw_rmk_twice(self.bw_rmk_out);
}

// ---------------------------------------------------------------- Essence earned (self = player)
bw_rm_on_currency(params)
{
    if (!isplayer(self) || !isdefined(params) || !isdefined(params.amount) || !isdefined(params.currencytype))
    {
        return;
    }
    if (params.currencytype != #"essence" || params.amount < 1 || !level.bw_rmk_live)
    {
        return;
    }
    if (isdefined(params.reason) && (params.reason == #"bw_rm_bonus" || params.reason == #"bw_ph_bonus" || params.reason == #"bw_pm_bonus"))
    {
        return;
    }
    if (level.bw_rmk_fxn >= 1 && getdvarint("bw_godmode", level.bw_rmz) < 1)
    {
        self bw_rmk_earn(params.amount);
    }
    if (level.bw_rmk_pm == 1.0)
    {
        return;
    }
    if (level.bw_rmk_pm < 1.0)
    {
        if (!isdefined(self.bw_rmk_debt))
        {
            self.bw_rmk_debt = level.bw_rmz;
        }
        self.bw_rmk_debt = self.bw_rmk_debt + params.amount * (1.0 - level.bw_rmk_pm);
        return;
    }
    if (!isdefined(self.bw_rmk_extra))
    {
        self.bw_rmk_extra = level.bw_rmz;
    }
    self.bw_rmk_extra = self.bw_rmk_extra + params.amount * (level.bw_rmk_pm - 1.0);
    if (self.bw_rmk_extra >= 1)
    {
        self.bw_rmk_give = int(self.bw_rmk_extra);
        self.bw_rmk_extra = self.bw_rmk_extra - self.bw_rmk_give;
        self currency::add_currency_amount(#"essence", self.bw_rmk_give, #"bw_rm_bonus");
    }
}

// ---------------------------------------------------------------- players
bw_rm_player_spawned(params)
{
    if (!isplayer(self) || isdefined(self.bw_rmk_running))
    {
        return;
    }
    self.bw_rmk_running = 1;
    self thread bw_rm_player_loop();
    self thread bw_rm_fire_watch();
}

// extra_ammo_per_shot: every shot costs n more bullets
bw_rm_fire_watch()
{
    self endon(#"disconnect");
    for (;;)
    {
        self waittill(#"weapon_fired");
        self bw_rmk_shot();
        if (!level.bw_rmk_live || level.bw_rmk_ammo < 1)
        {
            continue;
        }
        self.bw_rmk_fw = self getcurrentweapon();
        if (!isdefined(self.bw_rmk_fw))
        {
            continue;
        }
        self.bw_rmk_fc = self getweaponammoclip(self.bw_rmk_fw);
        if (isdefined(self.bw_rmk_fc) && self.bw_rmk_fc >= 1)
        {
            self.bw_rmk_fc = self.bw_rmk_fc - int(level.bw_rmk_ammo);
            if (self.bw_rmk_fc < 1)
            {
                self.bw_rmk_fc = level.bw_rmz;
            }
            self setweaponammoclip(self.bw_rmk_fw, self.bw_rmk_fc);
        }
    }
}

// self = player: salvage x for the custom tiers (only ever on rises; spending resets the mark)
bw_rm_salvage()
{
    if (!isdefined(self.bw_salv))
    {
        self.bw_rmk_ls = undefined;
        return;
    }
    if (!level.bw_rmk_live || level.bw_rmk_sm == 1.0 || !isdefined(self.bw_rmk_ls) || self.bw_salv <= self.bw_rmk_ls)
    {
        self.bw_rmk_ls = self.bw_salv;
        return;
    }
    if (!isdefined(self.bw_rmk_sx))
    {
        self.bw_rmk_sx = level.bw_rmz;
    }
    self.bw_rmk_sx = self.bw_rmk_sx + (self.bw_salv - self.bw_rmk_ls) * (level.bw_rmk_sm - 1.0);
    self.bw_rmk_sg = int(self.bw_rmk_sx);
    if (self.bw_rmk_sg != level.bw_rmz)
    {
        self.bw_rmk_sx = self.bw_rmk_sx - self.bw_rmk_sg;
        self.bw_salv = self.bw_salv + self.bw_rmk_sg;
        if (self.bw_salv < 1)
        {
            self.bw_salv = level.bw_rmz;
        }
        if (self.bw_rmk_sg >= 1)
        {
            self iprintln("^3RELIC TIER: +" + self.bw_rmk_sg + " Salvage (" + self.bw_salv + ")");
        }
        if (isdefined(level.players) && level.players.size >= 1 && level.players[level.bw_rmz] == self)
        {
            setdvar("bw_salvage", "" + self.bw_salv);
        }
    }
    self.bw_rmk_ls = self.bw_salv;
}

bw_rm_player_loop()
{
    self endon(#"disconnect");
    self.bw_rmk_tick = level.bw_rmz;
    self.bw_rmk_lh = undefined;
    self.bw_rmk_still_at = gettime();
    self.bw_rmk_fpos = self.origin;
    self.bw_rmk_jmp = undefined;
    for (;;)
    {
        wait 0.05;
        self.bw_rmk_tick = self.bw_rmk_tick + 1;
        if (self.bw_rmk_tick >= 10)
        {
            self.bw_rmk_tick = level.bw_rmz;
        }
        // no_jump (Force Jump wins)
        if (level.bw_rmk_live && level.bw_rmk_nojump >= 1 && getdvarint("bw_force_jump", level.bw_rmz) < 1)
        {
            if (!isdefined(self.bw_rmk_jmp))
            {
                self.bw_rmk_jmp = 1;
                self setjumpheightscale(0.1);
            }
        }
        else if (isdefined(self.bw_rmk_jmp))
        {
            self.bw_rmk_jmp = undefined;
            if (getdvarint("bw_force_jump", level.bw_rmz) < 1)
            {
                self setjumpheightscale(1.0);
            }
        }
        // salvage x (custom tiers): zm_blackwing_weapons.gsc keeps self.bw_salv; a rise since the last look is a pickup
        if (self.bw_rmk_tick == 3)
        {
            self bw_rm_salvage();
        }
        // the hunt effects: what the hands may do (also restores it after the last relic is off)
        if (level.bw_rmk_fxn >= 1 || isdefined(self.bw_rmk_used))
        {
            self bw_rmk_flags();
            if (level.bw_rmk_fxn >= 1)
            {
                self.bw_rmk_used = 1;
            }
            else
            {
                self bw_rmk_reset();
                if (self.bw_rmk_tick == 7)
                {
                    self.bw_rmk_used = undefined;
                }
            }
        }
        if (!level.bw_rmk_live || !isalive(self) || !isdefined(self.health) || istrue(self.inlaststand) || getdvarint("bw_godmode", level.bw_rmz) >= 1)
        {
            if (isdefined(self.bw_rmk_used))
            {
                self bw_rmk_reset();
            }
            self.bw_rmk_lh = undefined;
            continue;
        }
        // player_damage_mult: a health drop since the last look is a hit; add (or give back) the difference
        if (isdefined(self.bw_rmk_lh) && level.bw_rmk_pd != 1.0 && self.health < self.bw_rmk_lh)
        {
            self.bw_rmk_hit = self.bw_rmk_lh - self.health;
            if (level.bw_rmk_pd > 1.0)
            {
                self.bw_rmk_nh = self.health - int(self.bw_rmk_hit * (level.bw_rmk_pd - 1.0));
                if (self.bw_rmk_nh < 1)
                {
                    self.bw_rmk_nh = 1;
                }
            }
            else
            {
                self.bw_rmk_nh = self.health + int(self.bw_rmk_hit * (1.0 - level.bw_rmk_pd));
                if (isdefined(self.maxhealth) && self.bw_rmk_nh > self.maxhealth)
                {
                    self.bw_rmk_nh = self.maxhealth;
                }
            }
            self.health = self.bw_rmk_nh;
        }
        self.bw_rmk_hitn = level.bw_rmz;
        if (isdefined(self.bw_rmk_lh) && self.health < self.bw_rmk_lh)
        {
            self.bw_rmk_hitn = self.bw_rmk_lh - self.health;
        }
        // max_health_cap
        if (level.bw_rmk_cap >= 1 && self.health > level.bw_rmk_cap)
        {
            self.health = int(level.bw_rmk_cap);
        }
        // still_health_drain: after 2 s standing still, n health every half second (never below 10)
        if (level.bw_rmk_drain >= 1)
        {
            if (distance(self.origin, self.bw_rmk_fpos) > 12)
            {
                self.bw_rmk_fpos = self.origin;
                self.bw_rmk_still_at = gettime();
            }
            else if (gettime() - self.bw_rmk_still_at > 2000 && self.bw_rmk_tick == 1 && self.health > 10)
            {
                self.health = self.health - int(level.bw_rmk_drain);
                if (self.health < 10)
                {
                    self.health = 10;
                }
            }
        }
        if (level.bw_rmk_fxn >= 1)
        {
            self bw_rmk_player_fx();
        }
        self.bw_rmk_lh = self.health;
    }
}

// ---------------------------------------------------------------- RELIC HUNT EFFECTS (12-03): 66 relics, 66 effects
// level.bw_rmk_fx[<type>] = the relic's number (only while a relic with that type is equipped), level.bw_rmk_fxn = how many.
// Everybody in the match has them. Health a relic takes never kills (except three_hits_down) and never counts as a hit.
bw_rmk_v(k)
{
    if (isdefined(level.bw_rmk_fx[k]))
    {
        return level.bw_rmk_fx[k];
    }
    return level.bw_rmz;
}

// self = player or level: 1 every <relic number> seconds
bw_rmk_due(k)
{
    if (bw_rmk_v(k) < 1)
    {
        self.bw_rmk_tm[k] = undefined;
        return level.bw_rmz;
    }
    if (!isdefined(self.bw_rmk_tm[k]))
    {
        self.bw_rmk_tm[k] = gettime() + bw_rmk_v(k) * 1000;
        return level.bw_rmz;
    }
    if (gettime() < self.bw_rmk_tm[k])
    {
        return level.bw_rmz;
    }
    self.bw_rmk_tm[k] = gettime() + bw_rmk_v(k) * 1000;
    return 1;
}

bw_rmk_trial()
{
    return isdefined(level.bw_rt_state) && level.bw_rt_state >= 2;
}

bw_rmk_tell(t)
{
    for (level.bw_rmk_tli = level.bw_rmz; level.bw_rmk_tli < level.players.size; level.bw_rmk_tli++)
    {
        if (isdefined(level.players[level.bw_rmk_tli]) && isplayer(level.players[level.bw_rmk_tli]))
        {
            level.players[level.bw_rmk_tli] iprintlnbold(t);
        }
    }
}

// self = player: a small line, the same kind at most once in 8 s
bw_rmk_say(k, t)
{
    if (!isdefined(self.bw_rmk_sd))
    {
        self.bw_rmk_sd = [];
    }
    if (isdefined(self.bw_rmk_sd[k]) && gettime() - self.bw_rmk_sd[k] < 8000)
    {
        return;
    }
    self.bw_rmk_sd[k] = gettime();
    self iprintln("RELICS: " + t);
}

// self = player loses n health, never below lo
bw_rmk_lose(n, lo)
{
    if (!isalive(self) || istrue(self.inlaststand) || !isdefined(self.health) || self.health <= lo || getdvarint("bw_godmode", level.bw_rmz) >= 1)
    {
        return;
    }
    self.bw_rmk_lo_h = self.health - int(n);
    if (self.bw_rmk_lo_h < lo)
    {
        self.bw_rmk_lo_h = int(lo);
    }
    if (isdefined(self.bw_rmk_lh))
    {
        self.bw_rmk_lh = self.bw_rmk_lh - (self.health - self.bw_rmk_lo_h);
    }
    self.health = self.bw_rmk_lo_h;
}

// self = player pays n Essence (or what is left) -> how much it was
bw_rmk_take(n)
{
    self.bw_rmk_tkh = self currency::get_currency_amount(#"essence");
    if (!isdefined(self.bw_rmk_tkh))
    {
        return level.bw_rmz;
    }
    self.bw_rmk_tk = int(n);
    if (self.bw_rmk_tk > self.bw_rmk_tkh)
    {
        self.bw_rmk_tk = int(self.bw_rmk_tkh);
    }
    if (self.bw_rmk_tk < 1)
    {
        return level.bw_rmz;
    }
    self.bw_rmk_own = self.bw_rmk_tk;
    self.bw_rmk_ownt = gettime();
    self currency::sub_currency_amount(#"essence", self.bw_rmk_tk);
    return self.bw_rmk_tk;
}

// self = player: slower (rate x) for ms; a stronger one replaces a weaker one
bw_rmk_slow(rate, ms)
{
    if (isdefined(self.bw_rmk_slt) && gettime() < self.bw_rmk_slt && rate >= self.bw_rmk_slr)
    {
        return;
    }
    self.bw_rmk_slr = rate;
    self.bw_rmk_slt = gettime() + ms;
    self effect_slow::slow("bw_rmk_slow", rate, ms / 1000, self, undefined, undefined, "cold");
}

bw_rmk_nofire(secs)
{
    self.bw_rmk_nft = gettime() + int(secs * 1000);
}

// self = player goes down (real damage, so last stand works)
bw_rmk_down()
{
    self.bw_rmk_lh = undefined;
    self.bw_rmk_dz = self bw_rmk_near(250);
    if (isdefined(self.bw_rmk_dz))
    {
        self dodamage(self.health + 500, self.origin, self.bw_rmk_dz, self.bw_rmk_dz, "MOD_UNKNOWN");
        return;
    }
    self dodamage(self.health + 500, self.origin, undefined, undefined, "MOD_FALLING");
}

// self = player or zombie: the nearest living zombie within r; self.bw_rmk_nn = how many there are
bw_rmk_near(r)
{
    self.bw_rmk_nn = level.bw_rmz;
    self.bw_rmk_nb = undefined;
    self.bw_rmk_nl = getaiarrayinradius(self.origin, r);
    if (!isdefined(self.bw_rmk_nl))
    {
        return undefined;
    }
    for (self.bw_rmk_ni = level.bw_rmz; self.bw_rmk_ni < self.bw_rmk_nl.size; self.bw_rmk_ni++)
    {
        self.bw_rmk_ne = self.bw_rmk_nl[self.bw_rmk_ni];
        if (!isdefined(self.bw_rmk_ne) || !isalive(self.bw_rmk_ne) || !isdefined(self.bw_rmk_ne.team) || self.bw_rmk_ne.team != zm_utility::get_zombie_team())
        {
            continue;
        }
        self.bw_rmk_nn = self.bw_rmk_nn + 1;
        self.bw_rmk_nd = distance(self.origin, self.bw_rmk_ne.origin);
        if (!isdefined(self.bw_rmk_nb) || self.bw_rmk_nd < self.bw_rmk_nbd)
        {
            self.bw_rmk_nb = self.bw_rmk_ne;
            self.bw_rmk_nbd = self.bw_rmk_nd;
        }
    }
    return self.bw_rmk_nb;
}

// self = player: forget every running timer (down, dead, god mode, no relic on)
bw_rmk_reset()
{
    if (isdefined(self.bw_rmk_clean))
    {
        return;
    }
    self.bw_rmk_clean = 1;
    self.bw_rmk_tm = [];
    self.bw_rmk_sd = [];
    self.bw_rmk_ehn = [];
    self.bw_rmk_eht = [];
    self.bw_rmk_ehi = level.bw_rmz;
    self.bw_rmk_rwp = [];
    self.bw_rmk_rwi = level.bw_rmz;
    self.bw_rmk_rwl = undefined;
    self.bw_rmk_secn = level.bw_rmz;
    self.bw_rmk_nft = undefined;
    self.bw_rmk_air = undefined;
    self.bw_rmk_fear = undefined;
    self.bw_rmk_bleed = undefined;
    self.bw_rmk_h1 = undefined;
    self.bw_rmk_h2 = undefined;
    self.bw_rmk_wasrl = undefined;
    self.bw_rmk_cmp = undefined;
    self.bw_rmk_rlt = undefined;
    self.bw_rmk_rla = undefined;
    self.bw_rmk_airt = undefined;
    self.bw_rmk_slt = undefined;
    self.bw_rmk_la = undefined;
    self.bw_rmk_lps = undefined;
    self.bw_rmk_lw = undefined;
    self.bw_rmk_hs0 = undefined;
    self.bw_rmk_hs1 = undefined;
    if (isdefined(self.bw_rmk_blr))
    {
        self.bw_rmk_blr = undefined;
        self setblurforplayer(level.bw_rmz, 0.2);
    }
}

// self = player, every 0.05 s: what the hands may do now. Switched back on once when nothing forbids it any more.
bw_rmk_flags()
{
    self.bw_rmk_fup = level.bw_rmk_fxn >= 1 && isalive(self) && !istrue(self.inlaststand);
    self.bw_rmk_fw1 = self.bw_rmk_fup && ((isdefined(self.bw_rmk_nft) && gettime() < self.bw_rmk_nft) || isdefined(self.bw_rmk_air) || isdefined(self.bw_rmk_fear)
        || (isdefined(level.bw_rmk_bell) && gettime() < level.bw_rmk_bell && bw_rmk_v("bell_no_shoot") >= 1));
    if (self.bw_rmk_fw1)
    {
        if (!isdefined(self.bw_rmk_fo1) || self.bw_rmk_tick == 2 || self.bw_rmk_tick == 7)
        {
            self allowfire(level.bw_rmz);
        }
        self.bw_rmk_fo1 = 1;
    }
    else if (isdefined(self.bw_rmk_fo1))
    {
        self.bw_rmk_fo1 = undefined;
        self allowfire(1);
    }
    if (self.bw_rmk_tick != 2 && self.bw_rmk_tick != 7)
    {
        return;
    }
    if (self.bw_rmk_fup && bw_rmk_v("no_ads") >= 1)
    {
        self.bw_rmk_fo2 = 1;
        self allowads(level.bw_rmz);
    }
    else if (isdefined(self.bw_rmk_fo2))
    {
        self.bw_rmk_fo2 = undefined;
        self allowads(1);
    }
    if (self.bw_rmk_fup && bw_rmk_v("no_slide") >= 1)
    {
        self.bw_rmk_fo3 = 1;
        self allowslide(level.bw_rmz);
    }
    else if (isdefined(self.bw_rmk_fo3))
    {
        self.bw_rmk_fo3 = undefined;
        self allowslide(1);
    }
    if (self.bw_rmk_fup && bw_rmk_v("crouch_reload") >= 1 && self getstance() == "stand")
    {
        self.bw_rmk_fo4 = 1;
        self allowreload(level.bw_rmz);
    }
    else if (isdefined(self.bw_rmk_fo4))
    {
        self.bw_rmk_fo4 = undefined;
        self allowreload(1);
    }
}

// self = player that is up, every 0.05 s. self.bw_rmk_hitn = health lost to a hit since the last look
bw_rmk_player_fx()
{
    if (!isdefined(self.bw_rmk_tm))
    {
        self.bw_rmk_clean = undefined;
        self bw_rmk_reset();
    }
    self.bw_rmk_clean = undefined;
    self.bw_rmk_now = gettime();
    // a hit = 5 or more health, or armor
    self.bw_rmk_ishit = self.bw_rmk_hitn >= 5;
    if (isdefined(self.armorhealth))
    {
        if (isdefined(self.bw_rmk_la) && self.armorhealth < self.bw_rmk_la)
        {
            self.bw_rmk_ishit = true;
        }
        self.bw_rmk_la = self.armorhealth;
    }
    if (self.bw_rmk_ishit && (!isdefined(self.bw_rmk_hitt) || self.bw_rmk_now - self.bw_rmk_hitt >= 250))
    {
        self.bw_rmk_hitt = self.bw_rmk_now;
        self bw_rmk_hit();
        if (!isalive(self) || istrue(self.inlaststand))
        {
            return;
        }
    }
    self bw_rmk_money();
    self bw_rmk_move();
    self bw_rmk_hands();
    self bw_rmk_timers();
    if (self.bw_rmk_tick == 4)
    {
        self bw_rmk_half();
    }
    self.bw_rmk_secn = self.bw_rmk_secn + 1;
    if (self.bw_rmk_secn >= 20)
    {
        self.bw_rmk_secn = level.bw_rmz;
        self bw_rmk_second();
    }
    // shrinking_health: the limit of this player
    if (bw_rmk_v("shrinking_health") >= 1 && isdefined(self.bw_rmk_mycap) && self.health > self.bw_rmk_mycap)
    {
        self.health = int(self.bw_rmk_mycap);
    }
}

// self = player was hit
bw_rmk_hit()
{
    if (bw_rmk_v("armor_melt") >= 1 && isdefined(self.armorhealth) && self.armorhealth >= 1)
    {
        self armor::setarmorhealth(level.bw_rmz);
        self.bw_rmk_la = undefined;
        self bw_rmk_say("am", "your armor burned off");
    }
    if (bw_rmk_v("shrinking_health") >= 1)
    {
        if (!isdefined(self.bw_rmk_mycap))
        {
            self.bw_rmk_mycap = isdefined(self.maxhealth) ? self.maxhealth : 150;
        }
        self.bw_rmk_mycap = self.bw_rmk_mycap - bw_rmk_v("shrinking_health");
        if (self.bw_rmk_mycap < 40)
        {
            self.bw_rmk_mycap = 40;
        }
        self bw_rmk_say("sh", "your health limit is now " + self.bw_rmk_mycap);
    }
    if (bw_rmk_v("echo_hit") >= 1 && self.bw_rmk_hitn >= 5)
    {
        self.bw_rmk_ehn[self.bw_rmk_ehn.size] = self.bw_rmk_hitn / 2;
        self.bw_rmk_eht[self.bw_rmk_eht.size] = self.bw_rmk_now + bw_rmk_v("echo_hit") * 1000;
    }
    if (bw_rmk_v("hit_freeze") >= 1)
    {
        self bw_rmk_slow(0.5, bw_rmk_v("hit_freeze") * 1000);
    }
    if (bw_rmk_v("bleed_until_kill") >= 1 && !isdefined(self.bw_rmk_bleed))
    {
        self.bw_rmk_bleed = 1;
        self bw_rmk_say("bl", "you bleed until you get a kill");
    }
    if (bw_rmk_v("first_hit") >= 1 && (!isdefined(self.bw_rmk_fhr) || self.bw_rmk_fhr != level.bw_rmk_round))
    {
        self.bw_rmk_fhr = level.bw_rmk_round;
        self bw_rmk_lose(9999, bw_rmk_v("first_hit"));
    }
    if (bw_rmk_v("back_hits") >= 1)
    {
        self.bw_rmk_bz = self bw_rmk_near(220);
        if (isdefined(self.bw_rmk_bz))
        {
            self.bw_rmk_ba = self getplayerangles();
            self.bw_rmk_bd = vectordot(anglestoforward((level.bw_rmz, self.bw_rmk_ba[1], level.bw_rmz)), vectornormalize(self.bw_rmk_bz.origin - self.origin));
            if (self.bw_rmk_bd < -0.25)
            {
                self bw_rmk_lose(9999, 1);
                self bw_rmk_say("bk", "a hit from behind");
            }
        }
    }
    if (bw_rmk_v("three_hits_down") >= 1)
    {
        if (isdefined(self.bw_rmk_h2) && self.bw_rmk_now - self.bw_rmk_h2 <= bw_rmk_v("three_hits_down") * 1000)
        {
            self.bw_rmk_h1 = undefined;
            self.bw_rmk_h2 = undefined;
            self iprintlnbold("RELICS: 3 hits, you are down");
            self bw_rmk_down();
            return;
        }
        self.bw_rmk_h2 = self.bw_rmk_h1;
        self.bw_rmk_h1 = self.bw_rmk_now;
    }
}

// self = player: Essence that has to go (added up by the callbacks)
bw_rmk_money()
{
    if (isdefined(self.bw_rmk_toll))
    {
        self.bw_rmk_toll = undefined;
        self.bw_rmk_mh = self currency::get_currency_amount(#"essence");
        if (isdefined(self.bw_rmk_mh))
        {
            self.bw_rmk_mt = self bw_rmk_take(self.bw_rmk_mh * bw_rmk_v("door_toll") / 100);
            self iprintln("RELICS: the door took " + self.bw_rmk_mt + " more Essence");
        }
    }
    if (isdefined(self.bw_rmk_owe) && self.bw_rmk_owe >= 1)
    {
        self bw_rmk_take(self.bw_rmk_owe);
        self.bw_rmk_owe = level.bw_rmz;
    }
    if (isdefined(self.bw_rmk_owl) && self.bw_rmk_owl >= 1)
    {
        self.bw_rmk_held = (isdefined(self.bw_rmk_held) ? self.bw_rmk_held : level.bw_rmz) + self bw_rmk_take(self.bw_rmk_owl);
        self.bw_rmk_owl = level.bw_rmz;
    }
}

// self = player: running, jumping, aiming
bw_rmk_move()
{
    self.bw_rmk_gnd = self isonground();
    self.bw_rmk_vel = self getvelocity();
    if (!self.bw_rmk_gnd)
    {
        if (!isdefined(self.bw_rmk_airt))
        {
            self.bw_rmk_airt = self.bw_rmk_now;
        }
    }
    else if (isdefined(self.bw_rmk_airt))
    {
        if (bw_rmk_v("landing_stop") >= 1 && self.bw_rmk_now - self.bw_rmk_airt >= 300)
        {
            self setvelocity((level.bw_rmz, level.bw_rmz, level.bw_rmz));
            self bw_rmk_slow(0.2, bw_rmk_v("landing_stop") * 1000);
        }
        self.bw_rmk_airt = undefined;
    }
    if (bw_rmk_v("slow_backwards") >= 1 && self.bw_rmk_gnd)
    {
        self.bw_rmk_ba = self getplayerangles();
        if (vectordot(self.bw_rmk_vel, anglestoforward((level.bw_rmz, self.bw_rmk_ba[1], level.bw_rmz))) < -50)
        {
            self bw_rmk_slow(0.35, 500);
        }
    }
    // lift_off: up in the air, no shooting until the feet are down again
    if (self bw_rmk_due("lift_off") && self.bw_rmk_gnd)
    {
        self.bw_rmk_air = self.bw_rmk_now;
        self setvelocity((self.bw_rmk_vel[level.bw_rmz], self.bw_rmk_vel[1], 420));
    }
    if (isdefined(self.bw_rmk_air) && (bw_rmk_v("lift_off") < 1 || (self.bw_rmk_gnd && self.bw_rmk_now - self.bw_rmk_air > 300) || self.bw_rmk_now - self.bw_rmk_air > 4000))
    {
        self.bw_rmk_air = undefined;
    }
    if (bw_rmk_v("ads_blur") >= 1 && self adsbuttonpressed())
    {
        if (!isdefined(self.bw_rmk_blr) || self.bw_rmk_tick == 5)
        {
            self setblurforplayer(4, 0.15);
        }
        self.bw_rmk_blr = 1;
    }
    else if (isdefined(self.bw_rmk_blr))
    {
        self.bw_rmk_blr = undefined;
        self setblurforplayer(level.bw_rmz, 0.15);
    }
}

// self = player: reloading and swapping
bw_rmk_hands()
{
    if (bw_rmk_v("mag_dump") >= 1 || bw_rmk_v("reload_pause") >= 1)
    {
        if (self isreloading())
        {
            if (!isdefined(self.bw_rmk_wasrl) && bw_rmk_v("mag_dump") >= 1)
            {
                self.bw_rmk_rw = self getcurrentweapon();
                if (isdefined(self.bw_rmk_rw) && !isnullweapon(self.bw_rmk_rw))
                {
                    self setweaponammoclip(self.bw_rmk_rw, level.bw_rmz);
                }
            }
            self.bw_rmk_wasrl = 1;
        }
        else if (isdefined(self.bw_rmk_wasrl))
        {
            self.bw_rmk_wasrl = undefined;
            if (bw_rmk_v("reload_pause") >= 1)
            {
                self bw_rmk_nofire(bw_rmk_v("reload_pause"));
            }
        }
    }
    if (bw_rmk_v("swap_dump") >= 1 && isdefined(self.bw_rmk_pn))
    {
        self.bw_rmk_cw = self getcurrentweapon();
        if (isdefined(self.bw_rmk_cw) && !isnullweapon(self.bw_rmk_cw) && isdefined(self.bw_rmk_cw.basename) && issubstr(self.bw_rmk_pn, "|" + self.bw_rmk_cw.basename + "|"))
        {
            if (isdefined(self.bw_rmk_lw) && self.bw_rmk_lw.basename != self.bw_rmk_cw.basename && issubstr(self.bw_rmk_pn, "|" + self.bw_rmk_lw.basename + "|"))
            {
                self setweaponammoclip(self.bw_rmk_lw, level.bw_rmz);
            }
            self.bw_rmk_lw = self.bw_rmk_cw;
        }
    }
}

// self = player: things that come every n seconds
bw_rmk_timers()
{
    if (self bw_rmk_due("blackout") && !bw_rmk_trial())
    {
        self thread bw_rmk_black();
    }
    if (self bw_rmk_due("spin_around"))
    {
        self.bw_rmk_ba = self getplayerangles();
        self setplayerangles((self.bw_rmk_ba[level.bw_rmz], self.bw_rmk_ba[1] + 180, level.bw_rmz));
    }
    if (self bw_rmk_due("comet"))
    {
        self.bw_rmk_cmp = self.origin;
        self.bw_rmk_cmt = self.bw_rmk_now + 2000;
        self iprintlnbold("RELICS: a comet is coming, move!");
        if (isdefined(level.bw_rmk_fx_glow))
        {
            playfx(level.bw_rmk_fx_glow, self.bw_rmk_cmp + (0, 0, 40));
        }
    }
    if (isdefined(self.bw_rmk_cmp) && self.bw_rmk_now >= self.bw_rmk_cmt)
    {
        if (isdefined(level.bw_rmk_fx_boom))
        {
            playfx(level.bw_rmk_fx_boom, self.bw_rmk_cmp + (0, 0, 10));
        }
        earthquake(0.5, 0.8, self.bw_rmk_cmp, 500);
        if (distance(self.origin, self.bw_rmk_cmp) < 160)
        {
            self bw_rmk_lose(80, 5);
        }
        self.bw_rmk_cmp = undefined;
    }
    if (self bw_rmk_due("red_light"))
    {
        self.bw_rmk_rlt = self.bw_rmk_now;
        self.bw_rmk_rla = undefined;
        self iprintlnbold("RELICS: ^1RED LIGHT, stand still!");
    }
    if (isdefined(self.bw_rmk_rlt) && self.bw_rmk_now - self.bw_rmk_rlt >= 800)
    {
        if (!isdefined(self.bw_rmk_rla))
        {
            self.bw_rmk_rla = self.origin;
        }
        if (distance(self.origin, self.bw_rmk_rla) > 25)
        {
            self.bw_rmk_rlt = undefined;
            self bw_rmk_lose(30, 5);
            self iprintln("RELICS: you moved, -30 health");
        }
        else if (self.bw_rmk_now - self.bw_rmk_rlt >= 3800)
        {
            self.bw_rmk_rlt = undefined;
            self iprintlnbold("RELICS: ^2GREEN LIGHT");
        }
    }
    if (self bw_rmk_due("rewind") && !bw_rmk_trial() && self.bw_rmk_rwi >= 11)
    {
        self.bw_rmk_rwo = self.bw_rmk_rwp[self.bw_rmk_rwi % 11];
        self.bw_rmk_rwc = getclosestpointonnavmesh(self.bw_rmk_rwo);
        if (isdefined(self.bw_rmk_rwc) && distance(self.bw_rmk_rwc, self.bw_rmk_rwo) < 60)
        {
            self setorigin(self.bw_rmk_rwo + (0, 0, 4));
            self iprintlnbold("RELICS: 10 seconds back");
        }
        self.bw_rmk_rwi = level.bw_rmz;
        self.bw_rmk_rwl = undefined;
    }
    // echo_hit: half of the hit again
    if (self.bw_rmk_ehi < self.bw_rmk_ehn.size)
    {
        if (self.bw_rmk_now >= self.bw_rmk_eht[self.bw_rmk_ehi])
        {
            self bw_rmk_lose(self.bw_rmk_ehn[self.bw_rmk_ehi], 5);
            self.bw_rmk_ehi = self.bw_rmk_ehi + 1;
        }
    }
    else if (self.bw_rmk_ehi >= 1)
    {
        self.bw_rmk_ehn = [];
        self.bw_rmk_eht = [];
        self.bw_rmk_ehi = level.bw_rmz;
    }
}

bw_rmk_black()
{
    self endon(#"disconnect");
    level thread game_utility::fadetoblackforplayerkeepui(self, 1, 0.3);
    wait 2;
    level thread game_utility::fadetoblackforplayerkeepui(self, level.bw_rmz, 0.3);
}

// self = player, every half second: perks, guns, zombies close by
bw_rmk_half()
{
    if (bw_rmk_v("perk_sick") >= 1)
    {
        self.bw_rmk_pl = self zombie_perks::get_active_perks_str_array();
        if (isdefined(self.bw_rmk_pl))
        {
            if (isdefined(self.bw_rmk_lps) && self.bw_rmk_pl.size > self.bw_rmk_lps)
            {
                self bw_rmk_lose(9999, bw_rmk_v("perk_sick"));
                self iprintln("RELICS: the perk made you sick");
            }
            self.bw_rmk_lps = self.bw_rmk_pl.size;
        }
    }
    if (bw_rmk_v("one_spare_mag") >= 1 || bw_rmk_v("new_gun_no_ammo") >= 1 || bw_rmk_v("swap_dump") >= 1)
    {
        self bw_rmk_guns();
    }
    else
    {
        self.bw_rmk_kg = undefined;
        self.bw_rmk_pn = undefined;
    }
    if (bw_rmk_v("heavy_points") >= 1)
    {
        self.bw_rmk_mh = self currency::get_currency_amount(#"essence");
        if (isdefined(self.bw_rmk_mh) && self.bw_rmk_mh > bw_rmk_v("heavy_points"))
        {
            self bw_rmk_slow(0.7, 1500);
        }
    }
    self.bw_rmk_fear = undefined;
    if (bw_rmk_v("fear_no_shoot") >= 1)
    {
        self bw_rmk_near(118);
        if (self.bw_rmk_nn >= bw_rmk_v("fear_no_shoot"))
        {
            self.bw_rmk_fear = 1;
            self bw_rmk_say("fe", "too many zombies, you are too scared to shoot");
        }
    }
}

// self = player: the guns in the hands and on the back
bw_rmk_guns()
{
    self.bw_rmk_gl = self getweaponslistprimaries();
    if (!isdefined(self.bw_rmk_gl))
    {
        return;
    }
    self.bw_rmk_gn = "|";
    for (self.bw_rmk_gi = level.bw_rmz; self.bw_rmk_gi < self.bw_rmk_gl.size; self.bw_rmk_gi++)
    {
        self.bw_rmk_gw = self.bw_rmk_gl[self.bw_rmk_gi];
        if (!isdefined(self.bw_rmk_gw) || isnullweapon(self.bw_rmk_gw) || !isdefined(self.bw_rmk_gw.basename) || issubstr(self.bw_rmk_gw.basename, "_me_"))
        {
            continue;
        }
        self.bw_rmk_gn = self.bw_rmk_gn + self.bw_rmk_gw.basename + "|";
        if (bw_rmk_v("new_gun_no_ammo") >= 1 && isdefined(self.bw_rmk_kg) && !issubstr(self.bw_rmk_kg, "|" + self.bw_rmk_gw.basename + "|"))
        {
            self setweaponammostock(self.bw_rmk_gw, level.bw_rmz);
            self iprintln("RELICS: the new gun has no spare ammo");
        }
        if (bw_rmk_v("one_spare_mag") >= 1)
        {
            self.bw_rmk_gc = weaponclipsize(self.bw_rmk_gw);
            self.bw_rmk_gs = self getweaponammostock(self.bw_rmk_gw);
            if (isdefined(self.bw_rmk_gc) && isdefined(self.bw_rmk_gs) && self.bw_rmk_gc >= 1 && self.bw_rmk_gs > self.bw_rmk_gc)
            {
                self setweaponammostock(self.bw_rmk_gw, self.bw_rmk_gc);
            }
        }
    }
    self.bw_rmk_kg = self.bw_rmk_gn;
    self.bw_rmk_pn = self.bw_rmk_gn;
}

// self = player, every second
bw_rmk_second()
{
    if (bw_rmk_v("sprint_costs_health") >= 1 && self issprinting())
    {
        self bw_rmk_lose(bw_rmk_v("sprint_costs_health"), 20);
    }
    if (isdefined(self.bw_rmk_bleed))
    {
        if (bw_rmk_v("bleed_until_kill") < 1)
        {
            self.bw_rmk_bleed = undefined;
        }
        else
        {
            self bw_rmk_lose(bw_rmk_v("bleed_until_kill"), 5);
        }
    }
    if (bw_rmk_v("zombie_radiation") >= 1 && isdefined(self bw_rmk_near(100)))
    {
        self bw_rmk_lose(bw_rmk_v("zombie_radiation"), 5);
    }
    if (bw_rmk_v("round_clock") >= 1 && isdefined(level.bw_rmk_rst) && self.bw_rmk_now - level.bw_rmk_rst >= bw_rmk_v("round_clock") * 1000)
    {
        self bw_rmk_say("rc", "the round takes too long, you lose health");
        self bw_rmk_lose(5, 10);
    }
    if (bw_rmk_v("points_max") >= 1 || bw_rmk_v("points_leak") >= 1)
    {
        self.bw_rmk_mh = self currency::get_currency_amount(#"essence");
        if (isdefined(self.bw_rmk_mh) && bw_rmk_v("points_max") >= 1 && self.bw_rmk_mh > bw_rmk_v("points_max"))
        {
            self bw_rmk_take(self.bw_rmk_mh - bw_rmk_v("points_max"));
            self bw_rmk_say("px", "the cup is full, " + bw_rmk_v("points_max") + " points at most");
        }
        else if (isdefined(self.bw_rmk_mh) && bw_rmk_v("points_leak") >= 1 && self.bw_rmk_mh > 500)
        {
            self bw_rmk_take(bw_rmk_v("points_leak"));
        }
    }
    // rewind: where the player was, one spot a second, the last 11
    if (bw_rmk_v("rewind") >= 1 && self.bw_rmk_gnd)
    {
        if (isdefined(self.bw_rmk_rwl) && distance(self.bw_rmk_rwl, self.origin) > 700)
        {
            self.bw_rmk_rwi = level.bw_rmz;
        }
        self.bw_rmk_rwl = self.origin;
        self.bw_rmk_rwp[self.bw_rmk_rwi % 11] = self.origin;
        self.bw_rmk_rwi = self.bw_rmk_rwi + 1;
    }
}

// self = player fired
bw_rmk_shot()
{
    if (level.bw_rmk_fxn < 1 || !isdefined(self.bw_rmk_tm) || getdvarint("bw_godmode", level.bw_rmz) >= 1)
    {
        return;
    }
    if (bw_rmk_v("shot_costs_health") >= 1)
    {
        self bw_rmk_lose(bw_rmk_v("shot_costs_health"), 10);
    }
    if (bw_rmk_v("gun_overheat") >= 1)
    {
        if (!isdefined(self.bw_rmk_hs1) || gettime() - self.bw_rmk_hs1 > 450)
        {
            self.bw_rmk_hs0 = gettime();
        }
        self.bw_rmk_hs1 = gettime();
        if (self.bw_rmk_hs1 - self.bw_rmk_hs0 >= 2000)
        {
            self.bw_rmk_hs1 = undefined;
            self bw_rmk_nofire(bw_rmk_v("gun_overheat"));
            self iprintlnbold("RELICS: the gun is too hot");
        }
    }
    if (bw_rmk_v("gun_burns_up") < 1)
    {
        return;
    }
    self.bw_rmk_uw = self getcurrentweapon();
    if (!isdefined(self.bw_rmk_uw) || isnullweapon(self.bw_rmk_uw) || !isdefined(self.bw_rmk_uw.basename) || issubstr(self.bw_rmk_uw.basename, "_me_"))
    {
        return;
    }
    if (!isdefined(self.bw_rmk_us))
    {
        self.bw_rmk_us = [];
    }
    self.bw_rmk_ub = self.bw_rmk_uw.basename;
    self.bw_rmk_us[self.bw_rmk_ub] = (isdefined(self.bw_rmk_us[self.bw_rmk_ub]) ? self.bw_rmk_us[self.bw_rmk_ub] : level.bw_rmz) + 1;
    if (self.bw_rmk_us[self.bw_rmk_ub] == bw_rmk_v("gun_burns_up") - 50)
    {
        self iprintlnbold("RELICS: 50 shots until this gun is ash");
    }
    if (self.bw_rmk_us[self.bw_rmk_ub] < bw_rmk_v("gun_burns_up"))
    {
        return;
    }
    self.bw_rmk_us[self.bw_rmk_ub] = undefined;
    self.bw_rmk_ul = self getweaponslistprimaries();
    self iprintlnbold("RELICS: the gun is ash");
    self.bw_rmk_un = undefined;
    for (self.bw_rmk_ui = level.bw_rmz; isdefined(self.bw_rmk_ul) && self.bw_rmk_ui < self.bw_rmk_ul.size; self.bw_rmk_ui++)
    {
        self.bw_rmk_uo = self.bw_rmk_ul[self.bw_rmk_ui];
        if (isdefined(self.bw_rmk_uo) && !isnullweapon(self.bw_rmk_uo) && isdefined(self.bw_rmk_uo.basename) && self.bw_rmk_uo.basename != self.bw_rmk_ub && !issubstr(self.bw_rmk_uo.basename, "_me_"))
        {
            self.bw_rmk_un = self.bw_rmk_uo;
        }
    }
    if (isdefined(self.bw_rmk_un))
    {
        self takeweapon(self.bw_rmk_uw);
        self switchtoweapon(self.bw_rmk_un);
        return;
    }
    self setweaponammoclip(self.bw_rmk_uw, level.bw_rmz);
    self setweaponammostock(self.bw_rmk_uw, level.bw_rmz);
}

// ---------------------------------------------------------------- hunt effects: the level
bw_rmk_level_fx()
{
    if (bw_rmk_trial() && isdefined(level.bw_rmk_rst))
    {
        level.bw_rmk_rst = level.bw_rmk_rst + 500;   // the round waits during a Relic Trial: the clock too
    }
    if (level bw_rmk_due("whistle_sprint"))
    {
        level.bw_rmk_wht = gettime() + 8000;
        bw_rmk_tell("RELICS: the bone whistle, the zombies run!");
    }
    if (level bw_rmk_due("bell_no_shoot"))
    {
        level.bw_rmk_bell = gettime() + 4000;
        bw_rmk_tell("RELICS: the bell rings, nobody can shoot");
    }
}

// self = a living normal zombie, every half second; may raise level.bw_rmk_zw (2 sprint, 3 super sprint)
bw_rmk_zombie()
{
    if (!isdefined(self.bw_rmk_born))
    {
        self.bw_rmk_born = gettime();
    }
    if (isdefined(self.bw_rmk_tomb))
    {
        level.bw_rmk_tbn = level.bw_rmk_tbn + 1;
    }
    if (bw_rmk_v("invisible_zombies") >= 1)
    {
        if (!isdefined(self.bw_rmk_inv))
        {
            self.bw_rmk_inv = 1 + randomint(int(bw_rmk_v("invisible_zombies")));
            if (self.bw_rmk_inv == 1)
            {
                self hide();
            }
        }
    }
    else if (isdefined(self.bw_rmk_inv))
    {
        if (self.bw_rmk_inv == 1)
        {
            self show();
        }
        self.bw_rmk_inv = undefined;
    }
    if (bw_rmk_v("oni_zombies") >= 1)
    {
        if (!isdefined(self.bw_rmk_oni))
        {
            self.bw_rmk_oni = 1 + randomint(int(bw_rmk_v("oni_zombies")));
            if (self.bw_rmk_oni == 1 && isdefined(self.maxhealth) && isdefined(self.health))
            {
                self.maxhealth = int(self.maxhealth * 4);
                self.health = int(self.health * 4);
            }
        }
        if (self.bw_rmk_oni == 1)
        {
            level.bw_rmk_zw = 3;
        }
    }
    if (bw_rmk_v("unwatched_zombies") >= 1)
    {
        self.bw_rmk_seen = undefined;
        for (self.bw_rmk_wi = level.bw_rmz; self.bw_rmk_wi < level.players.size; self.bw_rmk_wi++)
        {
            self.bw_rmk_wp = level.players[self.bw_rmk_wi];
            if (isdefined(self.bw_rmk_wp) && isplayer(self.bw_rmk_wp) && isalive(self.bw_rmk_wp)
                && vectordot(anglestoforward(self.bw_rmk_wp getplayerangles()), vectornormalize(self.origin - self.bw_rmk_wp.origin)) > 0.5)
            {
                self.bw_rmk_seen = 1;
            }
        }
        if (!isdefined(self.bw_rmk_seen))
        {
            level.bw_rmk_zw = 3;
        }
    }
}

// self = player, at a round start (level.bw_rmk_firstround = the first one we see)
bw_rmk_round_fx()
{
    if (isdefined(self.bw_rmk_held) && self.bw_rmk_held >= 1)
    {
        self currency::add_currency_amount(#"essence", int(self.bw_rmk_held), #"bw_rm_bonus");
        self iprintln("RELICS: payday, +" + int(self.bw_rmk_held) + " Essence");
        self.bw_rmk_held = level.bw_rmz;
    }
    if (level.bw_rmk_firstround || level.bw_rmk_fxn < 1 || !isalive(self) || istrue(self.inlaststand))
    {
        return;
    }
    if (bw_rmk_v("coin_flip") >= 1)
    {
        if (randomint(100) < 50)
        {
            self currency::add_currency_amount(#"essence", int(bw_rmk_v("coin_flip")), #"bw_rm_bonus");
            self iprintlnbold("RELICS: heads, +" + int(bw_rmk_v("coin_flip")) + " Essence");
        }
        else
        {
            self.bw_rmk_mh = self currency::get_currency_amount(#"essence");
            if (isdefined(self.bw_rmk_mh))
            {
                self.bw_rmk_mt = self bw_rmk_take(self.bw_rmk_mh / 2);
                self iprintlnbold("RELICS: tails, -" + self.bw_rmk_mt + " Essence");
            }
        }
    }
    if (bw_rmk_v("round_ammo_loss") >= 1)
    {
        self.bw_rmk_gl = self getweaponslistprimaries();
        if (isdefined(self.bw_rmk_gl) && self.bw_rmk_gl.size >= 1)
        {
            self.bw_rmk_gw = self.bw_rmk_gl[randomint(self.bw_rmk_gl.size)];
            if (isdefined(self.bw_rmk_gw) && !isnullweapon(self.bw_rmk_gw))
            {
                self setweaponammostock(self.bw_rmk_gw, level.bw_rmz);
                self iprintln("RELICS: one of your guns lost its spare ammo");
            }
        }
    }
    if (bw_rmk_v("perk_rot") >= 1 && level.bw_rmk_round % int(bw_rmk_v("perk_rot")) < 1)
    {
        self.bw_rmk_pl = self zombie_perks::get_active_perks_str_array();
        if (isdefined(self.bw_rmk_pl) && self.bw_rmk_pl.size >= 1)
        {
            self zombie_perks::take_perk(self.bw_rmk_pl[randomint(self.bw_rmk_pl.size)]);
            self iprintlnbold("RELICS: one of your perks rotted away");
        }
    }
}

// ---------------------------------------------------------------- hunt effects: callbacks
// self = zombie (attacker and means of death are on it) -> 1.0 normal, less = x, 0 = nothing
bw_rmk_damage_fx()
{
    self.bw_rmk_dr = 1.0;
    self.bw_rmk_real = self.bw_rmk_mod != "MOD_UNKNOWN" && self.bw_rmk_mod != "MOD_TRIGGER_HURT";
    self.bw_rmk_bul = self.bw_rmk_mod != "MOD_MELEE" && utility::isbulletdamage(self.bw_rmk_mod);
    if (!self.bw_rmk_real)
    {
        return self.bw_rmk_dr;
    }
    if (bw_rmk_v("first_bullet_nothing") >= 1)
    {
        if (!isdefined(self.bw_rmk_b1))
        {
            self.bw_rmk_b1 = gettime();
        }
        if (gettime() == self.bw_rmk_b1)
        {
            return level.bw_rmz;   // every pellet of one shot is one hit
        }
    }
    if (bw_rmk_v("far_immune") >= 1 && distance(self.origin, self.bw_rmk_atk.origin) > bw_rmk_v("far_immune") * 39.37)
    {
        self.bw_rmk_atk bw_rmk_say("fa", "too far away, go closer");
        return level.bw_rmz;
    }
    if (self.bw_rmk_bul)
    {
        if (bw_rmk_v("misfire") >= 1 && randomint(int(bw_rmk_v("misfire"))) < 1)
        {
            return level.bw_rmz;
        }
        if (bw_rmk_v("still_to_shoot") >= 1 && length(self.bw_rmk_atk getvelocity()) > 40)
        {
            self.bw_rmk_atk bw_rmk_say("st", "stand still to hurt them");
            return level.bw_rmz;
        }
        if (bw_rmk_v("limbs_immune") >= 1 && isdefined(self.bw_rmk_ds.shitloc) && bw_rmk_limb(self.bw_rmk_ds.shitloc))
        {
            return level.bw_rmz;
        }
        if (bw_rmk_v("old_zombies") >= 1 && level.bw_rmk_mel < 1 && isdefined(self.bw_rmk_born) && gettime() - self.bw_rmk_born >= bw_rmk_v("old_zombies") * 1000)
        {
            self.bw_rmk_atk bw_rmk_say("ol", "this zombie is too old for bullets, use the knife or explosions");
            return level.bw_rmz;
        }
    }
    if (bw_rmk_v("third_hit_heals") >= 1 && self.aicategory === "normal")
    {
        if (!isdefined(self.bw_rmk_hct) || self.bw_rmk_hct != gettime())
        {
            self.bw_rmk_hct = gettime();
            self.bw_rmk_hc = (isdefined(self.bw_rmk_hc) && self.bw_rmk_hc < bw_rmk_v("third_hit_heals")) ? self.bw_rmk_hc + 1 : 1;
        }
        if (self.bw_rmk_hc >= bw_rmk_v("third_hit_heals"))
        {
            if (isdefined(self.maxhealth) && isdefined(self.health))
            {
                self.health = int(min(self.maxhealth, self.health + self.bw_rmk_ds.idamage));
            }
            return level.bw_rmz;
        }
    }
    if (bw_rmk_v("kill_tempo") >= 1 && (!isdefined(self.bw_rmk_atk.bw_rmk_lk) || gettime() - self.bw_rmk_atk.bw_rmk_lk > bw_rmk_v("kill_tempo") * 1000))
    {
        self.bw_rmk_dr = self.bw_rmk_dr * 0.5;
    }
    if (bw_rmk_v("hurt_weak") >= 1 && isdefined(self.bw_rmk_atk.health) && isdefined(self.bw_rmk_atk.maxhealth) && self.bw_rmk_atk.maxhealth >= 1)
    {
        self.bw_rmk_hw = self.bw_rmk_atk.health / self.bw_rmk_atk.maxhealth;
        if (self.bw_rmk_hw < 0.25)
        {
            self.bw_rmk_hw = 0.25;
        }
        if (self.bw_rmk_hw < 1.0)
        {
            self.bw_rmk_dr = self.bw_rmk_dr * self.bw_rmk_hw;
        }
    }
    if (bw_rmk_v("pack_guard") >= 1)
    {
        if (!isdefined(self.bw_rmk_pgt) || gettime() - self.bw_rmk_pgt > 400)
        {
            self.bw_rmk_pgt = gettime();
            self bw_rmk_near(79);   // the zombie itself is one of them
            self.bw_rmk_pg = self.bw_rmk_nn >= 2;
        }
        if (self.bw_rmk_pg)
        {
            self.bw_rmk_dr = self.bw_rmk_dr * 0.33;
        }
    }
    return self.bw_rmk_dr;
}

bw_rmk_limb(loc)
{
    return issubstr(loc, "_arm") || issubstr(loc, "_leg") || issubstr(loc, "_hand") || issubstr(loc, "_foot");
}

// self = zombie, n = the damage that is left: killed_twice stops the first hit that would kill
bw_rmk_twice(n)
{
    if (level.bw_rmk_fxn < 1 || bw_rmk_v("killed_twice") < 1 || isdefined(self.bw_rmk_l2) || !self.bw_rmk_real || !(self.aicategory === "normal")
        || !isdefined(self.health) || !isdefined(self.maxhealth) || n < self.health * 0.6)
    {
        return n;
    }
    self.bw_rmk_l2 = 1;
    self.health = self.maxhealth;
    return level.bw_rmz;
}

// self = the AI that died
bw_rmk_on_killed(params)
{
    if (level.bw_rmk_fxn < 1 || !isdefined(params) || !isdefined(params.eattacker) || isdefined(self.bw_rmk_dead))
    {
        return;
    }
    self.bw_rmk_dead = 1;
    level.bw_rmk_kp = params.eattacker;
    if (!isplayer(level.bw_rmk_kp) && isdefined(level.bw_rmk_kp.owner))
    {
        level.bw_rmk_kp = level.bw_rmk_kp.owner;
    }
    if (!isplayer(level.bw_rmk_kp))
    {
        return;
    }
    level.bw_rmk_kp.bw_rmk_lk = gettime();
    level.bw_rmk_kp.bw_rmk_bleed = undefined;
    if (bw_rmk_v("kill_costs_health") >= 1)
    {
        level.bw_rmk_kp bw_rmk_lose(bw_rmk_v("kill_costs_health"), 10);
    }
    if (bw_rmk_v("kill_fee") >= 1)
    {
        level.bw_rmk_kp.bw_rmk_kf = (isdefined(level.bw_rmk_kp.bw_rmk_kf) ? level.bw_rmk_kp.bw_rmk_kf : level.bw_rmz) + 1;
        if (level.bw_rmk_kp.bw_rmk_kf >= 10)
        {
            level.bw_rmk_kp.bw_rmk_kf = level.bw_rmz;
            level.bw_rmk_kp bw_rmk_take(bw_rmk_v("kill_fee"));
            level.bw_rmk_kp iprintln("RELICS: 10 kills, the undertaker wants " + bw_rmk_v("kill_fee"));
        }
    }
    if (bw_rmk_v("oni_zombies") >= 1 && isdefined(self.bw_rmk_oni) && self.bw_rmk_oni == 1)
    {
        level.bw_rmk_kp currency::add_currency_amount(#"essence", 200, #"bw_rm_bonus");
        level.bw_rmk_kp iprintln("RELICS: Oni, +200 Essence");
    }
    if (bw_rmk_v("tomb_spawn") >= 1 && !isdefined(self.bw_rmk_tomb) && !bw_rmk_trial())
    {
        level.bw_rmk_tbk = level.bw_rmk_tbk + 1;
        if (level.bw_rmk_tbk >= bw_rmk_v("tomb_spawn") && level.bw_rmk_tbn < 4)
        {
            level.bw_rmk_tbk = level.bw_rmz;
            level.bw_rmk_tbo = getclosestpointonnavmesh(self.origin + anglestoforward((level.bw_rmz, randomint(360), level.bw_rmz)) * 120);
            if (isdefined(level.bw_rmk_tbo))
            {
                level.bw_rmk_tbz = mp_agent::spawnnewagentaitype("sat_spawner_zombie_base_zm", level.bw_rmk_tbo, (level.bw_rmz, randomint(360), level.bw_rmz), zm_utility::get_zombie_team());
                if (isdefined(level.bw_rmk_tbz))
                {
                    level.bw_rmk_tbz.bw_rmk_tomb = 1;
                    level.bw_rmk_tbz.favoriteenemy = level.bw_rmk_kp;
                    level.bw_rmk_tbn = level.bw_rmk_tbn + 1;
                }
            }
        }
    }
}

// self = player earned n: how much of it has to go away again (bw_rmk_money does it)
bw_rmk_earn(n)
{
    self.bw_rmk_en = n;
    if (bw_rmk_v("start_debt") >= 1)
    {
        self.bw_rmk_dbt = isdefined(self.bw_rmk_dbt) ? self.bw_rmk_dbt : level.bw_rmz;
        self.bw_rmk_dbl = bw_rmk_v("start_debt") - self.bw_rmk_dbt;
        if (self.bw_rmk_dbl >= 1)
        {
            self.bw_rmk_dbl = int(min(self.bw_rmk_dbl, self.bw_rmk_en));
            self.bw_rmk_dbt = self.bw_rmk_dbt + self.bw_rmk_dbl;
            self.bw_rmk_en = self.bw_rmk_en - self.bw_rmk_dbl;
            self.bw_rmk_owe = (isdefined(self.bw_rmk_owe) ? self.bw_rmk_owe : level.bw_rmz) + self.bw_rmk_dbl;
            if (self.bw_rmk_dbt >= bw_rmk_v("start_debt"))
            {
                self iprintlnbold("RELICS: the temple is paid");
            }
        }
    }
    if (self.bw_rmk_en < 1)
    {
        return;
    }
    if (bw_rmk_v("no_early_points") >= 1 && isdefined(level.bw_rmk_rst) && gettime() - level.bw_rmk_rst < bw_rmk_v("no_early_points") * 1000)
    {
        self.bw_rmk_owe = (isdefined(self.bw_rmk_owe) ? self.bw_rmk_owe : level.bw_rmz) + self.bw_rmk_en;
        return;
    }
    if (bw_rmk_v("pay_later") >= 1)
    {
        self.bw_rmk_owl = (isdefined(self.bw_rmk_owl) ? self.bw_rmk_owl : level.bw_rmz) + self.bw_rmk_en;
    }
}

// self = player spent Essence (our own charges do not count)
bw_rmk_on_spend(params)
{
    if (level.bw_rmk_fxn < 1 || !isplayer(self) || !isdefined(params) || !isdefined(params.amount) || !isdefined(params.currencytype))
    {
        return;
    }
    if (params.currencytype != #"essence" || params.amount < 1 || getdvarint("bw_godmode", level.bw_rmz) >= 1)
    {
        return;
    }
    if (isdefined(self.bw_rmk_own) && self.bw_rmk_own == params.amount && gettime() - self.bw_rmk_ownt <= 100)
    {
        return;
    }
    if (bw_rmk_v("price_up") >= 1)
    {
        self.bw_rmk_owe = (isdefined(self.bw_rmk_owe) ? self.bw_rmk_owe : level.bw_rmz) + int(params.amount * bw_rmk_v("price_up") / 100);
    }
    if (bw_rmk_v("buy_hurts") >= 1 && (!isdefined(self.bw_rmk_bht) || gettime() - self.bw_rmk_bht >= 1000))
    {
        self.bw_rmk_bht = gettime();
        self bw_rmk_lose(bw_rmk_v("buy_hurts"), 10);
    }
}

bw_rmk_on_door(params)
{
    if (level.bw_rmk_fxn < 1 || bw_rmk_v("door_toll") < 1 || !isdefined(params) || !isdefined(params.doorbuy_origin))
    {
        return;
    }
    level.bw_rmk_dp1 = undefined;
    for (level.bw_rmk_di = level.bw_rmz; level.bw_rmk_di < level.players.size; level.bw_rmk_di++)
    {
        level.bw_rmk_dq = level.players[level.bw_rmk_di];
        if (!isdefined(level.bw_rmk_dq) || !isplayer(level.bw_rmk_dq) || distance(level.bw_rmk_dq.origin, params.doorbuy_origin) > 600)
        {
            continue;
        }
        if (!isdefined(level.bw_rmk_dp1) || distance(level.bw_rmk_dq.origin, params.doorbuy_origin) < distance(level.bw_rmk_dp1.origin, params.doorbuy_origin))
        {
            level.bw_rmk_dp1 = level.bw_rmk_dq;
        }
    }
    if (isdefined(level.bw_rmk_dp1))
    {
        level.bw_rmk_dp1.bw_rmk_toll = 1;
    }
}

bw_rmk_on_powerup(params)
{
    if (level.bw_rmk_fxn < 1 || bw_rmk_v("powerup_slow") < 1 || !isdefined(params) || !isdefined(params.player) || !isplayer(params.player) || !isalive(params.player))
    {
        return;
    }
    params.player bw_rmk_slow(0.5, bw_rmk_v("powerup_slow") * 1000);
}

// self = player that goes down
bw_rmk_on_down(params)
{
    if (level.bw_rmk_fxn < 1 || !isplayer(self) || bw_rmk_v("down_team_broke") < 1)
    {
        return;
    }
    for (level.bw_rmk_di = level.bw_rmz; level.bw_rmk_di < level.players.size; level.bw_rmk_di++)
    {
        level.bw_rmk_dq = level.players[level.bw_rmk_di];
        if (isdefined(level.bw_rmk_dq) && isplayer(level.bw_rmk_dq))
        {
            level.bw_rmk_dq bw_rmk_take(99999999);
        }
    }
    bw_rmk_tell("RELICS: a player is down, all points are gone");
}
'''


# ------------------------------------------------------------------------------------------------ Lua (picker rows)
def lstr(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def effect_text(r):
    e = r.get("effect") or {}
    spec = EFFECTS.get(e.get("type"), {})
    v = e.get("value")
    lab = spec.get("label", e.get("type", ""))
    if spec.get("value") in ("mult", "int", "pct"):
        lab = lab.replace(" x", " x%s" % v).replace(" n%", " %s%%" % v).replace(" n ", " %s " % v)
        if " x" not in lab and str(v) not in lab:
            lab += " (%s)" % v
    return lab


def rgb_num(c):
    """'#rrggbb' -> the Lua number 0xrrggbb"""
    c = str(c or "#ffffff").lstrip("#")
    return "0x" + (c.lower() if re.fullmatch(r"[0-9a-fA-F]{6}", c) else "ffffff")


LUA_HELPERS = r'''  local CL = rawget(G, "CLUA")
  local hashName = rawget(G, "xhash") or rawget(G, "PushXHash") or (type(CL) == "table" and CL.PushXHash)
  local hashDvar = rawget(G, "xhashdvar") or rawget(G, "PushXHashDvar") or (type(CL) == "table" and CL.PushXHashDvar)
  local function field(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok and v ~= nil then return v end
    if type(hashName) == "function" then
      ok, v = pcall(function() return t[hashName(k)] end)
      if ok then return v end
    end
    return nil
  end
  local function dkey(name)
    if type(hashDvar) == "function" then
      local ok, h = pcall(hashDvar, name)
      if ok and h ~= nil then return h end
    end
    return name
  end
  local function getDvar(name, def)
    local f = field(rawget(G, "Dvar"), "GetDvarString") or field(rawget(G, "Dvar"), "0x254084d7ca2317bb")
    if type(f) == "function" then
      local ok, v = pcall(f, dkey(name))
      if ok and v ~= nil and tostring(v) ~= "" then return tostring(v) end
    end
    return def
  end
  local function setDvar(name, val)
    local s = tostring(val)
    local f = field(rawget(G, "Dvar"), "SetDvarString")
    if type(f) == "function" then pcall(f, dkey(name), s) end
    local exec = field(rawget(G, "Engine"), "ExecNow") or field(rawget(G, "Engine"), "0xeb81a5136c5503e4")
    if type(exec) == "function" then pcall(exec, "set " .. name .. " \"" .. s .. "\"", 0) end
  end
  local function inMatch()
    local f = field(rawget(G, "Engine"), "InFrontend")
    if type(f) ~= "function" then return false end
    local ok, v = pcall(f)
    return ok and v == false
  end
'''

LUA_API = r'''  -- API for the RelicSelectMenu overlay (blackwing_cursed_holocrons_post.lua) and anyone else:
  --   R.selected(item) / R.select(item, on) -> read back ok / R.points() -> points, count / R.check(final) -> state, text
  --   state "ok" (green) | "wait" (the game has not caught up yet) | "bad" (red) | "menu" (saved, applies at load)
  function R.selected(it)
    return type(it) == "table" and getDvar(it.dvar, "0") == "1"
  end
  function R.select(it, on)
    if type(it) ~= "table" then return false end
    setDvar(it.dvar, on and "1" or "0")
    if on and getDvar("bw_relics", "") == "" then setDvar("bw_relics", "1") end
    R.touched = true
    return R.selected(it) == (on and true or false)
  end
  function R.points()
    local p, n = 0, 0
    for _, row in ipairs(R.items) do
      if row.pts and getDvar(row.dvar, "0") == "1" then p = p + row.pts; n = n + 1 end
    end
    return p, n
  end
  function R.tiersOn()
    local on = {}
    for _, t in ipairs(R.tiers) do
      for _, it in ipairs(t.items) do
        if R.selected(it) then on[#on + 1] = t.id; break end
      end
    end
    return table.concat(on, ",")
  end
  function R.check(final)
    local p, n = R.points()
    local want = R.tiersOn()
    if not inMatch() then
      return "menu", "SAVED: " .. n .. " relic(s), " .. p .. " pts" .. (want ~= "" and (", tiers " .. want) or "") .. " - applies when the match loads"
    end
    if getDvar("bw_rm_gsc", "") ~= "loaded" then return "bad", "RELIC SCRIPT NOT LOADED (bw_rm_gsc)" end
    local st = getDvar("bw_rm_status", "")
    if st:find("off", 1, true) == 1 and n > 0 then return "bad", "RELIC MAKER IS OFF (bw_relics 0)" end
    local got = tonumber(string.match(st, "(%d+) equipped"))
    local tiers = getDvar("bw_rm_tiers", "")
    if got == n and tiers == want then
      R.touched = nil
      return "ok", "GAME CONFIRMED: " .. n .. " equipped" .. (want ~= "" and (", tier effects " .. want) or "")
    end
    if R.touched and not final then return "wait", "CHECKING WITH THE GAME..." end
    R.touched = nil
    return "bad", "GAME HAS " .. tostring(got or "?") .. " EQUIPPED / TIERS '" .. tiers .. "' (menu: " .. n .. ")"
  end
'''


def lua_text(D):
    rows = menu_relics(D)
    tm = tier_map(D)
    stock_rows = [r for r in rows if not (r.get("tier") and r["tier"] in tm)]
    maps = []
    by_map = {}
    for r in stock_rows:
        if r["map"] not in by_map:
            by_map[r["map"]] = []
            maps.append(r["map"])
        by_map[r["map"]].append(r)
    tiers = custom_tiers(D)
    out = [
        "-- Blackwing Station: RELIC MAKER picker rows (BO7 Kronos), GENERATED by tools\\relic_maker_core.py from",
        "-- data\\relics\\relics.json - do not edit here. %d relics in %d map sections, %d custom curse tiers."
        % (len(rows), len(maps), len(tiers)),
        "-- Publishes BLACKWING_RELICMAKER.sections for BO7 Settings (blackwing_native_pages_post.lua sharedRows, the same",
        "-- { name, dvar, desc, opts } shape as BLACKWING_QOL.rows). Each row sets dvar bw_rm_<id> 1 = equipped; the first row",
        "-- is the master switch bw_relics. scripts\\zm_blackwing_relics.gsc applies the effects.",
        "-- 12-01 CUSTOM CURSE TIERS: BLACKWING_RELICMAKER.tiers = the owner's tiers after BO7's Wicked (name, colour, icon,",
        "-- points, effects, items); their relics get their own Settings section and the RelicSelectMenu overlay",
        "-- (blackwing_cursed_holocrons_post.lua) shows them as extra rows. R.check() = the green / red game check.",
        "-- OFF unless switched: this file is only in mods\\blackwing_menu\\lua while tools\\relic_maker_core.py on is set.",
        "-- Locals only; BLACKWING_RELICMAKER is this file's own shared table (rawset).",
        "do",
        "  local G = _G",
    ]
    out += LUA_HELPERS.rstrip("\n").split("\n")
    out += [
        "  local OFF_ON = { { \"Off\", \"0\" }, { \"Equipped\", \"1\" } }",
        "  local R = { version = \"1.1\", count = %d, sections = {}, tiers = {} }" % len(rows),
        "  R.stock = { { num = 0, name = \"Blessing\", rgb = 0x7dd3fc }, { num = 1, name = \"Grim\", rgb = 0x72c6e3 },",
        "    { num = 2, name = \"Sinister\", rgb = 0xc2a0fb }, { num = 3, name = \"Wicked\", rgb = 0xff8188 } }",
        "  local function sec(id, name, rows) R.sections[#R.sections + 1] = { id = id, name = name, rows = rows } end",
        "  local function relic(id, name, tier, desc, pts, art)",
        "    return { name = name .. \" (\" .. tier .. \")\", dvar = \"bw_rm_\" .. id, desc = desc, opts = OFF_ON, pts = pts,"
        " art = (art ~= \"\" and art or nil) }",
        "  end",
        "  local function tier(id, num, name, rgb, icon, pts, fx)",
        "    local t = { id = id, num = num, name = name, rgb = rgb, icon = icon, points = pts, fx = fx, items = {} }",
        "    R.tiers[#R.tiers + 1] = t",
        "    return t",
        "  end",
        "  local function titem(t, id, name, desc, art)",
        "    local row = relic(id, name, t.name .. \" +\" .. t.points, desc, t.points)",
        "    t.items[#t.items + 1] = { id = id, name = name, desc = desc, art = art, dvar = row.dvar, pts = t.points, tier = t }",
        "    return row",
        "  end",
        "  sec(\"bw_relicmaker\", \"BLACKWING STATION: RELIC MAKER\", {",
        "    { name = \"Relic Maker Relics\", dvar = \"bw_relics\", desc = \"Master switch: the equipped relics below only work"
        " while this is On.\",",
        "      opts = { { \"Off\", \"0\" }, { \"On\", \"1\" } } },",
        "  })",
    ]
    for mi, mname in enumerate(maps):
        out.append("  sec(%s, %s, {" % (lstr("bw_relicmaker_" + (slug(mname) or str(mi + 1))),
                                       lstr("BLACKWING STATION: RELICS - " + mname.upper())))
        for r in by_map[mname]:
            tier = TIERS.get(r.get("points"), "Grim") + (" +%d" % r["points"] if r.get("points") else "")
            out.append("    relic(%s, %s, %s, %s, %d, %s)," % (lstr(r["id"]), lstr(r["name"]), lstr(tier), lstr(relic_desc(r)),
                                                          int(r.get("points") or 0), lstr(r.get("icon") or "")))
        out.append("  })")
    for t in tiers:
        var = "t_" + t["id"]
        out.append("  local %s = tier(%s, %d, %s, %s, %s, %d, %s)" % (
            var, lstr(t["id"]), t["num"], lstr(t["name"]), rgb_num(t.get("color")), lstr(t.get("icon") or ""),
            int(t.get("points") or 1), lstr(tier_effect_text(t))))
        mine = [r for r in rows if r.get("tier") == t["id"]]
        if not mine:
            continue
        out.append("  sec(%s, %s, {" % (lstr("bw_relicmaker_tier_" + t["id"]), lstr(
            "BLACKWING STATION: CURSE TIER %d - %s" % (t["num"], t["name"].upper()))))
        for r in mine:
            out.append("    titem(%s, %s, %s, %s, %s)," % (var, lstr(r["id"]), lstr(r["name"]), lstr(relic_desc(r)),
                                                          lstr((r.get("icon") or "").replace("bw_holo_", "", 1))))
        out.append("  })")
    out += [
        "  local items = {}",
        "  for _, s in ipairs(R.sections) do for _, row in ipairs(s.rows) do items[#items + 1] = row end end",
        "  R.rows = nil",
        "  R.items = items",
    ]
    out += LUA_API.rstrip("\n").split("\n")
    out += [
        "  rawset(G, \"%s\", R)" % SHARED_GLOBAL,
        "end",
        "",
    ]
    return "\n".join(out)


def relic_desc(r):
    desc = "%s. Unlock: %s." % (r["description"].rstrip("."), (r.get("unlock") or {}).get("text", "free").rstrip("."))
    if not EFFECTS.get(r["effect"]["type"], {}).get("gsc"):
        desc += " (preview: no effect yet)"
    return desc


def lua_constants(text):
    """an upper bound for the constants of the generated main chunk (BO7 Lua dies silently past ~2400 in one function)"""
    strs = set(re.findall(r'"((?:[^"\\]|\\.)*)"', text))
    nums = set(re.findall(r"(?<![\w.])(0x[0-9a-fA-F]+|\d+(?:\.\d+)?)(?![\w.])", text))
    return len(strs) + len(nums)


def lua_runtime():
    from lupa import lua51
    return lua51.LuaRuntime(unpack_returned_tuples=True)


def lua_proof(text, n_relics, n_tiers=None):
    """run the Lua in lupa like the game would: -> (ok, detail). Checks: compiles, makes ONLY BLACKWING_RELICMAKER,
    every row is a valid sharedRows row, the relic rows = n_relics, every dvar is bw_rm_<id> or bw_relics, the custom
    tiers (n_tiers) are well formed, the API runs without the game (no Dvar / Engine) and the constants fit"""
    L = lua_runtime()
    fn = L.eval("""function(s)
      local before = {}
      for k in pairs(_G) do before[k] = true end
      local f, e = loadstring(s, 'relicmaker')
      if not f then return 'compile: ' .. tostring(e) end
      local ok, e2 = pcall(f)
      if not ok then return 'run: ' .. tostring(e2) end
      local extra = {}
      for k in pairs(_G) do if not before[k] and k ~= 'BLACKWING_RELICMAKER' then extra[#extra + 1] = tostring(k) end end
      if #extra > 0 then return 'new globals: ' .. table.concat(extra, ',') end
      local R = rawget(_G, 'BLACKWING_RELICMAKER')
      if type(R) ~= 'table' or type(R.sections) ~= 'table' then return 'no sections' end
      local n, secs = 0, 0
      for _, s in ipairs(R.sections) do
        secs = secs + 1
        if type(s.id) ~= 'string' or type(s.name) ~= 'string' or type(s.rows) ~= 'table' then return 'bad section' end
        if s.name:find('BLACKWING STATION', 1, true) ~= 1 then return 'section name ' .. s.name end
        for _, row in ipairs(s.rows) do
          if type(row.dvar) ~= 'string' or type(row.opts) ~= 'table' or #row.opts < 2 or type(row.name) ~= 'string' then
            return 'bad row in ' .. s.id
          end
          if row.dvar:find('bw_rm_', 1, true) == 1 then n = n + 1 elseif row.dvar ~= 'bw_relics' then return 'dvar ' .. row.dvar end
        end
      end
      if type(R.tiers) ~= 'table' then return 'no tiers table' end
      local last = 3
      for _, t in ipairs(R.tiers) do
        if type(t.id) ~= 'string' or type(t.name) ~= 'string' or type(t.num) ~= 'number' or t.num <= last then return 'bad tier ' .. tostring(t.id) end
        if type(t.rgb) ~= 'number' or type(t.icon) ~= 'string' or type(t.points) ~= 'number' or type(t.items) ~= 'table' then return 'bad tier fields ' .. t.id end
        last = t.num
        for _, it in ipairs(t.items) do
          if it.tier ~= t or it.pts ~= t.points or it.dvar ~= 'bw_rm_' .. it.id then return 'bad tier item ' .. tostring(it.id) end
        end
      end
      for _, k in ipairs({ 'selected', 'select', 'points', 'tiersOn', 'check' }) do
        if type(R[k]) ~= 'function' then return 'no R.' .. k end
      end
      local okc, st, txt = pcall(R.check)
      if not okc or st ~= 'menu' or type(txt) ~= 'string' then return 'check without the game: ' .. tostring(st) end
      local p, c = R.points()
      if p ~= 0 or c ~= 0 then return 'points without the game' end
      return 'ok ' .. n .. ' ' .. secs .. ' ' .. #R.tiers
    end""")
    res = str(fn(text))
    if not res.startswith("ok "):
        return False, res
    _ok, n, secs, nt = res.split()
    consts = lua_constants(text)
    ok = int(n) == n_relics and (n_tiers is None or int(nt) == n_tiers) and consts < 2400
    return ok, ("%s relic rows in %s sections (want %d), %s custom tiers%s, ~%d constants (< 2400), only "
                "BLACKWING_RELICMAKER is new" % (n, secs, n_relics, nt, "" if n_tiers is None else " (want %d)" % n_tiers,
                                                 consts))


def lua_compiles(path):
    L = lua_runtime()
    e = L.eval("function(s) local f, e = loadstring(s, 'f'); if not f then return e end; return nil end")(read(path))
    return e is None, "" if e is None else str(e)


# ------------------------------------------------------------------------------------------------ build / write
def compile_gsc(path, outdir):
    """-> (ok|None, detail). None = acts.exe missing"""
    acts = ACTS if ACTS and os.path.isfile(ACTS) else None
    if not acts:
        return None, getattr(bw_paths, "ACTS_MISSING_NOTE", "acts.exe not found") if bw_paths else "acts.exe not found"
    base = os.path.join(outdir, "compiled", "zm_blackwing_relics")
    os.makedirs(os.path.dirname(base), exist_ok=True)
    code, txt = run([acts, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, path], cwd=os.path.dirname(acts))
    if code != 0 or not os.path.isfile(base + ".gscc"):
        return False, "compile failed: " + txt.strip()[-600:]
    asm = base + "_asm"
    run([acts, "-t", "gscd", "-a", "-o", asm, base + ".gscc"], cwd=os.path.dirname(acts))
    zero, files = 0, 0
    for root, _d, fs in os.walk(asm):
        for fn in fs:
            files += 1
            with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                zero += len(re.findall(r"\bGetZero\b", fh.read()))
    if files == 0:
        return False, "gscd gave no disassembly"
    if zero:
        return False, "GetZero = %d (a literal 0 in the GSC)" % zero
    return True, "%d bytes, GetZero = 0" % os.path.getsize(base + ".gscc")


import bw_put_in_game  # noqa: E402


@bw_put_in_game.guard("Relic Maker", shape=lambda t: {"ok": False, "steps": [(False, "put in the game", t)], "backup": None, "changed": [], "warnings": [t]}, when=lambda D, apply=False, say=print: apply, log="say")
def build(D, apply=False, say=print):
    """validate, stage GSC + Lua, lupa + acts checks; apply=True (all passed): back up + write the GSC into the mod and
    the Lua into data\\relics\\build (and into the mod lua folder too while the switch is ON)."""
    D = copy.deepcopy(D)
    R = {"ok": False, "steps": [], "backup": None, "changed": [], "warnings": []}

    def step(ok, name, detail=""):
        R["steps"].append((bool(ok), name, detail))
        say(("PASS  " if ok else "FAIL  ") + name + ("  - " + detail if detail else ""))
        return ok

    errs, warns = validate(D)
    R["warnings"] = warns
    for w in warns[:12]:
        say("note  " + w)
    if len(warns) > 12:
        say("note  ... %d more notes" % (len(warns) - 12))
    if not step(not errs, "relics.json is valid", "; ".join(errs[:6])):
        return R
    gtext, ltext = gsc_text(D), lua_text(D)
    st = tempfile.mkdtemp(prefix="bw_relicmaker_")
    p_gsc = os.path.join(st, "scripts", "zm_blackwing_relics.gsc")
    p_lua = os.path.join(st, "lua", LUA_NAME)
    write(p_gsc, gtext)
    write(p_lua, ltext)
    n_gsc = len(gsc_relics(D))
    step(len(re.findall(r'^    bw_rm_add\("', gtext, re.M)) == n_gsc and "@@" not in gtext,
         "GSC data block: %d relics with a real effect" % n_gsc)
    try:
        ok, det = lua_proof(ltext, len(menu_relics(D)), len(custom_tiers(D)))
        step(ok, "picker Lua runs in lupa (Lua 5.1)", det)
    except Exception as e:  # noqa: BLE001
        step(False, "picker Lua runs in lupa", str(e)[:300])
    ok, det = compile_gsc(p_gsc, st)
    if ok is None:
        say("SKIP  GSC compile - " + det)
        R["warnings"].append(det)
    else:
        step(ok, "GSC compiles (acts gscc -g bo7 -p pc) with no literal zero", det)
    R["ok"] = all(s[0] for s in R["steps"])
    R["stage"] = st
    if not apply or not R["ok"]:
        return R
    todo = [(GSC, gtext), (LUA_BUILD, ltext)]
    if os.path.isfile(LUA_LIVE):
        todo.append((LUA_LIVE, ltext))
    todo = [(p, t) for p, t in todo if not os.path.isfile(p) or read(p) != t]
    old = [p for p, _t in todo if os.path.isfile(p)]
    if old:
        R["backup"] = backup(old, "write")
    for p, t in todo:
        write(p, t)
        R["changed"].append(p)
    bad = [p for p, t in todo if read(p) != t]
    step(not bad, "written", ("%d files changed" % len(R["changed"])) if not bad else "not equal: " + ", ".join(bad))
    R["ok"] = not bad
    return R


def backup(paths, why):
    stamp = datetime.datetime.now().strftime("%m%d_%H%M")
    bdir = os.path.join(BACKUP_ROOT, stamp + "_relicmaker")
    k = 2
    while os.path.exists(bdir):
        bdir = os.path.join(BACKUP_ROOT, "%s_relicmaker_%d" % (stamp, k))
        k += 1
    os.makedirs(bdir)
    man = []
    for p in paths:
        rel = re.sub(r"[:\\/]+", "_", p)
        shutil.copy2(p, os.path.join(bdir, rel))
        man.append({"file": p, "backup": rel})
    with open(os.path.join(bdir, "RESTORE.txt"), "w", encoding="utf-8") as fh:
        fh.write("Blackwing Relic Maker backup %s (%s). To undo: copy each backup over 'file'.\n" % (stamp, why))
        fh.write(json.dumps(man, indent=1))
    return bdir


# ------------------------------------------------------------------------------------------------ switch
def switch_state():
    return {"store": os.path.isfile(STORE), "lua_live": os.path.isfile(LUA_LIVE), "gsc": os.path.isfile(GSC),
            "lua_built": os.path.isfile(LUA_BUILD)}


@bw_put_in_game.guard("Relic Maker (on/off)", "tuple")
def switch(on):
    """ON: store file run=1 + the picker Lua into mods\\...\\lua. OFF: both removed (Lua backed up first)."""
    msgs = []
    if on:
        if not os.path.isfile(GSC) or not os.path.isfile(LUA_BUILD):
            return False, "Press Put it in the game first (the GSC or the built Lua is missing)."
        os.makedirs(STORE_DIR, exist_ok=True)
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"dvars": {}, "values": {"run": 1}, "version": 1}, fh, indent=4)
            fh.write("\n")
        if not os.path.isfile(LUA_LIVE) or read(LUA_LIVE) != read(LUA_BUILD):
            if os.path.isfile(LUA_LIVE):
                backup([LUA_LIVE], "switch on")
            shutil.copy2(LUA_BUILD, LUA_LIVE)
        msgs.append("Relic Maker ON for the next match load: store file written, picker rows copied into the mod.")
    else:
        if os.path.isfile(LUA_LIVE):
            backup([LUA_LIVE], "switch off")
            os.remove(LUA_LIVE)
        if os.path.isfile(STORE):
            os.remove(STORE)
        try:
            os.rmdir(STORE_DIR)
        except OSError:
            pass
        msgs.append("Relic Maker OFF: store file and picker rows removed (the GSC stays, doing nothing).")
    return True, " ".join(msgs)


def status_text():
    s = switch_state()
    lines = ["switch      : %s" % ("ON" if s["store"] else "OFF") + "  (store file %s)" % STORE,
             "picker Lua  : %s" % ("in the mod" if s["lua_live"] else "not in the mod (data\\relics\\build only)"),
             "GSC         : %s" % ("in the mod" if s["gsc"] else "MISSING - press Put it in the game"),
             "dvar        : bw_relics 1 / 0 in the game wins over the file (BO7 Settings, RELIC MAKER row)"]
    try:
        with open(LOG, encoding="utf-8", errors="replace") as fh:
            got = [ln.rstrip() for ln in fh if "relicmaker" in ln.lower() or "bw_rm_" in ln]
        if got:
            lines.append("log         : " + got[-1][:200])
    except OSError:
        pass
    return "\n".join(lines)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == "--seed":
        if os.path.isfile(RELICS_JSON) and "--force" not in argv:
            print("relics.json already there (use --force to remake it): " + RELICS_JSON)
            return 1
        if os.path.isfile(RELICS_JSON):
            print("backup: " + backup([RELICS_JSON], "seed --force"))
        D = seed()
        save(D)
        print("wrote %s: %d relics" % (RELICS_JSON, len(D["relics"])))
        return 0
    if cmd in ("--check", "--write"):
        R = build(load(), apply=(cmd == "--write"))
        print("RESULT: " + ("OK" if R["ok"] else "FAILED") + (("  backup " + R["backup"]) if R.get("backup") else ""))
        return 0 if R["ok"] else 1
    if cmd in ("on", "off"):
        ok, msg = switch(cmd == "on")
        print(msg)
        print(status_text())
        return 0 if ok else 1
    if cmd == "status":
        print(status_text())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
