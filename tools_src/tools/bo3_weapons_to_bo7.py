"""BO3 -> BO7 weapons, v2 (11-29, owner: "Bring all the weapons over from bo3 to bo7").

Every weapon of the BO3 work becomes an EXISTING BO7 gun with OUR name (Kronos cannot load new 3D models,
the char research report.md). v1 (11-29 03:38) mapped the 111 guns of the weapons CSV; v2 adds the rest of the
BO3 work and the GSC effects:
  - the weapons CSV (Star Wars blasters BF2 2005, stock BO3 guns, gun-pack guns, food guns, Map 1 / Mustafar wonder weapons)
  - Star Wars box names (sheets/box_weapons.json: E-11, DL-44, Bowcaster, Twin Bowcasters) as their own guns
  - Harvest of the Dead wonder weapons (map3/sheets/wonder_weapons.json), Yuletide (map4), Hoth's Tauntaun Warmer
    (map5/sheets/gravy_build.json), the Grudge Winch (menu mod)
  - the 19 stock-map wonder weapons of the menu mod (companion_mod/.../outbreak_<map>_ee.gsc WW_NAME + its hint line)
  - the 4 held lightsabers (sheets/sabers.json, docs/held_saber.md) + their Awakened upgrade
  - the Razorback (menu mod DLC guns, smg_longrange)
  - the BO7 guns ported INTO BO3 (tools/bo7_gun.py, outbreak_weapon_menu.lua): BO7 natives, 1:1 (no give row needed)
  - equipment (betty, monkey, frag, octobomb, shield, spikes): BO7's own equipment or not possible
  - parked gun packs (sheets/gun_packs.json enabled False): counted, not ported (they are not in the BO3 build)
Each gun: BO7 stems in order (the first one the map can build is used; map-only BO7 wonder weapons fall back to the
Ray Guns / a normal gun), our name, PaP name, rarity (label colour), box weight (Star Wars theme / Harvest theme), wall
cost (BO3 data), GSC effect (slow / freeze / stun / chain / burn / blast / fling / cloud / pop / heal / random /
timefreeze / vortex / flare / flash / saber).

Reads (read-only): <bo3>/gamedata/weapons/zm/zm_battlefront_outbreak_weapons.csv, sheets/*.json (box, wall, wonder,
  blasters, sabers, gun_packs), map3/map4/map5 sheets, tools/sw_weapons.py + food_weapons.py (names, parsed as text),
  companion_mod/zm_outbreak_menu/scripts/zm/outbreak_*_ee.gsc (stock-map WW names + hints).
Writes: data/weapons_map.json, data/weapons_review.md, staged/weapons/scripts/zm_blackwing_weapons.gsc,
  staged/weapons/lua/blackwing_weapons_post.lua. --stage-only: only the 2 staged files from data/weapons_map.json.
  --install: copy the 2 staged files into cod25/kronos/mods/blackwing_menu (compile-check them first: acts gscc + gscd).
  11-29: once tools/weapon_maker.pyw saved edits, data/weapons_map.json is the source of truth (data/weapon_maker_log.json
  exists) and a plain run refuses (it would re-import from BO3 and lose them); --from-bo3 forces the re-import. The Weapon Maker itself
  stages through write_gsc / write_lua / write_review and checks before it copies (tools/weapon_build.py).

BO7 stems: forge_tool lua/zm_builder_post.lua "Give Weapons" (display names) + <bo7_dump>\\inventory.md.
"proven" = also given by a Blackwing script that loads (F7 WW/AR/GUN lists, the modes.gsc ladder).
"""
import csv, json, os, re, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
BO3 = bw_paths.bo3_project()
MENU = os.path.join(BO3, "companion_mod", "zm_outbreak_menu")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD = os.path.join(bw_paths.kronos_mods(), "blackwing_menu")

# ---- BO7 pool: stem -> (BO7 name, class, feel tags, proven). Stems ending in _mp / _zm are given by that full name.
BO7 = {
    "sat_ar_hawk": ("M15 MOD 0", "ar", "standard full-auto AR", False),
    "sat_ar_kite": ("AK-27", "ar", "heavy hitting full-auto AR", True),
    "sat_ar_falcon": ("X9 Maverick", "ar", "fast full-auto AR", True),
    "sat_ar_condor": ("Peacekeeper Mk1", "ar", "balanced AR, big mag", True),
    "sat_ar_eagle": ("MXR-17", "ar", "accurate AR", True),
    "sat_ar_albatross": ("AN-94", "ar", "two-round hyperburst AR", True),
    "sat_ar_kiwi": ("VX Compact", "ar", "close-quarters compact AR", True),
    "sat_ar_macaw": ("Maddox RFB", "ar", "very fast fire AR", True),
    "sat_ar_vulture": ("DS20 Mirage", "ar", "long-range AR", True),
    "sat_ar_wren": ("FG42", "ar", "heavy slow-fire battle rifle", False),
    "sat_ar_egret": ("EGRT-17", "ar", "AR", False),
    "sat_ar_emu": ("TR51 Para", "ar", "AR", False),
    "sat_ar_finch": ("MK35 ISR", "ar", "AR", False),
    "sat_ar_heron": ("Voyak KT-3", "ar", "AR", False),
    "sat_dm_solomon": ("Swordfish A1", "dm", "burst marksman rifle", True),
    "sat_dm_kara": ("M34 Novaline", "dm", "semi-auto marksman rifle", True),
    "sat_dm_samar": ("KRS-7.62", "dm", "heavy semi-auto marksman", True),
    "sat_dm_scotia": ("M8A1", "dm", "burst rifle", False),
    "sat_dm_oman": ("Warden 308", "dm", "marksman", False),
    "sat_dm_tasman": ("The Miserable Bastille", "dm", "marksman", False),
    "sat_sm_komodo": ("Razor 9mm", "sm", "fast light SMG", True),
    "sat_sm_stoat": ("Bloodthirsty Papasha", "sm", "PPSh drum SMG", True),
    "sat_sm_cobra": ("MPC-25", "sm", "standard SMG", True),
    "sat_sm_bear": ("VST", "sm", "balanced SMG", True),
    "sat_sm_hyena": ("Kogot-7", "sm", "high fire-rate SMG", True),
    "sat_sm_puma": ("Carbon 57", "sm", "big-mag SMG (P90 feel)", True),
    "sat_sm_civet": ("VMP", "sm", "very fast SMG", False),
    "sat_sm_bengal": ("Sturmwolf 45", "sm", "slow heavy .45 SMG", False),
    "sat_sm_otter": ("RK-9", "sm", "SMG (blackwing_rooms wall gun)", False),
    "sat_sm_gecko": ("REV-46", "sm", "SMG", False),
    "sat_sm_mammoth": ("The Dreadful Dresden", "sm", "SMG", False),
    "sat_sm_marmot": ("CBRS-3", "sm", "SMG", False),
    "sat_sm_orca": ("Ryden 45K", "sm", "SMG", False),
    "sat_sm_serval": ("Gremlin", "sm", "SMG", False),
    "sat_sm_zebra": ("Dravec 45", "sm", "SMG", False),
    "sat_sh_akita": ("Akita", "sh", "auto shotgun", True),
    "sat_sh_shepherd": ("SG-12", "sh", "semi-auto shotgun", True),
    "sat_sh_husky": ("Echo 12", "sh", "pump-feel shotgun", True),
    "sat_sh_corso": ("M10 Breacher", "sh", "breaching shotgun", False),
    "sat_sh_terrier": ("Stormwrought Pantheon", "sh", "shotgun", False),
    "sat_lm_hades": ("MK.78", "lm", "standard LMG", True),
    "sat_lm_zeus": ("XM325", "lm", "heavy LMG", True),
    "sat_lm_typhon": ("Sokol 545", "lm", "102-round spray LMG", True),
    "sat_lm_hildr": ("Mammoth", "lm", "LMG", False),
    "sat_sn_aden": ("Hawker HX", "sn", "bolt sniper", True),
    "sat_sn_drake": ("VS Recon", "sn", "heavy one-shot sniper", True),
    "sat_sn_baltic": ("XR-3 Ion", "sn", "energy-look sniper", False),
    "sat_sn_caspian": ("Shadow SK", "sn", "sniper (blackwing_rooms box gun)", False),
    "sat_sn_coral": ("Strider 300", "sn", "sniper", False),
    "sat_pi_alcor": ("1911", "pi", "semi-auto pistol", True),
    "sat_pi_orion": ("Velox 5.7", "pi", "burst/fast pistol", True),
    "sat_pi_atlas": ("CODA 9", "pi", "light pistol", True),
    "sat_pi_timir": ("Jager 45", "pi", "heavy pistol / revolver feel", False),
    "sat_pi_handcannon": ("Hand Cannon", "pi", "revolver (no base-part zone found; map zones)", False),
    "sat_la_fang": ("AAROW 109", "la", "rocket launcher", True),
    "sat_la_polis": ("A.R.C. M1", "la", "launcher", False),
    "sat_sl_crossbow": ("NX Ravager", "sl", "explosive crossbow", True),
    "sat_sl_atria": ("Grimhawk", "sl", "special", False),
    "sat_sl_nembus": ("GDL Havoc", "sl", "grenade launcher", False),
    "sat_sl_sargas": ("Siren", "sl", "special", False),
    "sat_me_knife": ("Knife", "me", "melee", False),
    "sat_me_knife_mp": ("Knife", "me", "melee", False),
    "sat_me_nashira_mp": ("Katana", "me", "sword", False),
    "sat_me_wasat_mp": ("Arcblade", "me", "energy blade", False),
    "sat_me_elnath_mp": ("Path of Sorrows", "me", "blade", False),
    "sat_me_castor_mp": ("Mace", "me", "blunt", False),
    "sat_me_maru_mp": ("Executioner's Duet", "me", "dual blades", False),
    "sat_me_shockbaton_mp": ("Flatline MK.II", "me", "shock baton", False),
    "sat_me_saiph_mp": ("H311-SAW", "me", "saw", False),
    "sat_ww_raygun": ("Ray Gun", "ww", "splash energy pistol", True),
    "sat_ww_raygun_mp": ("Ray Gun", "ww", "splash energy pistol", True),
    "sat_ww_raygunmark2": ("Ray Gun Mark II", "ww", "3-round energy burst", True),
    "sat_ww_raygunmark2_mp": ("Ray Gun Mark II", "ww", "3-round energy burst", True),
    "sat_ww_firefly": ("Necrofluid Gauntlet", "ww", "map wonder (Ashes)", True),
    "sat_ww_firefly_zm": ("Necrofluid Gauntlet", "ww", "map wonder, liquid launcher", True),
    "sat_ww_hornet": ("Nekomancer", "ww", "map wonder", True),
    "sat_ww_hornet_zm": ("Nekomancer", "ww", "map wonder", True),
    "sat_ww_locust": ("Jotunn Star", "ww", "map wonder", True),
    "sat_ww_locust_zm": ("Jotunn Star", "ww", "map wonder", True),
    "sat_ww_mantis": ("Blundergat", "ww", "wonder shotgun", True),
    "sat_ww_mantis_zm": ("Blundergat", "ww", "wonder shotgun", True),
    "sat_ww_ruby": ("LGM-1", "ww", "map wonder beam/blast", True),
    "sat_ww_ruby_zm": ("LGM-1", "ww", "map wonder beam/blast", True),
    "sat_ww_scarab": ("Warden's Blight", "ww", "map wonder", True),
    "sat_ww_scarab_zm": ("Warden's Blight", "ww", "map wonder", True),
    # zm:ztron4 only (forge list scope); names from the code names, NOT read from BO7's localize
    "sat_ar_ztrondg2_mp": ("DG-2 (ztron4)", "ww", "Wunderwaffe: chain lightning (ztron4 map only)", False),
    "sat_pi_ztronraygun_mp": ("Ray Gun (ztron4)", "ww", "ztron4 Ray Gun", False),
    "sat_lm_ztronjetgun_mp": ("Jet Gun (ztron4)", "ww", "wind blower (ztron4 map only)", False),
    "sat_lm_ztrondeathmachine_mp": ("Death Machine (ztron4)", "ww", "minigun (ztron4 map only)", False),
}
# 12-01 BO6 wonder weapons in BO7 (data/box_wonder_weapons.json): the BO6 names to TRY (built from the BO6 model names,
# NOT verified in game: proven False). The GSC asks weaponexists() and falls back to the verified BO7 names after them.
try:
    _box_ww_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data",
                                "box_wonder_weapons.json")
    with open(_box_ww_path, encoding="utf8") as _box_ww_stream:
        _box_ww_document = json.load(_box_ww_stream)
    for _k, _w in _box_ww_document.get("weapons", {}).items():
        for _s in _w.get("try", []):
            BO7.setdefault(re.sub(r"[^a-z0-9_]", "", str(_s).lower()),
                           (_w.get("name", _k) + " (BO6, unverified name)", "ww", "BO6 wonder weapon candidate", False))
except (OSError, ValueError):
    pass
# a stem that is not proven gets a proven fall-back (the GSC takes the first stem the map can build)
FALLBACK = {
    "sat_ar_hawk": ["sat_ar_kite"], "sat_ar_wren": ["sat_ar_kite"], "sat_sm_civet": ["sat_sm_bear"],
    "sat_sm_bengal": ["sat_sm_cobra"], "sat_pi_timir": ["sat_pi_alcor"], "sat_pi_handcannon": ["sat_pi_alcor"],
    "sat_me_knife": ["sat_me_knife_mp"], "sat_sh_corso": ["sat_sh_husky"], "sat_dm_scotia": ["sat_dm_solomon"],
    "sat_sn_baltic": ["sat_sn_aden"],
}

# ---- explicit maps: bo3 id -> (stem(s), confidence 1-3, why). A list = stems in order.
EXPLICIT = {
    # Star Wars blasters (BF2 2005)
    "sw_e11": ("sat_ar_kite", 3, "Imperial rifle, hard hitting full auto"),
    "sw_dc15a": ("sat_ar_eagle", 3, "clone rifle, accurate full auto"),
    "sw_a280": ("sat_ar_vulture", 3, "Rebel rifle, long-range"),
    "sw_e5": ("sat_ar_falcon", 3, "droid rifle, fast and light"),
    "sw_se14": ("sat_pi_orion", 3, "fast-fire Imperial pistol"),
    "sw_dc17": ("sat_pi_atlas", 3, "light clone sidearm"),
    "sw_dl44": (["sat_pi_handcannon", "sat_pi_alcor"], 2, "heavy blaster pistol: Hand Cannon if the map has it, else the 1911"),
    "sw_rg4d": ("sat_pi_atlas", 2, "droid pistol, light"),
    "sw_e11s": ("sat_dm_kara", 2, "E-11 scoped; semi marksman fits better than a bolt"),
    "sw_dc15x": ("sat_sn_aden", 3, "clone sniper, bolt"),
    "sw_a280s": ("sat_dm_samar", 2, "Rebel heavy marksman"),
    "sw_e5s": ("sat_sn_drake", 3, "droid heavy one-shot sniper"),
    "sw_z6": ("sat_lm_typhon", 3, "rotary blaster: the 102-round spray LMG"),
    "sw_z6_ice": (["sat_lm_ztrondeathmachine_mp", "sat_lm_zeus"], 2, "Ice Rotary Cannon: Death Machine where it loads (ztron4), else the heavy LMG; ice in GSC"),
    "sw_bowcaster": ("sat_sl_crossbow", 2, "Wookiee crossbow blaster -> explosive crossbow"),
    "sw_cycler": ("sat_sn_drake", 2, "Tusken slug rifle, slow heavy"),
    # wonder weapons (Map 1 / Mustafar names)
    "ray_gun": ("sat_ww_raygun_mp", 3, "Ray Gun = Prototype Blaster"),
    "raygun_mark3": ("sat_ww_raygunmark2_mp", 2, "Mark 3 has no BO7 twin; Mark II is the nearest energy burst"),
    "thundergun": (["sat_lm_ztronjetgun_mp", "sat_ww_mantis_zm", "sat_ww_raygunmark2_mp"], 2, "Force Repulsor blast: Jet Gun (ztron4) / Blundergat spread, fling in GSC"),
    "tesla_gun": (["sat_ar_ztrondg2_mp", "sat_ww_raygun_mp"], 2, "Sith Lightning: the DG-2 itself where it loads (ztron4), else Ray Gun + GSC chain lightning"),
    "t6_blundergat": (["sat_ww_mantis_zm", "sat_sh_akita"], 3, "the Blundergat exists in BO7"),
    "special_crossbow_dw": ("sat_sl_crossbow", 2, "Twin Bowcasters / NX ShadowClaw -> one crossbow"),
    "launcher_standard": ("sat_la_fang", 3, "rocket launcher"),
    "launcher_multi": ("sat_la_fang", 2, "multi rocket launcher"),
    "knife": ("sat_me_knife", 2, "knife"),
    "bowie_knife": (["sat_me_nashira_mp", "sat_me_knife"], 2, "bowie -> Katana if it loads, else the knife"),
    # stock BO3 guns
    "ar_standard": ("sat_ar_kite", 2, "KN-44 standard AR"),
    "ar_accurate": ("sat_ar_eagle", 3, "accurate AR"),
    "ar_cqb": ("sat_ar_kiwi", 3, "close-quarters AR"),
    "ar_damage": ("sat_ar_condor", 2, "high-damage AR"),
    "ar_longburst": ("sat_dm_solomon", 3, "M8A7 burst -> burst marksman"),
    "ar_marksman": ("sat_dm_kara", 3, "Sheiva semi -> semi marksman"),
    "ar_famas": ("sat_ar_macaw", 3, "FFAR very fast fire"),
    "ar_garand": ("sat_dm_samar", 3, "MX Garand semi heavy"),
    "ar_peacekeeper": ("sat_ar_condor", 3, "Peacekeeper -> Peacekeeper Mk1"),
    "smg_ppsh": ("sat_sm_stoat", 3, "PPSh -> Papasha"),
    "t4_ppsh": ("sat_sm_stoat", 3, "PPSh drum -> Papasha"),
    "smg_versatile": (["sat_sm_civet", "sat_sm_bear"], 2, "VMP -> BO7's own VMP if it loads, else VST"),
    "smg_fastfire": ("sat_sm_hyena", 3, "Vesper fast fire"),
    "smg_capacity": ("sat_sm_puma", 3, "big-mag SMG"),
    "smg_burst": ("sat_sm_bear", 2, "Pharo burst SMG; no burst SMG in BO7, balanced SMG"),
    "smg_thompson": (["sat_sm_bengal", "sat_sm_cobra"], 2, "Thompson .45 -> Sturmwolf 45 if it loads"),
    "smg_longrange": ("sat_sm_bear", 2, "Razorback long-range SMG (menu mod DLC guns)"),
    "pistol_standard": ("sat_pi_alcor", 2, "MR6 semi pistol"),
    "pistol_burst": ("sat_pi_orion", 3, "RK5 burst"),
    "pistol_fullauto": ("sat_pi_orion", 2, "L-CAR auto pistol"),
    "pistol_revolver38": (["sat_pi_handcannon", "sat_pi_alcor"], 2, "revolver; Hand Cannon if it loads"),
    "pistol_energy": ("sat_pi_orion", 2, "Rift E9 energy pistol: fast pistol + small energy splash in GSC (v1 used the Ray Gun: too strong for a 500 wall buy)"),
    "shotgun_energy": ("sat_sh_shepherd", 1, "Banshii energy shotgun -> semi shotgun + short stun in GSC"),
    "shotgun_pump": ("sat_sh_husky", 3, "KRM pump"),
    "shotgun_fullauto": ("sat_sh_akita", 3, "auto shotgun"),
    "shotgun_semiauto": ("sat_sh_shepherd", 3, "semi shotgun"),
    "shotgun_precision": ("sat_sh_husky", 2, "precision pump"),
    "lmg_light": ("sat_lm_hades", 3, "light LMG"),
    "lmg_heavy": ("sat_lm_zeus", 3, "heavy LMG"),
    "lmg_slowfire": ("sat_lm_zeus", 2, "slow heavy LMG"),
    "lmg_cqb": ("sat_lm_typhon", 2, "spray LMG"),
    "sniper_powerbolt": ("sat_sn_drake", 3, "heavy bolt"),
    "sniper_fastbolt": ("sat_sn_aden", 3, "fast bolt"),
    "sniper_fastsemi": ("sat_dm_kara", 2, "semi sniper -> semi marksman"),
    "t6_dsr50": ("sat_sn_drake", 3, "heavy bolt"),
    "t6_an94": ("sat_ar_albatross", 3, "AN-94 exists in BO7"),
    "t5_ak47": ("sat_ar_kite", 3, "AK -> AK-27"),
    "t8_maddox_rfb": ("sat_ar_macaw", 3, "Maddox RFB exists in BO7"),
    "t9_krig6": ("sat_ar_eagle", 2, "accurate AR"),
    "t9_stoner63": ("sat_lm_hades", 3, "LMG"),
    "t8_titan": ("sat_lm_zeus", 2, "heavy LMG"),
    "t9_mac10": ("sat_sm_hyena", 3, "fast SMG"),
    "t6_pdw57": ("sat_sm_puma", 3, "P90-type big mag"),
    "t6_executioner": (["sat_pi_handcannon", "sat_pi_alcor"], 2, "revolver-shotgun -> heavy pistol"),
    "t9_magnum": (["sat_pi_handcannon", "sat_pi_alcor"], 2, "magnum revolver -> Hand Cannon if it loads"),
    "t5_python": (["sat_pi_handcannon", "sat_pi_alcor"], 2, "revolver -> Hand Cannon if it loads"),
    "t9_pi_burst": ("sat_pi_orion", 3, "burst pistol"),
    "t9_pi_burst_rdw": ("sat_pi_orion", 2, "dual burst pistol (BO7 gives one)"),
    "t6_fiveseven": ("sat_pi_orion", 3, "5.7 -> Velox 5.7"),
}
CLASS_DEFAULT = {"rifle": "sat_ar_hawk", "smg": "sat_sm_cobra", "lmg": "sat_lm_hades", "shotgun": "sat_sh_husky",
                 "sniper": "sat_sn_aden", "pistol": "sat_pi_alcor"}
FEEL_RULES = [
    ("burst", "sat_pi_orion", "pistol"), ("burst", "sat_dm_solomon", None),
    ("spas|ksg|mog|hauer|gallo", "sat_sh_shepherd", "shotgun"),
    ("mp5|msmc|saug|amp63", "sat_sm_komodo", "smg"), ("spitfire|commando", "sat_sm_hyena", None),
    ("hk21|hades", "sat_lm_hades", "lmg"), ("scarh|galil|icr7|kn57|xm4", "sat_ar_falcon", "rifle"),
    ("paladin|pelington", "sat_sn_aden", "sniper"), ("cz75|1911|diamatti|strife", "sat_pi_atlas", "pistol"),
]
# equipment: BO7 has its own (given by BO7's crafting / loadout, no give row), or nothing
EQUIP = {
    "frag_grenade": ("Frag Grenade", "sat_frag_grenade_zm", "native", "BO7 Frag (equip_frag)"),
    "cymbal_monkey": ("Cymbal Monkey", "sat_monkey_bomb_zm", "native", "BO7 Monkey Bomb (equip_monkey_bomb)"),
    "bouncingbetty": ("Bouncing Betty", "sat_claymore", "native", "nearest BO7 lethal: Claymore (equip_claymore); no jumping mine"),
    "octobomb": ("Li'l Arnie", "sat_blackhole_bomb_zm", "native", "nearest: BO7 Black Hole Bomb (pulls zombies in, no tentacles)"),
    "zod_riotshield": ("Rocket Shield", "", "not_possible", "BO7 zombies has no riot shield weapon (sat_me_riotshield_mp_ai is an OB AI prop)"),
    "hero_gravityspikes_melee": ("Ragnarok DG-4", "", "not_possible", "Gravity Spikes are BO3 hero gear; BO7 has no slam weapon (Frenzied Guard / Frost Blast field upgrades are the nearest)"),
}
STOCK_NAMES = {
    "pistol_standard": "MR6", "ray_gun": "Ray Gun", "tesla_gun": "Wunderwaffe DG-2", "ar_accurate": "ICR-1",
    "ar_cqb": "HVK-30", "ar_damage": "Man-O-War", "ar_longburst": "M8A7", "ar_marksman": "Sheiva", "ar_standard": "KN-44",
    "lmg_cqb": "Dingo", "lmg_heavy": "Gorgon", "lmg_light": "BRM", "lmg_slowfire": "48 Dredge", "pistol_burst": "RK5",
    "pistol_fullauto": "L-CAR 9", "shotgun_fullauto": "Haymaker 12", "shotgun_precision": "Argus",
    "shotgun_pump": "KRM-262", "shotgun_semiauto": "205 Brecci", "launcher_standard": "XM-53", "smg_burst": "Pharo",
    "smg_capacity": "Weevil", "smg_fastfire": "Vesper", "smg_standard": "Kuda", "smg_versatile": "VMP",
    "sniper_fastbolt": "Locus", "sniper_fastsemi": "Drakon", "sniper_powerbolt": "SVG-100", "pistol_revolver38": "Marshal 16",
    "smg_sten": "Bootlegger", "raygun_mark3": "Ray Gun Mark 3", "ar_famas": "FFAR", "ar_garand": "MX Garand",
    "smg_mp40": "MP40", "smg_ppsh": "PPSh", "special_crossbow_dw": "NX ShadowClaw", "ar_peacekeeper": "Peacekeeper MK2",
    "pistol_energy": "Rift E9", "shotgun_energy": "Banshii", "smg_thompson": "M1927", "thundergun": "Thundergun",
    "launcher_multi": "L4 Siege", "t4_ppsh": "PPSh-41 drum", "knife": "Knife", "bowie_knife": "Bowie Knife",
    "smg_longrange": "Razorback",
}
PACK_NAMES = {
    "t5_ak47": "AK-47", "t5_commando": "Commando", "t5_cz75": "CZ75", "t5_cz75_rdw": "CZ75 Dual Wield", "t5_galil": "Galil",
    "t5_hk21": "HK21", "t5_mp5k": "MP5K", "t5_python": "Python", "t5_spas12": "SPAS-12", "t6_an94": "AN-94",
    "t6_blundergat": "Blundergat", "t6_dsr50": "DSR 50", "t6_executioner": "Executioner", "t6_fiveseven": "Five-seven",
    "t6_fiveseven_rdw": "Five-seven Dual Wield", "t6_ksg": "KSG", "t6_msmc": "MSMC", "t6_pdw57": "PDW-57", "t6_scarh": "SCAR-H",
    "t8_hades": "Hades", "t8_icr7": "ICR-7", "t8_kn57": "KN-57", "t8_maddox_rfb": "Maddox RFB", "t8_mog12": "MOG 12",
    "t8_paladin_hb50": "Paladin HB50", "t8_saug9mm": "Saug 9mm", "t8_spitfire": "Spitfire", "t8_strife": "Strife",
    "t8_titan": "Titan", "t9_amp63": "AMP63", "t9_diamatti": "Diamatti", "t9_gallo_sa12": "Gallo SA12", "t9_hauer77": "Hauer 77",
    "t9_krig6": "Krig 6", "t9_mac10": "MAC-10", "t9_magnum": "Magnum", "t9_mp5": "MP5", "t9_pelington703": "Pelington 703",
    "t9_stoner63": "Stoner 63", "t9_xm4": "XM4", "t9_pi_1911": "1911", "t9_pi_1911_classic": "1911 Classic",
    "t9_pi_1911_rdw": "1911 Dual Wield", "t9_pi_burst": "Burst Pistol", "t9_pi_burst_rdw": "Burst Pistol Dual Wield",
}
# GSC effects per bo3 id / our key: "kind.a.b.c.d" joined with "+" (all ints; seconds in tenths, shares in % of the
# zombie's max health; bosses / elites / HVTs take a small share). PaP (BO7 PaP I+) = x1.5 time / share, +30% radius.
#   slow.speed%.s      freeze.hits.s.chill_r.chill%   stun.s      chain.n.range.share%.stun_s     burn.s.share%
#   blast.r.share%     fling.kill_under%.stun_s       cloud.r.s.share%_tick.speed%   pop.r.share% (on a kill)
#   heal.hp (on a kill)   random   timefreeze.s.bonus%   vortex.r.s.share%   flare.delay.r.share%   flash.r.s
#   saber.element(1 freeze 2 burn 3 chain 4 throw).share%  (melee hits only)
FX = {
    "thundergun": ("fling.60.15", "partial: kills weak zombies with a rag-doll, staggers the rest; no real push (no proven AI push call)"),
    "tesla_gun": ("chain.4.260.50.20", "done: chain lightning 4 jumps (6 PaP) + stun"),
    "raygun_mark3": ("blast.120.25", "done: splash around the hit (the Mark 3 gravity alt fire is not possible)"),
    "sw_z6_ice": ("freeze.4.30.0.45+slow.45.20", "done: every hit slows, 4 hits freeze 3 s (BO3 numbers); no overheat (BO7 uses ammo)"),
    "pistol_energy": ("blast.60.8", "done: small energy splash"),
    "shotgun_energy": ("stun.5", "done: short stun"),
    "food_corncob": ("pop.120.30", "done: a kill pops corn and hurts the zombies next to it"),
    "food_pie": ("stun.15", "done: pie in the face, the zombie stops 1.5 s"),
    "food_drumstick": ("heal.10", "done: a kill gives back 10 health"),
    "food_cranberry": ("slow.50.30", "done: sticky sauce, 3 s walk"),
    "food_churner": ("cloud.120.40.3.40", "partial: a butter puddle slows and melts zombies; no slip/slide animation, no chain spread"),
}
GAUNTLET = ["sw_se14", "sw_dc17", "sw_rg4d", "sw_dl44", "sw_bowcaster", "sw_e5", "sw_e11", "sw_dc15a", "sw_a280",
            "sw_e11s", "sw_a280s", "sw_dc15x", "sw_e5s", "sw_cycler", "sw_z6", "t6_blundergat", "tesla_gun", "ray_gun",
            "raygun_mark3"]
FOOD_NOTE = "Thanksgiving food gun: no BO7 food weapon; plain stand-in"
SKIP_CLASSES = {"grenade"}

# ---- wonder weapons of the other maps (BO3 base weapon -> stems), effects per row
WW_STEMS = {
    "thundergun": ["sat_lm_ztronjetgun_mp", "sat_ww_mantis_zm", "sat_ww_raygunmark2_mp"],
    "tesla_gun": ["sat_ar_ztrondg2_mp", "sat_ww_raygun_mp"],
    "ray_gun": ["sat_ww_raygun_mp"],
    "raygun_mark3": ["sat_ww_raygunmark2_mp"],
    "t6_blundergat": ["sat_ww_mantis_zm", "sat_sh_akita"],
}
HARVEST_FX = {  # map3 row id -> fx
    "force_repulsor": ("fling.60.15+slow.45.25", "partial: hot gravy slows 2.5 s; the blast kills weak zombies (rag-doll), no push"),
    "sith_lightning_cannon": ("chain.4.260.45.15+slow.50.20", "done: cranberry sauce chains and slows"),
    "prototype_blaster": ("stun.15", "done: pie splat stops the zombie 1.5 s"),
    "kyber_disruptor": ("blast.120.25", "done: splash (no double-points wish)"),
    "mandalorian_scattergun": ("pop.120.30", "done: kills pop like corn"),
}
YULE_FX = {
    "north_star": ("freeze.3.30.90.45", "done: 3 hits freeze 3 s (2 PaP) and chill the zombies around; shatter not separate"),
    "sith_lightning_cannon": ("chain.4.260.50.20", "done: fairy-light chain"),
    "prototype_blaster": ("stun.15", "done: boiled-sweet pop stuns"),
    "kyber_disruptor": ("freeze.1.25.120.40", "done: a flurry freezes the zombie hit and chills the area"),
    "mandalorian_scattergun": ("fling.40.20", "partial: the jaw kills weak zombies, staggers the rest; no knock-back push"),
}
YULE_STEMS = {"north_star": ["sat_ww_ruby_zm", "sat_ww_raygunmark2_mp"]}
# the 19 stock-map wonder weapons of the menu mod: map -> (stems, fx, status note)
STOCK_WW = {
    "asylum": (["sat_ar_ztrondg2_mp", "sat_ww_raygun_mp"], "chain.4.260.40.20", "done: chained stun (STRAPPED DOWN alt fire not possible yet)"),
    "castle": (["sat_ar_ztrondg2_mp", "sat_ww_raygunmark2_mp"], "chain.4.260.50.30", "done: arcing lightning + stun (storm call alt not possible yet)"),
    "coast": (["sat_ww_raygunmark2_mp"], "freeze.1.25.120.40", "done: freezes solid and chills the area (FROST NOVA alt not possible yet)"),
    "cosmo": (["sat_ww_raygun_mp"], "vortex.180.30.40", "partial: holds zombies near the hit then crushes them; no pull into orbit, no fling"),
    "die": (["sat_ww_raygunmark2_mp"], "fling.50.20", "partial: weak zombies die in a rag-doll, the rest stagger; no launch into the sky"),
    "generic": (["sat_ww_raygun_mp"], "random", "done: a random card each hit (freeze, fling, burn, chain, stun); ALL IN alt not possible yet"),
    "genesis": (["sat_ww_raygunmark2_mp"], "vortex.200.30.50", "partial: black hole holds and crushes; no drag"),
    "giant": (["sat_ww_raygun_mp"], "timefreeze.30.50", "partial: frozen in time, then a fixed bonus hit (stored damage not tracked); Phase Blink alt not possible"),
    "island": (["sat_ww_raygun_mp"], "cloud.140.40.6.60", "done: venom cloud (burst-all alt not possible yet)"),
    "kino": (["sat_ww_raygun_mp"], "burn.30.25+slow.50.30", "done: film burn slows and burns (SPOTLIGHT alt not possible yet)"),
    "moon": (["sat_ww_raygunmark2_mp"], "stun.15+flare.15.120.40", "partial: holds then slams; no float into the air, no MOON LEAP"),
    "prison": (["sat_ww_mantis_zm", "sat_sh_akita"], "fling.40.15", "partial: grapeshot kills weak zombies, staggers the rest; no push-back cone"),
    "proto": (["sat_ww_raygun_mp"], "flash.180.25", "done: blinding flash holds every zombie near the hit"),
    "stalin": (["sat_ww_raygunmark2_mp"], "blast.160.30+stun.10", "partial: flak blast + stagger; no knock-flying"),
    "sumpf": (["sat_ww_raygun_mp"], "chain.3.400.20.0+burn.25.20", "done: burning firefly hops (FIREFLY NEST alt not possible yet)"),
    "temple": (["sat_ww_raygun_mp"], "flash.150.20+burn.25.20", "done: blinds and sears (SUN BEAM alt not possible yet)"),
    "tomb": (["sat_ww_raygun_mp"], "burn.40.35+cloud.120.30.4.70", "done: fire + burning ground (FLAME WALL alt not possible yet)"),
    "town": (["sat_ww_raygun_mp"], "flare.20.160.50", "partial: the flare blows after 2 s; no lure"),
    "zod": (["sat_ww_raygunmark2_mp"], "vortex.180.30.60", "partial: the shadow holds and collects the fare; no drag"),
}
SABERS = {  # id -> (stems, element, colour)
    "frost": (["sat_me_nashira_mp", "sat_me_knife_mp", "sat_me_knife"], 1, "blue"),
    "ember": (["sat_me_nashira_mp", "sat_me_knife_mp", "sat_me_knife"], 2, "red"),
    "storm": (["sat_me_wasat_mp", "sat_me_nashira_mp", "sat_me_knife_mp", "sat_me_knife"], 3, "purple"),
    "gale": (["sat_me_elnath_mp", "sat_me_nashira_mp", "sat_me_knife_mp", "sat_me_knife"], 4, "green"),
}
# BO7 guns that our BO3 menu mod ported INTO BO3: they are BO7 natives (1:1)
BO7_IN_BO3 = [
    ("bo7_akita", "AKITA", "sat_sh_akita"), ("bo7_akita_dw", "DUAL AKITAS", "sat_sh_akita"),
    ("bo7_raygunmark2", "RAY GUN MARK II (BO7)", "sat_ww_raygunmark2_mp"), ("bo7_hornet", "HORNET (BO7)", "sat_ww_hornet_zm"),
    ("bo7_scarab", "SCARAB WW", "sat_ww_scarab_zm"), ("bo7_ruby", "RUBY WW", "sat_ww_ruby_zm"),
    ("bo7_raygun", "RAY GUN (BO7)", "sat_ww_raygun_mp"), ("bo7_sundergat", "SUNDERGAT WW", "sat_ww_mantis_zm"),
    ("bo7_crossbow", "CROSSBOW (BO7)", "sat_sl_crossbow"), ("bo7_stoat", "STOAT PPSH", "sat_sm_stoat"),
    ("bo7_kite", "KITE AR (BO7)", "sat_ar_kite"), ("bo7_komodo", "KOMODO SMG", "sat_sm_komodo"),
    ("bo7_orion", "ORION PISTOL", "sat_pi_orion"), ("bo7_shepherd", "SHEPHERD SH", "sat_sh_shepherd"),
    ("bo7_typhon", "TYPHON LMG", "sat_lm_typhon"), ("bo7_drake", "DRAKE SNIPER", "sat_sn_drake"),
]
# give rows of Settings > ARMORY (group -> dvar key, row name, description)
ROWS = [
    ("sw", "Give Star Wars Gun", "Our Star Wars blasters (Battlefront II 2005) and box names. The BO7 gun in [ ] carries our name by the ammo."),
    ("ww", "Give Wonder Weapon (ours)", "Force Repulsor, Sith Lightning Cannon, Ice Rotary Cannon ... and the 19 stock-map wonder weapons of our BO3 menu mod, with their effects (freeze, chain, burn ...)."),
    ("hol", "Give Holiday Gun", "Harvest of the Dead food guns and wonder weapons (no Star Wars), Yuletide wonder weapons, Hoth's Tauntaun Warmer."),
    ("cl1", "Give Classic Gun: Rifles / LMG / Snipers", "BO3 stock, DLC and gun-pack rifles, marksman rifles, LMGs, snipers and launchers."),
    ("cl2", "Give Classic Gun: SMG / Shotgun / Pistol", "BO3 stock, DLC and gun-pack SMGs, shotguns, pistols and specials."),
    ("saber", "Give Lightsaber", "Frost / Ember / Storm / Gale Saber (BO7 blade with our name). Melee hits freeze / burn / chain / throw; 40 kills awaken it."),
]
RARITY_WORDS = ["Common", "Uncommon", "Rare", "Epic", "Legendary", "Wonder"]


def nice(s):
    """FORCE REPULSOR MK II -> Force Repulsor MK II (keeps roman numerals, codes and apostrophes)."""
    out = []
    for w in s.split(" "):
        if re.fullmatch(r"(I|II|III|IV|V|X|MK|DC|SE|RG|DL|E|Z|[A-Z]+-?\d+\w*|[A-Z]\d*-\w+)", w):
            out.append(w)
        else:
            out.append("-".join(x[:1].upper() + x[1:].lower() for x in w.split("-")))
    return " ".join(out)


def load_json(*parts):
    with open(os.path.join(BO3, *parts), encoding="utf8") as fh:
        return json.load(fh)


def sw_names():
    src = open(os.path.join(BO3, "tools", "sw_weapons.py"), encoding="utf8").read()
    out = {"sw_" + a: nice(b) for a, b in re.findall(r'\(\s*"(\w+)",\s*"([^"]+)",\s*"side_', src)}
    m = re.search(r'ICE = \("(\w+)", "([^"]+)"', src)
    if m:
        out["sw_" + m.group(1)] = nice(m.group(2))
    for k in ("e11", "e11s", "e5", "e5s", "dc15a", "dc15x", "a280", "z6"):
        if "sw_" + k in out:
            out["sw_" + k] = re.sub(r"^\w+-\w+", lambda mm: mm.group(0).upper(), out["sw_" + k])
    return out


def food_names():
    p = os.path.join(BO3, "tools", "food_weapons.py")
    if not os.path.exists(p):
        return {}
    return {"food_" + a: nice(b) for a, b in re.findall(r'\("(\w+)", "([A-Z ]+)", "\w+", \d+', open(p, encoding="utf8").read())}


def stock_ww():
    """the 19 stock-map wonder weapons of the menu mod: map -> (name, hint)"""
    out = {}
    d = os.path.join(MENU, "scripts", "zm")
    for f in sorted(os.listdir(d)):
        m = re.fullmatch(r"outbreak_(\w+)_ee\.gsc", f)
        if not m:
            continue
        t = open(os.path.join(d, f), encoding="utf8", errors="replace").read()
        n = re.search(r'#define WW_NAME "([^"]+)"', t)
        if not n:
            continue
        h = re.search(r'IPrintLnBold\("\^3" \+ WW_NAME \+ "\^7: ([^"]+)"\)', t)
        out[m.group(1)] = (nice(n.group(1)), h.group(1) if h else "")
    return out


def pick(wid, cls):
    if wid in EXPLICIT:
        return EXPLICIT[wid]
    if wid.startswith("food_"):
        return (CLASS_DEFAULT.get(cls, "sat_ar_hawk"), 1, FOOD_NOTE)
    for pat, stem, need in FEEL_RULES:
        if re.search(pat, wid) and (need is None or need == cls):
            return (stem, 2, "pack gun, matched by type (%s)" % re.search(pat, wid).group(0))
    if cls in CLASS_DEFAULT:
        return (CLASS_DEFAULT[cls], 1, "class default for a %s" % cls)
    return None


def stems_of(s):
    lst = list(s) if isinstance(s, (list, tuple)) else [s]
    out = []
    for x in lst:
        for y in [x] + FALLBACK.get(x, []):
            if y not in out:
                out.append(y)
    return out


def cl_row(cls, bo7cls):
    if bo7cls in ("ar", "dm", "lm", "sn", "la") or cls in ("rifle", "lmg", "sniper"):
        return "cl1"
    return "cl2"


def rarity_of(e):
    g, c = e["group"], e["bo7_class"]
    if g in ("ww", "saber") or (g == "hol" and e["bo3_class"] == "special"):
        return 5
    if g == "sw":
        return 3 if c in ("sn", "lm", "dm") else 2
    if g == "hol":
        return 3 if e["bo3_id"] == "food_churner" else 2
    if (e.get("wall_cost") or 0) >= 5000 or c in ("lm", "sn", "la", "sl"):
        return 2
    if c == "pi":
        return 0
    return 1


def main():
    if any(arg in ("-h", "--help") for arg in sys.argv[1:]):
        print(__doc__)
        return 0
    # 11-29 WEAPON MAKER: once the owner edited guns in tools\weapon_maker.pyw, data/weapons_map.json is the source of
    # truth; a fresh import from the BO3 files would throw those edits away, so it needs --from-bo3 on purpose.
    wlog = os.path.join(HERE, "data", "weapon_maker_log.json")
    if os.path.isfile(wlog) and "--from-bo3" not in sys.argv:
        sys.exit("refused: data/weapons_map.json has Weapon Maker edits (see data/weapon_maker_log.json). Use the Weapon Maker "
                 "(Save & Build), or --stage-only [--install], or --from-bo3 to re-import from BO3 and LOSE those edits.")
    rows = list(csv.reader(open(os.path.join(BO3, "gamedata", "weapons", "zm", "zm_battlefront_outbreak_weapons.csv"), encoding="utf8")))
    ix = {h: i for i, h in enumerate(rows[0])}
    sw = sw_names()
    food = food_names()
    box = {r.get("bo3_stand_in"): r for r in load_json("sheets", "box_weapons.json") if r.get("kind") == "box_weapon"}
    walls = {}
    for sheet in ("sheets", "map2/sheets", "map3/sheets", "map4/sheets", "map5/sheets"):
        for r in load_json(*sheet.split("/"), "wall_weapons.json"):
            if r.get("kind") == "wall_weapon":
                w = walls.setdefault(r["weapon"], {"name": r.get("shown_name"), "rooms": [], "cost": r.get("cost")})
                w["rooms"].append("%s:%s" % (sheet.split("/")[0].replace("sheets", "map1"), r.get("room")))
    wonders = {r["weapon"]: r for r in load_json("sheets", "wonder_weapons.json") if r.get("kind") == "wonder"}
    oldp = os.path.join(HERE, "data", "weapons_map.json")
    out, skipped = [], []

    def add(e):
        e.setdefault("fx", "-")
        e.setdefault("fx_note", "")
        e.setdefault("status", "mapped")
        st = e["bo7_stems"]
        b7 = BO7.get(st[0], (st[0], "?", "", False)) if st else ("", "", "", False)
        e.setdefault("bo7_name", b7[0])
        e.setdefault("bo7_class", b7[1])
        e["bo7_stem"] = st[0] if st else ""
        e["proven_give"] = bool(st) and any(BO7.get(s, ("", "", "", False))[3] for s in st)
        # v1 (11-29 03:38) mapped exactly the weapons-CSV guns
        e["v1"] = e.get("source") == "weapons CSV"
        e.setdefault("rarity", rarity_of(e))
        out.append(e)

    # 1) the weapons CSV (v1's 111 + their effects)
    for r in rows[1:]:
        if not r or r[0].startswith("#") or r[0] == "weapon_name":
            continue
        wid, cls = r[0].strip(), (r[ix["class"]] if len(r) > ix["class"] else "").strip()
        in_box = len(r) > ix["in_box"] and r[ix["in_box"]].strip().upper() == "TRUE"
        cost = int(r[ix["cost"]]) if len(r) > ix["cost"] and r[ix["cost"]].strip().isdigit() else 0
        if cls in SKIP_CLASSES or wid in EQUIP:
            continue
        m = pick(wid, cls)
        if not m:
            skipped.append({"bo3_id": wid, "why": "no BO7 match for class %r" % cls})
            continue
        stem, conf, why = m
        ww = wonders.get(wid)
        name = (ww and nice(ww["name"])) or sw.get(wid) or food.get(wid) or PACK_NAMES.get(wid) \
            or STOCK_NAMES.get(wid) or (walls.get(wid) or {}).get("name") or wid
        pap = nice(ww["name_upgraded"]) if ww and ww.get("name_upgraded") else name + " (Upgraded)"
        stems = stems_of(stem)
        b7 = BO7.get(stems[0])
        if wid.startswith("sw_"):
            group = "ww" if ww else "sw"
        elif ww:
            group = "ww"
        elif wid.startswith("food_"):
            group = "hol"
        elif wid in ("knife", "bowie_knife"):
            group = "cl2"
        else:
            group = cl_row(cls, b7[1] if b7 else "")
        where = []
        if in_box or wid in box:
            where.append("box")
        if wid in walls:
            where.append("wall (%s)" % ", ".join(sorted(set(walls[wid]["rooms"]))))
        if wid in GAUNTLET:
            where.append("gauntlet #%d" % (GAUNTLET.index(wid) + 1))
        if ww:
            where.append("wonder weapon")
        fx, fxn = FX.get(wid, ("-", ""))
        # box weights: Star Wars theme / Harvest theme
        if group == "sw":
            bsw = 4 if wid in ("sw_z6", "sw_e11s", "sw_dc15x", "sw_a280s", "sw_e5s", "sw_cycler") else 6
            bhv = 0
        elif group == "ww":
            bsw, bhv = (0 if wid == "sw_z6_ice" else 1), 0
        elif group == "hol":
            bsw, bhv = 0, (2 if wid == "food_churner" else 6)
        elif wid in ("knife", "bowie_knife"):
            bsw = bhv = 0
        else:
            bsw = bhv = (4 if wid in PACK_NAMES else 5) if (in_box or wid in walls) else 0
        bl = "blaster, overheats in BO3 (BO7 uses normal ammo)" if wid.startswith("sw_") else ""
        add({"key": wid, "bo3_id": wid, "bo3_class": cls, "group": group, "map": "harvest" if wid.startswith("food_") else "all", "our_name": name, "pap_name": pap,
             "bo7_stems": stems, "feel": "%s; BO7 feel: %s%s" % (why, (b7 or ("", "", "?"))[2], ("; " + bl) if bl else ""),
             "confidence": conf, "where": where, "box_sw": bsw, "box_hv": bhv,
             "wall_cost": (walls.get(wid) or {}).get("cost") or cost, "fx": fx, "fx_note": fxn, "source": "weapons CSV"})

    # 1b) menu mod DLC guns that are not in the weapons CSV: the Razorback (docs/dlc_guns.md, outbreak_any_dlcguns.gsc)
    add({"key": "smg_longrange", "bo3_id": "smg_longrange", "bo3_class": "smg", "group": "cl2", "map": "stock maps (menu mod)",
         "our_name": "Razorback", "pap_name": "Razorback (Upgraded)", "bo7_stems": stems_of(EXPLICIT["smg_longrange"][0]),
         "confidence": 2, "feel": EXPLICIT["smg_longrange"][2] + "; BO7 feel: balanced SMG", "where": ["box (menu mod DLC GUNS switch)"],
         "box_sw": 3, "box_hv": 3, "wall_cost": 1500, "source": "companion_mod outbreak_any_dlcguns.gsc"})

    # 2) the Star Wars box names (own guns: their BO3 stand-in keeps its stock name)
    for bid, r in [(k, v) for k, v in box.items()]:
        if not r.get("id", "").startswith("box_"):
            continue
        st = EXPLICIT.get(bid, ("sat_ar_kite", 1, ""))[0]
        add({"key": r["id"], "bo3_id": bid, "bo3_class": "box", "group": "sw", "map": "all",
             "our_name": r["display_name"] + (" (heavy bolt)" if r["id"] == "box_bowcaster" else ""),
             "pap_name": r["display_name"] + " (Upgraded)", "bo7_stems": stems_of(st), "confidence": 2,
             "feel": "Star Wars box name over the stock %s (%s)" % (bid, r.get("role")), "where": ["box"],
             "box_sw": int(r.get("box_weight") or 5), "box_hv": 0, "wall_cost": 0, "source": "sheets/box_weapons.json"})

    # 3) Harvest of the Dead / Yuletide wonder weapons, Hoth, Grudge Winch
    for sheet, tag, fxmap, label in (("map3", "hv", HARVEST_FX, "Harvest of the Dead"), ("map4", "yu", YULE_FX, "Yuletide of the Dead")):
        for r in load_json(sheet, "sheets", "wonder_weapons.json"):
            if r.get("kind") != "wonder" or r.get("enabled") is False:
                continue
            fx, fxn = fxmap.get(r["id"], ("-", ""))
            stems = YULE_STEMS.get(r["id"]) if tag == "yu" else None
            add({"key": "%s_%s" % (tag, r["id"]), "bo3_id": r["weapon"], "bo3_class": "special", "group": "hol",
                 "map": "harvest" if tag == "hv" else "yule", "our_name": nice(r["name"]),
                 "pap_name": nice(r.get("name_upgraded") or r["name"] + " (Upgraded)"),
                 "bo7_stems": stems or WW_STEMS[r["weapon"]], "confidence": 2,
                 "feel": "%s wonder weapon over the stock %s; %s" % (label, r["weapon"], r.get("effect", r.get("announce", ""))),
                 "where": ["wonder weapon", label], "box_sw": 0, "box_hv": 1 if tag == "hv" else 0,
                 "wall_cost": 0, "fx": fx, "fx_note": fxn, "source": sheet + "/sheets/wonder_weapons.json"})
    g5 = [r for r in load_json("map5", "sheets", "gravy_build.json") if r.get("kind") == "settings"]
    if g5:
        add({"key": "hoth_" + g5[0]["weapon"], "bo3_id": g5[0]["weapon"], "bo3_class": "special", "group": "hol", "map": "hoth",
             "our_name": nice(g5[0]["name"]), "pap_name": nice(g5[0]["name"]) + " MK II",
             "bo7_stems": ["sat_ww_firefly_zm", "sat_sh_akita"], "confidence": 1,
             "feel": "Hoth buildable flamethrower (zeroy m2_flamethrower) -> Necrofluid Gauntlet spray where it loads, else the auto shotgun; fire in GSC",
             "where": ["buildable (Hoth)"], "box_sw": 0, "box_hv": 0, "wall_cost": 0,
             "fx": "burn.40.30", "fx_note": "done: sets zombies alight 4 s (no flame stream visual)", "source": "map5/sheets/gravy_build.json"})
    add({"key": "grudge_winch", "bo3_id": "ww_grudge_winch", "bo3_class": "special", "group": "ww", "map": "stock maps (menu mod)",
         "our_name": "Grudge Winch", "pap_name": "Widow's Tether", "bo7_stems": ["sat_sl_crossbow"], "confidence": 1,
         "feel": "menu mod's own winch WW (impale + yank, reel to walls) -> NX Ravager bolt; BO7's own Grapple Hook tactical does the reel",
         "where": ["box (menu mod switch)"], "box_sw": 0, "box_hv": 0, "wall_cost": 0,
         "fx": "stun.20", "fx_note": "partial: the bolt staggers; yank / reel-in not possible (no proven AI or player pull)",
         "source": "companion_mod outbreak_any_winch.gsc"})

    # 4) the 19 stock-map wonder weapons (menu mod)
    for mp, (nm, hint) in stock_ww().items():
        stems, fx, note = STOCK_WW.get(mp, (["sat_ww_raygun_mp"], "-", "no effect row"))
        add({"key": "smww_" + mp, "bo3_id": "outbreak_%s_ee:WW" % mp, "bo3_class": "special", "group": "ww",
             "map": "stock:" + mp, "our_name": nm, "pap_name": nm + " (Upgraded)", "bo7_stems": stems, "confidence": 2,
             "feel": "menu mod stock-map WW on a Ray Gun / Mark II / DG-2 base: " + hint, "where": ["EE build (menu mod)"],
             "box_sw": 0, "box_hv": 0, "wall_cost": 0, "fx": fx, "fx_note": note,
             "source": "companion_mod outbreak_%s_ee.gsc" % mp})

    # 5) the held lightsabers
    for r in load_json("sheets", "sabers.json"):
        if r.get("kind") != "saber":
            continue
        stems, el, col = SABERS[r["id"]]
        add({"key": "saber_" + r["id"], "bo3_id": "zm_outbreak_saber_held_" + r["id"], "bo3_class": "melee", "group": "saber",
             "map": "Map 1 / Mustafar", "our_name": r["name"], "pap_name": "Awakened " + r["name"], "bo7_stems": stems,
             "confidence": 1, "feel": "held lightsaber (%s blade, %s) -> a BO7 blade with our name" % (col, r["element"]),
             "where": ["buildable (parts + forge)", "shrine upgrade: Awakened"], "box_sw": 0, "box_hv": 0, "wall_cost": 0,
             "fx": "saber.%d.50" % el,
             "fx_note": "done: melee hits deal +50%% max health and %s; 40 kills = Awakened (stronger). Not tested: whether BO7 keeps a melee weapon in a gun slot" % {1: "freeze 4 s", 2: "burn 4 s", 3: "chain to 3 (8 Awakened)", 4: "throw weak zombies (rag-doll)"}[el],
             "source": "sheets/sabers.json + docs/held_saber.md"})

    # 6) BO7 guns inside our BO3 menu mod: natives
    for k, nm, st in BO7_IN_BO3:
        add({"key": k, "bo3_id": k, "bo3_class": "bo7", "group": "bo7", "map": "all (menu mod)", "our_name": nice(nm),
             "pap_name": nice(nm) + " (Upgraded)", "bo7_stems": [st], "confidence": 3, "status": "native",
             "feel": "a BO7 gun ported into BO3 (tools/bo7_gun.py / outbreak_weapon_menu.lua): BO7 has it itself",
             "where": ["menu mod BO7 box / start weapon"], "box_sw": 0, "box_hv": 0, "wall_cost": 0,
             "fx": "-", "fx_note": "native: BO7's own gun and effects", "source": "companion_mod outbreak_weapon_menu.lua"})

    # 7) equipment
    for k, (nm, st, status, why) in EQUIP.items():
        add({"key": "eq_" + k, "bo3_id": k, "bo3_class": "equipment", "group": "equip", "map": "all", "our_name": nm,
             "pap_name": "", "bo7_stems": [st] if st else [], "confidence": 2 if st else 0, "status": status, "feel": why,
             "where": ["equipment"], "box_sw": 0, "box_hv": 0, "wall_cost": 0, "fx": "-",
             "fx_note": "BO7 gives its own equipment (crafting / loadout); no give row" if st else "not possible",
             "source": "weapons CSV / scripts", "rarity": 0})

    # 8) parked gun packs (not in the BO3 build)
    parked = []
    for r in load_json("sheets", "gun_packs.json"):
        if r.get("kind") == "pack" and str(r.get("enabled")).lower() == "false":
            parked += [{"bo3_id": g, "pack": r["id"]} for g in str(r.get("guns", "")).split(",") if g]

    keys = [e["key"] for e in out]
    assert len(keys) == len(set(keys)), "duplicate keys"
    gun_rows = [e for e in out if e["status"] == "mapped" and e["group"] in [k for k, _, _ in ROWS]]
    for i, e in enumerate(gun_rows):
        e["gsc_index"] = i
    # default name of a held BO7 gun nobody of ours gave (bw_sw_weapons 1), per theme
    pref_sw = {"sw": 0, "ww": 1, "cl1": 2, "cl2": 2, "hol": 9, "saber": 9}
    pref_hv = {"hol": 0, "cl1": 1, "cl2": 1, "sw": 9, "ww": 9, "saber": 9}
    dsw, dhv = {}, {}
    for e in sorted(gun_rows, key=lambda e: (pref_sw[e["group"]], -e["box_sw"], -e["confidence"])):
        if pref_sw[e["group"]] < 9:
            dsw.setdefault(short(e["bo7_stem"]), e["key"])
    for e in sorted(gun_rows, key=lambda e: (pref_hv[e["group"]], -e["box_hv"], -e["confidence"])):
        if pref_hv[e["group"]] < 9 and (e["group"] != "hol" or e["map"] in ("all", "harvest")):
            dhv.setdefault(short(e["bo7_stem"]), e["key"])
    counts = {
        "bo3_total": len(out) + len(skipped),
        "v1_already_mapped": len([e for e in out if e["v1"]]),
        "newly_mapped": len([e for e in out if not e["v1"] and e["status"] == "mapped"]),
        "bo7_native": len([e for e in out if e["status"] == "native"]),
        "not_possible": len([e for e in out if e["status"] == "not_possible"]) + len(skipped),
        "partial_effects": len([e for e in out if e["fx_note"].startswith("partial")]),
        "parked_pack_guns_not_in_bo3_build": len(parked),
        "give_rows": {k: len([e for e in gun_rows if e["group"] == k]) for k, _, _ in ROWS},
        "box_sw": len([e for e in gun_rows if e["box_sw"] > 0]), "box_hv": len([e for e in gun_rows if e["box_hv"] > 0]),
    }
    data = {"version": 2, "source": BO3, "count": len(out), "counts": counts, "guns": out, "skipped": skipped,
            "parked": parked, "default_sw": dsw, "default_hv": dhv, "gauntlet": GAUNTLET,
            "rows": [{"key": k, "name": n, "desc": d} for k, n, d in ROWS],
            "model_wishlist": MODEL_WISHLIST,
            "note": "Kronos cannot load new models: each gun is an existing BO7 gun with our name. confidence 3 = clear twin, 1 = guess"}
    os.makedirs(os.path.join(HERE, "data"), exist_ok=True)
    json.dump(data, open(oldp, "w", encoding="utf8"), indent=1, ensure_ascii=False)
    write_review(data)
    stage(data)
    print(json.dumps(counts))


def short(stem):
    t = stem.split("_")
    return "_".join(t[:3]) if len(t) >= 3 else stem


MODEL_WISHLIST = [
    {"order": 1, "what": "4 held lightsaber hilts + glowing blades", "files": "model_export/zm_outbreak/vm_outbreak_saber_{frost,ember,storm,gale}.xmodel_export (+ zm_outbreak_saber_*.xmodel_export stands)", "why": "a Katana is the furthest look from a lightsaber; the blade glow is the signature"},
    {"order": 2, "what": "E-11, DC-15A, A280, E-5 blaster rifles", "files": "model_export/zm_outbreak/vm_sw_{e11,dc15a,a280,e5}.xmodel_export", "why": "the four faction rifles: box, gauntlet rungs 6-9, most-held guns"},
    {"order": 3, "what": "DL-44, SE-14, DC-17, RG-4D pistols", "files": "vm_sw_{dl44,se14,dc17,rg4d}.xmodel_export", "why": "gauntlet rungs 1-4, start of every ladder"},
    {"order": 4, "what": "Z-6 rotary blaster (also the Ice Rotary Cannon body)", "files": "vm_sw_z6.xmodel_export", "why": "one model covers two guns (Z-6 + the Mustafar buildable WW)"},
    {"order": 5, "what": "Bowcaster", "files": "vm_sw_bowcaster.xmodel_export", "why": "Chewbacca's iconic gun, rung 5 + Twin Bowcasters"},
    {"order": 6, "what": "snipers E-11S, DC-15X, A280S, E-5S, Tusken Cycler", "files": "vm_sw_{e11s,dc15x,a280s,e5s,cycler}.xmodel_export", "why": "rungs 10-14"},
    {"order": 7, "what": "food guns (Corn Cob Cannon, Pie Launcher, Drumstick, Cranberry Repeater, Butter Churner)", "files": "vm_food_*.xmodel_export", "why": "Harvest must not show Star Wars; these are its own look"},
    {"order": 8, "what": "Outbreak Breaker (our original WW model) and the Grudge Winch", "files": "tools/make_outbreak_breaker.py output, companion mod winch model", "why": "our own designs, no licence question"},
    {"order": 9, "what": "Sith boss sabers (single + Maul staff)", "files": "zm_outbreak_sith_saber*.xmodel_export", "why": "boss gear, needs the boss port first"},
]


def write_review(data):
    with open(os.path.join(HERE, "data", "weapons_review.md"), "w", encoding="utf8") as fh:
        c = data["counts"]
        fh.write("# BO3 weapons -> BO7 v2 (lowest confidence first)\n\nGenerated by tools/bo3_weapons_to_bo7.py. %s\n\n" % json.dumps(c))
        fh.write("Columns: [confidence] name (key, BO3 id) group -> BO7 stems in order | PaP | rarity | box SW/HV | wall | where | effect | feel\n\n")
        for e in sorted(data["guns"], key=lambda e: (e["status"] != "mapped", e["confidence"], e["group"], e["key"])):
            fh.write("- [%d] **%s** (`%s`, %s) %s -> %s `%s` | PaP: %s | %s | box %d/%d | wall %s | %s | fx `%s` %s | %s%s\n" % (
                e["confidence"], e["our_name"], e["key"], e["bo3_id"], e["group"], e["bo7_name"], " / ".join(e["bo7_stems"]) or "-",
                e["pap_name"] or "-", RARITY_WORDS[e["rarity"]], e["box_sw"], e["box_hv"], e["wall_cost"] or "-",
                ", ".join(e["where"]) or "-", e["fx"], e["fx_note"], e["feel"], "" if e["status"] == "mapped" else "  **%s**" % e["status"].upper()))
        fh.write("\n## Skipped\n\n" + "".join("- `%s`: %s\n" % (s["bo3_id"], s["why"]) for s in data["skipped"]))
        fh.write("\n## Parked gun packs (off in the BO3 build, not ported)\n\n%d guns: %s\n" % (len(data["parked"]), ", ".join(p["bo3_id"] for p in data["parked"])))
        fh.write("\n## Real Star Wars models: wish-list for when Kronos can load models\n\n")
        for m in data["model_wishlist"]:
            fh.write("%d. %s (%s): %s\n" % (m["order"], m["what"], m["files"], m["why"]))


def q(s):
    return '"' + str(s).replace("\\", "").replace('"', "'") + '"'


def gsc_field(s):
    return str(s).replace("|", "/").replace('"', "'").replace("\\", "")


BOX_WW_JSON = os.path.join(HERE, "data", "box_wonder_weapons.json")


def box_ww_data():
    try:
        with open(BOX_WW_JSON, encoding="utf8") as stream:
            return json.load(stream)
    except (OSError, ValueError):
        return {"weapons": {}, "maps": []}


def merge_box_ww(data):
    """12-01: the BO6 wonder weapons of data/box_wonder_weapons.json as our guns (group ww: ARMORY 'ww' row, box roll,
    EE reward). Stems = the BO6 names to try first, then the verified BO7 fallback. Idempotent (updates by key, a new
    key gets the next gsc_index so existing ARMORY numbers never move). Returns the number of new guns."""
    bw = box_ww_data()
    by_key = {e["key"]: e for e in data["guns"]}
    nxt = max([e.get("gsc_index", -1) for e in data["guns"]] + [-1]) + 1
    added = 0
    for k, w in bw.get("weapons", {}).items():
        stems = []
        for n in list(w.get("try", [])) + list(w.get("fallback", [])):
            n = re.sub(r"[^a-z0-9_]", "", str(n).lower())
            if n and n not in stems:
                stems.append(n)
        fb = (w.get("fallback") or ["sat_ww_raygunmark2"])[0]
        e = by_key.get(k)
        if e is None:
            e = {"key": k, "bo3_id": k, "bo3_class": "ww", "map": "all", "confidence": 1, "where": [], "wall_cost": 0,
                 "v1": False, "gsc_index": nxt}
            nxt += 1
            added += 1
            data["guns"].append(e)
        e.update({"group": "ww", "our_name": w.get("name", k), "pap_name": w.get("pap", w.get("name", k) + " (Upgraded)"),
                  "bo7_stems": stems, "feel": "BO6 wonder weapon shipped in BO7 (BO6 name tried first, unverified)",
                  "box_sw": 0, "box_hv": 0, "fx": w.get("fx") or "-",
                  "fx_note": "native BO6 behaviour when the BO6 name resolves; else the fallback %s" % fb,
                  "source": "data/box_wonder_weapons.json", "status": "mapped", "bo7_name": "BO6, else " + fb,
                  "bo7_class": "ww", "bo7_stem": fb, "proven_give": False, "rarity": int(w.get("rarity", 5))})
    return added


def mapww_rows():
    """GSC rows "match|gun key,gun key|permille|box" for bw_wp_mapww_build (one row per match text, file order)"""
    bw = box_ww_data()
    out = []
    for r in bw.get("maps", []):
        keys = [k for k in r.get("ww", []) if k in bw.get("weapons", {})]
        if not keys:
            continue
        for m in r.get("match", []):
            m = re.sub(r"[^a-z0-9_]", "", str(m).lower())
            if m:
                out.append("%s|%s|%d|%d" % (m, ",".join(keys), int(r.get("chance_permille", 40)), int(r.get("box", 1))))
    return out


BOX_LISTS_JSON = os.path.join(HERE, "data", "box_lists.json")
# 12-01 BOX MAKER: tools/box_maker_core.py sets this to its unsaved lists while it stages (None = read BOX_LISTS_JSON)
BOX_LISTS_DATA = None


def boxlist_rows():
    """GSC rows of the per-map Mystery Box lists (bw_wp_boxl_build in the template); [] = no box_lists.json = box as before"""
    try:
        import box_maker_core
    except ImportError:
        return []
    lists = BOX_LISTS_DATA if BOX_LISTS_DATA is not None else box_maker_core.load_lists(BOX_LISTS_JSON, default_if_missing=False)
    if not lists:
        return []
    return box_maker_core.gsc_rows(lists)


# 12-01 GUN TOOL: tools/gun_tool_core.py sets this to {"gun_tool":.., "economy":.., "workbench":..} (unsaved) while it stages
GT_DATA = None


def gt_rows():
    """GSC rows of the Gun Tool (wall guns, PaP, rarity, armory), Economy Maker and Workbench Maker; [] = none saved"""
    try:
        import gun_tool_core
    except ImportError:
        return []
    return gun_tool_core.all_rows(GT_DATA)


CLASS_MAKER_BEGIN = "// ===== BEGIN CLASS MAKER (tools\\class_core.py) ====="
CLASS_MAKER_END = "// ===== END CLASS MAKER ====="


def _class_maker_block(text, label):
    """Return the single complete Class Maker block, or None when the file has none."""
    has_start = CLASS_MAKER_BEGIN in text
    has_end = CLASS_MAKER_END in text
    if not has_start and not has_end:
        return None
    if (not has_start or not has_end or text.count(CLASS_MAKER_BEGIN) != 1
            or text.count(CLASS_MAKER_END) != 1):
        raise ValueError("%s has malformed or duplicate Class Maker block markers; refusing to drop its data" % label)
    start = text.index(CLASS_MAKER_BEGIN)
    end = text.index(CLASS_MAKER_END, start) + len(CLASS_MAKER_END)
    return text[start:end]


def template_with_live_class_maker_block(template, live_gsc_path):
    """Carry the installed Class Maker block into weapon rebuilds so Gun Tool/Box Maker cannot erase it."""
    if not live_gsc_path or not os.path.isfile(live_gsc_path):
        return template
    with open(live_gsc_path, encoding="utf-8") as fh:
        live = fh.read()
    live_block = _class_maker_block(live, live_gsc_path)
    if live_block is None:
        return template
    old_block = _class_maker_block(template, "weapon generator template")
    if old_block is None:
        raise ValueError("weapon generator template has no Class Maker block; refusing to overwrite an installed block")
    start = template.index(CLASS_MAKER_BEGIN)
    end = template.index(CLASS_MAKER_END, start) + len(CLASS_MAKER_END)
    return template[:start] + live_block + template[end:]


def stage(data, live_gsc_path=None):
    merge_box_ww(data)
    guns = [e for e in data["guns"] if "gsc_index" in e]
    guns.sort(key=lambda e: e["gsc_index"])
    template = template_with_live_class_maker_block(
        GSC, live_gsc_path or os.path.join(MOD, "gsc_src", "zm_blackwing_weapons.gsc"))
    write_gsc(data, guns, gsc_template=template)
    write_lua(data, guns)


def chunk(lst, n):
    return [lst[i:i + n] for i in range(0, len(lst), n)]


def write_gsc(data, guns, gsc_template=None):
    defs = ["%s|%s|%s|%s|%s|%d|%d|%d|%s" % (e["key"], gsc_field(e["our_name"]), gsc_field(e["pap_name"]), ",".join(e["bo7_stems"]),
                                            e["group"], e["box_sw"], e["box_hv"], e["rarity"], e["fx"] or "-") for e in guns]
    fns, calls = [], []
    for n, part in enumerate(chunk(defs, 30), 1):
        fns.append("bw_wp_defs_%d()\n{\n%s\n}\n" % (n, "\n".join("    level.bw_wp_def[level.bw_wp_def.size] = %s;" % q(d) for d in part)))
        calls.append("    bw_wp_defs_%d();" % n)
    names = [(k, data["default_sw"][k], data["default_hv"].get(k)) for k in sorted(data["default_sw"])] + \
            [(k, None, v) for k, v in sorted(data["default_hv"].items()) if k not in data["default_sw"]]
    nfns, ncalls = [], []
    for n, part in enumerate(chunk(names, 40), 1):
        lines = []
        for stem, ksw, khv in part:
            if ksw:
                lines.append("    level.bw_sw_dfk[%s] = %s;" % (q(stem), q(ksw)))
            if khv:
                lines.append("    level.bw_hv_dfk[%s] = %s;" % (q(stem), q(khv)))
        nfns.append("bw_wp_names_%d()\n{\n%s\n}\n" % (n, "\n".join(lines)))
        ncalls.append("    bw_wp_names_%d();" % n)
    # wall names on our BO7 room layouts: bo3 id -> our classic gun
    bo3map = {}
    for e in guns:
        if e["group"] in ("cl1", "cl2", "hol") and e["key"] == e["bo3_id"]:
            bo3map.setdefault(e["bo3_id"], e["key"])
    wl = ["    level.bw_wp_bo3[%s] = %s;" % (q(k), q(v)) for k, v in sorted(bo3map.items())]
    wfns, wcalls = [], []
    for n, part in enumerate(chunk(wl, 40), 1):
        wfns.append("bw_wp_walls_%d()\n{\n%s\n}\n" % (n, "\n".join(part)))
        wcalls.append("    bw_wp_walls_%d();" % n)
    polls = "\n".join(
        '    level.bw_gp_v = getdvar(@"bw_wp_give_%s", "");\n'
        '    if (isdefined(level.bw_gp_v) && level.bw_gp_v != "" && level.bw_gp_v != "0")\n'
        '    {\n        setdvar("bw_wp_give_%s", "0");\n        bw_wp_give_all(int(level.bw_gp_v) - 1);\n    }' % (k, k)
        for k, _, _ in ROWS)
    clears = "\n".join('    setdvar("bw_wp_give_%s", "0");' % k for k, _, _ in ROWS)
    src = ((GSC if gsc_template is None else gsc_template).replace("@@DEFCALLS@@", "\n".join(calls)).replace("@@NAMECALLS@@", "\n".join(ncalls))
           .replace("@@WALLCALLS@@", "\n".join(wcalls)).replace("@@GG@@", " ".join(data["gauntlet"]))
           .replace("@@POLLS@@", polls).replace("@@CLEARS@@", clears).replace("@@USINGS@@", "\n".join("#using %s;" % u for u in USINGS))
           + "\n" + "\n".join(fns) + "\n" + "\n".join(nfns) + "\n" + "\n".join(wfns)
           + "\n// 12-01 BO6 wonder weapons per map (data/box_wonder_weapons.json): match|gun keys|chance per 1000|box\n"
           + "bw_wp_mapww_rows()\n{\n" + "\n".join("    level.bw_wp_mww[level.bw_wp_mww.size] = %s;" % q(r) for r in mapww_rows())
           + "\n}\n")
    # 12-01 BOX MAKER: per-map Mystery Box lists (data/box_lists.json), 40 rows per function
    bfns, bcalls = [], []
    for n, part in enumerate(chunk(boxlist_rows(), 40), 1):
        bfns.append("bw_wp_boxl_rows_%d()\n{\n%s\n}\n" % (n, "\n".join("    level.bw_wp_bxl[level.bw_wp_bxl.size] = %s;" % q(r) for r in part)))
        bcalls.append("    bw_wp_boxl_rows_%d();" % n)
    # 12-01 GUN TOOL / ECONOMY / WORKBENCH rows (data/gun_tool.json, economy.json, workbench.json), 40 per function
    gfns, gcalls = [], []
    for n, part in enumerate(chunk(gt_rows(), 40), 1):
        gfns.append("bw_gt_rows_%d()\n{\n%s\n}\n" % (n, "\n".join("    level.bw_gt_rows[level.bw_gt_rows.size] = %s;" % q(r) for r in part)))
        gcalls.append("    bw_gt_rows_%d();" % n)
    src += ("\n// 12-01 Gun Tool / Economy / Workbench rows (tools/gun_tool_core.py)\nbw_gt_rows()\n{\n" + "\n".join(gcalls) + "\n}\n"
            + ("\n" + "\n".join(gfns) if gfns else ""))
    src += ("\n// 12-01 Mystery Box lists (data/box_lists.json, tools/box_maker.pyw): L|list|match|scope|keep, E|list|gun|weight|ww,"
            " B|list|BO7 stem|weight|ww\nbw_wp_boxl_rows()\n{\n" + "\n".join(bcalls) + "\n}\n" + ("\n" + "\n".join(bfns) if bfns else ""))
    # 12-03 the CLASS MAKER block goes to the end, where class_core.inject puts it: both tools then write the same file
    ca, cb = src.find(CLASS_MAKER_BEGIN), src.find(CLASS_MAKER_END)
    if -1 < ca < cb:
        cb += len(CLASS_MAKER_END)
        src = (src[:ca].rstrip("\n") + "\n\n" + src[cb:].lstrip("\n")).rstrip("\n") + "\n" + src[ca:cb] + "\n"
    p = os.path.join(HERE, "staged", "weapons", "scripts")
    os.makedirs(p, exist_ok=True)
    with open(os.path.join(p, "zm_blackwing_weapons.gsc"), "w", encoding="utf8", newline="\n") as fh:
        fh.write(src)


def lua_s(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_lua(data, guns):
    items = ["{%s,%s,%d}" % (lua_s(e["group"]), lua_s("%s  [%s]" % (e["our_name"], e["bo7_name"])), e["gsc_index"] + 1) for e in guns]
    fns, calls = [], []
    for n, part in enumerate(chunk(items, 40), 1):
        fns.append("  local function items%d(t)\n%s\n  end" % (n, "\n".join("    t[#t + 1] = %s" % it for it in part)))
        calls.append("  items%d(ITEMS)" % n)
    rows = ",\n".join("    { key = %s, name = %s, desc = %s }" % (lua_s(k), lua_s(nm), lua_s(d)) for k, nm, d in ROWS)
    src = LUA.replace("@@ITEMFNS@@", "\n".join(fns)).replace("@@ITEMCALLS@@", "\n".join(calls)).replace("@@ROWS@@", rows) \
        .replace("@@COUNT@@", str(len(guns)))
    p = os.path.join(HERE, "staged", "weapons", "lua")
    os.makedirs(p, exist_ok=True)
    with open(os.path.join(p, "blackwing_weapons_post.lua"), "w", encoding="utf8", newline="\n") as fh:
        fh.write(src)


# the same #using set as the room maps (bo3_map_to_bo7.py USINGS, linked in game) + the status effects
USINGS = r"""scripts\common\utility
script_4c770a9a4ad7659c
script_77dca3b46e01eb1e
script_3f8889c16399185c
script_2301d27669c5a079
scripts\common\weapon
scripts\common\callbacks
scripts\common\values
scripts\common\ai\aitypes\shared\zombie\zombie_utils
scripts\common\status_effects\effect_slow
scripts\common\status_effects\effect_stun
scripts\common\status_effects\effect_burn
scripts\mp\zm\zm_utility
scripts\mp\currency
scripts\mp\pack_a_punch
scripts\mp\loot\common_item_weapon
scripts\mp\armor
scripts\mp\zm\systems\zm_armor""".split("\n")

def _read_template(filename):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    try:
        with open(path, encoding="utf8") as fh:
            return fh.read()
    except OSError:
        return ""


GSC = _read_template("bo3_weapons_to_bo7_template.gsc")
LUA = _read_template("bo3_weapons_to_bo7_template.lua")


def stage_only():
    if any(arg in ("-h", "--help") for arg in sys.argv[1:]):
        print(__doc__)
        return 0
    with open(os.path.join(HERE, "data", "weapons_map.json"), encoding="utf8") as stream:
        data = json.load(stream)
    n0 = len(data["guns"])
    stage(data)
    if len(data["guns"]) != n0 or "--save-map" in sys.argv:   # 12-01: keep the merged BO6 wonder weapons in the map
        data["count"] = len(data["guns"])
        try:   # counts / default names / gsc_index exactly as the Weapon Maker derives them
            import weapon_build
            weapon_build.recompute(data)
        except ImportError:
            pass
        with open(os.path.join(HERE, "data", "weapons_map.json"), "w", encoding="utf8") as stream:
            json.dump(data, stream, indent=1, ensure_ascii=False)
        write_review(data)
    print("staged from weapons_map.json: %d guns" % len([e for e in data["guns"] if "gsc_index" in e]))


def install():
    for sub, name in (("scripts", "zm_blackwing_weapons.gsc"), ("lua", "blackwing_weapons_post.lua")):
        dst = os.path.join(MOD, "gsc_src" if sub == "scripts" else sub, name)  # GSC 64 LIMIT: GSC source
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(HERE, "staged", "weapons", sub, name), dst)
        print("installed", dst)


def cli(argv=None):
    """Dispatch the legacy weapon exporter CLI; help always wins over every action flag."""
    args = list(sys.argv[1:] if argv is None else argv)
    if any(arg in ("-h", "--help") for arg in args):
        print(__doc__)
        return 0
    if not GSC or not LUA:
        print("template files tools/bo3_weapons_to_bo7_template.gsc / .lua missing", file=sys.stderr)
        return 2
    if "--stage-only" in args:
        stage_only()
    else:
        main()
    if "--install" in args:
        install()
    return 0


if __name__ == "__main__":
    sys.exit(cli())
