"""bo3_map_to_bo7.py - bring a BO3 zombies map into Black Ops 7 (Kronos) as runtime-spawned BO7 props, in layers.

Input : a map export made by tools/export_map_rooms.py (<map_export>\\<map>\\rooms\\<room>\\room.json).
Output: ONE self-contained GSC  mods\\blackwing_rooms\\scripts\\zm_blackwing_<map>.gsc  with dvars
          bw_<map>          layer 1 floor plan (floor tiles at the real room sizes + edge posts)
          bw_<map>_marks    gameplay markers (start, perks, wall-buys, box, PaP, power, doors) - look only
          bw_<map>_props    layer 2 look-alike props (each BO3 model -> closest BO7 model that loads there)
          bw_<map>_play     PLAYABLE layer: start teleport, zombies moved to our spawn spots in open zones,
                            buyable doors (BO3 costs), perk / wall-buy / box / PaP / power use points
          bw_<map>_anchor   "x y z" world spot for the BO3 start point (default: host position)
        + <proto>\\<map>_layout.png (top-down) + <proto>\\data\\<map>_layer2_plan.json.

Usage (see BO3_TO_BO7.md):
  python -I bo3_map_to_bo7.py --map mustafar
  python -I bo3_map_to_bo7.py --map blackwing --bo7map zm_sat_ruby --rooms auto --budget 350
  python -I bo3_map_to_bo7.py --map X:\\exports\\someones_map --name their_map --bo7map zm_sat_firefly
"""
import argparse, json, math, os, re, subprocess, sys, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
try:  # CCD-LINKER-LOCK-1213: one acts.exe at a time
    from bw_acts_lock import subprocess_run as _acts_run  # noqa: E402
except ImportError:  # tool copied without bw_acts_lock: old behaviour, said once
    _acts_run = subprocess.run
    print("WARNING: bo3_map_to_bo7.py: bw_acts_lock is missing; acts.exe runs WITHOUT the acts lock", file=sys.stderr)
from map_common import letters as _pn  # noqa: E402
from bo7_native.modular_room_adapter import (MapCoordinateTransform, resolve_map_source_anchor)  # noqa: E402
EXPORT_ROOT = bw_paths.map_export()
KRONOS = bw_paths.kronos_mods()
PROTO = bw_paths.workbench()
ACTS = bw_paths.acts() or ""
POOL_LUA = os.path.join(KRONOS, r"forge_tool\lua\zm_builder_models_post.lua")
PERKS_GSC = os.path.join(KRONOS, r"blackwing_menu\gsc_src\zm_blackwing_perks.gsc")   # read only (perk names; GSC 64 LIMIT: source)

# Built-in presets (anything can be overridden on the command line).
PRESETS = {
    # MUSTAFAR-ANCHOR-220b: the rows come from the export room.json (hangar floor_z 128), so the source anchor is that
    # frame's start point = the installed blackwing_rooms frame. Without it the shared resolver picks the saved Map Maker
    # anchor (data/maps/imp_mustafar.json, OBJ frame, -944,-3504,118) and every row moves by (-16,-16,+10).
    "mustafar": dict(folder="mustafar", bo7map="zm_sat_hornet", title="Mustafar",
                     rooms=["hangar", "pad_overlook", "hangar_ramp", "hangar_halls", "hall_ribbed_1", "control",
                            "control_middle", "control2_stairs", "control02", "walkway", "lava_stairs", "lava_hall"],
                     # 072: frame 036 (BO3 + 960,3520,-128) and the 2y/065 hand edits as data
                     anchor_bo3=(-960.0, -3520.0, 128.0), legacy_frame036=True,
                     # MUSTAFAR-REGEN-242c (Claude 2 243): door rows at the trigger bbox bottom (gate base on the floor)
                     door_base_z=True,
                     # MUSTAFAR-REGEN-242d (243 floor check): 3 doors whose trigger bottom is off the floor -> floor z (BO3)
                     door_floor_z={(-640, -1792): 46.0, (0, 1472): 46.0, (32, 2816): 14.0},
                     overrides="data/maps/mustafar_overrides_065.json",
                     # 072b: runbook 2y3 MUSTAFAR-PERK-ROTATION-074 (appended GSC, called when play turns on)
                     extra_gsc="data/maps/mustafar_perk_rotation_074.gsc", play_on_call="rot_setup",
                     # MULTIGATE-260 (Claude 7 258/259): hall_ribbed_1 only (256 opening); wider doors stay 1 gate until a live
                     # test shows a scaled gate keeps its collision
                     multigate=dict(n=3, rooms=["hall_ribbed_1"])),
    # Blackwing Station: Star-Destroyer-style interiors -> Paradox Junction-style sci-fi map (zm_sat_ruby:
    # machines, pipes, wires, server consoles, armillary/organ tech loaded there).
    "blackwing": dict(folder="blackwing", bo7map="zm_sat_ruby", title="Blackwing Station", rooms="auto",
                      # 113: frame of the installed 2l line (BO3 start point 1728,-256 = offset 0,0), as Mustafar 036
                      anchor_bo3=(1728.0, -256.0, 0.0), legacy_frame036=True,
                      # 113: runbook 2l4/2l5/2l6 hand edits + G6 stock perks as data (STATION-PARITY-105)
                      overrides="data/maps/blackwing_overrides_113.json", door_base_z=True, full_deck=True,   # STATION-LAYOUT-1222
                      multigate=dict(n=3),                 # MULTIGATE-260: 3 gates per played door (258: 256 openings)
                      # STATION-GUM-018: the BO3 Station GobbleGum machine (2l row); other presets leave it out
                      gum=True),
    # Harvest Feast (Thanksgiving village): farm/barn/kitchen props load on zm_sat_firefly (hay bales, wood barrels,
    # wheelbarrows, baskets, benches, corn bushes, gas lanterns).
    "harvest_feast": dict(folder="harvest", bo7map="zm_sat_firefly", title="Harvest Feast", rooms="auto"),
}
PRESETS["harvest"] = PRESETS["harvest_feast"]

FLOOR = "me_corrugated_metal4x8"; FLOOR_W, FLOOR_L, FLOOR_S = 48.0, 96.0, 8.0   # Every mode; 384 x 768 tiles
# STATION-FLOOR-214 (Dependency, 12-07): the model is 48 x 1.5 x 96 with the 96 along LOCAL Z (LOD0 lo (-24,-1,-48) hi (24,0.5,48),
# data/assets/index.json), so angles (0,0,0) stand it upright. Roll 90 lays it flat (96 along y); its top is then local hi_y
# 0.5 x scale above the row z, so z = floor_z - FLOOR_TOP x scale puts the walk surface exactly at floor_z.
FLOOR_ROLL, FLOOR_TOP = 90, 0.5
POST_STEP = 640.0
POSTS = {"zm_sat_hornet": "jup_pillar_stone_ornate_24x24x128", "zm_sat_ruby": "me_pillar_stone_ornate_corinthian_01",
         "zm_sat_firefly": "building_support_wood_beam_05"}
POST_FALLBACK = "sat_storage_steel_drum_rusted_01"     # Every mode
DOOR = "t10_zm_door_metal_gate_01"                     # Zombies: all maps
MARK = {"start": "prop_flag_neutral", "perk": "sat_zm_large_ammo_crate", "wallbuy": "military_dom_flag_neutral",
        "box": "military_loot_crate_01_br", "pap": "sat_storage_steel_drum_rusted_01",
        "power": "decor_barrel_metal_rusty_01", "gum": "sat_zm_large_ammo_crate"}         # all Every mode / all maps
SKIP_RE = re.compile(r"_bldg_|_ship_|speeder|rancor|skeleton|excrement|_cable|vent_ceiling|sfx_|mando_helmet|gum_stand")

# Layer 2: exact per-model choices (kept from mustafar_to_kronos.py), used when loadable on the target map.
OVERRIDE = {"zm_mus_prop_crate": "military_crate_large_stackable_02", "p7_crate_plastic_tech_01": "sat_storage_crate_commercial_tech_03",
            "p7_crate_plastic_tech_02": "sat_storage_crate_commercial_tech_03", "zm_mus_prop_holotable": "t10_electronics_console_control_med_b_01_noplayercoll",
            "zm_mus_prop_holotable_damaged": "t10_electronics_console_control_med_b_01_noplayercoll", "zm_mus_prop_console": "sat_electronics_server_console_resort_01",
            "p7_computer_mobile_military_open": "sat_electronics_server_console_resort_02", "p7_cai_sign_inteactive_kiosk": "sat_electronics_server_console_resort_03",
            "p7_zm_der_handheld_radio": "sat_storage_steel_drum_rusted_01"}
# Layer 2: categories. First regex that matches the BO3 name wins; first candidate loadable on the target map is used.
CATS = [
    ("ammo_crate", r"ammo_crate", ["sat_zm_large_ammo_crate"]),
    ("wood_crate", r"crate_wood|box_wood|autumn_board|wine_storage", ["decor_wooden_crate_01", "lm_crate_wooden_02", "p7_crate_wood_01_plank_d2", "military_crate_large_stackable_02"]),
    ("tech_crate", r"crate|cargo|container|sparepart|junkpart|tat_box|scrapmetal|junkcylinder", ["sat_storage_crate_commercial_tech_03", "military_crate_large_stackable_02", "military_loot_crate_01_br"]),
    ("console", r"console|panel|commandpost|kiosk|computer|holotable|standdisplay|machinewall|droiddetector|displaymarket|shield_sw", ["sat_electronics_server_console_resort_01", "sat_electronics_server_console_resort_02", "t10_electronics_console_control_med_b_01_noplayercoll"]),
    ("generator", r"generator|reactor|regulator|machine|transporter|gonk|cantinadispenser|techbottles", ["me_electric_generator_01", "t10_storage_service_tank_01_sml", "sat_electronics_server_console_resort_03"]),
    ("tank", r"watertank|fuelcontainer|hosefolding|pipewall|pillartech", ["t10_storage_service_tank_01_sml", "decor_gas_storage_tank_01", "decor_barrel_metal_rusty_01"]),
    ("wood_barrel", r"autumn_barrel", ["decor_barrel_wood_01", "decor_barrel_metal_rusty_01"]),
    ("barrel", r"barrel|drum", ["decor_barrel_metal_rusty_01", "sat_storage_steel_drum_rusted_01"]),
    ("radio", r"radio", ["t10_zm_radio_pack_01", "equipment_military_radio_old_05", "decor_wooden_radio_old_01", "sat_storage_steel_drum_rusted_01"]),
    ("rack", r"rack|bunkbed|hamrack", ["electrical_server_tape_shelf_01", "jup_furniture_bookshelf_old_lrg_01", "storage_food_shelf_metal_white", "t10_furniture_cabinet_metal_closed_standing_01_white"]),
    ("bed", r"mattress|bed", ["furniture_mattresses_boxspring_01_a_yellow", "furniture_mattresses_boxspring_01_a_green"]),
    ("stool", r"stool", ["ee_stool_wood_01", "furniture_wooden_bar_stool_01"]),
    ("chair", r"chair", ["furniture_wood_folding_chair_01", "jup_furniture_chair_dining_round_01", "t10_furniture_wheel_chair_01"]),
    ("bench", r"bench|pew", ["furniture_bench_wooden_outdoor_01", "furniture_bench_outdoor_worn_01", "furniture_bench_leather_tufted_01"]),
    ("table", r"table|lectern|wok|bbq|gong", ["ee_furniture_table_patio", "furniture_modern_table_01", "furniture_cafe_table_01", "jup_kitchen_wood_table_01"]),
    ("hay", r"hay", ["sat_zm_haybale_01"]),
    ("pumpkin", r"pumpkin", ["sat_usa_decor_pumpkin_carved_scary_02_s1_f1"]),
    ("corn", r"corn", ["foliage_bush_corn_cluster_medium_01"]),
    ("sacks", r"sack", ["me_food_spice_sack_tall_01", "ee_food_bag_beans_01", "me_trash_bag_01"]),
    ("woodpile", r"woodpile|cookfire|millstone", ["board_wood_01_pile", "tool_wood_log_stools_02", "un_industrial_wooden_pallet_01"]),
    ("bucket", r"bucket", ["decor_metal_bucket_small_01", "zmb_bucket_01_rusty", "bucket_plastic"]),
    ("basket", r"basket", ["as_decor_wicker_basket_02", "furniture_wooden_basket_01"]),
    ("cart", r"cart", ["decor_hand_cart_01", "decor_wheelbarrow_01"]),
    ("fence", r"fence|autumn_post", ["ee_fence_wood_plank_02_128", "fence_wood_planks_01_64", "fence_garden_metal_06"]),
    ("tool", r"shovel|axe|spear", ["tool_rake_shovel_01", "tool_wood_axe_01", "tool_bow_rake_01"]),
    ("boat", r"canoe", ["ee_mooring_boat", "decor_miniature_boat_01"]),
    ("well", r"_well", ["decor_stone_well_01"]),
    ("scarecrow", r"scarecrow", ["sat_zm_haybale_01"]),
    ("vase", r"vase|pottable", ["as_decor_vase_02", "lm_tra_flower_vase_02", "pot_clay_02_dark"]),
    ("rug", r"carpet|skinanimal|awning", ["decor_vintage_rug_rolled_01", "fabric_rug_tuft_01_circle", "uk_furniture_rug_large_01"]),
    ("light", r"light|torch|lamp|lantern", ["me_gas_lantern_01", "t10_lighting_lamp_wall_02", "sat_zm_lava_lamp_01", "t10_zm_opal_torch"]),
    ("trophy", r"trophy|jerbatrohpy|mooring|displayhook|pole|beam|endorewok", ["un_industrial_wooden_pallet_01", "decor_barrel_wood_01", "sat_storage_steel_drum_rusted_01"]),
]
# BO3 wall-buy -> BO7 weapon (names seen in loading Kronos scripts); cost in Essence.
WEAPONS = [(r"pistol|1911|colt", "sat_pi_timir", 500), (r"shotgun|olympia|trench|spas|ksg", "sat_sh_husky", 1000),
           (r"sniper|kar98|svu|drag", "sat_sn_caspian", 1500), (r"lmg|mg42|rpd|hamr|dingo", "sat_lm_typhon", 1500),
           (r"smg|ppsh|mp40|thompson|sten|mp5|uzi|ak74u", "sat_sm_otter", 1000), (r".", "sat_ar_eagle", 1200)]
BOX_WEAPONS = ["sat_ar_eagle", "sat_ar_condor", "sat_ar_albatross", "sat_sm_otter", "sat_sm_cobra", "sat_sh_husky",
               "sat_sh_akita", "sat_lm_typhon", "sat_sn_caspian", "sat_pi_timir", "sat_pi_ztronraygun", "sat_lm_ztronjetgun"]
PERK_COST, BOX_COST, PAP_COST = 2500, 950, 5000
# 12-01 BO3-like box: the Dead Ops Ray Gun / Jet Gun leave the common list on maps with a wonder weapon row (they were
# 1 in 12 each); wonder weapons come from data/box_wonder_weapons.json instead (rare roll per spin, per map).
# BOX_WEAPONS stays the full old list for maps without a row and for readers without the per-map roll.
BOX_NORMAL = [w for w in BOX_WEAPONS if "ztron" not in w]
BOX_WW_JSON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "box_wonder_weapons.json")


def box_ww_data():
    try:
        with open(BOX_WW_JSON, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"weapons": {}, "maps": []}


def box_ww_row(key, box_only=True, data=None):
    """the data/box_wonder_weapons.json map row for map key `key` (first row whose match text is in the key), or None"""
    d = data or box_ww_data()
    k = (key or "").lower()
    for r in d.get("maps", []):
        if box_only and not int(r.get("box", 1)):
            continue
        if any(m.lower() in k for m in r.get("match", [])):
            return r
    return None


def box_ww_tokens(key, data=None):
    """(tokens, names, permille) for the GSC box: token = candidate names joined by '/' (BO6 names first, then the
    verified BO7 fallback), names = display names joined by '|'. ([], '', 0) when the map has no wonder weapon row."""
    d = data or box_ww_data()
    r = box_ww_row(key, True, d)
    if not r:
        return [], "", 0
    toks, nms = [], []
    for wk in r.get("ww", []):
        w = d.get("weapons", {}).get(wk)
        if not w:
            continue
        toks.append("/".join(re.sub(r"[^a-z0-9_]", "", n.lower()) for n in list(w.get("try", [])) + list(w.get("fallback", []))))
        nms.append(re.sub(r"[|\"\\]", "", w.get("name", wk)))
    return toks, "|".join(nms), (int(r.get("chance_permille", 40)) if toks else 0)


def box_weapons_for(key):
    """per-map common box list (tools/map_import.py packs: Map Maker builds, the start room): without the Dead Ops
    wonder guns when the map has a wonder weapon row, or for the start room (one loader for every variant: the
    variant's row is matched in game) - the rare wonder weapon roll replaces them (box_ww_gsc / box_ww_gsc_runtime)."""
    return list(BOX_NORMAL) if (box_ww_tokens(key)[0] or "startroom" in (key or "")) else list(BOX_WEAPONS)


def _ww_adds(P, toks, names, ind="        "):
    # built by append (one short literal per weapon: one long string literal does not compile)
    return "".join('%slevel.%s_wwl[level.%s_wwl.size] = "%s";\n%slevel.%s_wwm[level.%s_wwm.size] = "%s";\n'
                   % (ind, P, P, tk, ind, P, P, nm) for tk, nm in zip(toks, names.split("|")))


def _ww_tail(P, label):
    """the roll + resolve part (level.P_wwl / _wwm / _wwpm filled before). label = GSC string expression for the dvar"""
    return """        if (level.%(P)s_wwl.size >= 1 && randomint(1000) < level.%(P)s_wwpm)
        {
            level.%(P)s_wwx = randomint(level.%(P)s_wwl.size);
            level.%(P)s_wwc = strtok(level.%(P)s_wwl[level.%(P)s_wwx], "/");
            level.%(P)s_wwn = undefined;
            for (level.%(P)s_wwi = int("0"); level.%(P)s_wwi < level.%(P)s_wwc.size; level.%(P)s_wwi++)
            {
                if (!isdefined(level.%(P)s_wwn))
                {
                    level.%(P)s_wwq = level.%(P)s_wwc[level.%(P)s_wwi];
                    if (weaponexists(level.%(P)s_wwq))
                    {
                        level.%(P)s_wwn = level.%(P)s_wwq;
                    }
                    else if (weaponexists(level.%(P)s_wwq + "_zm"))
                    {
                        level.%(P)s_wwn = level.%(P)s_wwq + "_zm";
                    }
                    else if (weaponexists(level.%(P)s_wwq + "_mp"))
                    {
                        level.%(P)s_wwn = level.%(P)s_wwq + "_mp";
                    }
                }
            }
            if (isdefined(level.%(P)s_wwn))
            {
                self.%(P)s_wn = level.%(P)s_wwn;
                self iprintlnbold("^5WONDER WEAPON: " + level.%(P)s_wwm[level.%(P)s_wwx]);
            }
            setdvar("bw_box_ww_last", %(label)s + " " + level.%(P)s_wwm[level.%(P)s_wwx] + " -> " + self.%(P)s_wn);
        }
""" % dict(P=P, label=label)


def box_ww_gsc(P, key, data=None):
    """GSC for a box branch of ONE known map (room maps: P = 'bw_<key>'). Expects the common pick already in self.P_wn;
    on a rare roll replaces it by the map's wonder weapon (first candidate weaponexists accepts, plain / _zm / _mp).
    Kronos rules: no literal 0 (int("0")), state on level / self fields only. '' = the map has no row."""
    toks, names, pm = box_ww_tokens(key, data)
    if not toks or pm < 1:
        return ""
    return ("        // 12-01 BO6 wonder weapon (data/box_wonder_weapons.json): %d in 1000 spins; BO6 name first, verified BO7 fallback\n"
            "        level.%s_wwl = [];\n        level.%s_wwm = [];\n        level.%s_wwpm = %d;\n" % (pm, P, P, P, pm)
            + _ww_adds(P, toks, names) + _ww_tail(P, '"%s"' % key))


def box_ww_gsc_runtime(P, key, data=None):
    """box branch GSC for tools/map_import.py packs (P = 'gp_<key>'): every box row of data/box_wonder_weapons.json,
    matched IN GAME against '<pack key> <dvar bw_startroom_key>' (the start room is one loader for all its variants),
    first matching row wins. '' when the data has no box rows."""
    d = data or box_ww_data()
    blocks = []
    for r in d.get("maps", []):
        if not int(r.get("box", 1)) or int(r.get("chance_permille", 40)) < 1:
            continue
        toks, nms = [], []
        for wk in r.get("ww", []):
            w = d.get("weapons", {}).get(wk)
            if w:
                toks.append("/".join(re.sub(r"[^a-z0-9_]", "", n.lower()) for n in list(w.get("try", [])) + list(w.get("fallback", []))))
                nms.append(re.sub(r"[|\"\\]", "", w.get("name", wk)))
        ms = [re.sub(r"[^a-z0-9_]", "", m.lower()) for m in r.get("match", [])]
        ms = [m for m in ms if m]
        if not toks or not ms:
            continue
        cond = " || ".join('issubstr(level.%s_wwk, "%s")' % (P, m) for m in ms)
        blocks.append("        if (level.%s_wwl.size < 1 && (%s))\n        {\n            level.%s_wwpm = %d;\n%s        }\n"
                      % (P, cond, P, int(r.get("chance_permille", 40)), _ww_adds(P, toks, "|".join(nms), "            ")))
    if not blocks:
        return ""
    return ("        // 12-01 BO6 wonder weapon (data/box_wonder_weapons.json): this map's row, matched in game; BO6 name first,\n"
            "        // verified BO7 fallback\n"
            '        level.%s_wwk = "%s " + getdvar(@"bw_startroom_key", "");\n' % (P, key)
            + "        level.%s_wwl = [];\n        level.%s_wwm = [];\n        level.%s_wwpm = int(\"0\");\n" % (P, P, P)
            + "".join(blocks) + _ww_tail(P, "level.%s_wwk" % P))


def loadable(bo7map):
    with open(POOL_LUA, encoding="utf-8") as fh:
        t = fh.read()
    pool = t.split("pool=[==[", 1)[1].split("]==]", 1)[0].strip("\n").split("\n")
    a = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"; b = {c: i for i, c in enumerate(a)}
    s, maps = set(), set()
    for name, _k, _n, c in re.findall(r'\{"([^"]*)","([^"]*)",(\d+),"([0-9A-Za-z]*)"', t):
        if name.startswith("Zombies: zm"):
            maps.add(name[9:])
        if name in ("Every mode", "Zombies: all maps", "Zombies: " + bo7map):
            s.update(pool[b[c[j]] * 3844 + b[c[j + 1]] * 62 + b[c[j + 2]]] for j in range(0, len(c) - 2, 3))
    if bo7map not in maps:
        sys.exit("unknown BO7 zombies map %r; Forge knows: %s" % (bo7map, ", ".join(sorted(maps))))
    return s


def perk_names():
    try:
        with open(PERKS_GSC, encoding="utf-8", errors="replace") as fh:
            t = fh.read()
    except OSError:
        return {}
    # BUYFIX 12-01: Kronos GSC forbids a literal 0, so perk #0 (Headhunter) is registered as bw_p_reg(int("0"), ...)
    return {re.sub(r"[^a-z]", "", n.lower()): gsc_int(i)
            for i, n in re.findall(r'bw_p_reg\(\s*(int\(\s*"\d+"\s*\)|\d+)\s*,\s*"([^"]+)"', t)}


def gsc_int(tok):
    """'7' or 'int("0")' (Kronos GSC zero form) -> int"""
    m = re.search(r"\d+", str(tok))
    if not m:
        raise ValueError("not a GSC integer: %r" % tok)
    return int(m.group(0))


# ---------------------------------------------------------------- perk name resolution (BUYFIX 12-01)
PERKS_JSON = os.path.join(PROTO, "data", "perks", "perks.json")
# Thanksgiving / village names -> perk id. Snapshot of PERK_VILLAGE in the BO3 project's tools\map3_harvest_rooms.py
# (Harvest Feast renames the Star Wars perks; owner rule 11-18: every perk on every map). The live table is merged in
# at run time when that file is present (village_perk_ids()).
VILLAGE_PERKS = {
    "Thunder Cider": "arc_discharge", "Bramble Snare": "stasis_web", "Drawing Lots": "requisition_lottery",
    "Powder Guard": "blast_dampener", "Hawk Eye": "kyber_precision", "Healer's Brew": "bacta_surge",
    "Hold Fast": "last_stand_protocol", "Kinfolk Bond": "squad_link", "Lantern Watch": "sensor_sweep",
    "Gleaner's Knack": "salvage_instinct", "Flail Strike": "shock_strike", "Muster Call": "imperial_readiness",
    "Horn of Plenty": "power_synergy", "Tracker": "bounty_hunter", "Common Pot": "overcharge",
    "Forager's Way": "scavenger_protocol", "Whetstone Edge": "vibro_edge", "Sundial Draught": "time_dilation",
    "Hoarfrost Grip": "cryo_shock", "Puffball Burst": "spore_burst", "Four Seasons": "element_roulette",
    "Ox Charge": "slide_charge", "Firefly Jar": "wisp_drone", "Marrow Broth": "midi_chlorian_tonic",
    "Wildfire Rage": "sith_rage", "First Frost Rounds": "frostbite_rounds", "Spring Water Flask": "coolant_flask",
    "Bear's Blood": "sith_blood", "Hearth Ward": "magma_ward", "Hide Apron": "heat_shield", "Oak Bark": "obsidian_skin",
    "Field Run": "refinery_rush", "Gleaner's Eye": "collectors_instinct", "Rowan Ward": "force_barrier",
    "Double Charge": "blaster_overcharge", "Hayride Cider": "hyperdrive_cola", "Stag Leap": "force_leap",
    "Woodsman's Cloak": "cloaking_device", "Pumpkin Companion": "droid_companion", "Hunter's Reflex": "jedi_reflex",
    "Bellows Blast": "force_push", "Storm Lightning": "sith_lightning", "Harvest Basket": "rebel_supply_drop",
    "Brimming Kettle": "molten_overflow", "Threshing Rhythm": "assembly_line", "Quick Hands": "quick_cut",
    "Final Measure": "last_call", "Steeple Perch": "top_floor", "Seed Corn": "compound_interest",
    "Harvest Hunger": "sith_bloodthirst", "Wagon Runner": "supply_runner", "Storm Cider": "elemental_surge",
    "Oak Hide": "beskar_iron_hide", "Tithe Doubler": "point_doubler", "Hearth Stout": "magma_stout",
    "Elder's Resolve": "vaders_resolve",
}
# stock BO3 perks the Blackwing shop has no twin for (BO7's own perk machines sell those): closest shop stand-in,
# printed as a NOTE at build time
STOCK_PERKS = {"Juggernog": "midi_chlorian_tonic", "Quick Revive": "second_wind", "Stamin-Up": "hyperdrive_cola",
               "Speed Cola": "imperial_readiness", "Double Tap": "hard_hitter", "Mule Kick": "bandolier_bandit"}
# an unknown perk name is NEVER silently hashed into a random shop perk: it gets one of these (core perks, by
# perks.json id) chosen by crc32 of the name, and a WARNING line
PERK_FALLBACK = ["headhunter", "steady_hands", "second_wind", "fat_wallet", "iron_skin"]
_PERK_ROWS = None
_VILLAGE = None


def perk_rows():
    global _PERK_ROWS
    if _PERK_ROWS is None:
        try:
            with open(PERKS_JSON, encoding="utf-8-sig") as fh:
                _PERK_ROWS = json.load(fh).get("perks", [])
        except (OSError, ValueError):
            _PERK_ROWS = []
    return _PERK_ROWS


def village_perk_ids():
    """{normalised village name: perk id}: the snapshot above + the BO3 project's live PERK_VILLAGE when readable"""
    global _VILLAGE
    if _VILLAGE is None:
        _VILLAGE = {_pn(k): v for k, v in VILLAGE_PERKS.items()}
        try:
            import ast
            src = os.path.join(os.path.expanduser("~"), r"Desktop\zm_battlefront_outbreak\zm_battlefront_outbreak",
                               r"tools\map3_harvest_rooms.py")
            with open(src, encoding="utf-8") as fh:
                source = fh.read()
            for node in ast.parse(source).body:
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "PERK_VILLAGE":
                    for pid, v in ast.literal_eval(node.value).items():
                        if isinstance(v, dict) and v.get("name"):
                            _VILLAGE.setdefault(_pn(v["name"]), pid)
        except Exception:  # noqa: BLE001  the snapshot is enough
            pass
    return _VILLAGE


def _id_to_idx(pid, pn):
    """perk id -> shop idx via perks.json (name in the shop first, then its idx), or the id spelled as a shop name"""
    for p in perk_rows():
        if p.get("id") == pid:
            return pn.get(_pn(p.get("name")), int(p["idx"]))
    return pn.get(_pn(pid))


def resolve_perk(name, perk_id=None, pn=None, warn=None):
    """display name (+ perks.json id) -> (shop idx, how). how: name | id | village | stock | FALLBACK. Unknown names get
    PERK_FALLBACK and a WARNING through warn() (default print)."""
    pn = perk_names() if pn is None else pn
    n = _pn(name)
    if n and n in pn:
        return pn[n], "name"
    if perk_id:
        i = _id_to_idx(str(perk_id), pn)
        if i is not None:
            return i, "id"
    vid = village_perk_ids().get(n)
    if vid:
        i = _id_to_idx(vid, pn)
        if i is not None:
            return i, "village"
    sid = {_pn(k): v for k, v in STOCK_PERKS.items()}.get(n) or {_pn(v): v for v in STOCK_PERKS.values()}.get(n)
    sid = sid or {_pn(k): v for k, v in STOCK_PERKS.items()}.get(_pn(perk_id))
    if sid:
        i = _id_to_idx(sid, pn)
        if i is not None:
            (warn or print)("  NOTE stock perk %r has no Blackwing shop twin: stand-in %s (shop #%d, STOCK_PERKS)" % (
                name, sid, i))
            return i, "stock"
    fb = PERK_FALLBACK[zlib.crc32((n or str(perk_id or "perk")).encode()) % len(PERK_FALLBACK)]
    i = _id_to_idx(fb, pn)
    (warn or print)("  WARNING perk %r (id %r) is not a shop perk, a perks.json id or a village name: fallback %s "
                    "(shop #%s) from PERK_FALLBACK %s" % (name, perk_id, fb, i, PERK_FALLBACK))
    return (i if i is not None else 0), "FALLBACK"


def load_rooms(folder):
    rd = os.path.join(folder, "rooms")
    out = {}
    for r in sorted(os.listdir(rd)):
        p = os.path.join(rd, r, "room.json")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
            if d.get("bounds"):
                out[r] = d
    return out


# ---------------------------------------------------------------- per-room content
def zfix(o, fz):
    return o[2] if o[2] > fz - 64 else fz


def room_items(d):
    """gameplay items of one room: list of (kind, what, origin, extra)"""
    fz = d["bounds"]["floor_z"]; it = []
    for dr in d["doors"]:
        it.append(("door", dr.get("zombie_cost", "1000"), dr["origin"], dr))
    for p in d["perk_machines"]:
        it.append(("perk", p.get("name") or p.get("perk", "?"), p["origin"], p))
    for w in d["wall_buys"]:
        it.append(("wallbuy", w.get("zombie_weapon_upgrade") or w.get("weapon") or w.get("model", "?"), w["origin"], w))
    for m in d["mystery_box"]:
        if m.get("classname", "").startswith("zbarrier"):
            it.append(("box", "950", m["origin"], m))
    for pf in d["prefabs"]:
        if "weapon_upgrade" in pf["model"]:
            it.append(("pap", "pack_a_punch", pf["origin"], pf))
        if "power_switch" in pf["model"]:
            it.append(("power", "power_switch", pf["origin"], pf))
        if "vending_bgb_machine" in pf["model"]:                          # STATION-GUM-018: BO3 GobbleGum machine
            it.append(("gum", "gobblegum", pf["origin"], pf))
    return it


def floor_rows(d):
    b = d["bounds"]; x0, y0, x1, y1, fz = b["x0"], b["y0"], b["x1"], b["y1"], b["floor_z"]
    tw, tl = FLOOR_W * FLOOR_S, FLOOR_L * FLOOR_S
    nx, ny = max(1, math.ceil((x1 - x0) / tw)), max(1, math.ceil((y1 - y0) / tl))
    tiles, posts = [], []
    for i in range(nx):
        for j in range(ny):
            cx = x0 + (i + 0.5) * (x1 - x0) / nx; cy = y0 + (j + 0.5) * (y1 - y0) / ny
            sc = round(min(FLOOR_S, (x1 - x0) / nx / FLOOR_W * 1.02, (y1 - y0) / ny / FLOOR_L * 1.02), 2)
            tiles.append((cx, cy, fz - FLOOR_TOP * sc, sc))
    for (ax, ay, bx, by) in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        n = max(1, int(math.hypot(bx - ax, by - ay) // POST_STEP))
        for k in range(n):
            posts.append((ax + (bx - ax) * k / n, ay + (by - ay) * k / n, fz))
    return tiles, posts


def full_deck(b, extra=1):
    # STATION-LAYOUT-1222: decks that cover the whole room. floor_rows() fits one tile per grid cell, so a cell that is not 1:2 kept
    # holes (38 % of a corridor covered). Here the deck may lie either way round and neighbours overlap; the edges stay flush with the room.
    w, l = b["x1"] - b["x0"], b["y1"] - b["y0"]
    best = None
    for yaw in (0, 90):
        for s in [FLOOR_S - 0.25 * k for k in range(29)]:
            tx, ty = (FLOOR_W * s, FLOOR_L * s) if yaw == 0 else (FLOOR_L * s, FLOOR_W * s)
            if tx > w + 1 or ty > l + 1:
                continue
            nx, ny = math.ceil(w / tx - 0.01), math.ceil(l / ty - 0.01)
            if best is None or nx * ny < best[0]:
                best = (nx * ny, yaw, s, nx, ny, tx, ty)
    if best is None:
        raise SystemExit("full_deck: the room is smaller than the smallest deck")
    _n, yaw, s, nx, ny, tx, ty = best
    at = lambda lo, size, t, n, i: lo + size / 2 if n == 1 else lo + t / 2 + (size - t) * i / (n - 1)
    # a tenth of a unit between neighbours: overlapping decks must not flicker, and nobody trips over 0.1
    return [(at(b["x0"], w, tx, nx, i), at(b["y0"], l, ty, ny, j), b["floor_z"] - FLOOR_TOP * s - 0.1 * ((i + j) % 2), s, yaw) for i in range(nx) for j in range(ny)]


def importance(d):
    s = 0.0
    s += 100 if d["player_start_points"] else 0
    for k, _w, _o, _e in room_items(d):
        s += {"pap": 80, "power": 40, "box": 12, "perk": 6, "wallbuy": 4, "door": 1, "gum": 6}[k]
    s += min(len(d["models"]), 20) * 0.2
    return s


def touching(a, b, gap=48):
    A, B = a["bounds"], b["bounds"]
    return not (A["x1"] + gap < B["x0"] or B["x1"] + gap < A["x0"] or A["y1"] + gap < B["y0"] or B["y1"] + gap < A["y0"])


def room_cost(d):
    t, p = floor_rows(d)
    it = room_items(d)
    return len(t) + len(p) + len(it) + len([1 for k in it if k[0] == "door"])   # floor + markers/play + door collision


def auto_rooms(rooms, budget):
    """grow from the start room, best (importance + look-ahead) neighbour first, until ~65% of the budget
    is floor/markers (the rest is left for layer-2 props)."""
    start = next((r for r, d in rooms.items() if d["player_start_points"]), None) or max(rooms, key=lambda r: importance(rooms[r]))
    zone_rooms = {}
    for r, d in rooms.items():
        zone_rooms.setdefault(d.get("zone"), []).append(r)
    nb = {r: set() for r in rooms}
    for r, d in rooms.items():
        for z in d.get("connections", []):
            for o in zone_rooms.get(z, []):
                if o != r and touching(d, rooms[o], 200):
                    nb[r].add(o); nb[o].add(r)
        for o in rooms:
            if o != r and touching(d, rooms[o]):
                nb[r].add(o)
    sel, used, cap = [start], room_cost(rooms[start]), budget * 0.65
    while True:
        front = {o for r in sel for o in nb[r] if o not in sel}
        if not front:
            break
        def score(o):
            look, ring, seen = 0.0, {o}, set(sel) | {o}
            for depth in range(1, 4):      # best room up to 3 hops behind o, decayed
                ring = {x for y in ring for x in nb[y] if x not in seen}; seen |= ring
                look = max([look] + [importance(rooms[x]) * 0.6 ** (depth - 1) for x in ring])
            return (importance(rooms[o]) + 0.7 * look) / math.sqrt(max(1, room_cost(rooms[o])))
        best = None
        # 096: equal scores fall back to the room name; a set's order changes with PYTHONHASHSEED (str hash randomisation)
        for o in sorted(front, key=lambda o: (-score(o), o)):
            if used + room_cost(rooms[o]) <= cap:
                best = o; break
        if not best:
            break
        sel.append(best); used += room_cost(rooms[best])
    return sel


def l2_choice(bo3, ok):
    if bo3 in OVERRIDE and OVERRIDE[bo3] in ok:
        return OVERRIDE[bo3], "override"
    if SKIP_RE.search(bo3):
        return None, "shell/vehicle/creature: not a prop"
    for cat, rx, cands in CATS:
        if re.search(rx, bo3):
            for c in cands:
                if c in ok:
                    return c, cat
            return None, cat + ": no candidate loads on this map"
    return None, "no category"


WALL_PRICES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "own_map_wallbuy_prices.json")
WALL_PRICE_MAP = {"mustafar": "zm_battlefront_mustafar", "harvest_feast": "zm_harvest_feast",
                  "blackwing": "zm_battlefront_outbreak"}   # STATION-113-FAILS: 2l3 Station table (Claude 6)


def wall_price(key, what, default):
    """G4-REGEN-086: x1 base wall-buy cost of BO3 weapon `what` on map `key` (Claude 5 table 083); default if the map has no table"""
    if not os.path.isfile(WALL_PRICES):
        return default
    with open(WALL_PRICES, encoding="utf-8") as fh:
        t = json.load(fh)["maps"].get(WALL_PRICE_MAP.get(key, key), {})
    if t and what not in t:
        raise ValueError("G4: no wall-buy price for %s on %s" % (what, key))
    return t.get(what, default)


PLAYED_WALLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "research", "wallbuy_prices_083.json")
PLAYED_WALL_MAP = {"mustafar": "mustafar"}


def played_walls(key):
    """WALLBUY-PLAYED-220E: set of wall weapons on the played map (Claude 5 table 083, played-ff list), or None = no filter.
    Fails closed for a listed map: missing file or a list that is not from the played ff raises."""
    m = PLAYED_WALL_MAP.get(key)
    if m is None:
        return None
    with open(PLAYED_WALLS, encoding="utf-8") as fh:
        rows = [r for r in json.load(fh)["rows"] if r["map"] == m]
    if not rows or not all("played ff" in r.get("weapon_list_source", "") for r in rows):
        raise ValueError("220e: no played-ff wall list for %s in %s" % (m, PLAYED_WALLS))
    return {r["weapon"] for r in rows}


def weapon_for(name):
    for rx, w, c in WEAPONS:
        if re.search(rx, name):
            return w, c


def build_coordinate_transform(source_origin, *, yaw_degrees=0.0, unit_scale=1.0, position_offset=(0.0, 0.0, 0.0)):
    """Build the shared map transform while leaving the host anchor runtime-configurable."""
    return MapCoordinateTransform(
        source_origin=tuple(source_origin), host_anchor=(0.0, 0.0, 0.0),
        position_offset=tuple(position_offset), yaw_degrees=float(yaw_degrees), unit_scale=float(unit_scale),
        source_unit="BO3_Radiant_unit", target_unit="BO7_script_unit",
        source_frame="BO3_Radiant_Z_up", target_frame="BO7_dynamic_host_anchor_relative_unverified")


def resolve_source_map_anchor(map_id, start_origin, explicit=None, *, project_root=None):
    """Use the canonical saved map anchor; retain the gameplay start as a labeled fallback."""
    return resolve_map_source_anchor(
        map_id, project_root=project_root, explicit=explicit,
        fallback=start_origin, fallback_basis="source_player_start_or_room_center")


def format_runtime_offset(transform, point):
    """Format one shared-transform result for the generated host-anchor-relative GSC rows."""
    xyz = tuple(0.0 if abs(value) < 1e-9 else value for value in transform.transform_point(point))
    return "%.1f,%.1f,%.1f" % xyz


def transformed_facing(transform, angles):
    """Transform pitch/yaw/roll using the shared Z-up rotation convention."""
    return transform.transform_angles(angles)


def _gsc_number(value):
    """Format finite transformed values without tiny trigonometric zero artifacts."""
    value = float(value)
    return "%g" % (0.0 if abs(value) < 1e-9 else value)


def _step_expr(F, step):
    """KR001: a literal 0 compiles to GetZero (undefined) in Kronos, so a zero step becomes int("0")."""
    v = 0.0 if abs(step) < 1e-9 else float(step)
    return 'int("0")' if v == 0 else "level.%s_pi * %s" % (F, _gsc_number(v))


def _legacy_frame036(hdr, body, F):
    """072: identity-transform output in the frame-036 form installed by runbook 2y (start-point anchored)."""
    swaps = [
        (hdr, "world spot for the shared BO3 map anchor (default", "world spot for the BO3 start point (default"),
        (hdr, "//                                 The shared position offset is applied to the full layout, including the player start. Pick a flat\n"
              "//                                 spot with navmesh around the transformed start point.\n",
              "//                                 Pick a flat spot with navmesh around it.\n"),
    ]
    for _, a, b in swaps:
        assert a in hdr, a
        hdr = hdr.replace(a, b)
    hdr = re.sub(r"// Shared transform: [^\n]*\n// Source anchor basis: [^\n]*\n", "", hdr)
    hdr = re.sub(r"\(shared-transform offset from source anchor \(([^)]*)\)\)", r"(offset from the BO3 start point (\1), inches)", hdr)
    body = body.replace("level.%s_start = level.%s_base + (0, 0, 0);" % (F, F), "level.%s_start = level.%s_base;" % (F, F))
    stub = ('        if (float("1") != 1)\n        {\n            level.%s_m setscale(float("1"));\n        }\n' % F)
    body = body.replace(stub, "")
    body = body.replace('        level.%s_m.angles = (int("0"), float("0"), int("0"));\n' % F,
                        '        if (level.%s_f.size > 9)\n        {\n            level.%s_m.angles = (int("0"), float(level.%s_f[9]), int("0"));\n        }\n' % (F, F, F))
    body = body.replace("< 9216 &&", "< 96 * 96 &&")
    return hdr, body



def _one(body, a, b):
    assert body.count(a) == 1, "113 hook not found once: %r" % a[:80]
    return body.replace(a, b)


def _multigate_gsc(body, F, title):
    """MULTIGATE-260: spawn <F>_gate_rows next to their door; delete them with the door and on play off."""
    T = lambda t: t.replace("@F@", F).replace("@T@", title).replace("@DOOR@", DOOR)
    a = T('        level.@F@_m.@F@_zb = level.@F@_f[2];\n')
    body = _one(body, a, a + T('        level.@F@_m.@F@_gk = level.@F@_f[3] + "," + level.@F@_f[4] + "," + level.@F@_f[5];\n'))
    a = T('    level.@F@_rows = @F@_machine_rows();\n')
    body = _one(body, a, T(
        '    // MULTIGATE-260: extra gates (solid, not usable), each tied to its door by the door offset\n'
        '    level.@F@_gents = [];\n'
        '    level.@F@_rows = @F@_gate_rows();\n'
        '    for (level.@F@_ri2 = int("0"); level.@F@_ri2 < level.@F@_rows.size; level.@F@_ri2++)\n    {\n'
        '        level.@F@_f = strtok(level.@F@_rows[level.@F@_ri2], ",");\n'
        '        level.@F@_gk = level.@F@_f[int("0")] + "," + level.@F@_f[1] + "," + level.@F@_f[2];\n'
        '        for (level.@F@_di = int("0"); level.@F@_di < level.@F@_ents.size; level.@F@_di++)\n        {\n'
        '            level.@F@_dm = level.@F@_ents[level.@F@_di];\n'
        '            if (isdefined(level.@F@_dm) && isdefined(level.@F@_dm.@F@_gk) && level.@F@_dm.@F@_gk == level.@F@_gk)\n            {\n'
        '                level.@F@_m = spawn("script_model", level.@F@_base + (float(level.@F@_f[3]), float(level.@F@_f[4]), float(level.@F@_f[5])));\n'
        '                if (isdefined(level.@F@_m))\n                {\n'
        '                    level.@F@_m setmodel("@DOOR@");\n'
        '                    level.@F@_m.angles = (int("0"), float(level.@F@_f[6]), int("0"));\n'
        '                    level.@F@_m solid();\n'
        '                    if (!isdefined(level.@F@_dm.@F@_sibs))\n                    {\n'
        '                        level.@F@_dm.@F@_sibs = [];\n                    }\n'
        '                    level.@F@_dm.@F@_sibs[level.@F@_dm.@F@_sibs.size] = level.@F@_m;\n'
        '                    level.@F@_gents[level.@F@_gents.size] = level.@F@_m;\n'
        '                }\n                break;\n            }\n        }\n    }\n') + a)
    sib = lambda ind, who: T(
        ind + 'if (isdefined(' + who + '.@F@_sibs))\n' + ind + '{\n'
        + ind + '    foreach (g in ' + who + '.@F@_sibs)\n' + ind + '    {\n'
        + ind + '        if (isdefined(g))\n' + ind + '        {\n' + ind + '            g delete();\n' + ind + '        }\n'
        + ind + '    }\n' + ind + '}\n')
    a = T('        level.@F@_zopen[self.@F@_um.@F@_zb] = 1;\n        self.@F@_um delete();\n')
    body = _one(body, a, T('        level.@F@_zopen[self.@F@_um.@F@_zb] = 1;\n') + sib('        ', 'self.@F@_um')
                + T('        self.@F@_um delete();\n'))
    a = T('                level.@F@_dm delete();\n')
    if a in body:                                       # 113 power doors
        body = _one(body, a, sib('                ', 'level.@F@_dm') + a)
    a = T('    level.@F@_ents = [];\n    @F@_log("play", "PLAY layer off");\n')
    body = _one(body, a, T('    level.@F@_ents = [];\n') + sib('    ', 'level') .replace(T('level.@F@_sibs'), T('level.@F@_gents'))
                + T('    @F@_log("play", "PLAY layer off");\n'))
    return body


def apply_station_overrides(ov, F, title, start_zone, body, doors, zsp, mach):
    """113: door_flags / start_open / split_start / one_box / window_rows / stockfor (each optional, keyed data)."""
    T = lambda t: t.replace("@F@", F).replace("@T@", title)
    flags = ov.get("door_flags") or {}
    if flags:
        doors = list(doors)
        for key, flag in flags.items():
            if key.startswith("_"):
                continue
            za, zb = key.split("|")
            hits = [i for i, r in enumerate(doors) if r.split(",")[1:3] == [za, zb]]
            if len(hits) != 1:
                raise SystemExit("113 door_flags: %s matches %d doors" % (key, len(hits)))
            assert flag in ("power", "sealed"), flag
            doors[hits[0]] += "," + flag
        body = _one(body, T('        level.@F@_m.@F@_hint = "^3USE^7: open door  ^5" + level.@F@_f[int("0")] + " Essence";\n'), T(
            '        level.@F@_m.@F@_hint = "^3USE^7: open door  ^5" + level.@F@_f[int("0")] + " Essence";\n'
            '        // 113 door_flags: optional 8th field: power = opens when the power comes on; sealed = room not built\n'
            '        level.@F@_m.@F@_lock = undefined;\n'
            '        if (level.@F@_f.size > 7)\n        {\n'
            '            level.@F@_m.@F@_lock = level.@F@_f[7];\n'
            '            level.@F@_m.@F@_hint = "^1Sealed";\n'
            '            if (level.@F@_f[7] == "power")\n            {\n'
            '                level.@F@_m.@F@_hint = "^3Opens when the power is on";\n            }\n        }\n'))
        a = T('    if (self.@F@_k == "power")\n    {\n        level.@F@_power = int("1");\n        iprintlnbold("^3[@T@]^7 Power is ON");\n')
        body = _one(body, a, T(
            '    if (self.@F@_k == "door" && isdefined(self.@F@_um.@F@_lock))\n    {\n'
            '        self iprintlnbold(self.@F@_um.@F@_hint);\n        wait 1;\n        self.@F@_busy = undefined;\n        return;\n    }\n')
            + a + T(
            '        // 113: power doors open by themselves\n'
            '        for (level.@F@_di = int("0"); level.@F@_di < level.@F@_ents.size; level.@F@_di++)\n        {\n'
            '            level.@F@_dm = level.@F@_ents[level.@F@_di];\n'
            '            if (isdefined(level.@F@_dm) && level.@F@_dm.@F@_kind == "door" && isdefined(level.@F@_dm.@F@_lock) && level.@F@_dm.@F@_lock == "power")\n            {\n'
            '                level.@F@_zopen[level.@F@_dm.@F@_za] = 1;\n'
            '                level.@F@_zopen[level.@F@_dm.@F@_zb] = 1;\n'
            '                level.@F@_dm delete();\n            }\n        }\n'
            '        @F@_rebuild_spots();\n'))
    so = [z for z in (ov.get("start_open") or []) if z != start_zone]
    if so:
        a = T('    level.@F@_zopen["%s"] = 1;\n' % start_zone)
        body = _one(body, a, a + "".join(T('    level.@F@_zopen["%s"] = 1;\n' % z) for z in so))
    sp = ov.get("split_start")
    if sp:
        import re as _re
        m = _re.findall(T(r'( *)level\.@F@_p setorigin\(level\.@F@_start \+ \((.*), (.*), (.*)\)\);\n'), body)
        assert len(m) == 1, "113 split_start: setorigin line"
        ind, sx, sy, sz = m[0]
        line = T('%slevel.@F@_p setorigin(level.@F@_start + (%s, %s, %s));\n') % (ind, sx, sy, sz)
        ex, ey = sp["even_at"]
        stepx = T('int(level.@F@_pi / 2) * 48')
        # literal negatives: write "<step> - N" (KR004 convention)
        ev = T('%slevel.@F@_p setorigin(level.@F@_start + (%s%s, %s, %s));\n') % (
            ind + "    ", stepx, (" - %s" % _gsc_number(float(-ex))) if ex < 0 else (" + %s" % _gsc_number(float(ex)) if ex else ""),
            ('int("0") - %s' % _gsc_number(float(-ey))) if ey < 0 else (_gsc_number(float(ey)) if ey else 'int("0")'), sz)
        od = T('%slevel.@F@_p setorigin(level.@F@_start + (%s, int("0"), %s));\n') % (ind + "    ", stepx, sz)
        body = _one(body, line,
                    T('%s// 113 split_start: BO3 split_spawns - even players in %s, odd in %s\n') % (ind, sp["even"], sp["odd"]) +
                    T('%sif (level.@F@_pi %% 2 < 1)\n%s{\n') % (ind, ind) + ev + "%s}\n%selse\n%s{\n" % (ind, ind, ind) + od + "%s}\n" % ind)
    if ov.get("one_box"):
        a = T('    level.@F@_rows = @F@_zspawn_rows();\n')
        body = _one(body, a, T(
            '    // 113 one_box: one Mystery Box as in BO3 (box_random_start); moves after 4 to 8 uses to a different spot\n'
            '    level.@F@_bxs = [];\n    level.@F@_bxe = undefined;\n'
            '    for (level.@F@_ri2 = int("0"); level.@F@_ri2 < level.@F@_ents.size; level.@F@_ri2++)\n    {\n'
            '        level.@F@_m = level.@F@_ents[level.@F@_ri2];\n'
            '        if (isdefined(level.@F@_m) && level.@F@_m.@F@_kind == "box")\n        {\n'
            '            level.@F@_bxs[level.@F@_bxs.size] = level.@F@_m.origin;\n'
            '            if (!isdefined(level.@F@_bxe))\n            {\n                level.@F@_bxe = level.@F@_m;\n            }\n'
            '            else\n            {\n                level.@F@_m delete();\n            }\n        }\n    }\n'
            '    if (isdefined(level.@F@_bxe))\n    {\n'
            '        level.@F@_bxi = randomint(level.@F@_bxs.size);\n'
            '        level.@F@_bxe.origin = level.@F@_bxs[level.@F@_bxi];\n'
            '        level.@F@_bxu = int("0");\n        level.@F@_bxm = 4 + randomint(5);\n    }\n') + a)
        a = T('        self iprintlnbold("Mystery Box: " + self.@F@_wn);\n        self @F@_give();\n')
        body = _one(body, a, a + T(
            '        level.@F@_bxu++;\n'
            '        if (level.@F@_bxu >= level.@F@_bxm && level.@F@_bxs.size > 1 && isdefined(level.@F@_bxe))\n        {\n'
            '            level.@F@_bxn = randomint(level.@F@_bxs.size - 1);\n'
            '            if (level.@F@_bxn >= level.@F@_bxi)\n            {\n                level.@F@_bxn++;\n            }\n'
            '            level.@F@_bxi = level.@F@_bxn;\n'
            '            level.@F@_bxe.origin = level.@F@_bxs[level.@F@_bxi];\n'
            '            level.@F@_bxu = int("0");\n            level.@F@_bxm = 4 + randomint(5);\n'
            '            iprintlnbold("^3[@T@]^7 The Mystery Box moves");\n        }\n'))
    w = ov.get("window_rows")
    if w:
        assert len(w) == 22, "113 window_rows: expected the 22 BO3 window spawn points"
        zsp = list(zsp) + list(w)
    for x, y, _why in ov.get("drop_zspawn") or []:                      # STATION-LAYOUT-1222: a spot inside a prop
        n = len(zsp)
        zsp = [r for r in zsp if [float(v) for v in r.split(",")[1:3]] != [x, y]]
        if len(zsp) != n - 1:
            raise SystemExit("drop_zspawn: %s matches %d spots" % ([x, y], n - len(zsp)))
    st = (ov.get("stockfor") or {}).get("rows") or []
    if st:
        mach = list(mach) + ["stock,%s,0,%s,%.1f,%.1f,%.1f,%s,%s" % (r[1], r[2], r[3], r[4], r[5], MARK["perk"], r[6]) for r in st]
        a = T('        if (level.@F@_f[int("0")] == "perk")\n')
        body = _one(body, a, T(
            '        if (level.@F@_f[int("0")] == "stock")\n        {\n'
            '            level.@F@_m.@F@_hint = "^3USE^7: perk " + level.@F@_f[8] + " (BO7 stock price)";\n        }\n        else ') + a.lstrip())
        a = T('    if (self.@F@_k == "perk")\n    {\n        setdvar("bw_perk_cmd", "buyfor|"')
        body = _one(body, a, T(
            '    // 113 stockfor: one player buys a BO7 stock perk (menu 2v3); power needed, except solo Quick Revive as in BO3\n'
            '    if (self.@F@_k == "stock")\n    {\n'
            '        if (level.@F@_power != 1 && !(self.@F@_um.@F@_what == "specialty_quickrevive" && level.players.size < 2))\n        {\n'
            '            self iprintlnbold("^1Turn the power on first");\n            self.@F@_busy = undefined;\n            return;\n        }\n'
            '        setdvar("bw_perk_cmd", "stockfor|" + self getentitynumber() + "|" + self.@F@_um.@F@_what + "|" + gettime());\n'
            '        wait 1;\n        self.@F@_busy = undefined;\n        return;\n    }\n') + a)
    return body, doors, zsp, mach


def apply_row_overrides(ovr, mach, mdata, mrows):
    """072: per-map row edits kept as data (drop / move / 10th-field yaw), matched on kind, label and x,y."""
    lists = {"mach": list(mach), "mdata": list(mdata), "mrows": list(mrows)}

    def xy_of(name, f):
        i = {"mach": 4, "mdata": 2, "mrows": 1}[name]
        return float(f[i]), float(f[i + 1]), i

    def hit(name, f, o, xy):
        if name == "mrows":
            return True
        kind = f[0]
        what = f[8] if name == "mach" and kind == "wallbuy" else (f[1] if name == "mdata" else None)
        return kind == o["kind"] and (o.get("what") is None or what == o["what"])

    for o in ovr.get("drop", []):
        for name in o["lists"]:
            lists[name] = [r for r in lists[name] if not (hit(name, r.split(","), o, None) and
                                                          xy_of(name, r.split(","))[:2] == tuple(o["xy"]))]
    for o in ovr.get("move", []):
        for name in o["lists"]:
            out = []
            for r in lists[name]:
                f = r.split(","); x, y, i = xy_of(name, f)
                if (x, y) == tuple(o["xy"]) and hit(name, f, o, None):
                    f[i], f[i + 1] = "%.1f" % o["to"][0], "%.1f" % o["to"][1]
                out.append(",".join(f))
            lists[name] = out
    for o in ovr.get("yaw", []):
        out = []
        for r in lists["mach"]:
            f = r.split(","); x, y, _ = xy_of("mach", f)
            if (x, y) == tuple(o["xy"]) and hit("mach", f, o, None) and len(f) == 9:
                f.append("%g" % o["yaw"])
            out.append(",".join(f))
        lists["mach"] = out
    return lists["mach"], lists["mdata"], lists["mrows"]


# ---------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--map", required=True, help="blackwing | mustafar | harvest_feast | path to an export folder")
    ap.add_argument("--name", help="dvar/file key (default: preset name or folder name)")
    ap.add_argument("--bo7map", help="internal BO7 map the layout spawns on, e.g. zm_sat_hornet")
    ap.add_argument("--rooms", help='comma list of room ids, or "auto"')
    ap.add_argument("--budget", type=int, default=350, help="max props for floor + markers/play + props together")
    ap.add_argument("--out", help="GSC path (default mods\\blackwing_rooms\\scripts\\zm_blackwing_<name>.gsc)")
    ap.add_argument("--title", help="display name")
    ap.add_argument("--yaw-degrees", type=float, default=0.0,
                    help="rotate every generated position and facing around the BO3 start point")
    ap.add_argument("--unit-scale", type=float, default=1.0,
                    help="uniform conversion from BO3 source units to target script units (default 1)")
    ap.add_argument("--position-offset", nargs=3, type=float, metavar=("X", "Y", "Z"), default=(0.0, 0.0, 0.0),
                    help="offset applied consistently to the BO3 origin and every generated component")
    ap.add_argument("--anchor-bo3", nargs=3, type=float, metavar=("X", "Y", "Z"), default=None,
                    help="explicit BO3 source anchor; otherwise use the saved Map Maker anchor when available")
    ap.add_argument("--no-compile", action="store_true")
    ap.add_argument("--prop-map", help="layer 2 mapping JSON from tools/prop_match.py (bo7 model + scale + yaw + offset per "
                    "BO3 model); models it does not list, or lists with a model that does not load here, use the regex table")
    a = ap.parse_args(argv)

    pre = PRESETS.get(a.map.lower(), {})
    folder = a.map if os.path.isdir(a.map) else os.path.join(EXPORT_ROOT, pre.get("folder", a.map))
    if not os.path.isdir(os.path.join(folder, "rooms")):
        sys.exit("no rooms\\ folder in %s (export the map with export_map_rooms.py first)" % folder)
    key = re.sub(r"[^a-z0-9_]", "_", (a.name or (a.map.lower() if pre else os.path.basename(folder.rstrip("\\/")))).lower())
    if key == "harvest":
        key = "harvest_feast"
    bo7map = a.bo7map or pre.get("bo7map") or "zm_sat_hornet"
    title = a.title or pre.get("title") or key
    rooms_all = load_rooms(folder)
    rsel = a.rooms or (",".join(pre["rooms"]) if isinstance(pre.get("rooms"), list) else "auto")
    names = auto_rooms(rooms_all, a.budget) if rsel == "auto" else [r.strip() for r in rsel.split(",") if r.strip()]
    bad = [r for r in names if r not in rooms_all]
    if bad:
        sys.exit("unknown rooms: %s" % bad)
    rooms = {r: rooms_all[r] for r in names}
    ok = loadable(bo7map)
    pmap = {}
    if a.prop_map:      # prop_match.py output (maptool PROP MATCH, 11-29)
        with open(a.prop_map, encoding="utf-8") as fh:
            pj = json.load(fh)
        if pj.get("bo7map") != bo7map:
            print("WARNING: --prop-map was made for %s, this layout is for %s" % (pj.get("bo7map"), bo7map))
        pmap = {k: v for k, v in pj.get("models", {}).items() if v.get("bo7_model") in ok}
        print("prop map: %d of %d BO3 models mapped (%s)" % (len(pmap), len(pj.get("models", {})), a.prop_map))
    post = POSTS.get(bo7map) if POSTS.get(bo7map) in ok else POST_FALLBACK
    pnames = perk_names()

    st = next((d for d in rooms.values() if d["player_start_points"]), None)
    if st:
        o = st["player_start_points"][0]["origin"]; origin = (o[0], o[1], float(st["bounds"]["floor_z"]))
        start_zone = st.get("zone") or "start_zone"
    else:
        d0 = rooms[names[0]]; b = d0["bounds"]
        origin = ((b["x0"] + b["x1"]) / 2, (b["y0"] + b["y1"]) / 2, float(b["floor_z"])); start_zone = d0.get("zone") or "start_zone"

    anchor_in = a.anchor_bo3 if a.anchor_bo3 is not None else pre.get("anchor_bo3")   # MUSTAFAR-ANCHOR-220b: preset anchor
    source_anchor, anchor_basis = resolve_source_map_anchor(key, origin, anchor_in)
    coordinate_transform = build_coordinate_transform(
        source_anchor, yaw_degrees=a.yaw_degrees, unit_scale=a.unit_scale, position_offset=a.position_offset)
    print("source map anchor %s (%s)" % (" ".join("%g" % value for value in source_anchor), anchor_basis))

    def off(x, y, z):
        return format_runtime_offset(coordinate_transform, (x, y, z))

    def row(model, x, y, z, p=0, yw=0, r=0, sc=1.0):
        p, yw, r = coordinate_transform.transform_angles((p, yw, r))
        return "%s,%s,%g,%g,%g,%g" % (model, off(x, y, z), p, yw, r,
                                        float(sc) * coordinate_transform.unit_scale)

    floor, mrows, props, l2plan, boxes, mdata = [], [], [], [], [], []
    doors, mach, zsp, seen_doors = [], [], [], set()
    gates = []                                          # MULTIGATE-260
    has_power = False
    played, dropped_walls = played_walls(key), []
    for name, d in rooms.items():
        fz = d["bounds"]["floor_z"]; zone = d.get("zone") or name
        tiles, posts = floor_rows(d)
        if pre.get("full_deck"):
            tiles = full_deck(d["bounds"])
            ways = [(i[2], 120 if i[0] == "door" else 60) for q in rooms.values() for i in room_items(q)]
            posts = [p for p in posts if all(math.hypot(p[0] - o[0], p[1] - o[1]) > far for o, far in ways)]   # no post in a doorway or a machine
        for cx, cy, z, sc, *turn in tiles:
            floor.append(row(FLOOR, cx, cy, z, 0, turn[0] if turn else 0, FLOOR_ROLL, sc))
            boxes.append(("floor", cx - FLOOR_W * sc / 2, cy - FLOOR_L * sc / 2, cx + FLOOR_W * sc / 2, cy + FLOOR_L * sc / 2))
        for px, py, z in posts:
            floor.append(row(post, px, py, z)); boxes.append(("post", px - 16, py - 16, px + 16, py + 16))
        for kind, what, o, e in room_items(d):
            if kind == "wallbuy" and played is not None and str(what) not in played:
                dropped_walls.append("%s %s" % (what, off(o[0], o[1], o[2])))
                continue                                    # 220e: export-only wall-buy, never on the played map
            if kind == "gum" and not pre.get("gum"):
                continue                                    # STATION-113-FAILS: GUM-018 machine only on presets with gum=True (Station)
            z = zfix(o, fz)
            if kind == "door":
                k = (round(o[0] / 32), round(o[1] / 32))
                if k in seen_doors:
                    continue
                seen_doors.add(k)
                # DOOR-PUSH-240 (Claude 7): t10_zm_door_metal_gate_01 is 109.5 wide along its LOCAL Y (index.json lo/hi y +-54.7,
                # x +-2.4). A door narrow in x runs along y, so the gate keeps yaw 0; a door narrow in y runs along x -> yaw 90.
                # Before 240 this was the other way round: every gate stood across its doorway (4.7 u of cover).
                yaw = 90
                bb = e.get("bbox")
                if bb and (bb[1][0] - bb[0][0]) < (bb[1][1] - bb[0][1]):
                    yaw = 0
                if bb and pre.get("door_base_z"):
                    z = float(bb[0][2])                     # 242c: BO7 gate origin is its base -> trigger bottom, not its centre
                z = pre.get("door_floor_z", {}).get((round(o[0]), round(o[1])), z)   # 242d: per-door floor snap
                za, zb = e.get("zone_a") or zone, e.get("zone_b") or zone
                cost = int(float(what)) if str(what).replace(".", "").isdigit() else 1000
                door_angles = coordinate_transform.transform_angles((0, yaw, 0))
                doors.append("%d,%s,%s,%s,%g" % (cost, za, zb, off(o[0], o[1], z), door_angles[1]))
                mg = pre.get("multigate")
                if bb and mg and (mg.get("rooms") is None or name in mg["rooms"]):
                    n = int(mg.get("n", 3)); assert n % 2 == 1, "multigate n must be odd"
                    along_y = (bb[1][0] - bb[0][0]) < (bb[1][1] - bb[0][1])
                    step = ((bb[1][1] - bb[0][1]) if along_y else (bb[1][0] - bb[0][0])) / n
                    for i in range(n):
                        d_ = (i - (n - 1) // 2) * step
                        if d_:
                            gx, gy = (o[0], o[1] + d_) if along_y else (o[0] + d_, o[1])
                            gates.append("%s,%s,%g" % (off(o[0], o[1], z), off(gx, gy, z), door_angles[1]))
            mrows.append(row(DOOR if kind == "door" else MARK[kind], o[0], o[1], z))
            mdata.append("%s,%s,%s" % (kind, what, off(o[0], o[1], z)))
            boxes.append((kind, o[0] - 24, o[1] - 24, o[0] + 24, o[1] + 24))
            if kind == "perk":
                idx, _how = resolve_perk(what, e.get("perk"), pnames)
                mach.append("perk,%d,%d,%s,%s,%s,%s" % (idx, PERK_COST, zone, off(o[0], o[1], z), MARK["perk"], re.sub(r"[,|]", " ", str(what))))
            elif kind == "wallbuy":
                w, c = weapon_for(str(what))
                c = wall_price(key, str(what), c)
                mach.append("wallbuy,%s,%d,%s,%s,%s,%s" % (w, c, zone, off(o[0], o[1], z), MARK["wallbuy"], what))
            elif kind == "box":
                mach.append("box,random,%d,%s,%s,%s,Mystery Box" % (BOX_COST, zone, off(o[0], o[1], z), MARK["box"]))
            elif kind == "pap":
                mach.append("pap,pap,%d,%s,%s,%s,Pack-a-Punch" % (PAP_COST, zone, off(o[0], o[1], z), MARK["pap"]))
            elif kind == "gum":
                mach.append("gum,gum,500,%s,%s,%s,GobbleGum" % (zone, off(o[0], o[1], z), MARK["gum"]))
            elif kind == "power":
                has_power = True
                mach.append("power,power,0,%s,%s,%s,Power" % (zone, off(o[0], o[1], z), MARK["power"]))
        for zs in d.get("zombie_spawns", []):
            o = zs["origin"]; zsp.append("%s,%s" % (zone, off(o[0], o[1], zfix(o, fz))))
            boxes.append(("zspawn", o[0] - 12, o[1] - 12, o[0] + 12, o[1] + 12))
        if d["player_start_points"]:
            mrows.append(row(MARK["start"], origin[0], origin[1], origin[2]))
            mdata.append("start,initial_spawn,0.0,0.0,0.0")
            boxes.append(("start", origin[0] - 24, origin[1] - 24, origin[0] + 24, origin[1] + 24))
    # layer 2 (props get whatever the budget leaves)
    left = a.budget - len(floor) - max(len(mrows), len(doors) + len(mach))
    model_map = {}
    for name, d in rooms_all.items():
        for m in d["models"]:
            if m["model"] not in model_map:
                pm = pmap.get(m["model"])
                if pm:
                    model_map[m["model"]] = {"bo7_model": pm["bo7_model"], "why": "prop_map score %s" % pm.get("score"),
                                             "scale": pm.get("scale", 1.0), "yaw": pm.get("yaw", 0), "offset": pm.get("offset", [0, 0, 0])}
                else:
                    c, why = l2_choice(m["model"], ok); model_map[m["model"]] = {"bo7_model": c, "why": why}
    for name, d in rooms.items():
        fz = d["bounds"]["floor_z"]
        for m in d["models"]:
            mm = model_map[m["model"]]; to = mm["bo7_model"]
            l2plan.append({"room": name, "bo3_model": m["model"], "origin": m["origin"], "angles": m["angles_pyr"], "bo7_model": to})
            if to and len(props) < left:
                o = m["origin"]; pp, yw, rr = m["angles_pyr"]
                if "scale" in mm:   # --prop-map: scale, extra yaw and a model-space offset (turned by the BO3 yaw)
                    bs = float(m.get("scale") or 1.0); dx, dy, dz = (v * bs for v in mm["offset"])
                    c, s_ = math.cos(math.radians(yw)), math.sin(math.radians(yw))
                    props.append(row(to, o[0] + dx * c - dy * s_, o[1] + dx * s_ + dy * c, zfix(o, fz) + dz, pp,
                                     (yw + mm["yaw"]) % 360, rr, round(mm["scale"] * bs, 3)))
                else:
                    props.append(row(to, o[0], o[1], zfix(o, fz), pp, yw, rr))
    used = {r.split(",")[0] for r in floor + mrows + props} | {r.split(",")[7] for r in mach} | {DOOR}
    badm = sorted(used - ok)
    assert not badm, "not loadable on %s: %s" % (bo7map, badm)
    play_n = len(doors) + len(mach) + len(gates)
    total = len(floor) + max(len(mrows), play_n) + len(props)
    print("%s on %s: %d rooms %s" % (title, bo7map, len(rooms), names))
    if dropped_walls:
        print("220e: left out %d export-only wall-buy(s) not on the played map: %s" % (len(dropped_walls), "; ".join(dropped_walls)))
    print("floor plan %d, markers %d, props %d, play %d (doors %d, machines %d), zombie spots %d -> max live %d / budget %d"
          % (len(floor), len(mrows), len(props), play_n, len(doors), len(mach), len(zsp), total, a.budget))
    if gates:
        print("MULTIGATE-260: %d extra gates (play %d = doors %d + machines %d + gates %d)" % (len(gates), play_n, len(doors), len(mach), len(gates)))

    out = a.out or os.path.join(KRONOS, r"blackwing_rooms\scripts\zm_blackwing_%s.gsc" % key)
    ovr = None
    if pre.get("overrides"):
        with open(os.path.join(PROTO, pre["overrides"]), encoding="utf-8") as fh:
            ovr = json.load(fh)
    write_gsc(out, key, title, bo7map, origin, start_zone, has_power, floor, mrows, props, mdata, doors, mach, zsp,
              names, coordinate_transform=coordinate_transform, source_anchor_basis=anchor_basis,
              legacy=bool(pre.get("legacy_frame036")), overrides=ovr,
              extra_gsc=os.path.join(PROTO, pre["extra_gsc"]) if pre.get("extra_gsc") else None,
              play_on_call=pre.get("play_on_call"), gates=gates)
    os.makedirs(os.path.join(PROTO, "data"), exist_ok=True)
    plan_path = os.path.join(PROTO, "data", "%s_layer2_plan.json" % key)
    with open(plan_path, "w", encoding="utf-8") as fh:
        json.dump({"map": key, "bo7map": bo7map, "rooms": names, "model_map": model_map, "placements": l2plan,
                   "source_room_bounds": {room_name: dict(rooms_all[room_name]["bounds"]) for room_name in names},
                   "source_room_dimensions_preserved": True,
                   "coordinate_transform": coordinate_transform.to_dict() | {
                       "source_anchor_basis": anchor_basis,
                       "runtime_anchor_source": "bw_%s_anchor or selected host player origin" % key,
                       "runtime_alignment_verified": False,
                       "components_using_transform": ["visual_layers", "doors", "machines", "zombie_spawns", "player_start"]}},
                  fh, indent=1)
    try:
        render(os.path.join(PROTO, "%s_layout.png" % key), rooms, boxes, "%s on %s" % (title, bo7map))
    except ImportError as e:   # python -I hides the user-site Pillow; the GSC + plan are already written
        print("layout PNG skipped (%s); run without -I to draw it" % e)
    if not a.no_compile and not ACTS:
        print("compile skipped:", bw_paths.ACTS_MISSING_NOTE)
    elif not a.no_compile:
        cdir = os.path.join(os.environ.get("BO3BO7_COMPILE_DIR", os.path.join(os.environ.get("TEMP", "."), "bo3_map_to_bo7")))
        os.makedirs(cdir, exist_ok=True)
        r = _acts_run([ACTS, "gscc", "-g", "bo7", "-p", "pc", "-o", os.path.join(cdir, key), out], capture_output=True, text=True)
        print("compile:", "OK" if r.returncode == 0 else "FAILED", (r.stdout + r.stderr).strip()[-1500:])
    print("wrote", out)


# ---------------------------------------------------------------- GSC
def arr(name, rows):
    # built by append, never as an array literal: ["a", "b"] compiles key 0 as GetZero = undefined in this Kronos build
    return "%s()\n{\n    r = [];\n%s    return r;\n}\n" % (name, "".join('    r[r.size] = "%s";\n' % r for r in rows))


# Kronos links a script only if every namespaced call has its #using (else poi_reg.log: "not linked: unresolved
# import" and NOTHING in the file runs). This set is copied from loading Blackwing scripts (11-29 in-game test).
USINGS = r"""scripts\common\utility
script_4c770a9a4ad7659c
script_77dca3b46e01eb1e
script_3f8889c16399185c
script_2301d27669c5a079
scripts\common\weapon
scripts\common\callbacks
scripts\common\status_effects\effect_charm
scripts\mp\zm\systems\zm_armor
scripts\mp\zm\systems\agent_manager
script_3b64eb40368c1450
script_4e3b2b1d9542e66b
script_4fca32f463c5e4fa
script_25a8fa2ac8997425
script_3a9d7a7cfee99885
script_aa3bac81ad4fc8e
script_427ce33ec0c820cf
script_4f24ca7a470a5fa8
script_724b8f06df0c96b1
script_734dce84c468439b
script_1f6b7243f8d72fef
script_53d9b43dfecd95ed
script_681a06cc8e9fcb34
script_7b92812967b04687
script_6c2f6a14fa53759e
script_6b0663a111030b30
script_c1369b1abe9a0d1
script_8c8e132af264960
script_1ade2fa7cae9593d
scripts\common\powerups
scripts\common\values
scripts\mp\interaction
script_692b19b8e5f8f9e8
scripts\common\ai\aitypes\shared\zombie\zombie_utils
scripts\mp\zm\zm_utility
scripts\mp\zm\systems\zm_round_logic""".split("\n")

# Kronos GSC rules baked into the template below (11-28/29 in-game tests + 11-29 MAP LOAD FIX):
#  - a literal 0 comes out UNDEFINED in this acts->BO7 build (opcode GetZero), in EVERY place: values (return 0,
#    x = 0, f(0), x < 0) AND array indexes (f[0], level.players[0]) AND the first element of an array literal
#    ([a, b] / return ["row", ...] compiles key 0 as GetZero). So: int("0") for every zero, rows arrays are built by
#    append (r[r.size] = ...). All-constant vectors like (0, 0, 8) compile as GetVector and are fine.
#    The generated file must disassemble with 0 GetZero (acts gscd -a ...; grep GetZero).
#  - Kronos loses locals across a wait AND across script calls (a local set before a call is gone after it,
#    parameters too): anything that lives over a wait or a script call is on self / level.
#  - level vars set right after autoexec can be wiped: the waits re-create their counters, the main loop re-inits.
#  - no calls into other mod files (whole file "not linked"); no physicstrace / vectortoangles / getdvarstring.
#  - every dvar defaults OFF (0).
#  - every gate writes a debug line (only when its text changes): poi_reg.log through the blackwing_menu Lua ring
#    buffer (bw_bots_msg_<n> -> "computers: k1 rooms: <map> <gate>: ..."), dvar bw_<map>_dbg (last line) and
#    kronos\blackwing_rooms_dbg\state.json (nengine_store, keys "bw_<map>.<gate>").
GSC = r'''
autoexec @F@_autoexec()
{
    level thread @F@_watch();
}

// Debug trail (see the generator notes): one line per gate, only when the text changes.
@F@_log(gate, msg)
{
    level.@F@_lgg = gate;
    level.@F@_lgm = msg;
    if (!isdefined(level.@F@_lg))
    {
        level.@F@_lg = [];
    }
    if (isdefined(level.@F@_lg[level.@F@_lgg]) && level.@F@_lg[level.@F@_lgg] == level.@F@_lgm)
    {
        return;
    }
    level.@F@_lg[level.@F@_lgg] = level.@F@_lgm;
    level.@F@_lt = "k1 rooms: @KEY@ " + level.@F@_lgg + ": " + level.@F@_lgm;
    if (!isdefined(level.bw_bots_message_seq))
    {
        level.bw_bots_message_seq = int("0");
    }
    level.bw_bots_message_seq = level.bw_bots_message_seq + 1;
    setdvar("bw_bots_msg_" + (level.bw_bots_message_seq % 32), "" + level.bw_bots_message_seq + "|" + level.@F@_lt);
    setdvar("bw_bots_msg_seq", "" + level.bw_bots_message_seq);
    setdvar("@K@_dbg", level.@F@_lt);
    nengine_store_set("blackwing_rooms_dbg", "@K@." + level.@F@_lgg, level.@F@_lgm);
    nengine_store_set("blackwing_rooms_dbg", "@K@.last", level.@F@_lgg + ": " + level.@F@_lgm);
    nengine_store_set("blackwing_rooms_dbg", "@K@.time", gettime());
    nengine_store_save("blackwing_rooms_dbg", "state");
}

// "x y z" text of a vector into level.@F@_vt (no vector-to-string cast; nothing kept in a local over a call)
@F@_vs(v)
{
    level.@F@_vt = "" + int(v[int("0")]) + " " + int(v[1]) + " " + int(v[2]);
}

@F@_map_ok()
{
    level.@F@_mn = getdvar(@"mapname", "");
    if (!isdefined(level.@F@_mn))
    {
        level.@F@_mn = "";
    }
    level.@F@_ls = "";
    if (isdefined(level.script))
    {
        level.@F@_ls = "" + level.script;
    }
    level.@F@_mapok = int("0");
    if (level.@F@_mn == "@MAP@" || level.@F@_ls == "@MAP@" || getdvarint(@"@K@_anymap", int("0")) == 1)
    {
        level.@F@_mapok = int("1");
    }
}

@F@_init_state()
{
    level.@F@_props = [];
    level.@F@_on = [];
    for (level.@F@_wi = int("0"); level.@F@_wi < 3; level.@F@_wi++)
    {
        level.@F@_props[level.@F@_wi] = [];
        level.@F@_on[level.@F@_wi] = int("0");
    }
    level.@F@_play = int("0");
    level.@F@_anchored = int("0");
}

@F@_watch()
{
    @F@_log("start", "script running, waiting for level.gamemodebundle (max 20 s)");
    // wait for the game mode, but never forever (~20 s): some loads never set it for us
    level.@F@_wt = int("0");
    while (!isdefined(level.gamemodebundle))
    {
        if (!isdefined(level.@F@_wt))
        {
            level.@F@_wt = int("0");
        }
        if (level.@F@_wt >= 400)
        {
            break;
        }
        wait 0.05;
        if (isdefined(level.@F@_wt))
        {
            level.@F@_wt = level.@F@_wt + 1;
        }
    }
    if (isdefined(level.gamemodebundle))
    {
        @F@_log("mode", "gate gamemodebundle passed");
    }
    else
    {
        @F@_log("mode", "gamemodebundle never came (20 s timeout), carrying on");
    }
    @F@_init_state();
    @F@_handoff();
    for (;;)
    {
        wait 1;
        if (!isdefined(level.@F@_on) || !isdefined(level.@F@_props) || !isdefined(level.@F@_play))
        {
            @F@_log("state", "level vars were wiped - state re-made");
            @F@_init_state();
        }
        @F@_map_ok();
        if (level.@F@_mapok != 1)
        {
            @F@_log("map", "not this map (mapname '" + level.@F@_mn + "', level.script '" + level.@F@_ls + "', needs @MAP@) - idle");
            continue;
        }
        @F@_log("map", "gate map passed (mapname '" + level.@F@_mn + "', level.script '" + level.@F@_ls + "')");
        level.@F@_want_play = getdvarint(@"@K@_play", int("0"));
        level.@F@_want0 = getdvarint(@"@K@", int("0"));
        level.@F@_want1 = getdvarint(@"@K@_marks", int("0"));
        level.@F@_want2 = getdvarint(@"@K@_props", int("0"));
        if (isdefined(level.@F@_hk) && level.@F@_hk == 1)
        {
            level.@F@_want_play = int("1");   // the menu row of this map started the match
            level.@F@_want0 = int("1");
            level.@F@_want2 = int("1");
        }
        level.@F@_dv = "@K@=" + level.@F@_want0 + " @K@_marks=" + level.@F@_want1 + " @K@_props=" + level.@F@_want2 + " @K@_play=" + level.@F@_want_play;
        if (level.@F@_want0 != 1 && level.@F@_want1 != 1 && level.@F@_want2 != 1 && level.@F@_want_play != 1)
        {
            @F@_log("dvars", level.@F@_dv + " -> all OFF, nothing to build (the native-modes start should have set them to 1)");
        }
        else
        {
            @F@_log("dvars", "gate dvars passed: " + level.@F@_dv);
        }
        @F@_layer(int("0"), level.@F@_want0);
        if (level.@F@_want_play == 1)
        {
            @F@_layer(1, int("0"));
        }
        else
        {
            @F@_layer(1, level.@F@_want1);
        }
        @F@_layer(2, level.@F@_want2);
        if (level.@F@_want_play == 1 && level.@F@_play != 1)
        {
            @F@_play_on();
        }
        else if (level.@F@_want_play != 1 && level.@F@_play == 1)
        {
            @F@_play_off();
        }
        if (!level.@F@_on[int("0")] && !level.@F@_on[1] && !level.@F@_on[2] && level.@F@_play != 1)
        {
            level.@F@_anchored = int("0");
        }
    }
}

// STATION-HANDOFF-1222: a menu row can not hand plain dvars to the match; it writes bwrooms=<key> into kronos_bo6_var, which survives
// the map load. Read once at the match start. Same reader as MUSTAFAR-NOT-BUILT-340 (there it was added by hand).
@F@_handoff()
{
    level.@F@_hk = int("0");
    level.@F@_hp = strtok(getdvar(@"kronos_bo6_var", ""), ";");
    for (level.@F@_hi = int("0"); level.@F@_hi < level.@F@_hp.size; level.@F@_hi++)
    {
        level.@F@_hkv = strtok(level.@F@_hp[level.@F@_hi], "=");
        if (level.@F@_hkv.size == 2 && level.@F@_hkv[int("0")] == "bwrooms" && level.@F@_hkv[1] == "@KEY@")
        {
            level.@F@_hk = int("1");
        }
    }
    @F@_log("handoff", "kronos_bo6_var bwrooms=@KEY@: " + level.@F@_hk);
}

@F@_layer(idx, want)
{
    if (want == 1 && !level.@F@_on[idx])
    {
        @F@_spawn(idx);
    }
    else if (want != 1 && level.@F@_on[idx])
    {
        @F@_clear(idx);
    }
}

@F@_set_anchor()
{
    if (level.@F@_anchored)
    {
        return;
    }
    level.@F@_a = getdvar(@"@K@_anchor", "");
    if (isdefined(level.@F@_a) && level.@F@_a != "" && level.@F@_a != "player")
    {
        level.@F@_af = strtok(level.@F@_a, " ");
        if (level.@F@_af.size >= 3)
        {
            level.@F@_base = (float(level.@F@_af[int("0")]), float(level.@F@_af[1]), float(level.@F@_af[2]));
            level.@F@_anchored = int("1");
            @F@_vs(level.@F@_base);
            @F@_log("anchor", "gate anchor passed: dvar @K@_anchor " + level.@F@_vt);
            return;
        }
    }
    if (!isdefined(level.players) || level.players.size < 1)
    {
        @F@_log("anchor", "waiting: no players yet");
        return;
    }
    level.@F@_host = level.players[int("0")];
    if (!isdefined(level.@F@_host))
    {
        @F@_log("anchor", "waiting: level.players[0] not defined");
        return;
    }
    // 11-29 test: the first layer used to anchor during the intro cutscene (player not spawned yet), far from the
    // play space, so nothing was visible. Wait for a live host in "playing" state for 5 s in a row (after 45 s alive
    // any sessionstate is accepted, so an unexpected BO7 state name cannot block the build forever).
    if (!isalive(level.@F@_host))
    {
        level.@F@_alive_t = undefined;
        level.@F@_play_t = undefined;
        @F@_log("anchor", "waiting: host not alive yet");
        return;
    }
    if (!isdefined(level.@F@_alive_t))
    {
        level.@F@_alive_t = gettime();
    }
    level.@F@_ss = "undefined";
    if (isdefined(level.@F@_host.sessionstate))
    {
        level.@F@_ss = "" + level.@F@_host.sessionstate;
    }
    if (level.@F@_ss != "playing" && gettime() - level.@F@_alive_t < 45000)
    {
        level.@F@_play_t = undefined;
        @F@_log("anchor", "waiting: host alive, sessionstate '" + level.@F@_ss + "' (needs 'playing'; any state after 45 s alive)");
        return;
    }
    if (!isdefined(level.@F@_play_t))
    {
        level.@F@_play_t = gettime();
        @F@_log("anchor", "host alive, sessionstate '" + level.@F@_ss + "' - anchoring in 5 s");
    }
    if (gettime() - level.@F@_play_t < 5000)
    {
        return;
    }
    level.@F@_base = level.@F@_host.origin;
    level.@F@_anchored = int("1");
    @F@_vs(level.@F@_base);
    @F@_log("anchor", "gate anchor passed: host position " + level.@F@_vt + " (sessionstate '" + level.@F@_ss + "')");
}

@F@_spawn(idx)
{
    level.@F@_si = idx;
    @F@_set_anchor();
    if (!level.@F@_anchored)
    {
        return;
    }
    if (level.@F@_si == int("0"))
    {
        level.@F@_rows = @F@_floor_rows();
    }
    else if (level.@F@_si == 1)
    {
        level.@F@_rows = @F@_mark_rows();
    }
    else
    {
        level.@F@_rows = @F@_prop_rows();
    }
    @F@_vs(level.@F@_base);
    @F@_log("layer" + level.@F@_si, "spawning " + level.@F@_rows.size + " props at " + level.@F@_vt);
    level.@F@_props[level.@F@_si] = [];
    level.@F@_nfail = int("0");
    for (level.@F@_ri2 = int("0"); level.@F@_ri2 < level.@F@_rows.size; level.@F@_ri2++)
    {
        level.@F@_f = strtok(level.@F@_rows[level.@F@_ri2], ",");
        level.@F@_m = spawn("script_model", level.@F@_base + (float(level.@F@_f[1]), float(level.@F@_f[2]), float(level.@F@_f[3])));
        if (!isdefined(level.@F@_m))
        {
            level.@F@_nfail++;
            continue;
        }
        level.@F@_m setmodel(level.@F@_f[int("0")]);
        level.@F@_m.angles = (float(level.@F@_f[4]), float(level.@F@_f[5]), float(level.@F@_f[6]));
        if (float(level.@F@_f[7]) != 1)
        {
            level.@F@_m setscale(float(level.@F@_f[7]));
        }
        if (level.@F@_si != 1)
        {
            level.@F@_m solid();
        }
        level.@F@_props[level.@F@_si][level.@F@_props[level.@F@_si].size] = level.@F@_m;
    }
    level.@F@_on[level.@F@_si] = 1;
    @F@_vs(level.@F@_base);
    @F@_log("layer" + level.@F@_si, "spawned " + level.@F@_props[level.@F@_si].size + " of " + level.@F@_rows.size + " props (" + level.@F@_nfail + " spawn() failed) at " + level.@F@_vt);
    iprintln("[@T@] layer " + level.@F@_si + ": spawned " + level.@F@_props[level.@F@_si].size + " props");
}

@F@_clear(idx)
{
    level.@F@_ci = idx;
    foreach (m in level.@F@_props[level.@F@_ci])
    {
        if (isdefined(m))
        {
            m delete();
        }
    }
    level.@F@_props[level.@F@_ci] = [];
    level.@F@_on[level.@F@_ci] = int("0");
    @F@_log("layer" + level.@F@_ci, "cleared");
    iprintln("[@T@] layer " + level.@F@_ci + " cleared");
}

// ------------------------------------------------------------ PLAYABLE layer (bw_@K@_play)
@F@_play_on()
{
    @F@_set_anchor();
    if (!level.@F@_anchored)
    {
        return;
    }
    level.@F@_start = level.@F@_base + @START_OFFSET@;
    level.@F@_power = int("@POWER0@");
    level.@F@_zopen = [];
    level.@F@_zopen["@START_ZONE@"] = 1;
    level.@F@_ents = [];
    level.@F@_rows = @F@_door_rows();
    for (level.@F@_ri2 = int("0"); level.@F@_ri2 < level.@F@_rows.size; level.@F@_ri2++)
    {
        level.@F@_f = strtok(level.@F@_rows[level.@F@_ri2], ",");
        level.@F@_m = spawn("script_model", level.@F@_base + (float(level.@F@_f[3]), float(level.@F@_f[4]), float(level.@F@_f[5])));
        if (!isdefined(level.@F@_m))
        {
            continue;
        }
        level.@F@_m setmodel("@DOOR@");
        if (float("@UNIT_SCALE@") != 1)
        {
            level.@F@_m setscale(float("@UNIT_SCALE@"));
        }
        level.@F@_m.angles = (int("0"), float(level.@F@_f[6]), int("0"));
        level.@F@_m solid();
        level.@F@_m.@F@_kind = "door";
        level.@F@_m.@F@_cost = int(level.@F@_f[int("0")]);
        level.@F@_m.@F@_za = level.@F@_f[1];
        level.@F@_m.@F@_zb = level.@F@_f[2];
        level.@F@_m.@F@_hint = "^3USE^7: open door  ^5" + level.@F@_f[int("0")] + " Essence";
        level.@F@_ents[level.@F@_ents.size] = level.@F@_m;
    }
    level.@F@_rows = @F@_machine_rows();
    for (level.@F@_ri2 = int("0"); level.@F@_ri2 < level.@F@_rows.size; level.@F@_ri2++)
    {
        level.@F@_f = strtok(level.@F@_rows[level.@F@_ri2], ",");
        level.@F@_m = spawn("script_model", level.@F@_base + (float(level.@F@_f[4]), float(level.@F@_f[5]), float(level.@F@_f[6])));
        if (!isdefined(level.@F@_m))
        {
            continue;
        }
        level.@F@_m setmodel(level.@F@_f[7]);
        if (float("@UNIT_SCALE@") != 1)
        {
            level.@F@_m setscale(float("@UNIT_SCALE@"));
        }
        level.@F@_m.angles = (int("0"), float("@MAP_YAW@"), int("0"));
        level.@F@_m solid();
        level.@F@_m.@F@_kind = level.@F@_f[int("0")];
        level.@F@_m.@F@_what = level.@F@_f[1];
        level.@F@_m.@F@_cost = int(level.@F@_f[2]);
        level.@F@_m.@F@_zone = level.@F@_f[3];
        if (level.@F@_f[int("0")] == "perk")
        {
            level.@F@_m.@F@_hint = "^3USE^7: perk " + level.@F@_f[8] + " (Blackwing perk shop price)";
        }
        else if (level.@F@_f[int("0")] == "power")
        {
            level.@F@_m.@F@_hint = "^3USE^7: turn the power on";
        }
        else
        {
            level.@F@_m.@F@_hint = "^3USE^7: " + level.@F@_f[8] + "  ^5" + level.@F@_f[2] + " Essence";
        }
        level.@F@_ents[level.@F@_ents.size] = level.@F@_m;
    }
    level.@F@_rows = @F@_zspawn_rows();
    level.@F@_zs_pos = [];
    level.@F@_zs_zone = [];
    for (level.@F@_ri2 = int("0"); level.@F@_ri2 < level.@F@_rows.size; level.@F@_ri2++)
    {
        level.@F@_f = strtok(level.@F@_rows[level.@F@_ri2], ",");
        level.@F@_zs_zone[level.@F@_zs_zone.size] = level.@F@_f[int("0")];
        level.@F@_zs_pos[level.@F@_zs_pos.size] = level.@F@_base + (float(level.@F@_f[1]), float(level.@F@_f[2]), float(level.@F@_f[3]));
    }
    @F@_rebuild_spots();
    for (level.@F@_ri2 = int("0"); level.@F@_ri2 < level.players.size; level.@F@_ri2++)
    {
        if (isdefined(level.players[level.@F@_ri2]))
        {
            level.players[level.@F@_ri2].@F@_in = undefined;
        }
    }
    level.@F@_play = int("1");
    level thread @F@_play_tick();
    level thread @F@_zombie_tick();
    @F@_vs(level.@F@_start);
    @F@_log("play", "PLAY layer on: " + level.@F@_ents.size + " doors/machines, " + level.@F@_zs_pos.size + " zombie spots, " + level.@F@_spots.size + " open now, start " + level.@F@_vt);
    iprintln("[@T@] PLAY layer on: " + level.@F@_ents.size + " doors/machines, " + level.@F@_zs_pos.size + " zombie spots");
}

@F@_play_off()
{
    level.@F@_play = int("0");
    foreach (m in level.@F@_ents)
    {
        if (isdefined(m))
        {
            m delete();
        }
    }
    level.@F@_ents = [];
    @F@_log("play", "PLAY layer off");
    iprintln("[@T@] PLAY layer off");
}

@F@_rebuild_spots()
{
    level.@F@_spots = [];
    for (level.@F@_ri = int("0"); level.@F@_ri < level.@F@_zs_pos.size; level.@F@_ri++)
    {
        if (isdefined(level.@F@_zopen[level.@F@_zs_zone[level.@F@_ri]]))
        {
            level.@F@_spots[level.@F@_spots.size] = level.@F@_zs_pos[level.@F@_ri];
        }
    }
}

@F@_play_tick()
{
    // index loops on level fields: "p thread @F@_use()" is a script call, and Kronos drops locals (foreach
    // state included) across script calls
    while (level.@F@_play == 1)
    {
        wait 0.2;
        if (!isdefined(level.players))
        {
            continue;
        }
        for (level.@F@_pi = int("0"); level.@F@_pi < level.players.size; level.@F@_pi++)
        {
            level.@F@_p = level.players[level.@F@_pi];
            if (!isdefined(level.@F@_p))
            {
                continue;
            }
            if (!isalive(level.@F@_p))
            {
                level.@F@_p.@F@_dead = 1;
                continue;
            }
            if (!isdefined(level.@F@_p.@F@_in) || isdefined(level.@F@_p.@F@_dead))
            {
                level.@F@_p.@F@_in = 1;
                level.@F@_p.@F@_dead = undefined;
                level.@F@_p setorigin(level.@F@_start + (level.@F@_pi * @PLAYER_STEP_X@, level.@F@_pi * @PLAYER_STEP_Y@, @PLAYER_HEIGHT@));
                continue;
            }
            level.@F@_near = undefined;
            for (level.@F@_ei = int("0"); level.@F@_ei < level.@F@_ents.size; level.@F@_ei++)
            {
                level.@F@_em = level.@F@_ents[level.@F@_ei];
                if (!isdefined(level.@F@_em))
                {
                    continue;
                }
                if (distance2dsquared(level.@F@_p.origin, level.@F@_em.origin) < @INTERACT_RADIUS_SQ@ && level.@F@_p.origin[2] - level.@F@_em.origin[2] < @INTERACT_HEIGHT@ && level.@F@_em.origin[2] - level.@F@_p.origin[2] < @INTERACT_HEIGHT@)
                {
                    level.@F@_near = level.@F@_em;
                    break;
                }
            }
            if (!isdefined(level.@F@_near))
            {
                level.@F@_p.@F@_hinted = undefined;
                level.@F@_p.@F@_held = undefined;
                continue;
            }
            if (!isdefined(level.@F@_p.@F@_hinted) || level.@F@_p.@F@_hinted != level.@F@_near)
            {
                level.@F@_p.@F@_hinted = level.@F@_near;
                level.@F@_p iprintlnbold(level.@F@_near.@F@_hint);
            }
            if (!level.@F@_p usebuttonpressed())
            {
                level.@F@_p.@F@_held = undefined;
                continue;
            }
            if (isdefined(level.@F@_p.@F@_held) || isdefined(level.@F@_p.@F@_busy))
            {
                continue;
            }
            level.@F@_p.@F@_held = 1;
            level.@F@_p.@F@_um = level.@F@_near;
            level.@F@_p thread @F@_use();
        }
    }
}

// self = player. 1 = may buy now; sets self.@F@_c to the gum price (500 / 1000 / 2000, 3 a round).
// Gums come from blackwing_menu (level.bw_gum_on, dvar bw_gum_cmd "give|random"), which gives to the HOST only -> others refused.
@F@_gumok()
{
    if (!isdefined(level.bw_gum_on) || !level.bw_gum_on)
    {
        self iprintlnbold("^1GobbleGum is off");
        return int("0");
    }
    if (!self ishost())
    {
        self iprintlnbold("^1GobbleGum: host only for now");
        return int("0");
    }
    level.@F@_gr = int("0");
    if (isdefined(level.round_number))
    {
        level.@F@_gr = level.round_number;
    }
    if (!isdefined(self.@F@_gq) || self.@F@_gq != level.@F@_gr)
    {
        self.@F@_gq = level.@F@_gr;
        self.@F@_gn = int("0");
    }
    if (self.@F@_gn >= 3)
    {
        self iprintlnbold("^1No more gums this round");
        return int("0");
    }
    self.@F@_c = 500;
    if (self.@F@_gn == 1)
    {
        self.@F@_c = 1000;
    }
    if (self.@F@_gn >= 2)
    {
        self.@F@_c = 2000;
    }
    return 1;
}

// self = player. Every value lives on self / level: Kronos GSC loses locals across a wait.
@F@_use()
{
    self.@F@_busy = 1;
    self.@F@_k = self.@F@_um.@F@_kind;
    self.@F@_c = self.@F@_um.@F@_cost;
    if ((self.@F@_k == "perk" || self.@F@_k == "pap") && level.@F@_power != 1)
    {
        self iprintlnbold("^1Turn the power on first");
        self.@F@_busy = undefined;
        return;
    }
    if (self.@F@_k == "power")
    {
        level.@F@_power = int("1");
        iprintlnbold("^3[@T@]^7 Power is ON");
        self.@F@_um delete();
        self.@F@_busy = undefined;
        return;
    }
    if (self.@F@_k == "perk")
    {
        setdvar("bw_perk_cmd", "buyfor|" + self getentitynumber() + "|" + self.@F@_um.@F@_what + "|" + gettime());
        wait 1;
        self.@F@_busy = undefined;
        return;
    }
    // STATION-GUM-018 (Claude 6, 12-07): GobbleGum soft-linked to blackwing_menu (same rules as own maps ENGINE-MACHINES-013)
    if (self.@F@_k == "gum" && self @F@_gumok() < 1)
    {
        self.@F@_busy = undefined;
        return;
    }
    self.@F@_pts = self namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (!isdefined(self.@F@_pts) || self.@F@_pts < self.@F@_c)
    {
        self iprintlnbold("^1Need " + self.@F@_c + " Essence");
        self.@F@_busy = undefined;
        return;
    }
    self namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(self.@F@_pts - self.@F@_c);
    if (self.@F@_k == "door")
    {
        level.@F@_zopen[self.@F@_um.@F@_za] = 1;
        level.@F@_zopen[self.@F@_um.@F@_zb] = 1;
        self.@F@_um delete();
        @F@_rebuild_spots();
        iprintln("[@T@] door opened");
    }
    else if (self.@F@_k == "wallbuy")
    {
        self.@F@_wn = self.@F@_um.@F@_what;
        self @F@_give();
    }
    else if (self.@F@_k == "box")
    {
        level.@F@_boxl = strtok("@BOXW@", " ");
        self.@F@_wn = level.@F@_boxl[randomint(level.@F@_boxl.size)];
@BOXWW@        self iprintlnbold("Mystery Box: " + self.@F@_wn);
        self @F@_give();
    }
    else if (self.@F@_k == "gum")
    {
        self.@F@_gn = self.@F@_gn + 1;
        setdvar("bw_gum_cmd", "give|random");
        self iprintlnbold("GobbleGum");
    }
    else if (self.@F@_k == "pap")
    {
        self @F@_pap();
    }
    wait 0.5;
    self.@F@_busy = undefined;
}

@F@_refund()
{
    self.@F@_pts = self namespace_c40c7bec6c50de09::function_8f0a9502ff7321a();
    if (isdefined(self.@F@_pts))
    {
        self namespace_c40c7bec6c50de09::function_40dc4b206b63ac2e(self.@F@_pts + self.@F@_c);
    }
}

@F@_build()
{
    self.@F@_wb = weapon::buildweapon(self.@F@_wn, getweapondefaultattachments(self.@F@_wn));
}

@F@_give()
{
    self.@F@_wb = undefined;
    self thread @F@_build();
    waitframe();
    waitframe();
    if (!isdefined(self.@F@_wb) || isnullweapon(self.@F@_wb))
    {
        self iprintlnbold("^1could not build " + self.@F@_wn + " (refunded)");
        self @F@_refund();
        return;
    }
    // built by append: an array literal [w] compiles its key as a literal 0 (undefined in this build)
    self.@F@_wl = [];
    self.@F@_wl[self.@F@_wl.size] = self.@F@_wb;
    self loadweaponsforplayer(self.@F@_wl, 1);
    for (self.@F@_wt = int("0"); self.@F@_wt < 30; self.@F@_wt++)
    {
        if (self hasloadedviewweapons(self.@F@_wl))
        {
            break;
        }
        wait 0.1;
    }
    self.@F@_pr = self getweaponslistprimaries();
    if (isdefined(self.@F@_pr) && self.@F@_pr.size >= 3)
    {
        self.@F@_wold = self getcurrentweapon();
        if (isdefined(self.@F@_wold) && !isnullweapon(self.@F@_wold))
        {
            self takeweapon(self.@F@_wold);
            wait 0.1;
        }
    }
    self giveweapon(self.@F@_wb, undefined, int("0"), -1, int("0"));
    self assignweaponprimaryslot(self.@F@_wb);
    self switchtoweapon(self.@F@_wb);
    self givemaxammo(self.@F@_wb);
}

@F@_pap_call()
{
    self.@F@_pnew = self utility::callsharedfunc(#"pack_a_punch", #"pap_weapon", self.@F@_pg, self.@F@_pl, int("0"), undefined, undefined, int("0"), int("0"), self.@F@_pt);
}

@F@_pap()
{
    self.@F@_pg = self getcurrentweapon();
    if (!isdefined(self.@F@_pg) || isnullweapon(self.@F@_pg))
    {
        self iprintlnbold("^1no gun to Pack-a-Punch (refunded)");
        self @F@_refund();
        return;
    }
    self.@F@_pl = self utility::callsharedfunc(#"pack_a_punch", #"get_pap_level", self.@F@_pg);
    if (!isdefined(self.@F@_pl) || self.@F@_pl < int("0"))
    {
        self.@F@_pl = int("0");
    }
    if (self.@F@_pl >= 3)
    {
        self iprintlnbold("already max Pack-a-Punch (refunded)");
        self @F@_refund();
        return;
    }
    self.@F@_pt = self.@F@_pl;
    self.@F@_pt++;
    self.@F@_pnew = undefined;
    self thread @F@_pap_call();
    waitframe();
    waitframe();
    if (!isdefined(self.@F@_pnew) || isnullweapon(self.@F@_pnew))
    {
        self iprintlnbold("^1Pack-a-Punch failed (refunded)");
        self @F@_refund();
        return;
    }
    self assignweaponprimaryslot(self.@F@_pnew);
    self switchtoweapon(self.@F@_pnew);
    self givemaxammo(self.@F@_pnew);
    self iprintlnbold("Pack-a-Punch " + self.@F@_pt);
}

// New zombies are moved to our spawn spots in open zones (nearest navmesh point; skipped if none).
@F@_zombie_tick()
{
    while (level.@F@_play == 1)
    {
        wait 0.5;
        if (level.@F@_spots.size == int("0"))
        {
            continue;
        }
        if (isdefined(level.zombie_team))
        {
            level.@F@_ai = getaiarray(level.zombie_team);
        }
        else
        {
            level.@F@_ai = getaiarray("team_two_hundred");
        }
        for (level.@F@_ai_i = int("0"); level.@F@_ai_i < level.@F@_ai.size; level.@F@_ai_i++)
        {
            ai = level.@F@_ai[level.@F@_ai_i];
            if (!isdefined(ai) || !isalive(ai) || isdefined(ai.@F@_moved))
            {
                continue;
            }
            ai.@F@_moved = 1;
            spot = level.@F@_spots[randomint(level.@F@_spots.size)];
            nav = getclosestpointonnavmesh(spot);
            if (!isdefined(nav) || distance2d(nav, spot) > 160 || abs(nav[2] - spot[2]) > 96)
            {
                continue;   // STATION-HANDOFF-1222: no host navmesh at this spot, the zombie stays at the host's own spawn
            }
            ai forceteleport(nav + (0, 0, @PLAYER_HEIGHT@), (int("0"), randomint(360), int("0")));
        }
    }
}

'''


def write_gsc(out, key, title, bo7map, origin, start_zone, has_power, floor, mrows, props, mdata, doors, mach, zsp, names,
              *, coordinate_transform=None, source_anchor_basis="unspecified", legacy=False, overrides=None,
              extra_gsc=None, play_on_call=None, gates=None):
    F = "bw_" + key
    if overrides and overrides.get("extra_floor_rows"):   # STATION-DECK-FIX: extra deck rows as data (Claude 5 STATION-DECKS-251)
        floor = list(floor) + [r for r in overrides["extra_floor_rows"] if not r.startswith("_")]   # before the header counts
    coordinate_transform = coordinate_transform or build_coordinate_transform(origin)
    start_offset = coordinate_transform.transform_point(origin)
    hdr = """// zm_blackwing_%(k)s.gsc  (GENERATED by blackwing_bo7_prototype/tools/bo3_map_to_bo7.py - do not hand edit)
// %(t)s (BO3) rebuilt from BO7 props on top of %(map)s, in switchable layers. Self-contained: no calls into other mod files.
// Only runs on %(map)s (set bw_%(k)s_anymap 1 to allow any map). Console / menu dvars:
//   set bw_%(k)s 1          layer 1 FLOOR PLAN: %(n1)d props (floors at the real room sizes + edge posts)
//   set bw_%(k)s_marks 1    gameplay markers (look only): %(n2)d props
//   set bw_%(k)s_props 1    layer 2 look-alike props: %(n3)d props
//   set bw_%(k)s_play 1     PLAYABLE: %(nd)d buyable doors + %(nm)d use points (perk/wall-buy/box/PaP/power), %(nz)d zombie spots;
//                           teleports players to the start (and on respawn), moves new zombies to open-zone spots
//                           (marks layer is switched off while play is on)
//   set <dvar> 0            removes that layer
//   set bw_%(k)s_anchor "x y z"   world spot for the shared BO3 map anchor (default: host position, read once the host has been
//                                 alive + "playing" for 5 s - not during the intro; set all layers 0 to re-anchor).
//                                 The shared position offset is applied to the full layout, including the player start. Pick a flat
//                                 spot with navmesh around the transformed start point.
// Shared transform: yaw %(yaw)g degrees, unit scale %(scale)g, position offset %(offset)s; all locations use this transform.
// Source anchor basis: %(anchor_basis)s.
// Rooms (%(nr)d): %(rooms)s
// Row: model,dx,dy,dz,pitch,yaw,roll,scale  (shared-transform offset from source anchor (%(ox)g,%(oy)g,%(oz)g)).
// Door rows: cost,zone_a,zone_b,dx,dy,dz,yaw.  Machine rows: kind,what,cost,zone,dx,dy,dz,model,label.
// Zombie spot rows: zone,dx,dy,dz.  Gameplay data rows: kind,what,dx,dy,dz.
""" % dict(k=key, t=title, map=bo7map, n1=len(floor), n2=len(mrows), n3=len(props), nd=len(doors), nm=len(mach),
           nz=len(zsp), nr=len(names), rooms=" ".join(names), ox=coordinate_transform.source_origin[0],
           oy=coordinate_transform.source_origin[1], oz=coordinate_transform.source_origin[2],
           yaw=coordinate_transform.yaw_degrees, scale=coordinate_transform.unit_scale,
           offset=coordinate_transform.position_offset, anchor_basis=source_anchor_basis)
    body = (GSC.replace("level.@F@_pi * @PLAYER_STEP_X@", "@PLAYER_STEP_X_EXPR@").replace("level.@F@_pi * @PLAYER_STEP_Y@", "@PLAYER_STEP_Y_EXPR@").replace("@F@", F).replace("@K@", "bw_" + key).replace("@MAP@", bo7map).replace("@T@", title).replace("@KEY@", key)
            .replace("@DOOR@", DOOR).replace("@START_ZONE@", start_zone).replace("@POWER0@", "0" if has_power else "1")
            .replace("@BOXW@", " ".join(box_weapons_for(key))).replace("@BOXWW@", box_ww_gsc(F, key))
            .replace("@UNIT_SCALE@", _gsc_number(coordinate_transform.unit_scale))
            .replace("@MAP_YAW@", _gsc_number(coordinate_transform.yaw_degrees))
            .replace("@START_OFFSET@", "(%s, %s, %s)" % tuple(_gsc_number(v) for v in start_offset))
            .replace("@PLAYER_STEP_X_EXPR@", _step_expr(F, coordinate_transform.transform_vector((48, 0, 0))[0]))   # 242b
            .replace("@PLAYER_STEP_Y_EXPR@", _step_expr(F, coordinate_transform.transform_vector((48, 0, 0))[1]))
            .replace("@PLAYER_HEIGHT@", _gsc_number(8 * coordinate_transform.unit_scale))
            .replace("@INTERACT_RADIUS_SQ@", _gsc_number((96 * coordinate_transform.unit_scale) ** 2))
            .replace("@INTERACT_HEIGHT@", _gsc_number(120 * coordinate_transform.unit_scale)))
    if legacy:
        hdr, body = _legacy_frame036(hdr, body, F)
        # 2y form writes a half turn as 180 (the shared transform yields -180)
        props = [",".join(f[:5] + ["180"] + f[6:]) if len(f) > 5 and f[5] == "-180" else r
                 for r, f in ((r, r.split(",")) for r in props)]
    if overrides:
        mach, mdata, mrows = apply_row_overrides(overrides, mach, mdata, mrows)
        body, doors, zsp, mach = apply_station_overrides(overrides, F, title, start_zone, body, doors, zsp, mach)
    if play_on_call:
        hook = '    level.%s_play = int("1");\n' % F
        assert body.count(hook) == 1, "play_on hook point not found"
        body = body.replace(hook, hook + "    %s_%s();\n" % (F, play_on_call))
    if gates:
        body = _multigate_gsc(body, F, title)
    uses = "".join("#using %s;\n" % u for u in USINGS) + "\n"
    src = uses + hdr + body + "\n".join([arr(F + "_floor_rows", floor), arr(F + "_mark_rows", mrows), arr(F + "_prop_rows", props),
                                  arr(F + "_door_rows", doors), arr(F + "_machine_rows", mach), arr(F + "_zspawn_rows", zsp),
                                  arr(F + "_gameplay_rows", mdata)] + ([arr(F + "_gate_rows", gates)] if gates else []))
    if extra_gsc:
        with open(extra_gsc, encoding="utf-8", newline="") as fh:
            src += fh.read()
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(src)


def render(path, rooms, boxes, label):
    from PIL import Image, ImageDraw
    xs = [v for d in rooms.values() for v in (d["bounds"]["x0"], d["bounds"]["x1"])]
    ys = [v for d in rooms.values() for v in (d["bounds"]["y0"], d["bounds"]["y1"])]
    X0, X1, Y0, Y1 = min(xs) - 200, max(xs) + 200, min(ys) - 200, max(ys) + 200
    S = min(0.12, 2400.0 / max(X1 - X0, Y1 - Y0)); W, H = int((X1 - X0) * S), int((Y1 - Y0) * S)
    im = Image.new("RGB", (W + 260, max(H, 320)), (24, 18, 16)); g = ImageDraw.Draw(im)
    P = lambda x, y: ((x - X0) * S, (Y1 - y) * S)
    for n, d in rooms.items():
        b = d["bounds"]; g.rectangle([P(b["x0"], b["y1"]), P(b["x1"], b["y0"])], outline=(255, 120, 40), width=3)
        g.text(P(b["x0"] + 20, b["y1"] - 20), n, fill=(255, 200, 120))
    col = {"floor": (110, 110, 120), "post": (200, 200, 200), "door": (255, 60, 60), "perk": (60, 200, 255), "wallbuy": (80, 255, 80),
           "box": (255, 255, 60), "pap": (200, 60, 255), "power": (255, 160, 0), "start": (255, 255, 255), "zspawn": (160, 40, 40),
           "gum": (255, 105, 180)}   # STATION-113-FAILS: GUM-018 marker colour (render KeyError)
    for k, a, b2, c, d2 in sorted(boxes, key=lambda t: t[0] != "floor"):
        g.rectangle([P(a, d2), P(c, b2)], outline=col[k], fill=None if k == "floor" else col[k])
    for i, (k, c) in enumerate(col.items()):
        g.rectangle([W + 20, 20 + i * 24, W + 36, 36 + i * 24], fill=c); g.text((W + 44, 22 + i * 24), k, fill=(255, 255, 255))
    g.text((W + 20, 20 + len(col) * 24 + 10), label + "\nnorth = up, BO3 coords", fill=(255, 255, 255))
    im.save(path)


if __name__ == "__main__":
    main()
