"""Star Wars zombies for BO7: each BO3 Star Wars zombie body -> the closest BO7 look-alike (main pc helper ENEMY MAKER, 11-29).

BO3 (read only): tools\\fit_rigged.py BF2_TROOPERS (the 37 Battlefront II 2005 zombie bodies) + sheets\\map_settings.json
zombie_look_mix / zombie_look_mix_swtor (every Star Wars zombie body the BO3 maps wear). MY CHARACTERS (12-22): the
owner's own models (bw_ch_*, a character pack in kronos\\mods with characters.json) are the map "own": a zombie wears one on
every map that has them loaded. Where they are not loaded, every BO3 type gets a LOOK CLASS (white trooper, heavy trooper, droid, snow, officer, pilot, rebel, robed, creature)
and every class has BO7 zombie bodies PER MAP: only bodies that the map's own Forge list says that map loads, plus an
"any" list of bodies in the every-Zombies-map list (zm_all / every_mode). Player operator bodies (body_c_*_pl_*) are
NOT used: Forge marks them "cosmetic (does not spawn in a match)", so a setmodel to them is a crash risk on a zombie.
Only human-rig zombie bodies are used (no Mangler / Abomination / dog rigs: their skeletons would break the walk).

    py -3 sw_zombie_map.py            prints the mapping (BO3 type -> class -> BO7 bodies per map) and the checks
Used by enemy_build.py (data section "star_wars_zombies" of data\\enemies\\enemies.json, the GSC rows, the switch).
"""
import json
import os
import re
import time
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30
BO3 = bw_paths.bo3_project()
MAPS = ["zm_sat_firefly", "zm_sat_hornet", "zm_sat_locust", "zm_sat_mantis", "zm_sat_ruby", "zm_sat_scarab", "zm_sat_ztron4"]
HUMAN_SUBS = ["zombie_base"]
ARMOR_SUBS = ["zombie_base", "zombie_base_armored_light", "zombie_base_armored_heavy"]

# class id -> (name shown, subclasses it may dress)
CLASSES = {
    "trooper_white": ("Zombie Stormtrooper / Clone", HUMAN_SUBS),
    "trooper_heavy": ("Zombie Heavy / Dark Trooper / Mandalorian", ARMOR_SUBS),
    "droid": ("Zombie Battle Droid", ARMOR_SUBS),
    "snow": ("Zombie Snowtrooper / Hoth Rebel", HUMAN_SUBS),
    "officer": ("Zombie Imperial Officer / Guard", HUMAN_SUBS),
    "pilot": ("Zombie Pilot", HUMAN_SUBS),
    "rebel": ("Zombie Rebel / Mercenary", HUMAN_SUBS),
    "robed": ("Zombie Jedi / Sith / Tusken / Jawa", HUMAN_SUBS),
    "creature": ("Zombie Wookiee / Gamorrean / Rakghoul", HUMAN_SUBS),
}
HL = "c_sat_zmb_zombie_armored_light_armor_helmet"     # every Zombies map
HH = "c_sat_zmb_zombie_armored_heavy_armor_helmet"     # every Zombies map
# (class, map or "any", BO7 body, full body 0/1, attach "" or a BO7 zombie helmet). "any" bodies are used on a map
# only when that map has none of its own for the class.
BODIES = [
    # white troopers: white overalls / space suits / hazmat suits on the maps that have them, else light armour + helmet
    ("trooper_white", "zm_sat_firefly", "c_sat_zmb_farm_zombie_overalls_male_heavy_white", 0, HL),
    ("trooper_white", "zm_sat_firefly", "c_sat_zmb_cosmo_zombie_spacesuit_male_1", 0, ""),
    ("trooper_white", "zm_sat_firefly", "c_sat_zmb_cosmo_zombie_spacesuit_male_2", 0, ""),
    ("trooper_white", "zm_sat_ztron4", "c_sat_zmb_farm_zombie_overalls_male_heavy_white", 0, HL),
    ("trooper_white", "zm_sat_ztron4", "c_sat_zmb_cosmo_zombie_spacesuit_male_2", 0, ""),
    ("trooper_white", "zm_sat_mantis", "c_sat_zmb_dlc2_zombie_hazmat_1", 0, ""),
    ("trooper_white", "zm_sat_mantis", "c_sat_zmb_dlc2_zombie_hazmat_2", 0, ""),
    ("trooper_white", "zm_sat_scarab", "c_t10_zmb_zombie_hazmat_suit_1_blue", 0, ""),
    ("trooper_white", "any", "c_sat_zmb_zombie_armored_light", 0, HL),
    # heavy troopers: the BO7 armoured zombie bodies + their helmets
    ("trooper_heavy", "zm_sat_hornet", "c_sat_zmb_hornet_zombie_armored_heavy", 0, "c_sat_zmb_hornet_zombie_armored_heavy_armor_helmet"),
    ("trooper_heavy", "zm_sat_scarab", "c_sat_zmb_scarab_zombie_armored_heavy_body", 0, "c_sat_zmb_scarab_zombie_heavy_armor_helmet"),
    ("trooper_heavy", "zm_sat_mantis", "c_sat_zmb_dlc2_zombie_armored_base", 0, "c_sat_zmb_dlc2_zombie_armored_armor_helmet"),
    ("trooper_heavy", "zm_sat_locust", "c_sat_zmb_dlc3_zombie_armored_heavy_base", 0, "c_sat_zmb_dlc3_zombie_heavy_armor_helmet"),
    ("trooper_heavy", "zm_sat_firefly", "c_t10_zmb_heavy_armored_zombie_1_basebody", 0, "c_t10_zmb_heavy_armored_zombie_1_armor_helmet"),
    ("trooper_heavy", "zm_sat_ztron4", "c_t10_zmb_heavy_armored_zombie_1_fullbody", 1, ""),
    ("trooper_heavy", "any", "c_sat_zmb_zombie_armored_heavy", 0, HH),
    # droids: light armour + helmet (metal look) on every map; the Forge "every mode" humanoid robot as an experiment
    ("droid", "zm_sat_hornet", "c_sat_zmb_hornet_zombie_armored_light", 0, "c_sat_zmb_hornet_zombie_armored_light_armor_helmet"),
    ("droid", "zm_sat_scarab", "c_sat_zmb_scarab_zombie_armored_light", 0, "c_sat_zmb_scarab_zombie_light_armor_helmet"),
    ("droid", "zm_sat_mantis", "c_sat_zmb_dlc2_zombie_armored_base_light", 0, "c_sat_zmb_dlc2_zombie_armored_light_armor_helmet"),
    ("droid", "zm_sat_locust", "c_sat_zmb_dlc3_zombie_armored_light_base", 0, "c_sat_zmb_dlc3_zombie_light_armor_helmet"),
    ("droid", "any", "c_sat_zmb_zombie_armored_light", 0, HH),
    ("droid", "any", "c_sat_zmb_npc_pops_humanoid_powerup", 1, ""),
    # snow: the frost zombies (every map), the cloaked one on Locust
    ("snow", "zm_sat_locust", "c_sat_zmb_zombie_frost_2_cloak", 0, ""),
    ("snow", "any", "c_sat_zmb_zombie_frost", 0, ""),
    ("snow", "any", "c_sat_zmb_zombie_frost_2", 0, ""),
    # officers: uniforms / security guards
    ("officer", "zm_sat_ztron4", "c_sat_zmb_security_guard_blue", 0, ""),
    ("officer", "zm_sat_ztron4", "c_sat_zmb_security_guard_shortsleeve_tan", 0, ""),
    ("officer", "zm_sat_firefly", "c_sat_zmb_zombie_male_guard_longsleeve", 0, ""),
    ("officer", "zm_sat_firefly", "c_sat_zmb_zombie_male_guard_shortsleeve", 0, ""),
    ("officer", "zm_sat_locust", "c_sat_zmb_dlc3_zombie_uniform_full", 0, ""),
    ("officer", "zm_sat_locust", "c_sat_zmb_dlc3_zombie_uniform_rolled", 0, ""),
    ("officer", "any", "c_sat_zmb_zombie_male_technician_vest", 0, ""),
    # pilots: the exfil pilot (full body, every map); flight-suit technicians on Firefly / Ztron
    ("pilot", "zm_sat_firefly", "c_sat_zmb_cosmo_zombie_technician_blue", 0, ""),
    ("pilot", "zm_sat_ztron4", "c_sat_zmb_cosmo_zombie_technician_blue", 0, ""),
    ("pilot", "any", "c_t10_zmb_npc_exfil_pilot_fb", 1, ""),
    # rebels / mercenaries: field clothes
    ("rebel", "zm_sat_firefly", "c_sat_zmb_cabin_zombie_hunter_male_bando", 0, ""),
    ("rebel", "zm_sat_firefly", "c_sat_zmb_cabin_zombie_hunter_male_binoculars", 0, ""),
    ("rebel", "zm_sat_firefly", "c_sat_zmb_zombie_male_mechanic_belt", 0, ""),
    ("rebel", "zm_sat_ztron4", "c_sat_zmb_cabin_zombie_hunter_male_binoculars", 0, ""),
    ("rebel", "zm_sat_ztron4", "c_sat_zmb_zombie_male_mechanic_belt", 0, ""),
    ("rebel", "zm_sat_mantis", "c_sat_zmb_dlc2_zombie_male_longsleeve_brown", 0, ""),
    ("rebel", "zm_sat_mantis", "c_sat_zmb_dlc2_zombie_letterman_green", 0, ""),
    ("rebel", "zm_sat_locust", "c_sat_zmb_dlc3_zombie_tanktop_1_body", 0, ""),
    ("rebel", "zm_sat_locust", "c_sat_zmb_dlc3_zombie_uniform_ripped", 0, ""),
    ("rebel", "zm_sat_hornet", "c_sat_zmb_hornet_zombie_male_gardener_green", 0, ""),
    ("rebel", "zm_sat_hornet", "c_sat_zmb_hornet_zombie_male_gardener_brown", 0, ""),
    ("rebel", "zm_sat_scarab", "c_sat_zmb_scarab_zombie_male_green", 0, ""),
    ("rebel", "zm_sat_scarab", "c_sat_zmb_scarab_zombie_fem_vest_green", 0, ""),
    ("rebel", "any", "c_sat_zmb_zombie_male_technician_vest", 0, ""),
    ("rebel", "any", "c_sat_zmb_diner_zombie_patron_flannel_green", 0, ""),
    # robed: Jedi / Sith robes, desert hoods (Tusken, Jawa)
    ("robed", "zm_sat_hornet", "c_sat_zmb_hornet_zombie_male_robe_brown", 0, ""),
    ("robed", "zm_sat_hornet", "c_sat_zmb_hornet_zombie_male_robe_black", 0, ""),
    ("robed", "zm_sat_hornet", "c_sat_zmb_hornet_zombie_male_robe_red", 0, ""),
    ("robed", "zm_sat_hornet", "c_sat_zmb_robed_templar", 0, ""),
    ("robed", "zm_sat_ruby", "c_sat_zmb_robed_templar", 0, ""),
    ("robed", "zm_sat_ruby", "c_sat_zmb_robed_templar_black", 0, ""),
    ("robed", "zm_sat_ruby", "c_sat_zmb_zombie_male_robed_hood", 0, ""),
    ("robed", "zm_sat_ruby", "c_sat_zmb_zombie_male_robed_sash_hood", 0, ""),
    ("robed", "zm_sat_scarab", "c_sat_zmb_scarab_zombie_male_hood_brown", 0, ""),
    ("robed", "zm_sat_scarab", "c_sat_zmb_scarab_zombie_male_robed_hood_grey", 0, ""),
    ("robed", "any", "c_sat_zmb_farm_zombie_fem_hoodie_up_brown", 0, ""),
    ("robed", "any", "c_sat_zmb_farm_zombie_fem_hoodie_up", 0, ""),
    # creatures / aliens: burned, scorched, bare bodies
    ("creature", "zm_sat_mantis", "c_sat_zmb_dlc2_burned_husk_male", 0, ""),
    ("creature", "zm_sat_locust", "c_t10_zmb_zombie_labtest_spikes_flesh", 0, ""),
    ("creature", "any", "c_sat_zmb_hornet_scorched_zombie_1", 0, ""),
    ("creature", "any", "c_sat_zmb_hornet_scorched_zombie_2", 0, ""),
    ("creature", "any", "c_sat_zmb_zombie_charred_shorts_body", 0, ""),
    ("creature", "any", "c_sat_zmb_farm_zombie_shirtless_male_brown", 0, ""),
]

# MY CHARACTERS (12-22): the owner's own models for each look. OWN_HEAVY = big ones (25,000 points and more, no smaller copy for far
# away): they can be picked in the window, but are not used by themselves, so a full round stays smooth.
OWN = "own"
OWN_LOOKS = {
    "trooper_white": """stormtrooper_2017 scout_trooper_2017 clone_trooper_2005 clone_trooper_phase_i_2005 clone_commander_2005
        clone_sharpshooter_2005 clone_trooper_republic_commando shock_trooper_2005""",
    "trooper_heavy": """dark_trooper_2005 arc_trooper_2005 clone_jet_trooper_2005 clone_heavy_trooper_2005 boba_fett_2005 jango_fett_2005
        sabine_wren bo_katan_kryze boss_republic_commando fixer_republic_commando scorch_republic_commando sev_republic_commando""",
    "droid": """b1_battle_droid_2005 super_battle_droid_2005 magnaguard_2005 bx_commando_droid_2017 general_grievous_2005""",
    "snow": """snowtrooper_2005 hoth_rebel_trooper_2005""",
    "officer": """imperial_officer_2005 galak_fyyar_jedi_outcast""",
    "pilot": """rebel_pilot_2005 tie_fighter_pilot_2005 at_at_driver_2005""",
    "rebel": """rebel_vanguard_2005 rebel_fleet_trooper_2005 bothan_spy_2005 han_solo_2005 princess_leia princess_leia_2005 padme_amidala
        hera_syndulla kyle_katarn_jedi_outcast jan_ors_jedi_outcast lando_calrissian_jedi_outcast""",
    "robed": """tusken_raider_2005 jawa_2005 darth_vader_2005 darth_vader_2017 darth_maul_2005 count_dooku_2005 emperor_palpatine_2005
        tavion_axmis_jedi_outcast luke_skywalker luke_skywalker_2005 luke_skywalker_jedi_outcast obi_wan_kenobi obi_wan_kenobi_2005
        mace_windu mace_windu_2005 anakin_skywalker_2005 ahsoka_tano cal_kestis kanan_jarrus ezra_bridger yoda yoda_2005
        aayla_secura_2005 ki_adi_mundi_2005 darth_vader_lego darth_vader_cloaked_lego""",
    "creature": """chewbacca wookiee_warrior_2005 trandoshan_mercenary_republic_commando desann_jedi_outcast""",
}
OWN_HEAVY = {"clone_trooper_phase_ii_2017": "trooper_white", "din_djarin": "trooper_heavy", "b1_battle_droid_2017": "droid",
             "han_solo_hoth": "snow", "anakin_skywalker": "robed", "orgus_din_jedi_master": "robed", "obi_wan_kenobi_2017": "robed"}
NOT_STAR_WARS = {"bw_ch_pilgrim_1621", "bw_ch_wampanoag_1621"}     # the Thanksgiving characters stay on Harvest Feast
MAP_NAMES = {"zm_sat_firefly": "Ashes of the Damned", "zm_sat_ruby": "Astra Malorum", "zm_sat_mantis": "Paradox Junction",
             "zm_sat_scarab": "Rex Infernus", "zm_sat_hornet": "Kowakujo", "zm_sat_locust": "Totenreich"}

# keyword -> class, first hit wins
RULES = [
    ("snow", r"snow|hoth"),
    ("pilot", r"pilot"),
    ("droid", r"_b1$|_b1_|_sbd$|droid|magna|autotrooper|enforcer|skytrooper|_cis_|_hk\d|_hk_|probe|_bx"),
    ("robed", r"jedi|reborn|tusken|jawa|bando|cultist|acolyte|disciple|dread|zakuul_knight|revanite|crazed_sith|"
              r"infected_jedi|_k1_dark|sith$|sith_(?!trooper|commando|soldier)|inquisitor|nightsister|_monk"),
    ("creature", r"wook|gamorrean|rakghoul|nekghoul|trandoshan|rodian|_gran$|_gran_|weequay|ghoul|wampa"),
    ("trooper_heavy", r"heavy|_dark$|darktrooper|shadow|mando|mandal|jumptrooper|dk_trooper|possessed|honor_guard|gunner|"
                      r"bobafett|_jet|_arc|commando|deathtrooper|death_trooper|purge"),
    ("officer", r"officer|commander|corsec|police|imperial_soldier|coruscant|korriban|(?<!van)guard"),
    ("trooper_white", r"storm|clone|trooper|scout|felucia|swamp|shock|tie_"),
    ("rebel", r"."),
]
BF2_37 = """zm_outbreak_clone_trooper zm_outbreak_clone_phase1 zm_outbreak_clone_arc zm_outbreak_clone_commander
zm_outbreak_clone_heavy zm_outbreak_clone_jet zm_outbreak_clone_jet1 zm_outbreak_clone_sniper zm_outbreak_clone_felucia
zm_outbreak_clone_pilot zm_outbreak_clone_armored_pilot zm_outbreak_clone_space_pilot zm_outbreak_imp_stormtrooper
zm_outbreak_imp_shock zm_outbreak_imp_scout zm_outbreak_imp_dark zm_outbreak_imp_snow zm_outbreak_imp_officer
zm_outbreak_imp_gunner zm_outbreak_imp_pilot zm_outbreak_imp_atat_pilot zm_outbreak_imp_atat_commander
zm_outbreak_imp_bobafett zm_outbreak_cis_b1 zm_outbreak_cis_sbd zm_outbreak_cis_magnaguard zm_outbreak_reb_soldier
zm_outbreak_reb_hoth zm_outbreak_reb_tantive zm_outbreak_reb_engineer zm_outbreak_reb_pilot zm_outbreak_reb_bothan
zm_outbreak_reb_marksman zm_outbreak_reb_marksman_snow zm_outbreak_reb_vanguard zm_outbreak_reb_wookiee
zm_outbreak_tusken zm_outbreak_jawa""".split()
SPECIAL = {"zm_outbreak_clone_commander": "trooper_white", "zm_outbreak_k1_sith_trooper": "trooper_white",
           "zm_outbreak_clone_sniper": "trooper_white"}


def classify(name):
    if name in SPECIAL:
        return SPECIAL[name]
    n = name.lower()
    for cls, rx in RULES:
        if re.search(rx, n):
            return cls
    return "rebel"


def nice(name):
    n = re.sub(r"^zm_outbreak_", "", name)
    n = re.sub(r"^(imp|reb|cis|swz|jko|df2|mots|k1|bhz|tfu1|tfu2|jka|clone)_", lambda m: {"imp": "imperial ", "reb": "rebel ",
               "cis": "", "clone": "clone "}.get(m.group(1), ""), n)
    return ("Zombie " + n.replace("_", " ")).title().replace("2017", "(2017)")


def bo3_types():
    """[(bo3 body, source)] every BO3 Star Wars zombie body (BF2 37 + the zombie_look_mix rows), read only"""
    out, seen = [], set()
    for n in BF2_37:
        out.append((n, "Battlefront II (2005)"))
        seen.add(n)
    for rel in ("sheets\\map_settings.json", "map2\\sheets\\map_settings.json"):
        p = os.path.join(BO3, rel)
        try:
            with open(p, encoding="utf-8") as fh:
                rows = json.load(fh)
        except (OSError, ValueError):
            continue
        for r in rows if isinstance(rows, list) else []:
            if str(r.get("id", "")).startswith("zombie_look_mix"):
                for n in str(r.get("value", "")).split(","):
                    n = n.strip()
                    if n and n not in seen:
                        seen.add(n)
                        out.append((n, "zombie_look_mix (" + rel.split("\\")[0].replace("sheets", "map 1") + ")"))
    return out


def _ai():
    try:
        import asset_index
        return asset_index
    except Exception:  # noqa: BLE001
        return None


# ZOMBIE LOOKS (11-29): what a body must NOT be. Shirtless / bare bodies look like plain zombies, boss / special
# rigs have other skeletons (the walk breaks), parts are not bodies. setmodel to a model the map does not load
# crashes the game (cod25-cod.exe+abd7e00), so loaded-on-this-map is the hard rule.
BAD_LOOK = re.compile(r"shirtless|tanktop|_shorts(_|$)|corpse|naked|_bare(_|$)")
BAD_RIG = re.compile(r"mangler|abom|amalgam|karkinos|loom|viper|mimic|orion|callisto|disciple|phobos|raptor|hellhound|"
                     r"vermin|parasite|ghoul|boss|virgil|wither|weyward|aeon|uranus|neptune|hermes|deathworm|europa|galileo|"
                     r"methone|skoll|triton|shade|cat\b|_cat_|zmb_cat|tentacle|worm|obsidian_skull|entity|brain|charon|diana$")
BAD_PART = re.compile(r"(^|_)(head|arm|leg|gore|chunks?|gib|pose|sword|kanabo|trident|cannon|headcam|dst|projectile|wreath|"
                      r"spawn|hand|foot|hitbox|trap|pauldron|wpn|cymbal|mask|static|cin|scr|prop)(_|$)")
EVERY_MAP = ("zm_all", "every_mode")


def kronos_dir():
    return os.environ.get("BW_ENEMYMAKER_KRONOS") or bw_paths.kronos()


def _json(p):
    try:
        with open(p, encoding="utf-8-sig") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


NO_PACK = "no installed character pack has it"
_PACKS = {}      # {kronos folder: (time, packs)}: the checks ask once per body


def own_packs(kronos=None):
    """the installed character packs: [{"pack", "on", "maps", "models": {model: row}}] (kronos\\mods\\*\\characters.json)"""
    k = kronos or kronos_dir()
    if k in _PACKS and 0 <= time.monotonic() - _PACKS[k][0] < 5:
        return _PACKS[k][1]
    en = _json(os.path.join(k, "mods.json")).get("enabled") or {}
    out, md = [], os.path.join(k, "mods")
    for m in sorted(os.listdir(md)) if os.path.isdir(md) else []:
        c = _json(os.path.join(md, m, "characters.json"))
        if not str(c.get("format", "")).startswith("blackwing_own_characters"):
            continue
        rows = {str(r.get("model")): r for r in c.get("characters") or [] if isinstance(r, dict) and r.get("model")}
        j = _json(os.path.join(md, m, "mod.json"))
        needs = [str(x) for x in j.get("requires") or []]
        on = en.get(m, True) is not False
        miss = [x for x in needs if not os.path.isdir(os.path.join(md, x)) or en.get(x, True) is False]
        out.append({"pack": m, "on": on and not miss, "needs": miss, "maps": [str(x) for x in j.get("zone_maps") or (MAPS if j.get("zone_load") == "per_map" else [])], "models": rows})   # no zone_maps = every map
    _PACKS[k] = (time.monotonic(), out)
    return out


def own_models(kronos=None):
    """{model: row} of every installed character pack, on or off"""
    out = {}
    for p in sorted(own_packs(kronos), key=lambda p: p["on"]):
        out.update({m: dict(r, pack=p["pack"], on=p["on"]) for m, r in p["models"].items()})
    return out


def own_listed(sec=None):
    """the characters the looks use (sec None = the default ones)"""
    rows = own_rows() if sec is None else [b for b in sec.get("bodies") or [] if b.get("map") == OWN]
    return {str(b.get("body")) for b in rows}


def own_status(kronos=None, sec=None):
    """(good, text) short, for the window: how many of the listed characters a switched-on pack loads, and on which maps"""
    ps, want = own_packs(kronos), own_listed(sec)
    if not want:
        return False, "No look has one of my characters: the zombies wear BO7 bodies on every map."
    if not ps:
        return False, "No character pack is installed: the zombies wear BO7 bodies on every map."
    has = lambda p: len(want & set(p["models"]))
    use = [p for p in ps if p["on"] and p["maps"] and has(p)]
    got = set().union(*[want & set(p["models"]) for p in use]) if use else set()
    left = want - got
    best = max([p for p in ps if p not in use], key=lambda p: (len(left & set(p["models"])), has(p)), default=None)
    why = ""
    if best is not None and left & set(best["models"]):
        if best["needs"]:
            why = "%s needs %s, which is not installed or switched off." % (best["pack"], ", ".join(best["needs"]))
        elif not best["on"]:
            why = "%s is switched OFF: switch it on in the Kronos Library." % best["pack"]
        else:
            why = "%s loads on no map." % best["pack"]
    if not use:
        return False, "None of the %d listed characters is loaded. %s The zombies wear BO7 bodies." % (
            len(want), why or "No installed character pack has them.")
    maps = [m for m in MAPS if any(m in p["maps"] for p in use)]
    here = lambda m: len({b for p in use if m in p["maps"] for b in want & set(p["models"])})
    most = max([here(m) for m in maps], default=0)
    full = [m for m in maps if here(m) == most]                                # a pack for every map can bring one of them along
    where = "every map" if len(full) == len(MAPS) else ", ".join(MAP_NAMES.get(m, m) for m in full) or "no Zombies map"
    text = "%d of %d listed characters are loaded on %s." % (most, len(want), where)
    if len(full) < len(MAPS):
        text += " On the other maps the zombies wear BO7 bodies" + (", most of them." if len(maps) > len(full) else ".")
    if left:
        text += " The other %d: %s" % (len(left), why or "in no installed character pack.")
    return bool(maps), text


def own_counts(kronos=None, sec=None):
    """(how many of the listed characters a switched-on pack loads on a map, how many are listed)"""
    want = own_listed(sec)
    got = set().union(*[want & set(p["models"]) for p in own_packs(kronos) if p["on"] and p["maps"]] or [set()])
    return len(got), len(want)


def for_file(sec):
    """the section as it is saved: my characters under a key of their own, so an older Enemy Maker still accepts the file"""
    out = {k: v for k, v in sec.items() if k != "own_bodies"}
    out["bodies"] = [b for b in sec.get("bodies") or [] if b.get("map") != OWN]
    own = [b for b in sec.get("bodies") or [] if b.get("map") == OWN]
    if own or sec.get("own_characters"):
        out["own_bodies"] = own
    return out


def own_rows():
    """the default "my characters" rows"""
    return [{"class": c, "map": OWN, "body": "bw_ch_" + n, "full_body": 1, "attach": ""} for c, s in OWN_LOOKS.items() for n in s.split()]


def own_label(row):
    v = int(row.get("verts") or 0)
    return "%s   %s points%s%s" % (row.get("name") or row.get("model"), format(v, ","), "  (BIG: can cost frames)" if v >= 25000 else "",
                                   "" if row.get("on", True) else "  [pack %s is OFF]" % row.get("pack"))


def model_maps(name):
    A = _ai()
    e = A.get(name) if A else None
    return None if e is None else (e.get("maps") or [])


def loaded_on(name, mp):
    """True when the Forge lists say map mp loads this model ('any' = the every-Zombies-map list)"""
    maps = model_maps(name)
    if maps is None:
        return False
    if any(m in maps for m in EVERY_MAP):
        return True
    return mp != "any" and mp in maps


def body_problem(name, mp, helmet=False):
    """None when the model may be put on a zombie on map mp, else the reason it is refused"""
    if not name or not re.match(r"^[a-z0-9_]+$", name):
        return "bad model name"
    if mp == OWN or name.startswith("bw_ch_"):
        if not re.match(r"^bw_ch_[a-z0-9_]+$", name):
            return "not one of your characters (their names start with bw_ch_)"
        if mp != OWN:
            return "one of your own characters: add it to \"my characters\", not to one map (the game checks by itself where it is loaded)"
        if helmet:
            return "a whole character, not a helmet"
        if name in NOT_STAR_WARS:
            return "a Thanksgiving character, not a Star Wars one"
        have = own_models()
        return None if not have or name in have else NO_PACK
    maps = model_maps(name)
    if maps is None:
        return "not a BO7 model we know"
    if not loaded_on(name, mp):
        return "not loaded on %s (Forge lists it for %s) - would crash the game" % (mp, ", ".join(maps) or "nothing")
    if helmet:
        return None if re.search(r"helmet|_hat($|_)|_cap($|_)|mask|hood($|_)", name) else "not a helmet / hat / hood model"
    if BAD_RIG.search(name):
        return "boss / special zombie rig (another skeleton)"
    if BAD_LOOK.search(name):
        return "shirtless / bare body (looks like a plain zombie)"
    if BAD_PART.search(name):
        return "a part, not a whole body"
    if not re.match(r"^(body_)?c_[a-z0-9]+_zmb_", name):
        return "not a zombie body (player / prop models are cosmetic or another rig)"
    return None


def candidates(mp, text="", helmet=False):
    """[(name, label)] bodies (or helmets) the picker offers for map mp: loaded there and not refused"""
    if mp == OWN:
        ws = (text or "").lower().split()
        return sorted((n, own_label(r)) for n, r in own_models().items() if not body_problem(n, mp, helmet)
                      and all(w in (n + " " + str(r.get("name", ""))).lower() for w in ws))
    A = _ai()
    if A is None:
        return []
    words = [w for w in (text or "").lower().split() if w]
    seen, out = set(), []
    for kind in ("body", "prop"):
        for e in A.search(kind=kind, text="zmb"):
            n = e["name"]
            if n in seen:
                continue
            seen.add(n)
            if body_problem(n, mp, helmet):
                continue
            if words and not all(w in n for w in words):
                continue
            out.append((n, ", ".join(m for m in (e.get("maps") or []) if m.startswith("zm") or m == "every_mode")))
    return sorted(out)


def check_section(sec):
    """[(level, where, message)] for a 'star_wars_zombies' section (the ZOMBIE LOOKS tab data)"""
    out = []
    A = _ai()
    if A is None:
        return [("warn", "zombie looks", "asset_index.py not found: bodies not checked")]
    cls = sec.get("classes") or {}
    tot = 0
    for cid, c in cls.items():
        w = "zombie looks " + cid
        if not re.match(r"^[a-z][a-z0-9_]{1,30}$", cid):
            out.append(("error", w, "class id must be lower case letters, digits, _"))
        for k in ("name",):
            if not str(c.get(k, "")).strip() or "|" in str(c.get(k, "")) or '"' in str(c.get(k, "")):
                out.append(("error", w, "needs a name without | or \""))
        p = c.get("pct", 0)
        if not isinstance(p, int) or not 0 <= p <= 100:
            out.append(("error", w, "%% of zombies must be 0..100"))
        else:
            tot += p
        if not isinstance(c.get("first_round", 1), int) or c.get("first_round", 1) < 1:
            out.append(("error", w, "start round must be 1 or more"))
        if c.get("attach"):
            pr = body_problem(c["attach"], "any", helmet=True)
            if pr:
                out.append(("error", w, "helmet %s refused: %s (a class helmet must load on every map; put a map's own "
                                        "helmet on that map's body instead)" % (c["attach"], pr)))
        if not c.get("subclasses"):
            out.append(("error", w, "needs at least one zombie subclass (zombie_base* = every plain zombie)"))
        if c.get("pct", 0) > 0 and not any(b.get("class") == cid for b in sec.get("bodies") or []):
            out.append(("error", w, "has a %% but no body"))
    if tot > 100:
        out.append(("error", "zombie looks", "the classes add up to %d%% of the zombies (100%% at most)" % tot))
    gone = []
    for bd in sec.get("bodies") or []:
        w = "zombie looks %s %s" % (bd.get("class"), bd.get("map"))
        if bd.get("class") not in cls:
            out.append(("error", w, "body %s names an unknown class" % bd.get("body")))
        if bd.get("map") not in MAPS + ["any", OWN]:
            out.append(("error", w, "unknown map %s" % bd.get("map")))
        pr = body_problem(bd.get("body"), bd.get("map"))
        if pr == NO_PACK:
            gone.append(str(bd.get("body")))      # the game skips a model that is not loaded, so this is no error
        elif pr:
            out.append(("error", w, "body %s refused: %s" % (bd.get("body"), pr)))
        if bd.get("attach"):
            pr = body_problem(bd["attach"], bd.get("map"), helmet=True)
            if pr:
                out.append(("error", w, "helmet %s refused: %s" % (bd["attach"], pr)))
    if gone:
        out.append(("warn", "zombie looks", "my characters: %d of them are in no character pack on this PC and are left out in the game (%s%s)" % (
            len(gone), ", ".join(gone[:3]), ", ..." if len(gone) > 3 else "")))
    lst = own_listed(sec) - set(gone)
    if lst:
        have = own_models()
        off = sorted(n for n in lst if n in have and not have[n].get("on"))
        if off or not own_status(sec=sec)[0]:
            out.append(("warn", "zombie looks", "my characters: " + own_status(sec=sec)[1]))
    for cid, c in cls.items():
        if c.get("pct", 0) > 0:
            for mp in MAPS:
                if not any(b.get("class") == cid and b.get("map") in (mp, "any") for b in sec.get("bodies") or []):
                    out.append(("warn", "zombie looks " + cid, "no body on %s (that map leaves those zombies stock)" % mp))
    return out


def check_bodies():
    """[(level, message)] the built-in default table, same rules as the tab"""
    return [(lv, w + ": " + m) for lv, w, m in check_section(section())]


def add_own(sec):
    """12-22: a section from before MY CHARACTERS gets the default ones once (removed ones stay removed after that)"""
    if sec.get("own_bodies"):                 # as saved (for_file): back into the one list the tool works with
        have = {(b.get("class"), b.get("map"), b.get("body")) for b in sec.get("bodies") or []}
        sec.setdefault("bodies", []).extend(b for b in sec["own_bodies"] if (b.get("class"), b.get("map"), b.get("body")) not in have)
    sec.pop("own_bodies", None)
    if not sec.get("own_characters"):
        have = {(b.get("class"), b.get("body")) for b in sec.get("bodies") or []}
        sec.setdefault("bodies", []).extend(r for r in own_rows() if r["class"] in (sec.get("classes") or {}) and (r["class"], r["body"]) not in have)
        sec["own_characters"] = 1
        if "BO7 cannot load the BO3 models" in str(sec.get("note", "")):
            sec["note"] = NOTE
    return sec


NOTE = ("Owner 11-29: 'turn the zombies into the Star Wars zombies we have from BO3', 12-22: 'make the zombies the star wars operators'. "
        "A zombie wears one of the owner's own characters (map 'own', bw_ch_* of a character pack) on every map that has them loaded, else the "
        "closest BO7 zombie body that the map loads (tools/sw_zombie_map.py, the Enemy Maker ZOMBIE LOOKS tab). OFF by default: "
        "switch kronos/blackwing_sw_zombies/settings.json or dvar bw_sw_zombies 1. Never on Harvest Feast.")


def upgrade(sec):
    """11-29 ZOMBIE LOOKS: old sections (one global pct + class weights) get a % + start round + helmet per class"""
    cls = sec.get("classes") or {}
    if cls and all("pct" in c for c in cls.values()):
        return add_own(sec)
    total = max(0, min(100, int(sec.get("pct", 60))))
    wsum = sum(max(0, int(c.get("weight", 0))) for c in cls.values()) or 1
    left = total
    items = list(cls.items())
    for i, (cid, c) in enumerate(items):
        p = int(round(total * max(0, int(c.get("weight", 0))) / wsum)) if i < len(items) - 1 else left
        p = max(0, min(left, p))
        left -= p
        c["pct"] = p
        c.setdefault("first_round", 1)
        c.setdefault("attach", "")
        subs = c.get("subclasses") or ["zombie_base"]
        c["subclasses"] = ["zombie_base*" if s == "zombie_base" else s for s in subs]
        c.setdefault("bo3_label", c.get("name", cid))
    sec["bodies"] = [b for b in sec.get("bodies") or [] if not body_problem(b.get("body"), b.get("map"))]
    sec["pct_note"] = "Each class: % of the round zombies that wear it (all classes together 100 at most). dvar " \
                      "bw_sw_zombies_pct N (or 'swz on --pct N') scales them so they add up to N."
    return add_own(sec)


def section(pct=60):
    """the 'star_wars_zombies' data section (the ZOMBIE LOOKS tab of the Enemy Maker edits it in enemies.json)"""
    types = [{"bo3": n, "source": s, "class": classify(n), "name": nice(n)} for n, s in bo3_types()]
    cnt = {c: 0 for c in CLASSES}
    for t in types:
        cnt[t["class"]] += 1
    sec = {
        "note": "Owner 11-29: 'turn the zombies into the Star Wars zombies we have from BO3'. BO7 cannot load the BO3 models: "
                "each BO3 Star Wars zombie type wears the closest BO7 zombie body that the map loads (tools/sw_zombie_map.py, "
                "the Enemy Maker ZOMBIE LOOKS tab). OFF by default: switch kronos/blackwing_sw_zombies/settings.json or dvar "
                "bw_sw_zombies 1. Never on Harvest Feast.",
        "pct": pct,
        "min_map_bodies": 1,
        "classes": {c: {"name": CLASSES[c][0], "weight": cnt[c], "subclasses": CLASSES[c][1]} for c in CLASSES},
        "bodies": [{"class": c, "map": m, "body": b, "full_body": f, "attach": a} for c, m, b, f, a in BODIES],
        "bo3_types": types,
    }
    return upgrade(sec)


def bodies_on(sec, cid, mp):
    own = [b for b in sec.get("bodies") or [] if b.get("class") == cid and b.get("map") == mp]
    if len(own) >= sec.get("min_map_bodies", 1):
        return own
    return own + [b for b in sec.get("bodies") or [] if b.get("class") == cid and b.get("map") == "any"]


def table(sec, mp=None):
    L = []
    for c, info in sec["classes"].items():
        ts = [t["name"] for t in sec.get("bo3_types") or [] if t["class"] == c]
        L.append("%s  [%s]  %d%% of zombies from round %d%s  (%d BO3 types)" % (
            info.get("name"), c, info.get("pct", 0), info.get("first_round", 1),
            ("  helmet " + info["attach"]) if info.get("attach") else "", len(ts)))
        if ts:
            L.append("    BO3: " + ", ".join(ts[:14]) + (" ..." if len(ts) > 14 else ""))
        own = [b["body"] for b in sec.get("bodies") or [] if b.get("class") == c and b.get("map") == OWN]
        if own:
            L.append("    %-15s %s" % ("my characters", ", ".join(own)))
        for m in ([mp] if mp else MAPS):
            use = bodies_on(sec, c, m)
            L.append("    %-15s %s" % (m, ", ".join(b["body"] + ((" + " + b["attach"]) if b.get("attach") else "")
                                               + (" (full body)" if b.get("full_body") else "") for b in use) or "(none: stock)"))
    return "\n".join(L)


if __name__ == "__main__":
    s = section()
    print("%d BO3 Star Wars zombie types (%d from Battlefront II 2005)" % (len(s["bo3_types"]), len(BF2_37)))
    print()
    print(table(s))
    print()
    for lv, m in check_bodies():
        print(lv.upper(), m)
