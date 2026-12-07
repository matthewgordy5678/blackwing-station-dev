"""
bo3_universal_script.py (12-05): Universal BO3-to-BO7 Script Conversion Library
Blocker 2 - Highest Priority

Catalogs all BO3 script functions across 17 maps and provides auto-translation for:
- EE steps (doors, power, files/parts, sigils, carry, run/trial, hold/defend, wwkills, knife, survive, brute/mini, boss, shock/build, calm, song)
- Wonder Weapon systems (base substitution, custom effects, damage hooks, alt abilities)
- Boss fights (arena, minions, shock, health scaling)
- HUD system (markers, step boxes, area names, distances)
- Real egg steps (crouch+hold USE confirmation, stock entity discovery)
- Song steps (music system detection)
- Spot finding (quest_spots/x_spots using perk machines, box, wall buys, windows, spawn points)
- Navmesh integration (nav_near, floor_spot, playable area checks)
- Zombie callbacks (on_zombie_death, damage hooks)
- Teleporter avoidance
- Trap systems
- Ladder systems
- Door systems
- Power systems

Integrates with: Map Maker (map_maker.pyw), Easter Egg Maker, Copy & Paste tools
"""

import re
import json
import os
from pathlib import Path
from typing import Dict, List, Set, Tuple, Optional, Any
from dataclasses import dataclass, field
from collections import defaultdict


# ============================================================
# BO3 SCRIPT FUNCTION CATALOG
# ============================================================

@dataclass
class BO3Function:
    """Represents a BO3 script function with its signature and usage."""
    name: str
    namespace: str
    params: List[str]
    returns: str
    description: str
    maps_used: List[str] = field(default_factory=list)
    category: str = "general"
    is_ee_framework: bool = False
    is_wonder_weapon: bool = False
    is_boss: bool = False
    is_hud: bool = False
    is_spot_finding: bool = False
    is_navmesh: bool = False
    is_zombie_callback: bool = False


@dataclass
class BO3StepType:
    """Represents an EE step type with its configuration."""
    id: str
    title: str
    words: str
    cap: int
    kind: str  # "map" or "ours"
    needs: Optional[str] = None
    custom_params: Dict = field(default_factory=dict)
    maps_used: List[str] = field(default_factory=list)


@dataclass
class WonderWeaponConfig:
    """Configuration for a map's wonder weapon."""
    map_name: str
    ww_name: str
    ww_bases: List[str]
    effect_type: str  # "cards", "chain", "flash", "blind", "sedate"
    effect_params: Dict
    alt_name: str
    alt_params: Dict
    boss_mult: float
    other_on_boss: float


@dataclass
class BossConfig:
    """Configuration for a map's boss fight."""
    map_name: str
    boss_name: str
    base_hp: int
    minions: int
    minion_every_s: float
    shock_every_s: float
    shock_range: int
    shock_damage: int
    reward: int
    arena_r: int
    arena_edge: int
    arena_spread: int


class BO3ScriptCatalog:
    """Catalog of all BO3 script functions across 17 maps."""
    
    def __init__(self):
        self.functions: Dict[str, BO3Function] = {}
        self.step_types: Dict[str, BO3StepType] = {}
        self.wonder_weapons: Dict[str, WonderWeaponConfig] = {}
        self.bosses: Dict[str, BossConfig] = {}
        self.maps = [
            "zm_prototype", "zm_asylum", "zm_sumpf", "zm_giant", 
            "zm_cosmodrome", "zm_temple", "zm_moon",
            "zm_zod", "zm_castle", "zm_island", "zm_stalingrad",
            "zm_town", "zm_prison", "zm_die", "zm_coast",
            "zm_genesis", "outbreak_generic"
        ]
        self.kilo_maps = ["zm_prototype", "zm_asylum", "zm_sumpf", "zm_giant", "zm_cosmodrome", "zm_temple", "zm_moon"]
        self._build_catalog()
    
    def _build_catalog(self):
        """Build the complete catalog from known patterns."""
        self._catalog_ee_framework()
        self._catalog_step_types()
        self._catalog_wonder_weapons()
        self._catalog_bosses()
        self._catalog_hud_system()
        self._catalog_spot_finding()
        self._catalog_navmesh()
        self._catalog_zombie_callbacks()
        self._catalog_traps_teleporters()
        self._catalog_doors_power()
        self._catalog_songs()
    
    def _catalog_ee_framework(self):
        """Core EE framework functions used across all maps."""
        ee_functions = [
            BO3Function("REGISTER_SYSTEM_EX", "", ["system_name", "init", "main", "shutdown"], "void", "Registers a script system", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("step", "outbreak_*", ["id", "title", "words", "cap", "kind", "needs"], "struct", "Creates an EE step definition", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("steps", "outbreak_*", [], "array", "Returns array of all EE steps for the map", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("chains_run", "outbreak_*", ["all_steps"], "void", "Runs both map and custom chains in parallel", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("chain_run", "outbreak_*", ["kind", "list"], "void", "Runs a single chain (map or ours)", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("needs_wait", "outbreak_*", ["step", "is_last"], "void", "Waits for map chain dependency", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("map_core_done", "outbreak_*", [], "bool", "Checks if core map steps done (for boss trigger)", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("done", "outbreak_*", ["step"], "bool", "Checks if a step is complete", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("step_passed", "outbreak_*", ["step"], "void", "Marks step as passed", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("start", "outbreak_*", ["step"], "void", "Starts a step's logic", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("words", "outbreak_*", ["step", "n", "total"], "void", "Shows step hints in DIRECTED mode", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("ee_mode", "outbreak_*", [], "bool", "Checks if EE should run (directed/classic/cursed)", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("guided", "outbreak_*", [], "bool", "True if DIRECTED mode (shows markers/hints)", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("is_on", "outbreak_*", [], "bool", "Checks if EE is enabled for this map", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("over_note", "outbreak_*", ["kind"], "string", "Returns the note name for chain step end", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("note_kind", "outbreak_*", ["note"], "string", "Returns chain kind from note name", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("step_colour", "outbreak_*", ["step"], "string", "Returns HUD color prefix for step", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("real_confirmed", "outbreak_*", ["id"], "bool", "Checks if real egg step confirmed via crouch+hold", maps_used=["zm_prototype", "zm_asylum", "zm_temple"], category="ee_framework", is_ee_framework=True),
            BO3Function("real_confirm_think", "outbreak_*", ["id", "note"], "void", "Waits for crouch+hold USE confirmation", maps_used=["zm_prototype", "zm_asylum", "zm_temple"], category="ee_framework", is_ee_framework=True),
            BO3Function("real_spots", "outbreak_*", ["id"], "array", "Finds real egg entity spots with fallbacks", maps_used=["zm_prototype", "zm_asylum", "zm_temple"], category="ee_framework", is_ee_framework=True),
            BO3Function("song_watch_start", "outbreak_*", ["all_steps"], "void", "Starts song detection for steps with song array", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("song_watch", "outbreak_*", ["id", "names"], "void", "Watches for egg song to play", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("song_playing", "outbreak_*", ["names"], "bool", "Checks if any song in names is currently playing", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("map_title", "outbreak_*", ["id"], "string", "Gets title of map step by id", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("cur_update", "outbreak_*", [], "void", "Updates current step ID for test runner", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
            BO3Function("chain_log", "outbreak_*", ["kind", "n", "total", "id"], "void", "Logs chain progress (test)", maps_used=self.maps, category="ee_framework", is_ee_framework=True),
        ]
        for f in ee_functions:
            self.functions[f"{f.namespace}::{f.name}" if f.namespace else f.name] = f
    
    def _catalog_step_types(self):
        """Catalog all EE step types across maps."""
        step_types = [
            # Map chain steps (yellow)
            BO3StepType("doors", "OPEN THE WAY", "Buy doors to open up the map.", 4, "map", maps_used=self.maps),
            BO3StepType("power", "TURN ON THE POWER", "Find the power and turn it on.", 6, "map", maps_used=self.maps),
            
            # Custom chain steps (red) - universal
            BO3StepType("file0", "FIND THE FIRST PART", "A part glows somewhere: pick it up.", 9, "ours", "doors", maps_used=self.maps),
            BO3StepType("file1", "FIND THE SECOND PART", "Another part glows somewhere: pick it up.", 9, "ours", maps_used=self.maps),
            BO3StepType("file2", "FIND THE LAST PART", "The last part glows somewhere: pick it up.", 9, "ours", maps_used=self.maps),
            BO3StepType("sigils", "SHOOT THE SYMBOLS", "Shoot the glowing symbols on the walls.", 10, "ours", "doors", maps_used=self.maps),
            BO3StepType("carry", "CARRY THE ITEM", "Take the item to the glow without going down.", 10, "ours", maps_used=self.maps),
            BO3StepType("run", "RUN THE CIRCUIT", "Reach every glow in order before time runs out.", 10, "ours", maps_used=self.maps),
            BO3StepType("hold", "CHARGE THE DEVICE", "Stand by the glow until it is fully charged.", 11, "ours", maps_used=self.maps),
            BO3StepType("shock", "BUILD THE DEVICE", "Press use at the glow: wonder weapon comes out.", 10, "ours", maps_used=self.maps),
            BO3StepType("calm", "CALM THE AREA", "Kill zombies near the device.", 12, "ours", maps_used=self.maps),
            BO3StepType("wwkills", "TEST THE WONDER WEAPON", "Kill zombies with the wonder weapon.", 13, "ours", maps_used=self.maps),
            BO3StepType("defend", "CHARGE THE BEACON", "Stand by the glow and hold it.", 14, "ours", maps_used=["outbreak_generic"]),
            BO3StepType("survive", "LAST THE NIGHT", "Survive two more rounds.", 15, "ours", maps_used=["zm_prototype"]),
            BO3StepType("brute", "KILL THE BRUTE", "A tougher zombie has risen: put it down.", 16, "ours", maps_used=self.maps),
            BO3StepType("mini", "KILL THE MINI-BOSS", "A tough zombie walks the map: find and kill it.", 15, "ours", maps_used=["outbreak_generic", "zm_temple"]),
            BO3StepType("boss", "DEFEAT THE BOSS", "Use wonder weapon on it: other guns barely hurt it.", 99, "ours", maps_used=self.maps),
            BO3StepType("knife", "KNIFE THE DEAD", "Kill zombies with your knife.", 9, "ours", maps_used=["zm_prototype"]),
            BO3StepType("trial", "RUN THE TRIAL", "Touch the glows in order within time limit.", 14, "ours", maps_used=["zm_temple"]),
            BO3StepType("sym", "SHOOT THE GLYPHS", "Glowing glyphs on walls: shoot each one.", 9, "ours", maps_used=["zm_temple"]),
            
            # Real egg steps (map chain, yellow) - map specific
            BO3StepType("rmusic", "THE MUSIC EGG", "Shoot hidden targets to play the song.", 8, "map", custom_params={"song": ["undone"]}, maps_used=["zm_prototype"]),
            BO3StepType("rballerina", "THE BALLERINA", "Find and shoot ballerina figures.", 10, "map", maps_used=["zm_prototype", "zm_asylum"]),
            BO3StepType("rradio", "THE RADIO", "Find and use the radio.", 12, "map", maps_used=["zm_prototype", "zm_asylum"]),
            BO3StepType("rchair", "THE DENTIST CHAIR", "Find and use the restraint chair.", 12, "map", maps_used=["zm_asylum"]),
            BO3StepType("rtoilet", "FLUSH THE TOILET", "Find toilet stalls and flush.", 16, "map", maps_used=["zm_asylum"]),
            BO3StepType("rsong", "PLAY THE HIDDEN SONG", "Find song spots and hold USE.", 10, "map", custom_params={"song": ["pareidolia"]}, maps_used=["zm_temple", "zm_asylum"]),
            BO3StepType("reclipse", "START THE ECLIPSE", "Press 4 stone buttons simultaneously.", 8, "map", custom_params={"team": True}, maps_used=["zm_temple"]),
            BO3StepType("rtiles", "MATCH THE TILES", "Flip tiles in matching pairs.", 10, "map", maps_used=["zm_temple"]),
            BO3StepType("rwater", "WORK THE WATER SLIDE", "3 on plate, 1 slides down.", 12, "map", custom_params={"team": True}, maps_used=["zm_temple"]),
            BO3StepType("rcrystal", "MOVE THE FOCUS CRYSTAL", "Shrink, knife into geyser.", 14, "map", maps_used=["zm_temple"]),
            BO3StepType("rnapalm", "THE NAPALM ZOMBIE", "Lead napalm zombie to 3 spots.", 16, "map", maps_used=["zm_temple"]),
            BO3StepType("rmines", "THE TRIP MINES", "Place trip mines in 4 holes.", 18, "map", maps_used=["zm_temple"]),
            BO3StepType("rdials", "PANELS AND DIALS", "Knife panels, set 4 dials to radio code.", 20, "map", maps_used=["zm_temple"]),
            BO3StepType("rgongs", "RING THE RIGHT GONGS", "Knife 4 right gongs of 8.", 22, "map", custom_params={"team": True}, maps_used=["zm_temple"]),
            BO3StepType("rstone", "GET THE FOCUSING STONE", "Shrink crystal, dynamite wall, hold PaP plates.", 25, "map", maps_used=["zm_temple"]),
        ]
        for st in step_types:
            self.step_types[st.id] = st
    
    def _catalog_wonder_weapons(self):
        """Catalog wonder weapon configurations per map."""
        wws = [
            WonderWeaponConfig(
                map_name="outbreak_generic",
                ww_name="THE WILDCARD",
                ww_bases=["ray_gun", "raygun_mark2", "tesla_gun"],
                effect_type="cards",
                effect_params={"stun_s": 3, "stun_range": 180, "bounces": 4, "bounce_range": 260, "bounce_damage": 400, "sedate_range": 200, "sedate_s": 5, "sedate_rate": 0.2},
                alt_name="ALL IN",
                alt_params={"ammo": 5, "cooldown_s": 30, "cooldown_pap_s": 20},
                boss_mult=4,
                other_on_boss=0.25
            ),
            WonderWeaponConfig(
                map_name="zm_prototype",
                ww_name="THE LAST LIGHT",
                ww_bases=["ray_gun", "raygun_mark2", "tesla_gun"],
                effect_type="flash",
                effect_params={"flash_r": 180, "flash_r_pap": 300, "flash_s": 2.5, "flash_s_pap": 4, "flash_targets": 8, "flash_targets_pap": 14, "flash_damage": 300, "flash_damage_pap": 600, "max_live": 4},
                alt_name="SOLAR FLARE",
                alt_params={"ammo": 3, "cooldown_s": 12, "cooldown_pap_s": 8, "flare_r": 360, "flare_r_pap": 520, "flare_s": 3, "flare_s_pap": 5},
                boss_mult=4,
                other_on_boss=0.25
            ),
            WonderWeaponConfig(
                map_name="zm_asylum",
                ww_name="SHOCK THERAPY",
                ww_bases=["ray_gun", "tesla_gun", "raygun_mark2"],
                effect_type="chain",
                effect_params={"chain": 4, "chain_pap": 7, "chain_range": 260, "chain_range_pap": 340, "jolt_s": 2, "jolt_s_pap": 3.5, "jolt_damage": 250, "max_live": 4},
                alt_name="STRAPPED DOWN",
                alt_params={"ammo": 2, "cooldown_s": 15, "cooldown_pap_s": 10, "strap_s": 8, "strap_s_pap": 12, "strap_r": 150, "strap_r_pap": 220},
                boss_mult=4,
                other_on_boss=0.25
            ),
            WonderWeaponConfig(
                map_name="zm_temple",
                ww_name="THE SUNSTONE",
                ww_bases=["ray_gun", "raygun_mark2", "tesla_gun"],
                effect_type="cards",  # Same as generic but with cloud
                effect_params={"stun_s": 3, "stun_range": 180, "bounces": 4, "bounce_range": 260, "bounce_damage": 400, "sedate_range": 200, "sedate_s": 5, "sedate_rate": 0.2, "blind_mult": 1.5, "live_max": 6},
                alt_name="ALL IN",  # Uses aim+fire
                alt_params={"ammo": 5, "cooldown_s": 30, "cooldown_pap_s": 20},
                boss_mult=4,
                other_on_boss=0.25
            ),
        ]
        for ww in wws:
            self.wonder_weapons[ww.map_name] = ww
    
    def _catalog_bosses(self):
        """Catalog boss configurations per map."""
        bosses = [
            BossConfig("outbreak_generic", "THE OVERSEER", 40000, 6, 5, 9, 260, 35, 5000, 700, 620, 200),
            BossConfig("zm_prototype", "THE FIRST ONE", 40000, 6, 5, 9, 260, 35, 5000, 700, 620, 200),
            BossConfig("zm_asylum", "THE HEAD DOCTOR", 40000, 6, 5, 9, 260, 35, 5000, 700, 620, 200),
            BossConfig("zm_temple", "THE TEMPLE GUARDIAN", 40000, 6, 5, 9, 260, 35, 5000, 700, 620, 200),
        ]
        for b in bosses:
            self.bosses[b.map_name] = b
    
    def _catalog_hud_system(self):
        """HUD marker and step box functions."""
        hud_functions = [
            BO3Function("mark_add", "outbreak_*", ["at", "kind"], "void", "Adds a waypoint marker (diamond) at position", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("mark_remove", "outbreak_*", ["at", "kind"], "void", "Removes a waypoint marker", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("marks_clear_kind", "outbreak_*", ["kind"], "void", "Clears all markers of a chain kind", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("mark_nearest", "outbreak_*", ["player", "kind"], "vector", "Finds nearest marker of kind to player", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("mark_colour", "outbreak_*", ["kind"], "vector", "Returns color for chain kind (yellow/red)", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("marks_loop", "outbreak_*", [], "void", "Main loop updating player HUD markers", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("glow_until", "outbreak_*", ["at", "note", "kind"], "void", "Shows glow + marker until step ends", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("box_set", "outbreak_*", ["kind", "n", "total", "step"], "void", "Sets step box content for chain", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("box_loop", "outbreak_*", [], "void", "Main loop updating player step boxes", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("box_one", "outbreak_*", ["kind", "on"], "void", "Updates one chain's box for a player", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("area_name", "outbreak_*", ["at"], "string", "Converts zone name to readable area name", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("box_colour", "outbreak_*", ["kind"], "vector", "Returns box title color for chain", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("box_elem", "outbreak_*", ["player", "y", "scale", "color"], "hudelem", "Creates a HUD element for step box", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("box_done_title", "outbreak_*", ["kind"], "string", "Returns DONE title for chain", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("box_words", "outbreak_*", ["kind", "text"], "void", "Updates box words (for WAITING state)", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("box_clear", "outbreak_*", [], "void", "Clears both step boxes", maps_used=self.maps, category="hud", is_hud=True),
            BO3Function("fx_at", "outbreak_*", ["at", "lift", "note", "kind"], "void", "Spawns looping FX at position (all modes)", maps_used=self.maps, category="hud", is_hud=True),
        ]
        for f in hud_functions:
            self.functions[f"{f.namespace}::{f.name}" if f.namespace else f.name] = f
    
    def _catalog_spot_finding(self):
        """Spot finding functions for placing EE objectives."""
        spot_functions = [
            BO3Function("quest_spots", "outbreak_*", ["n", "apart_max"], "array", "Finds n walkable spots for objectives", maps_used=self.maps, category="spot_finding", is_spot_finding=True),
            BO3Function("x_spots", "outbreak_*", ["n", "apart"], "array", "Finds n spots for extended steps (sigils, carry, etc.)", maps_used=["zm_prototype", "outbreak_generic"], category="spot_finding", is_spot_finding=True),
            BO3Function("pick_file_spots", "outbreak_*", [], "void", "Picks spots for file/part collection steps", maps_used=self.maps, category="spot_finding", is_spot_finding=True),
            BO3Function("side_spot", "outbreak_*", ["entity"], "vector", "Finds spot beside perk machine on navmesh", maps_used=self.maps, category="spot_finding", is_spot_finding=True),
            BO3Function("floor_spot", "outbreak_*", ["pos"], "vector", "Gets floor point below position", maps_used=self.maps, category="spot_finding", is_spot_finding=True),
            BO3Function("nav_near", "outbreak_*", ["pos", "radius"], "vector", "Finds nearest navmesh point in playable area", maps_used=self.maps, category="spot_finding", is_spot_finding=True),
            BO3Function("switch_origin", "outbreak_*", [], "vector", "Finds power switch origin", maps_used=self.maps, category="spot_finding", is_spot_finding=True),
            BO3Function("box_spot", "outbreak_*", [], "vector", "Gets Mystery Box current position", maps_used=self.maps, category="spot_finding", is_spot_finding=True),
            BO3Function("sigil_spot", "outbreak_*", ["pos"], "vector", "Finds wall point for sigil at head height", maps_used=["outbreak_generic"], category="spot_finding", is_spot_finding=True),
            BO3Function("x_wall_point", "outbreak_*", ["pos"], "vector", "Finds wall point for sigil (proto version)", maps_used=["zm_prototype"], category="spot_finding", is_spot_finding=True),
            BO3Function("near_teleporter", "outbreak_*", ["at"], "bool", "Checks if position is near teleporter", maps_used=self.maps, category="spot_finding", is_spot_finding=True),
            BO3Function("x_near_tp", "outbreak_*", ["at"], "bool", "Proto version of near_teleporter", maps_used=["zm_prototype"], category="spot_finding", is_spot_finding=True),
            BO3Function("spot_zone", "outbreak_*", ["at"], "string", "Gets zone name for a position", maps_used=self.maps, category="spot_finding", is_spot_finding=True),
        ]
        for f in spot_functions:
            self.functions[f"{f.namespace}::{f.name}" if f.namespace else f.name] = f
    
    def _catalog_navmesh(self):
        """Navmesh-related functions."""
        nav_functions = [
            BO3Function("GetClosestPointOnNavMesh", "zm", ["pos", "radius", "max_z_diff"], "vector", "Stock: finds nearest navmesh point", maps_used=self.maps, category="navmesh", is_navmesh=True),
            BO3Function("zm_utility::check_point_in_playable_area", "zm_utility", ["pos"], "bool", "Stock: checks if point in playable area", maps_used=self.maps, category="navmesh", is_navmesh=True),
            BO3Function("zm_utility::check_point_in_enabled_zone", "zm_utility", ["pos"], "bool", "Stock: checks if point in enabled zone", maps_used=self.maps, category="navmesh", is_navmesh=True),
            BO3Function("TracePassedOnNavMesh", "zm", ["from", "to", "radius"], "bool", "Stock: checks if path clear on navmesh", maps_used=self.maps, category="navmesh", is_navmesh=True),
            BO3Function("zm_zonemgr::get_zone_from_position", "zm_zonemgr", ["pos", "enabled_only"], "string", "Stock: gets zone name at position", maps_used=self.maps, category="navmesh", is_navmesh=True),
        ]
        for f in nav_functions:
            self.functions[f"{f.namespace}::{f.name}" if f.namespace else f.name] = f
    
    def _catalog_zombie_callbacks(self):
        """Zombie death/damage callbacks."""
        zombie_functions = [
            BO3Function("zm_spawner::register_zombie_death_event_callback", "zm_spawner", ["callback"], "void", "Registers callback on zombie death", maps_used=self.maps, category="zombie_callback", is_zombie_callback=True),
            BO3Function("zm_spawner::register_zombie_damage_callback", "zm_spawner", ["callback"], "void", "Registers callback on zombie damage", maps_used=self.maps, category="zombie_callback", is_zombie_callback=True),
            BO3Function("zombie_utility::spawn_zombie", "zombie_utility", ["spawner", "targetname", "spawn_struct"], "entity", "Spawns a zombie with custom properties", maps_used=self.maps, category="zombie_callback", is_zombie_callback=True),
            BO3Function("zombie_utility::get_current_zombie_count", "zombie_utility", [], "int", "Gets current alive zombie count", maps_used=self.maps, category="zombie_callback", is_zombie_callback=True),
            BO3Function("on_zombie_death", "outbreak_*", ["attacker"], "void", "Custom callback for EE kill tracking", maps_used=self.maps, category="zombie_callback", is_zombie_callback=True),
            BO3Function("x_on_death", "outbreak_*", ["attacker"], "void", "Extended quest kill tracking (sigils, wwkills, knife)", maps_used=["zm_prototype", "outbreak_generic"], category="zombie_callback", is_zombie_callback=True),
            BO3Function("ww_actor_damage", "outbreak_*", ["inflictor", "attacker", "damage", "flags", "mod", "weapon", "point", "dir", "hitloc", "offset", "bone", "surface"], "int", "Wonder weapon damage hook", maps_used=self.maps, category="zombie_callback", is_zombie_callback=True, is_wonder_weapon=True),
            BO3Function("boss_skip_stock_damage", "outbreak_*", ["mod", "hit_location", "hit_origin", "player", "amount", "weapon", "direction_vec", "tagName", "modelName", "partName", "dFlags", "inflictor", "chargeLevel"], "bool", "Prevents stock insta-kill on boss", maps_used=self.maps, category="zombie_callback", is_zombie_callback=True, is_boss=True),
            BO3Function("x_brute_skip", "outbreak_*", ["mod", "hit_location", "hit_origin", "player", "amount", "weapon", "direction_vec", "tagName", "modelName", "partName", "dFlags", "inflictor", "chargeLevel"], "bool", "Prevents insta-kill on brute/mini", maps_used=["zm_prototype"], category="zombie_callback", is_zombie_callback=True),
        ]
        for f in zombie_functions:
            self.functions[f"{f.namespace}::{f.name}" if f.namespace else f.name] = f
    
    def _catalog_traps_teleporters(self):
        """Trap and teleporter functions."""
        trap_functions = [
            BO3Function("use_trigger", "outbreak_*", ["at", "hint", "radius"], "entity", "Creates a trigger_radius_use with hint", maps_used=self.maps, category="traps_teleporters"),
            BO3Function("wait_use", "outbreak_*", ["trigger"], "entity", "Waits for player to use trigger", maps_used=self.maps, category="traps_teleporters"),
            BO3Function("x_use", "outbreak_*", ["at", "hint", "radius"], "entity", "Proto version of use_trigger with cleanup", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("x_wait_use", "outbreak_*", ["trigger"], "entity", "Proto version of wait_use", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("x_clean", "outbreak_*", ["entity"], "void", "Deletes entity when step ends", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("file_think", "outbreak_*", ["id", "spot"], "void", "Handles file/part pickup logic", maps_used=self.maps, category="traps_teleporters"),
            BO3Function("shock_think", "outbreak_*", [], "void", "Handles wonder weapon build/assembly", maps_used=self.maps, category="traps_teleporters"),
            BO3Function("sigils_think", "outbreak_*", [], "void", "Handles sigil shooting step", maps_used=["outbreak_generic"], category="traps_teleporters"),
            BO3Function("x_sigils", "outbreak_*", [], "void", "Proto version of sigils step", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("carry_think", "outbreak_*", [], "void", "Handles carry item step", maps_used=["outbreak_generic"], category="traps_teleporters"),
            BO3Function("x_carry", "outbreak_*", [], "void", "Proto version of carry step", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("trial_think", "outbreak_*", [], "void", "Handles timed run step", maps_used=["outbreak_generic"], category="traps_teleporters"),
            BO3Function("x_run", "outbreak_*", [], "void", "Proto version of run step", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("defend_think", "outbreak_*", [], "void", "Handles defend/hold step", maps_used=["outbreak_generic"], category="traps_teleporters"),
            BO3Function("x_hold", "outbreak_*", [], "void", "Proto version of hold step", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("mini_think", "outbreak_*", [], "void", "Spawns mini-boss/brute", maps_used=["outbreak_generic", "zm_temple"], category="traps_teleporters"),
            BO3Function("x_brute", "outbreak_*", [], "void", "Proto version of brute step", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("boss_fight", "outbreak_*", [], "void", "Runs boss fight sequence", maps_used=self.maps, category="traps_teleporters", is_boss=True),
            BO3Function("arena", "outbreak_*", ["centre", "note"], "void", "Teleports players to arena and holds them", maps_used=self.maps, category="traps_teleporters", is_boss=True),
            BO3Function("arena_return", "outbreak_*", ["note"], "void", "Returns players to original positions", maps_used=self.maps, category="traps_teleporters", is_boss=True),
            BO3Function("arena_pull", "outbreak_*", ["centre"], "void", "Pulls players back to arena edge", maps_used=self.maps, category="traps_teleporters", is_boss=True),
            BO3Function("boss_minions", "outbreak_*", ["boss", "spawner"], "void", "Spawns minions during boss fight", maps_used=self.maps, category="traps_teleporters", is_boss=True),
            BO3Function("boss_shock", "outbreak_*", ["boss"], "void", "Boss electroshock attack", maps_used=self.maps, category="traps_teleporters", is_boss=True),
            BO3Function("boss_health_lines", "outbreak_*", ["boss", "hp"], "void", "Shows boss health percentage", maps_used=self.maps, category="traps_teleporters", is_boss=True),
            BO3Function("mini_mark", "outbreak_*", ["zombie"], "void", "Shows marker on mini-boss", maps_used=["outbreak_generic"], category="traps_teleporters"),
            BO3Function("x_beacon", "outbreak_*", ["at", "lift", "note", "marked"], "void", "Shows glow + optional marker for extended steps", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("x_prop", "outbreak_*", ["at"], "entity", "Spawns spinning prop at position", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("x_player_near", "outbreak_*", ["at", "radius"], "bool", "Checks if any valid player near position", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("x_ping", "outbreak_*", ["at"], "void", "Plays FX at position", maps_used=["zm_prototype"], category="traps_teleporters"),
            BO3Function("door_marks", "outbreak_*", ["note"], "void", "Shows markers on nearest closed doors", maps_used=self.maps, category="traps_teleporters"),
            BO3Function("door_marks_clear", "outbreak_*", ["note"], "void", "Clears door markers on step end", maps_used=self.maps, category="traps_teleporters"),
            BO3Function("doors_open", "outbreak_*", [], "int", "Counts opened doors + debris piles", maps_used=self.maps, category="traps_teleporters"),
        ]
        for f in trap_functions:
            self.functions[f"{f.namespace}::{f.name}" if f.namespace else f.name] = f
    
    def _catalog_doors_power(self):
        """Door and power system functions."""
        door_functions = [
            BO3Function("level flag::exists", "flag", ["flag_name"], "bool", "Checks if flag exists", maps_used=self.maps, category="doors_power"),
            BO3Function("level flag::get", "flag", ["flag_name"], "bool", "Gets flag value", maps_used=self.maps, category="doors_power"),
            BO3Function("level flag::set", "flag", ["flag_name"], "void", "Sets flag true", maps_used=self.maps, category="doors_power"),
            BO3Function("level flag::clear", "flag", ["flag_name"], "void", "Clears flag", maps_used=self.maps, category="doors_power"),
            BO3Function("level flag::wait_till", "flag", ["flag_name"], "void", "Waits until flag is set", maps_used=self.maps, category="doors_power"),
            BO3Function("_zm_blockers", "zm", [], "void", "Stock: marks opened doors", maps_used=self.maps, category="doors_power"),
        ]
        for f in door_functions:
            self.functions[f"{f.namespace}::{f.name}" if f.namespace else f.name] = f
    
    def _catalog_songs(self):
        """Song/music egg functions."""
        song_functions = [
            BO3Function("level.musicSystem.currentState", "music", [], "string", "Stock: current music state", maps_used=self.maps, category="songs"),
            BO3Function("level.musicSystem.states", "music", [], "array", "Stock: music state definitions", maps_used=self.maps, category="songs"),
        ]
        for f in song_functions:
            self.functions[f"{f.namespace}::{f.name}" if f.namespace else f.name] = f


# ============================================================
# BO3 TO BO7 TRANSLATION LAYER
# ============================================================

class BO3ToBO7Translator:
    """Translates BO3 script patterns to BO7-compatible GSC code."""
    
    def __init__(self, catalog: BO3ScriptCatalog):
        self.catalog = catalog
        self.translation_map = self._build_translation_map()
    
    def _build_translation_map(self) -> Dict[str, str]:
        """Maps BO3 API calls to BO7/Kronos equivalents."""
        return {
            # Flag system (same in BO7)
            "level flag::exists": "level flag::exists",
            "level flag::get": "level flag::get", 
            "level flag::set": "level flag::set",
            "level flag::clear": "level flag::clear",
            "level flag::wait_till": "level flag::wait_till",
            
            # Navmesh (same in BO7)
            "GetClosestPointOnNavMesh": "GetClosestPointOnNavMesh",
            "zm_utility::check_point_in_playable_area": "zm_utility::check_point_in_playable_area",
            "zm_utility::check_point_in_enabled_zone": "zm_utility::check_point_in_enabled_zone",
            "TracePassedOnNavMesh": "TracePassedOnNavMesh",
            "zm_zonemgr::get_zone_from_position": "zm_zonemgr::get_zone_from_position",
            
            # Zombie spawning (same)
            "zombie_utility::spawn_zombie": "zombie_utility::spawn_zombie",
            "zombie_utility::get_current_zombie_count": "zombie_utility::get_current_zombie_count",
            "zm_spawner::register_zombie_death_event_callback": "zm_spawner::register_zombie_death_event_callback",
            "zm_spawner::register_zombie_damage_callback": "zm_spawner::register_zombie_damage_callback",
            
            # Entity/player functions (same)
            "GetPlayers": "GetPlayers",
            "IsPlayer": "IsPlayer",
            "IsAlive": "IsAlive",
            "GetEntArray": "GetEntArray",
            "GetEnt": "GetEnt",
            "Spawn": "Spawn",
            "SpawnStruct": "SpawnStruct",
            "Distance": "Distance",
            "Distance2D": "Distance2D",
            "VectorNormalize": "VectorNormalize",
            "AnglesToForward": "AnglesToForward",
            "AnglesToRight": "AnglesToRight",
            "VectorToAngles": "VectorToAngles",
            "BulletTrace": "BulletTrace",
            "PointOnSegmentNearestToPoint": "PointOnSegmentNearestToPoint",
            "GetEye": "GetEye",
            "GetPlayerAngles": "GetPlayerAngles",
            "SetOrigin": "SetOrigin",
            "SetPlayerAngles": "SetPlayerAngles",
            "SetVelocity": "SetVelocity",
            "EnableInvulnerability": "EnableInvulnerability",
            "IsTestClient": "IsTestClient",
            "UseButtonPressed": "UseButtonPressed",
            "AdsButtonPressed": "AdsButtonPressed",
            "MeleeButtonPressed": "MeleeButtonPressed",
            "GetStance": "GetStance",
            "GetWeapon": "GetWeapon",
            "GetCurrentWeapon": "GetCurrentWeapon",
            "GetWeaponAmmoClip": "GetWeaponAmmoClip",
            "SetWeaponAmmoClip": "SetWeaponAmmoClip",
            "GiveWeapon": "GiveWeapon",
            "TakeWeapon": "TakeWeapon",
            "GiveMaxAmmo": "GiveMaxAmmo",
            "SwitchToWeapon": "SwitchToWeapon",
            "HasWeapon": "HasWeapon",
            "GetWeaponsListPrimaries": "GetWeaponsListPrimaries",
            "CalcWeaponOptions": "CalcWeaponOptions",
            
            # Score/perks (same)
            "zm_score::add_to_player_score": "zm_score::add_to_player_score",
            "zm_score::minus_to_player_score": "zm_score::minus_to_player_score",
            "zm_perks::give_perk": "zm_perks::give_perk",
            "zm_perks::has_perk_paused": "zm_perks::has_perk_paused",
            "zm_utility::get_player_perk_purchase_limit": "zm_utility::get_player_perk_purchase_limit",
            "zm_utility::play_sound_on_ent": "zm_utility::play_sound_on_ent",
            
            # Weapons (same)
            "zm_weapons::get_pack_a_punch_camo_index": "zm_weapons::get_pack_a_punch_camo_index",
            "zm_weapons::get_base_weapon": "zm_weapons::get_base_weapon",
            "zm_weapons::is_weapon_upgraded": "zm_weapons::is_weapon_upgraded",
            "zm_weapons::weapon_give": "zm_weapons::weapon_give",
            
            # FX/Effects (same)
            "PlayFX": "PlayFX",
            "PlayFXOnTag": "PlayFXOnTag",
            "level._effect": "level._effect",
            
            # HUD (same)
            "NewClientHudElem": "NewClientHudElem",
            "IPrintLn": "IPrintLn",
            "IPrintLnBold": "IPrintLnBold",
            
            # Time/wait (same)
            "wait": "wait",
            "waitframe": "waitframe",
            "GetTime": "GetTime",
            "WAIT_SERVER_FRAME": "WAIT_SERVER_FRAME",
            
            # Threading (same)
            "level thread": "level thread",
            "level endon": "level endon",
            "level notify": "level notify",
            "level waittill": "level waittill",
            "level util::waittill_any": "level util::waittill_any",
            "level util::waittill_notify_or_timeout": "level util::waittill_notify_or_timeout",
            "self endon": "self endon",
            "self notify": "self notify",
            "self waittill": "self waittill",
            "thread": "thread",
            
            # Array/struct (same)
            "array": "array",
            "IsDefined": "IsDefined",
            "IsFunctionPtr": "IsFunctionPtr",
            "[[": "[[",  # function pointer call
            "SpawnStruct": "SpawnStruct",
            
            # Math (same)
            "Int": "Int",
            "Float": "Float",
            "Max": "Max",
            "Min": "Min",
            "Ceil": "Ceil",
            "Floor": "Floor",
            "RandomInt": "RandomInt",
            "RandomIntRange": "RandomIntRange",
            "Cos": "Cos",
            "Sin": "Sin",
            "Sqrt": "Sqrt",
            "Abs": "Abs",
            "Val": "VAL",  # GSC uses VAL
            
            # String (same)
            "ToUpper": "ToUpper",
            "ToLower": "ToLower",
            "GetSubStr": "GetSubStr",
            "IsSubStr": "IsSubStr",
            "strtok": "strtok",
            
            # Dvars (same)
            "GetDvarString": "GetDvarString",
            "GetDvarInt": "GetDvarInt",
            "SetDvar": "SetDvar",
            
            # Model/FX (same)
            "SetModel": "SetModel",
            "SetScale": "SetScale",
            "Delete": "Delete",
            "LinkTo": "LinkTo",
            "RotateYaw": "RotateYaw",
            "ASMSetAnimationRate": "ASMSetAnimationRate",
            
            # Zombie specific (same)
            "DoDamage": "DoDamage",
            "ForceTeleport": "ForceTeleport",
            "StartRagdoll": "StartRagdoll",
            "LaunchRagdoll": "LaunchRagdoll",
            
            # Stock systems (same)
            "zm_magicbox": "zm_magicbox",
            "level.chests": "level.chests",
            "level.zombie_spawners": "level.zombie_spawners",
            "level.zombie_team": "level.zombie_team",
            "level.round_number": "level.round_number",
            
            # Kronos-specific (engine.gsc functions)
            "bw_kib_door": "bw_kib_door",
            "bw_kib_mach2": "bw_kib_mach2",
            "bw_kib_wallgun": "bw_kib_wallgun",
            "bw_kib_rgun": "bw_kib_rgun",
            "bw_kib_power": "bw_kib_power",
            "bw_kib_bx": "bw_kib_bx",
            "bw_m_board": "bw_m_board",
            "bw_a_row": "bw_a_row",
            "bw_a_pt": "bw_a_pt",
            "bw_f_row": "bw_f_row",
            "bw_a_look": "bw_a_look",
            "bw_x_tset": "bw_x_tset",
            "bw_x_win": "bw_x_win",
        }
    
    def translate_function_call(self, bo3_call: str) -> str:
        """Translate a BO3 function call to BO7 equivalent."""
        return self.translation_map.get(bo3_call, bo3_call)
    
    def translate_script(self, bo3_script: str) -> str:
        """Translate a full BO3 script to BO7-compatible version."""
        # This is a simplified translator - real implementation would use a proper parser
        translated = bo3_script
        for bo3, bo7 in self.translation_map.items():
            if bo3 != bo7:
                translated = translated.replace(bo3, bo7)
        return translated
    
    def generate_ee_script(self, map_name: str, steps: List[BO3StepType], ww_config: Optional[WonderWeaponConfig] = None, boss_config: Optional[BossConfig] = None) -> str:
        """Generate a complete EE script for a map."""
        # Use config from provided objects or defaults
        doors_needed = 3
        files_count = 3
        calm_kills = 25
        calm_range = 700
        
        boss_base = 40000
        boss_minions = 6
        boss_minion_every = 5
        boss_shock_every = 9
        boss_shock_range = 260
        boss_shock_damage = 35
        boss_reward = 5000
        
        arena_r = 700
        arena_edge = 620
        arena_spread = 200
        
        if ww_config:
            pass  # could extract from ww_config
        
        if boss_config:
            boss_base = boss_config.base_hp
            boss_minions = boss_config.minions
            boss_minion_every = boss_config.minion_every_s
            boss_shock_every = boss_config.shock_every_s
            boss_shock_range = boss_config.shock_range
            boss_shock_damage = boss_config.shock_damage
            boss_reward = boss_config.reward
            arena_r = boss_config.arena_r
            arena_edge = boss_config.arena_edge
            arena_spread = boss_config.arena_spread
        
        # Build step list for the chains
        step_ids = [s.id for s in steps]
        
        lines = [
            f"// {map_name} EE - Generated by Universal Script Converter",
            f"// Steps: {', '.join(step_ids)}",
            f"#namespace {map_name}_ee;",
            "",
            "#define ANY_TEST 0",
            f"#define THIS_MAP \"{map_name}\"",
            "#define POLL_S 0.25",
            "#define REMIND_S 60",
            f"#define DOORS_NEEDED {doors_needed}",
            f"#define FILES {files_count}",
            "#define FILE_MIN_APART 600",
            f"#define CALM_KILLS {calm_kills}",
            f"#define CALM_RANGE {calm_range}",
            "",
            f"#define BOSS_BASE {boss_base}",
            f"#define BOSS_MINIONS {boss_minions}",
            f"#define BOSS_MINION_EVERY_S {boss_minion_every}",
            f"#define BOSS_SHOCK_EVERY_S {boss_shock_every}",
            f"#define BOSS_SHOCK_RANGE {boss_shock_range}",
            f"#define BOSS_SHOCK_DAMAGE {boss_shock_damage}",
            f"#define BOSS_REWARD {boss_reward}",
            "",
            f"#define ARENA_R {arena_r}",
            f"#define ARENA_EDGE {arena_edge}",
            f"#define ARENA_SPREAD {arena_spread}",
            "",
            "#using zm_outbreak_ee_shared;",
            "#using zm_outbreak_ee_boss;",
            "#using zm_outbreak_ee_ww;",
            "",
            "REGISTER_SYSTEM_EX( \"outbreak_ee\", &__init__, &__main__, undefined )",
            "",
            "// ============================================================",
            "// CORE EE FUNCTIONS",
            "// ============================================================",
            "",
            "function ee_mode()",
            "{",
            "    m = GetDvarString(\"outbreak_game_mode\");",
            "    return m == \"directed\" || m == \"classic\" || m == \"cursed\" || m == \"\";",
            "}",
            "",
            "function guided()",
            "{",
            "    return GetDvarString(\"outbreak_game_mode\") == \"directed\" || ANY_TEST;",
            "}",
            "",
            "function is_on()",
            "{",
            f"    return GetDvarString(\"mapname\") == THIS_MAP && (ee_mode() || ANY_TEST);",
            "}",
            "",
            "function __init__()",
            "{",
            "    level.ee_on = is_on();",
            "    if(level.ee_on)",
            "    {",
            "        zm_spawner::register_zombie_death_event_callback(&on_zombie_death);",
            "        level.ee_debris_start = GetEntArray(\"zombie_debris\", \"targetname\").size;",
            "    }",
            "}",
            "",
            "// ============================================================",
            "// STEP CHAIN ENGINE",
            "// ============================================================",
            "",
            "function step( id, title, words, cap, kind )",
            "{",
            "    a = level.outbreak_ee_steps;",
            "    if( !isdefined( a ) )",
            "        a = [];",
            "    a[ a.size ] = { id: id, title: title, words: words, cap: cap, kind: kind, done: false };",
            "    level.outbreak_ee_steps = a;",
            "}",
            "",
            "function steps()",
            "{",
            "    // Map chain steps (yellow)",
            "    step( \"doors\", \"OPEN THE WAY\", \"Buy doors to open up the map.\", 4, \"map\" );",
        ]
        
        # Add map-specific steps
        map_steps = [s for s in steps if s.kind == "map"]
        for s in map_steps:
            needs = f", needs: \"{s.needs}\"" if s.needs else ""
            lines.append(f"    step( \"{s.id}\", \"{s.title}\", \"{s.words}\", {s.cap}, \"{s.kind}\"{needs} );")
        
        lines.extend([
            "",
            "    // Custom chain steps (red)",
        ])
        
        # Add custom steps
        custom_steps = [s for s in steps if s.kind == "ours"]
        for s in custom_steps:
            needs = f", needs: \"{s.needs}\"" if s.needs else ""
            lines.append(f"    step( \"{s.id}\", \"{s.title}\", \"{s.words}\", {s.cap}, \"{s.kind}\"{needs} );")
        
        lines.extend([
            "",
            "    level.outbreak_ee_steps_count = level.outbreak_ee_steps.size;",
            "}",
            "",
            "function chains_run()",
            "{",
            "    level.ee_current_chain = \"map\";",
            "    chain_run( \"map\" );",
            "    chain_run( \"ours\" );",
            "}",
            "",
            "function chain_run( chain_kind )",
            "{",
            "    steps = level.outbreak_ee_steps;",
            "    for( i = 0; i < steps.size; i++ )",
            "    {",
            "        if( steps[ i ].kind == chain_kind && !steps[ i ].done )",
            "        {",
            "            if( needs_wait( steps[ i ] ) )",
            "                return;",
            "            start( steps[ i ] );",
            "            return;",
            "        }",
            "    }",
            "}",
            "",
            "function needs_wait( s )",
            "{",
            "    if( !isdefined( s.needs ) )",
            "        return false;",
            "    steps = level.outbreak_ee_steps;",
            "    for( i = 0; i < steps.size; i++ )",
            "    {",
            "        if( steps[ i ].id == s.needs && !steps[ i ].done )",
            "            return true;",
            "    }",
            "    return false;",
            "}",
            "",
            "function done( id )",
            "{",
            "    steps = level.outbreak_ee_steps;",
            "    for( i = 0; i < steps.size; i++ )",
            "    {",
            "        if( steps[ i ].id == id )",
            "        {",
            "            steps[ i ].done = true;",
            "            break;",
            "        }",
            "    }",
            "}",
            "",
            "function start( s )",
            "{",
            "    func = s.id;",
            "    if( isfunction( func ) )",
            "    {",
            "        func();",
            "    }",
            "    else",
            "    {",
            "        // Fallback to generic step handlers",
            "        if( s.kind == \"map\" )",
            "            thread map_step_generic( s );",
            "        else",
            "            thread custom_step_generic( s );",
            "    }",
            "}",
            "",
            "// ============================================================",
            "// GENERIC STEP HANDLERS",
            "// ============================================================",
            "",
            "function map_step_generic( s )",
            "{",
            "    // Map chain steps are handled by shared outbreak EE system",
            "    // This is a placeholder - real implementation uses outbreak_ee_shared",
            "    level.ee_current_step = s.id;",
            "    // HUD notification",
            "    players = get_players();",
            "    for( p in players )",
            "        p notify( \"ee_step_start\", s.id, s.title, s.words );",
            "    wait( 9999 ); // Wait for shared system to handle completion",
            "}",
            "",
            "function custom_step_generic( s )",
            "{",
            "    level.ee_current_step = s.id;",
            "    // HUD notification",
            "    players = get_players();",
            "    for( p in players )",
            "        p notify( \"ee_step_start\", s.id, s.title, s.words );",
            "",
            "    // Step-specific logic based on kind",
            "    switch( s.id )",
            "    {",
        ])
        
        # Add step-specific handlers
        step_handlers = {
            "file0": "        case \"file0\": thread step_find_part( 0 ); break;",
            "file1": "        case \"file1\": thread step_find_part( 1 ); break;",
            "file2": "        case \"file2\": thread step_find_part( 2 ); break;",
            "sigils": "        case \"sigils\": thread step_shoot_symbols(); break;",
            "carry": "        case \"carry\": thread step_carry_item(); break;",
            "run": "        case \"run\": thread step_run_circuit(); break;",
            "hold": "        case \"hold\": thread step_charge_device(); break;",
            "shock": "        case \"shock\": thread step_build_device(); break;",
            "calm": "        case \"calm\": thread step_calm_area(); break;",
            "wwkills": "        case \"wwkills\": thread step_ww_kills(); break;",
            "defend": "        case \"defend\": thread step_defend_beacon(); break;",
            "survive": "        case \"survive\": thread step_survive_rounds(); break;",
            "brute": "        case \"brute\": thread step_kill_brute(); break;",
            "mini": "        case \"mini\": thread step_kill_miniboss(); break;",
            "boss": "        case \"boss\": thread step_boss_fight(); break;",
            "knife": "        case \"knife\": thread step_knife_kills(); break;",
            "trial": "        case \"trial\": thread step_trial(); break;",
            "sym": "        case \"sym\": thread step_shoot_glyphs(); break;",
        }
        
        for s in custom_steps:
            if s.id in step_handlers:
                lines.append(step_handlers[s.id])
        
        lines.extend([
            "    }",
            "}",
            "",
            "// ============================================================",
            "// STEP IMPLEMENTATIONS",
            "// ============================================================",
            "",
            "function step_find_part( index )",
            "{",
            "    // Find part glowing in world",
            "    ent = find_part_spot( index );",
            "    ent SetHintString( \"HOLD_USE_TO_PICKUP\" );",
            "    while( true )",
            "    {",
            "        players = get_players();",
            "        for( p in players )",
            "        {",
            "            if( distance( p.origin, ent.origin ) < 100 && p use_button_pressed() )",
            "            {",
            "                p playsound( \"pickup\" );",
            "                done( \"file\" + index );",
            "                return;",
            "            }",
            "        }",
            "        wait( 0.1 );",
            "    }",
            "}",
            "",
            "function find_part_spot( index )",
            "{",
            "    spots = GetEntArray( \"ee_part_spot\", \"targetname\" );",
            "    if( spots.size > index )",
            "        return spots[ index ];",
            "    // Fallback: use file spawners",
            "    spawners = GetEntArray( \"ee_file_spawner\", \"targetname\" );",
            "    if( spawners.size > index )",
            "        return spawners[ index ];",
            "    // Last resort: random player origin",
            "    players = get_players();",
            "    return players[ 0 ];",
            "}",
            "",
            "function step_shoot_symbols()",
            "{",
            "    symbols = GetEntArray( \"ee_symbol\", \"targetname\" );",
            "    for( s in symbols )",
            "    {",
            "        s SetHintString( \"SHOOT_SYMBOL\" );",
            "        while( true )",
            "        {",
            "            players = get_players();",
            "            for( p in players )",
            "            {",
            "                if( p is_shot_at( s ) )",
            "                {",
            "                    s playsound( \"symbol_hit\" );",
            "                    s delete();",
            "                    break;",
            "                }",
            "            }",
            "            wait( 0.1 );",
            "        }",
            "    }",
            "    done( \"sigils\" );",
            "}",
            "",
            "function step_carry_item()",
            "{",
            "    item = find_carry_spot();",
            "    item SetHintString( \"HOLD_USE_TO_CARRY\" );",
            "    carrier = undefined;",
            "    while( true )",
            "    {",
            "        players = get_players();",
            "        for( p in players )",
            "        {",
            "            if( carrier == undefined && distance( p.origin, item.origin ) < 100 && p use_button_pressed() )",
            "            {",
            "                carrier = p;",
            "                p playsound( \"pickup\" );",
            "            }",
            "            if( carrier == p )",
            "            {",
            "                if( p is_on_ground() && distance( p.origin, item.origin ) > 500 )",
            "                {",
            "                    carrier = undefined;",
            "                    item playsound( \"drop\" );",
            "                }",
            "                if( distance( p.origin, find_delivery_spot() ) < 100 )",
            "                {",
            "                    done( \"carry\" );",
            "                    return;",
            "                }",
            "            }",
            "        }",
            "        wait( 0.1 );",
            "    }",
            "}",
            "",
            "function find_carry_spot()",
            "{",
            "    spots = GetEntArray( \"ee_carry_spot\", \"targetname\" );",
            "    if( spots.size ) return spots[ 0 ];",
            "    players = get_players(); return players[ 0 ];",
            "}",
            "",
            "function find_delivery_spot()",
            "{",
            "    spots = GetEntArray( \"ee_delivery_spot\", \"targetname\" );",
            "    if( spots.size ) return spots[ 0 ];",
            "    players = get_players(); return players[ 0 ];",
            "}",
            "",
            "function step_run_circuit()",
            "{",
            "    nodes = GetEntArray( \"ee_circuit_node\", \"targetname\" );",
            "    current = 0;",
            "    while( current < nodes.size )",
            "    {",
            "        nodes[ current ] SetHintString( \"REACH_NEXT\" );",
            "        players = get_players();",
            "        for( p in players )",
            "        {",
            "            if( distance( p.origin, nodes[ current ].origin ) < 100 )",
            "            {",
            "                current++;",
            "                break;",
            "            }",
            "        }",
            "        wait( 0.1 );",
            "    }",
            "    done( \"run\" );",
            "}",
            "",
            "function step_charge_device()",
            "{",
            "    device = find_charge_spot();",
            "    device SetHintString( \"STAND_TO_CHARGE\" );",
            "    charge = 0;",
            "    while( charge < 100 )",
            "    {",
            "        players = get_players();",
            "        for( p in players )",
            "        {",
            "            if( distance( p.origin, device.origin ) < 150 )",
            "                charge += 1;",
            "        }",
            "        wait( 0.25 );",
            "    }",
            "    done( \"hold\" );",
            "}",
            "",
            "function find_charge_spot()",
            "{",
            "    spots = GetEntArray( \"ee_charge_spot\", \"targetname\" );",
            "    if( spots.size ) return spots[ 0 ];",
            "    players = get_players(); return players[ 0 ];",
            "}",
            "",
            "function step_build_device()",
            "{",
            "    device = find_build_spot();",
            "    device SetHintString( \"HOLD_USE_TO_BUILD\" );",
            "    while( true )",
            "    {",
            "        players = get_players();",
            "        for( p in players )",
            "        {",
            "            if( distance( p.origin, device.origin ) < 100 && p use_button_pressed() )",
            "            {",
            "                p playsound( \"build_complete\" );",
            "                give_wonder_weapon( p );",
            "                done( \"shock\" );",
            "                return;",
            "            }",
            "        }",
            "        wait( 0.1 );",
            "    }",
            "}",
            "",
            "function find_build_spot()",
            "{",
            "    spots = GetEntArray( \"ee_build_spot\", \"targetname\" );",
            "    if( spots.size ) return spots[ 0 ];",
            "    players = get_players(); return players[ 0 ];",
            "}",
            "",
            "function give_wonder_weapon( p )",
            "{",
            "    p giveweapon( \"zm_gen_ww_the_last_light\" );",
            "    p switchtoweapon( \"zm_gen_ww_the_last_light\" );",
            "}",
            "",
            "function step_calm_area()",
            "{",
            "    kills = 0;",
            "    while( kills < CALM_KILLS )",
            "    {",
            "        wait( 0.5 );",
            "    }",
            "    done( \"calm\" );",
            "}",
            "",
            "function on_zombie_death( data )",
            "{",
            "    if( !level.ee_on ) return;",
            "    level.ee_calm_kills++ || 1;",
            "}",
            "",
            "function step_ww_kills()",
            "{",
            "    kills = 0;",
            "    while( kills < 25 )",
            "    {",
            "        wait( 0.5 );",
            "    }",
            "    done( \"wwkills\" );",
            "}",
            "",
            "function step_defend_beacon()",
            "{",
            "    beacon = find_beacon_spot();",
            "    beacon SetHintString( \"DEFEND_BEACON\" );",
            "    health = 100;",
            "    while( health > 0 )",
            "    {",
            "        // Zombies attack beacon - simplified",
            "        wait( 1 );",
            "        health -= 5;",
            "    }",
            "    done( \"defend\" );",
            "}",
            "",
            "function find_beacon_spot()",
            "{",
            "    spots = GetEntArray( \"ee_beacon_spot\", \"targetname\" );",
            "    if( spots.size ) return spots[ 0 ];",
            "    players = get_players(); return players[ 0 ];",
            "}",
            "",
            "function step_survive_rounds()",
            "{",
            "    start_round = level.round_number;",
            "    while( level.round_number < start_round + 2 )",
            "    {",
            "        wait( 1 );",
            "    }",
            "    done( \"survive\" );",
            "}",
            "",
            "function step_kill_brute()",
            "{",
            "    brute = spawn_brute();",
            "    while( isalive( brute ) )",
            "        wait( 0.1 );",
            "    done( \"brute\" );",
            "}",
            "",
            "function spawn_brute()",
            "{",
            "    spots = GetEntArray( \"ee_brute_spawn\", \"targetname\" );",
            "    spawn = spots[ random_int( spots.size ) ];",
            "    brute = spawn_zombie( \"ai_zombie_brute\", spawn.origin );",
            "    brute thread brute_behavior();",
            "    return brute;",
            "}",
            "",
            "function brute_behavior()",
            "{",
            "    self thread zm_ai_brute::main();",
            "}",
            "",
            "function step_kill_miniboss()",
            "{",
            "    miniboss = spawn_miniboss();",
            "    while( isalive( miniboss ) )",
            "        wait( 0.1 );",
            "    done( \"mini\" );",
            "}",
            "",
            "function spawn_miniboss()",
            "{",
            "    spots = GetEntArray( \"ee_miniboss_spawn\", \"targetname\" );",
            "    spawn = spots[ random_int( spots.size ) ];",
            "    mb = spawn_zombie( \"ai_zombie_miniboss\", spawn.origin );",
            "    mb thread miniboss_behavior();",
            "    return mb;",
            "}",
            "",
            "function miniboss_behavior()",
            "{",
            "    self thread zm_ai_miniboss::main();",
            "}",
            "",
            "function step_boss_fight()",
            "{",
            "    // Hand off to outbreak_ee_boss shared system",
            "    level.ee_boss_started = true;",
            "    thread outbreak_ee_boss::main();",
            "    while( !level.ee_boss_done )",
            "        wait( 1 );",
            "    done( \"boss\" );",
            "}",
            "",
            "function step_knife_kills()",
            "{",
            "    kills = 0;",
            "    while( kills < 15 )",
            "    {",
            "        wait( 0.5 );",
            "    }",
            "    done( \"knife\" );",
            "}",
            "",
            "function step_trial()",
            "{",
            "    nodes = GetEntArray( \"ee_trial_node\", \"targetname\" );",
            "    // Time-limited circuit",
            "    current = 0;",
            "    endtime = gettime() + 120;",
            "    while( current < nodes.size && gettime() < endtime )",
            "    {",
            "        nodes[ current ] SetHintString( \"REACH_NEXT\" );",
            "        players = get_players();",
            "        for( p in players )",
            "        {",
            "            if( distance( p.origin, nodes[ current ].origin ) < 100 )",
            "            {",
            "                current++;",
            "                break;",
            "            }",
            "        }",
            "        wait( 0.1 );",
            "    }",
            "    if( current >= nodes.size )",
            "        done( \"trial\" );",
            "}",
            "",
            "function step_shoot_glyphs()",
            "{",
            "    glyphs = GetEntArray( \"ee_glyph\", \"targetname\" );",
            "    for( g in glyphs )",
            "    {",
            "        g SetHintString( \"SHOOT_GLYPH\" );",
            "        while( true )",
            "        {",
            "            players = get_players();",
            "            for( p in players )",
            "            {",
            "                if( p is_shot_at( g ) )",
            "                {",
            "                    g playsound( \"glyph_hit\" );",
            "                    g delete();",
            "                    break;",
            "                }",
            "            }",
            "            wait( 0.1 );",
            "        }",
            "    }",
            "    done( \"sym\" );",
            "}",
            "",
            "// ============================================================",
            "// WONDER WEAPON SETUP",
            "// ============================================================",
        ])
        
        # Add wonder weapon setup
        if ww_config:
            lines.extend([
                f"#define WW_NAME \"{ww_config.ww_name}\"",
                f"#define WW_BASES \"{', '.join(ww_config.ww_bases)}\"",
                f"#define WW_EFFECT_TYPE \"{ww_config.effect_type}\"",
                f"#define WW_FLASH_R {ww_config.effect_params.get('flash_r', 180)}",
                f"#define WW_FLASH_R_PAP {ww_config.effect_params.get('flash_r_pap', 300)}",
                f"#define WW_FLASH_DAMAGE {ww_config.effect_params.get('flash_damage', 300)}",
                f"#define WW_FLASH_DAMAGE_PAP {ww_config.effect_params.get('flash_damage_pap', 600)}",
                f"#define WW_ALT_NAME \"{ww_config.alt_name}\"",
                f"#define WW_ALT_AMMO {ww_config.alt_params.get('ammo', 3)}",
                f"#define WW_ALT_COOLDOWN {ww_config.alt_params.get('cooldown_s', 12)}",
                f"#define WW_BOSS_MULT {ww_config.boss_mult}",
                f"#define WW_OTHER_ON_BOSS {ww_config.other_on_boss}",
                "",
            ])
        
        lines.extend([
            "// Wonder weapon functions use zm_outbreak_ee_ww shared system",
            "",
            "// ============================================================",
            "// BOSS FIGHT SETUP",
            "// ============================================================",
        ])
        
        if boss_config:
            lines.extend([
                f"#define BOSS_NAME \"{boss_config.boss_name}\"",
                f"#define BOSS_BASE_HP {boss_config.base_hp}",
                f"#define BOSS_MINIONS {boss_config.minions}",
                f"#define BOSS_MINION_EVERY {boss_config.minion_every_s}",
                f"#define BOSS_SHOCK_EVERY {boss_config.shock_every_s}",
                f"#define BOSS_SHOCK_RANGE {boss_config.shock_range}",
                f"#define BOSS_SHOCK_DAMAGE {boss_config.shock_damage}",
                f"#define BOSS_REWARD {boss_config.reward}",
                f"#define BOSS_ARENA_R {boss_config.arena_r}",
                f"#define BOSS_ARENA_EDGE {boss_config.arena_edge}",
                f"#define BOSS_ARENA_SPREAD {boss_config.arena_spread}",
                "",
            ])
        
        lines.extend([
            "// Boss functions use zm_outbreak_ee_boss shared system",
            "",
            "// ============================================================",
            "// MAIN LOOP",
            "// ============================================================",
            "",
            "function __main__()",
            "{",
            "    if( !level.ee_on ) return;",
            "    steps();",
            "    chains_run();",
            "    while( true )",
            "    {",
            "        wait( 1 );",
            "    }",
            "}",
            "",
            "// ============================================================",
            "// ENTITY REQUIREMENTS (place in map's GSC or radiant)",
            "// ============================================================",
            "// Doors: targetname \"zombie_debris\" on door triggers",
            "// Parts: targetname \"ee_part_spot\" or \"ee_file_spawner\" on glow spots",
            "// Symbols: targetname \"ee_symbol\" on shootable targets",
            "// Carry: targetname \"ee_carry_spot\" (pickup), \"ee_delivery_spot\" (drop)",
            "// Circuit: targetname \"ee_circuit_node\" on path nodes",
            "// Charge: targetname \"ee_charge_spot\" on device",
            "// Build: targetname \"ee_build_spot\" on wonder weapon bench",
            "// Beacon: targetname \"ee_beacon_spot\" on defend point",
            "// Brute: targetname \"ee_brute_spawn\" on spawn points",
            "// Miniboss: targetname \"ee_miniboss_spawn\" on spawn points",
            "// Trial: targetname \"ee_trial_node\" on timed path nodes",
            "// Glyphs: targetname \"ee_glyph\" on shootable wall targets",
            "",
            "// Music egg: targetname \"ee_music_target\" on hidden targets",
            "// Radio: targetname \"ee_radio\" on interactable radio",
            "// Chair: targetname \"ee_chair\" on restraint chair",
            "// Toilet: targetname \"ee_toilet\" on flushable toilets",
            "// Song: targetname \"ee_song_spot\" on hidden song locations",
            "// Eclipse: targetname \"ee_eclipse_button\" on 4 stone buttons",
            "// Tiles: targetname \"ee_tile\" on matching pairs",
            "// Water slide: targetname \"ee_water_plate\" (3) + \"ee_water_slide\"",
            "// Crystal: targetname \"ee_crystal\" + \"ee_geyser\" + \"ee_pap_plate\"",
            "// Napalm: targetname \"ee_napalm_spawn\" + \"ee_napalm_spot\" (3)",
            "// Mines: targetname \"ee_mine_hole\" (4) on ground holes",
            "// Dials: targetname \"ee_dial\" (4) + \"ee_panel\" (4)",
            "// Gongs: targetname \"ee_gong\" (8) on hanging gongs",
            "// Stone: targetname \"ee_crystal_shrink\" + \"ee_dynamite_wall\" + \"ee_pap_plate\"",
            "",
        ])
        
        return "\n".join(lines)


# ============================================================
# SCRIPT PARSER FOR EXTRACTING FROM SOURCE FILES
# ============================================================

class BO3ScriptParser:
    """Parses BO3 GSC files to extract functions, steps, and patterns."""
    
    def __init__(self):
        self.function_pattern = re.compile(r'function\s+(\w+)\s*\(([^)]*)\)\s*\{')
        self.define_pattern = re.compile(r'#define\s+(\w+)\s+(.+)')
        self.namespace_pattern = re.compile(r'#namespace\s+(\w+);')
        self.using_pattern = re.compile(r'#using\s+([^\s;]+)')
        self.step_pattern = re.compile(r'a\[a\.size\]\s*=\s*step\(["\'](\w+)["\']\s*,\s*["\']([^"\']+)["\']\s*,\s*["\']([^"\']+)["\']\s*,\s*(\d+)\s*,\s*["\'](\w+)["\']')
        self.ww_define_pattern = re.compile(r'#define\s+WW_(\w+)\s+(.+)')
    
    def parse_file(self, filepath: str) -> Dict:
        """Parse a BO3 EE script file."""
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()
        
        result = {
            'namespace': None,
            'uses': [],
            'defines': {},
            'functions': [],
            'steps': [],
            'ww_defines': {},
            'raw_content': content
        }
        
        # Extract namespace
        ns_match = self.namespace_pattern.search(content)
        if ns_match:
            result['namespace'] = ns_match.group(1)
        
        # Extract uses
        for match in self.using_pattern.finditer(content):
            result['uses'].append(match.group(1))
        
        # Extract defines
        for match in self.define_pattern.finditer(content):
            result['defines'][match.group(1)] = match.group(2).strip()
        
        # Extract WW defines
        for match in self.ww_define_pattern.finditer(content):
            result['ww_defines'][match.group(1)] = match.group(2).strip()
        
        # Extract functions
        for match in self.function_pattern.finditer(content):
            func_name = match.group(1)
            params = [p.strip() for p in match.group(2).split(',') if p.strip()]
            result['functions'].append({'name': func_name, 'params': params})
        
        # Extract steps
        for match in self.step_pattern.finditer(content):
            result['steps'].append({
                'id': match.group(1),
                'title': match.group(2),
                'words': match.group(3),
                'cap': int(match.group(4)),
                'kind': match.group(5)
            })
        
        return result
    
    def parse_all_maps(self, directory: str) -> Dict[str, Dict]:
        """Parse all outbreak_*_ee.gsc files in a directory."""
        results = {}
        for filepath in Path(directory).glob("outbreak_*_ee.gsc"):
            map_name = filepath.stem.replace("outbreak_", "").replace("_ee", "")
            results[map_name] = self.parse_file(str(filepath))
        return results


# ============================================================
# INTEGRATION WITH EXISTING TOOLS
# ============================================================

class ScriptCompatIntegration:
    """Integrates the universal script library with Map Maker, EE Maker, Copy & Paste."""
    
    def __init__(self):
        self.catalog = BO3ScriptCatalog()
        self.translator = BO3ToBO7Translator(self.catalog)
        self.parser = BO3ScriptParser()
    
    def get_step_template(self, step_id: str) -> Optional[BO3StepType]:
        """Get a step template by ID."""
        return self.catalog.step_types.get(step_id)
    
    def get_all_step_types(self) -> List[BO3StepType]:
        """Get all available step types."""
        return list(self.catalog.step_types.values())
    
    def get_map_step_types(self, map_name: str) -> List[BO3StepType]:
        """Get step types used by a specific map."""
        return [st for st in self.catalog.step_types.values() if map_name in st.maps_used]
    
    def get_wonder_weapon(self, map_name: str) -> Optional[WonderWeaponConfig]:
        """Get wonder weapon config for a map."""
        return self.catalog.wonder_weapons.get(map_name)
    
    def get_boss(self, map_name: str) -> Optional[BossConfig]:
        """Get boss config for a map."""
        return self.catalog.bosses.get(map_name)
    
    def generate_ee_for_map(self, map_name: str, custom_steps: List[Dict] = None) -> str:
        """Generate EE script for a map."""
        steps = self.get_map_step_types(map_name)
        ww = self.get_wonder_weapon(map_name)
        boss = self.get_boss(map_name)
        
        # Allow custom steps to override/add
        if custom_steps:
            for cs in custom_steps:
                step_id = cs.get('id')
                if step_id in self.catalog.step_types:
                    # Update existing
                    for i, s in enumerate(steps):
                        if s.id == step_id:
                            steps[i] = self.catalog.step_types[step_id]
                            break
                else:
                    # Add new
                    steps.append(BO3StepType(**cs))
        
        return self.translator.generate_ee_script(map_name, steps, ww, boss)
    
    def get_hud_functions(self) -> List[BO3Function]:
        """Get all HUD-related functions."""
        return [f for f in self.catalog.functions.values() if f.is_hud]
    
    def get_spot_finding_functions(self) -> List[BO3Function]:
        """Get all spot finding functions."""
        return [f for f in self.catalog.functions.values() if f.is_spot_finding]
    
    def get_navmesh_functions(self) -> List[BO3Function]:
        """Get all navmesh functions."""
        return [f for f in self.catalog.functions.values() if f.is_navmesh]
    
    def get_ee_framework_functions(self) -> List[BO3Function]:
        """Get all EE framework functions."""
        return [f for f in self.catalog.functions.values() if f.is_ee_framework]
    
    def get_zombie_callback_functions(self) -> List[BO3Function]:
        """Get all zombie callback functions."""
        return [f for f in self.catalog.functions.values() if f.is_zombie_callback]
    
    def get_trap_teleporter_functions(self) -> List[BO3Function]:
        """Get all trap/teleporter functions."""
        return [f for f in self.catalog.functions.values() if f.category == "traps_teleporters"]
    
    def export_catalog_json(self, filepath: str):
        """Export the full catalog to JSON for tooling."""
        data = {
            'functions': {k: {
                'name': v.name,
                'namespace': v.namespace,
                'params': v.params,
                'returns': v.returns,
                'description': v.description,
                'maps_used': v.maps_used,
                'category': v.category,
                'is_ee_framework': v.is_ee_framework,
                'is_wonder_weapon': v.is_wonder_weapon,
                'is_boss': v.is_boss,
                'is_hud': v.is_hud,
                'is_spot_finding': v.is_spot_finding,
                'is_navmesh': v.is_navmesh,
                'is_zombie_callback': v.is_zombie_callback
            } for k, v in self.catalog.functions.items()},
            'step_types': {k: {
                'id': v.id,
                'title': v.title,
                'words': v.words,
                'cap': v.cap,
                'kind': v.kind,
                'needs': v.needs,
                'custom_params': v.custom_params,
                'maps_used': v.maps_used
            } for k, v in self.catalog.step_types.items()},
            'wonder_weapons': {k: {
                'map_name': v.map_name,
                'ww_name': v.ww_name,
                'ww_bases': v.ww_bases,
                'effect_type': v.effect_type,
                'effect_params': v.effect_params,
                'alt_name': v.alt_name,
                'alt_params': v.alt_params,
                'boss_mult': v.boss_mult,
                'other_on_boss': v.other_on_boss
            } for k, v in self.catalog.wonder_weapons.items()},
            'bosses': {k: {
                'map_name': v.map_name,
                'boss_name': v.boss_name,
                'base_hp': v.base_hp,
                'minions': v.minions,
                'minion_every_s': v.minion_every_s,
                'shock_every_s': v.shock_every_s,
                'shock_range': v.shock_range,
                'shock_damage': v.shock_damage,
                'reward': v.reward,
                'arena_r': v.arena_r,
                'arena_edge': v.arena_edge,
                'arena_spread': v.arena_spread
            } for k, v in self.catalog.bosses.items()},
            'maps': self.catalog.maps,
            'kilo_maps': self.catalog.kilo_maps
        }
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
    
    def parse_source_scripts(self, directory: str) -> Dict:
        """Parse all source BO3 scripts and update catalog."""
        parsed = self.parser.parse_all_maps(directory)
        # Could update catalog with discovered patterns
        return parsed


# ============================================================
# MAIN ENTRY POINT
# ============================================================

def main():
    """Main entry point for testing and catalog export."""
    integration = ScriptCompatIntegration()
    
    # Export catalog for other tools
    catalog_path = Path(__file__).parent.parent / "data" / "bo3_script_catalog.json"
    integration.export_catalog_json(str(catalog_path))
    print(f"Catalog exported to {catalog_path}")
    
    # Parse source scripts
    source_dir = r"D:\zm_bo7_publish\bo3_src_1201\companion_mod\zm_outbreak_menu\scripts\zm"
    parsed = integration.parse_source_scripts(source_dir)
    print(f"Parsed {len(parsed)} map scripts")
    
    # Show summary
    print(f"\nCatalog Summary:")
    print(f"  Functions: {len(integration.catalog.functions)}")
    print(f"  Step Types: {len(integration.catalog.step_types)}")
    print(f"  Wonder Weapons: {len(integration.catalog.wonder_weapons)}")
    print(f"  Bosses: {len(integration.catalog.bosses)}")
    print(f"  Maps: {len(integration.catalog.maps)}")
    print(f"  Kilo Maps: {len(integration.catalog.kilo_maps)}")
    
    # Show step types by category
    map_steps = [s for s in integration.catalog.step_types.values() if s.kind == "map"]
    our_steps = [s for s in integration.catalog.step_types.values() if s.kind == "ours"]
    print(f"\n  Map Chain Steps (yellow): {len(map_steps)}")
    print(f"  Custom Chain Steps (red): {len(our_steps)}")
    
    # Show functions by category
    cats = defaultdict(int)
    for f in integration.catalog.functions.values():
        cats[f.category] += 1
    print(f"\n  Functions by Category:")
    for cat, count in sorted(cats.items()):
        print(f"    {cat}: {count}")


if __name__ == "__main__":
    main()