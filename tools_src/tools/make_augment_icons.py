#!/usr/bin/env python3
"""Blackwing Station: icon pictures for our rows on BO7's Augments page (owner 11-29: "real photos and not just blocks").
One 256 x 256 PNG per perk (blackwing_perks_data_post.lua), ammo mod and field upgrade (AMMO / FIELD tables of
blackwing_augments_post.lua, read only) plus the research-slot symbols:
    bw_aug_perk_<perk_id>.png   bw_aug_ammo_<id>.png   bw_aug_field_<id>.png   bw_aug_slot_<kind>.png
A round emblem in the item's colour. The picture in the middle is either our existing art (the rich perk badges in
kronos\\mods\\blackwing_menu\\images) or one of OUR OWN vector symbols from augment_symbols.py (plain shapes drawn in code).
No font and no emoji is used for any icon (11-29: the first set drew its symbols from the Windows emoji font, which is
Microsoft's design, so it was replaced; this script cannot do that any more). Nothing is downloaded.
An existing file is skipped and listed, unless --overwrite is given: then the vector-symbol icons are drawn again under
the same names. An icon that reuses our existing art is never overwritten.
Usage:  py -3.12 make_augment_icons.py <out_dir> [--manifest icons.json] [--added added.txt] [--only id,id]
                                                 [--overwrite] [--contact sheet.png]
Needs Pillow (py -3.12 has it)."""
import json, os, re, sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import augment_symbols

try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bw_paths
    KRONOS = bw_paths.kronos()
    WORKBENCH = bw_paths.workbench()
except ImportError:
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
    WORKBENCH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD = os.path.join(KRONOS, "mods", "blackwing_menu")
PERK_LUA = os.path.join(MOD, "lua", "blackwing_perks_data_post.lua")
AUG_LUA = os.path.join(MOD, "lua", "blackwing_augments_post.lua")
MOD_IMAGES = os.path.join(MOD, "images")
S = 512          # drawn at 512, saved at 256
OUT = 256

# perks whose existing picture is real art (not a letter block / shared plain symbol): reused in the middle of the emblem
REUSE = """teleport_shock hound_hunter mainframe_surge projectionist lava_boots firefly hound_tamer napalm_skin dragon_scale
phd_slider ethereal_razor dying_wish stone_cold bandolier_bandit blaze_phase blood_wolf death_perception winters_wail
zombshell widows_wine tombstone vulture_aid wisp_tea melee_macchiato elemental_pop phd_flopper electric_cherry timeslip
victorious_tortoise obsidian_skin ember_rounds slappy_taffy paladin_porter shifting_sherbet slip_trail""".split()

# one symbol per perk: a name in augment_symbols.py (our own vector art). "main+badge" adds a small second symbol.
PERK_SYMBOL = {
    "headhunter": "target", "steady_hands": "hand", "second_wind": "wind", "fat_wallet": "wallet", "iron_skin": "plate_armor",
    "trap_master": "trap", "wunder_charge": "charge", "spotlight": "spotlight", "crawler_crusher": "stomp", "encore": "mask",
    "intermission": "popcorn", "straitjacket": "straps", "shock_collar": "collar", "padded_cell": "cushion", "live_wire": "plug",
    "night_shift": "moon", "bus_fare": "bus", "road_runner": "road", "town_hero": "medal", "bank_job": "bank",
    "electric_cherry_cell": "bars", "afterlife": "ghost", "warden_key": "key", "tommy_gun": "drum", "shank": "knife",
    "vertigo": "spiral", "high_rise": "tower", "lift_music": "note", "climber": "peak", "penthouse": "glass",
    "sea_legs": "anchor", "ice_blood": "icecube", "harpoon": "trident", "shipwreck": "ship", "beacon": "lighthouse",
    "wildcard_luck": "card", "tough_hide": "scales", "quick_feet": "sneaker", "hard_hitter": "fist", "second_helping": "plate",
    "mud_boots": "mudboot", "leech": "worm", "hut_warden": "hut", "monkey_business": "monkey", "low_gravity": "balloon",
    "launch_ready": "rocket", "cosmic_ray": "comet", "countdown": "stopwatch", "monk_spirit": "lotus", "sure_footed": "footprints",
    "spike_trap": "spikes", "shrine_gold": "gate", "thin_air": "cloud", "hacker_kit": "terminal", "airlock": "hatch",
    "moon_walker": "cratermoon", "dark_side": "eclipse", "trench_coat": "coat", "mud_runner": "runner", "crusader": "swords",
    "dig_site": "pickaxe", "shellshock": "shell", "barricade": "barricade", "first_night": "candle", "bunker_rat": "rat",
    "last_round": "bullet", "dawn": "sunrise", "smoke_and_mirrors": "mirror", "night_fare": "taxi", "back_alley": "cat",
    "racketeer": "chips", "street_runner": "skateboard", "castle_guard": "castle", "bow_hand": "bow", "rampart": "rampart",
    "knights_toll": "coins", "jungle_skin": "leaf", "spore_eater": "mushroom", "water_runner": "wave", "bug_zapper": "bug",
    "lab_rat": "testtubes", "flak_vest": "vest", "winter_coat": "coat+snowflake", "sniper_nest": "scope", "supply_line": "crate",
    "red_army": "star", "world_walker": "globe", "rift_skin": "planet", "shard_power": "crystal", "keepers_gift": "gift",
    "void_touch": "galaxy", "blast_dampener": "mute", "rear_guard": "helmet", "midi_chlorian_tonic": "dna", "sith_rage": "demon",
    "vibro_edge": "vibro", "hyperdrive_cola": "warp", "deep_pockets": "pocket", "leftovers_lager": "mug", "last_gasp": "lungs",
    "power_synergy": "sparkles", "carrion_sense": "bone", "bulwark": "bricks", "gravy_train": "train", "stuffing_stout": "roast",
    "imperial_readiness": "gear", "salvage_instinct": "wrench", "scavenger_protocol": "cycle3", "bounty_hunter": "moneybag",
    "spore_burst": "burst_cells", "jedi_reflex": "sabers", "secret_sauce": "jar", "cranberry_cooler": "berries",
    "blaster_overcharge": "blaster", "rebel_supply_drop": "parachute", "wisp_drone": "wisp", "shock_strike": "fist+bolt",
    "pumpkin_spice_brew": "pumpkin", "cryo_shock": "snowflake", "stasis_web": "web", "force_barrier": "dome",
    "slide_charge": "swoosh", "sith_lightning": "forked", "last_stand_protocol": "bandage", "second_self": "twin",
    "wishbone_tonic": "wishbone", "element_roulette": "roulette", "overcharge": "battery", "cloaking_device": "hood",
    "force_push": "push", "force_leap": "leap", "cold_blood": "snake", "black_box": "datachip", "arc_discharge": "discharge",
    "kyber_precision": "kyber", "squad_link": "chain", "bacta_surge": "syringe", "time_dilation": "hourglass",
    "droid_companion": "hoverbot", "sensor_sweep": "radar", "frostbite_rounds": "bullet_ice", "coolant_flask": "flask",
    "sith_blood": "blood", "magma_ward": "volcano", "heat_shield": "shield_flame", "refinery_rush": "factory",
    "collectors_instinct": "magnet", "molten_overflow": "crucible", "assembly_line": "nut", "quick_cut": "scissors",
    "last_call": "bell", "top_floor": "stairs", "compound_interest": "chart", "mule_munchies": "horseshoe",
    "tactiquila": "cocktail+flame", "fighters_fizz": "soda+refresh", "bloodthirst": "bat", "deadeye_dewdrop": "dewdrop",
    "trailblazer": "trail", "bang_bangs": "dynamite", "point_cruncher": "abacus", "cashback_cooler": "banknote",
    "triage_tonic": "medkit", "sharpshot_sour": "lemon+crosshair", "double_draught": "mugs", "powder_keg_punch": "keg",
    "long_stride_lemonade": "soda+sneaker", "kickback_kombucha": "teacup+fist", "fountain_fizz": "fountain",
    "frostline_float": "float+bolt", "halo_highball": "halo", "brawn_shake": "dumbbell", "crimson_clip_cola": "can",
    "box_buddy_brew": "mysterybox", "full_tilt_tonic": "gauge", "ground_pound_grog": "hammer",
    "requisition_lottery": "ticket", "astromechs_cache": "robot+bullets", "lavaheart": "heart_lava", "cornucopia": "cornucopia",
}
# 11-29 PERK MAKER: a symbol picked in tools\perk_maker.pyw (data\perks\perks.json "icon_symbol") wins over the list above
# and over the reused art (so a perk added with the tool always gets a picture).
PERK_SYMBOL_PICKED = {}
try:
    with open(os.path.join(WORKBENCH, "data", "perks", "perks.json"),
              encoding="utf-8") as _fh:
        PERK_SYMBOL_PICKED = {p["id"]: p["icon_symbol"] for p in json.load(_fh).get("perks", []) if p.get("icon_symbol")}
except (OSError, ValueError, KeyError):
    PERK_SYMBOL_PICKED = {}
PERK_SYMBOL.update(PERK_SYMBOL_PICKED)
# ammo mods / field upgrades by their number in blackwing_augments_post.lua: (symbol, colour)
AMMO_ART = {1: ("coffin", 0xc0392b), 2: ("rocks", 0xa0785a), 3: ("rune", 0x8e44ad), 4: ("rot", 0x7cb342),
            5: ("megaphone", 0xf39c12), 6: ("cards", 0xe74c3c), 7: ("lightstar", 0xf7dc6f), 8: ("rift", 0x6c3fc4),
            9: ("shatter", 0xff7043), 10: ("pill", 0x1abc9c)}
FIELD_ART = {1: ("atom", 0x00a8ff), 2: ("heal_aura", 0x2ecc71), 3: ("guard", 0xe74c3c), 4: ("mist", 0x9b59b6),
             5: ("pulse", 0xf1c40f), 6: ("lock", 0x3498db), 7: ("scarecrow", 0xd4a017), 8: ("sun", 0xffb300),
             9: ("wolf", 0x95a5a6), 10: ("drone", 0x5dade2), 11: ("spring", 0x7bed9f), 12: ("vault", 0xf39c12),
             13: ("thorns", 0x27ae60), 14: ("tesla", 0x00d2d3), 15: ("mine", 0xe67e22), 16: ("glove", 0xc0392b),
             17: ("darkflare", 0x6c3fc4), 18: ("frostburst", 0x74b9ff)}
# research slots, by effect kind (the gsc_effect words of the Augments agent's note + a few general ones): (symbol, colour)
SLOT_ART = {
    "perk_boost": ("chevrons", 0x00d2d3), "points_per_kill": ("coin", 0xf1c40f), "max_health": ("heart", 0xe74c3c),
    "move_speed": ("sneaker", 0x1e90ff), "damage": ("burst", 0xff4757), "regen": ("bandage", 0x2ecc71),
    "ammo_per_kill": ("bullets", 0xe67e22), "round_refill": ("refresh", 0x3498db), "points_every": ("moneybag", 0xf39c12),
    "heal_per_kill": ("syringe", 0x2ecc71), "extra_minor_slot": ("plus", 0xffd269), "chance": ("die", 0x9b59b6),
    "cooldown": ("stopwatch", 0x7bed9f), "radius": ("rings", 0x00a8ff), "heal": ("medcross", 0x2ecc71),
    "power": ("fist", 0xff6b81), "duration": ("hourglass", 0x7bed9f), "headshot": ("crosshair", 0xff4757),
    "melee": ("knife", 0xff4757), "armor": ("shield", 0xd81b28), "elite": ("crown", 0xffd269), "major": ("star", 0xffd269),
    "minor": ("diamond", 0x38bdf8), "locked": ("lock", 0x95a5a6), "generic": ("sparkles", 0x95a5a6),
    # the icon_hint words of the research data files that had no picture above
    "chain": ("chain", 0x00a8ff), "skull": ("skull", 0x9b59b6), "stun": ("stun", 0xf1c40f), "bolt": ("bolt", 0x00a8ff),
    "fire": ("flame", 0xff7043), "team": ("team", 0x2ecc71), "twin": ("twin", 0x38bdf8), "blast": ("bomb", 0xff4757),
}
# other words for the same slot picture (BO3 sheet kinds, short forms)
SLOT_ALIAS = {"dmg": "damage", "head": "headshot", "hp": "max_health", "pts": "points_per_kill", "speed": "move_speed",
              "clip": "ammo_per_kill", "points": "points_per_kill", "health": "max_health", "ammo": "ammo_per_kill",
              "refill": "round_refill", "extra": "extra_minor_slot", "extra_slot": "extra_minor_slot", "time": "duration",
              "lock": "locked", "default": "generic", "boost": "perk_boost",
              "boss": "elite", "clock": "cooldown", "coin": "points_per_kill", "heart": "max_health", "knife": "melee",
              "plus": "extra_minor_slot", "shield": "armor", "zap": "bolt", "dying_wish": "skull", "second_wind": "regen"}


def slug(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def read_perks():
    lua = open(PERK_LUA, encoding="utf-8").read()
    rows = []
    for m in re.finditer(r"\{ idx=(\d+), (.*?) \},?\r?\n", lua):
        d = {"idx": int(m.group(1))}
        for k, v in re.findall(r'(\w+)=("[^"]*"|0x[0-9a-fA-F]+|\d+)', m.group(2)):
            d[k] = v.strip('"') if v.startswith('"') else int(v, 0)
        rows.append(d)
    return rows


def read_aug(table):
    lua = open(AUG_LUA, encoding="utf-8").read()
    body = re.search(r"local %s = \{(.*?)\n  \}" % table, lua, flags=re.S).group(1)
    return [{"n": int(n), "name": name, "old_img": img} for n, name, img in
            re.findall(r'\{ n = (\d+), name = "([^"]+)", img = "([^"]+)"', body)]


def rgb(v):
    return ((v >> 16) & 255, (v >> 8) & 255, v & 255)


def mix(a, b, t):
    return tuple(int(round(a[i] * (1 - t) + b[i] * t)) for i in range(3))


def disc_mask(r, cx=S // 2, cy=S // 2):
    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
    return m


def solid(col, mask):
    im = Image.new("RGBA", (S, S), tuple(col) + (0,))
    im.putalpha(mask)
    return im


def vgrad(top, bottom):
    g = Image.linear_gradient("L").resize((S, S))
    return Image.composite(Image.new("RGB", (S, S), bottom), Image.new("RGB", (S, S), top), g)


def fit(im, side):
    k = side / max(im.size)
    return im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)


def emblem(col, art, kind="perk", art_side=262, flat=False):
    """col: (r,g,b); art: RGBA picture for the middle; kind: perk | ammo | field | slot"""
    c = S // 2
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bright = mix(col, (255, 255, 255), 0.18)
    r_rim, r_ring, r_in = (232, 212, 198) if kind != "slot" else (214, 196, 184)
    # glow round the edge
    glow = disc_mask(r_rim + 4).filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * 0.62))
    out.alpha_composite(solid(bright, glow))
    # dark metal rim, lighter at the top
    rim = vgrad((86, 92, 106), (16, 18, 24)).convert("RGBA")
    rim.putalpha(disc_mask(r_rim))
    out.alpha_composite(rim)
    edge = ImageChops.subtract(disc_mask(r_rim), disc_mask(r_rim - 5))
    out.alpha_composite(solid((8, 9, 12), edge))
    # the colour ring
    ring = vgrad(mix(col, (255, 255, 255), 0.38), mix(col, (0, 0, 0), 0.25)).convert("RGBA")
    ring.putalpha(disc_mask(r_ring))
    out.alpha_composite(ring)
    d = ImageDraw.Draw(out)
    if kind == "ammo":      # twelve studs on the rim, like a cylinder
        import math
        for i in range(12):
            a = math.radians(i * 30 + 15)
            x, y = c + (r_rim + r_ring) / 2 * math.cos(a), c + (r_rim + r_ring) / 2 * math.sin(a)
            d.ellipse((x - 6, y - 6, x + 6, y + 6), fill=bright + (255,), outline=(8, 9, 12, 255))
    elif kind == "field":   # the colour ring cut into four arcs, like a charge meter
        for a in (45, 135, 225, 315):
            d.pieslice((c - r_ring - 1, c - r_ring - 1, c + r_ring + 1, c + r_ring + 1), a - 5, a + 5, fill=(22, 24, 30, 255))
    # the face: the item's colour, bright in the upper middle and dark at the edge
    rg = Image.radial_gradient("L").resize((int(S * 1.25), int(S * 1.25)))
    g = Image.new("L", (S, S), 255)
    g.paste(rg, (c - rg.width // 2, c - rg.height // 2 - 46))
    g = g.point(lambda v: min(255, int(v * 1.25)))
    hi, lo = (mix(col, (20, 22, 28), 0.30), mix(col, (6, 7, 10), 0.86)) if not flat else ((44, 48, 58), (10, 11, 15))
    face = Image.composite(Image.new("RGB", (S, S), lo), Image.new("RGB", (S, S), hi), g).convert("RGBA")
    face.putalpha(disc_mask(r_in))
    out.alpha_composite(face)
    inner_edge = ImageChops.subtract(disc_mask(r_in + 2), disc_mask(r_in - 3))
    out.alpha_composite(solid((6, 7, 10), inner_edge.point(lambda v: int(v * 0.8))))
    # gloss on the upper half
    gl = Image.new("L", (S, S), 0)
    ImageDraw.Draw(gl).ellipse((c - 150, c - 196, c + 150, c - 20), fill=46)
    gl = ImageChops.multiply(gl.filter(ImageFilter.GaussianBlur(14)), disc_mask(r_in - 4))
    out.alpha_composite(solid((255, 255, 255), gl))
    # the picture, with a soft light behind it and a shadow under it
    art = fit(art, art_side)
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    layer.paste(art, (c - art.width // 2, c - art.height // 2 + (4 if kind != "slot" else 0)))
    a = layer.getchannel("A")
    halo = a.filter(ImageFilter.GaussianBlur(26)).point(lambda v: int(v * 0.45))
    out.alpha_composite(solid(mix(col, (255, 255, 255), 0.45), ImageChops.multiply(halo, disc_mask(r_in))))
    sh = ImageChops.offset(a, 0, 12).filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * 0.62))
    out.alpha_composite(solid((0, 0, 0), sh))
    out.alpha_composite(layer)
    return out.resize((OUT, OUT), Image.LANCZOS)


def research_coverage(man):
    """every research slot of data/research/*.json must end at a picture; returns (slots, by rule, unresolved list)"""
    import glob
    here = os.path.join(WORKBENCH, "data", "research")
    n, how, bad = 0, {}, []

    def one(owner_pic, sl):
        e, h = sl.get("gsc_effect"), sl.get("icon_hint")
        for rule, key in (("gsc_effect", e), ("icon_hint", h)):
            if isinstance(key, str) and (key in man["slot"] or key in man["slot_alias"]):
                return rule
        if isinstance(h, str) and h.startswith("bw_perk_") and h[8:] in man["perk"]:
            return "perk picture"
        return "item's own picture" if owner_pic else None

    for f in sorted(glob.glob(os.path.join(here, "*.json"))):
        if os.path.basename(f) == "icons.json":
            continue
        data = json.load(open(f, encoding="utf-8"))
        for item in data if isinstance(data, list) else []:
            pid = item.get("perk_id") or item.get("id")
            own = pid in man["perk"] or pid in man["ammo"] or pid in man["field"]
            for sl in item.get("slots") or []:
                n += 1
                r = one(own, sl)
                how[r] = how.get(r, 0) + 1
                if r is None:
                    bad.append("%s slot %s (%s / %s)" % (pid, sl.get("slot"), sl.get("gsc_effect"), sl.get("icon_hint")))
    return n, how, bad


def contact_sheet(man, folder, path):
    """one review picture of every icon, grouped, with its id under it (the label font is Pillow's own built-in one)"""
    from PIL import ImageFont
    try:
        font, big = ImageFont.load_default(13), ImageFont.load_default(26)
    except TypeError:
        font = big = ImageFont.load_default()
    cols, cw, ch, pic = 12, 150, 152, 112
    det = man["detail"]
    groups = [("PERKS, our own vector symbols", [n for n, d in det.items() if d["kind"] == "perk" and d["art"] != "reused"]),
              ("PERKS, our existing art reused (unchanged)", [n for n, d in det.items() if d["art"] == "reused"]),
              ("AMMO MODS", [n for n, d in det.items() if d["kind"] == "ammo"]),
              ("FIELD UPGRADES", [n for n, d in det.items() if d["kind"] == "field"]),
              ("RESEARCH SLOT SYMBOLS", [n for n, d in det.items() if d["kind"] == "slot"])]
    h = 20 + sum(50 + ((len(g) + cols - 1) // cols) * ch for _, g in groups)
    sheet = Image.new("RGB", (cols * cw + 20, h), (30, 33, 40))
    d = ImageDraw.Draw(sheet)
    y = 14
    for title, names in groups:
        d.text((14, y), "%s (%d)" % (title, len(names)), font=big, fill=(240, 240, 240))
        y += 46
        for i, n in enumerate(names):
            x, yy = 10 + (i % cols) * cw, y + (i // cols) * ch
            p = os.path.join(folder, n + ".png")
            if os.path.exists(p):
                im = Image.open(p).convert("RGBA").resize((pic, pic), Image.LANCZOS)
                sheet.paste(im, (x + (cw - pic) // 2, yy), im)
            else:
                d.rectangle((x + 20, yy, x + cw - 20, yy + pic), outline=(255, 0, 0))
            label = det[n]["id"]
            cut = label.rfind("_", 0, 20)
            lines = [label] if len(label) <= 20 or cut < 1 else [label[:cut], label[cut:]]
            for j, t in enumerate(lines):
                w = d.textlength(t, font=font)
                d.text((x + (cw - w) / 2, yy + pic + 2 + j * 14), t, font=font, fill=(200, 206, 216))
        y += ((len(names) + cols - 1) // cols) * ch + 4
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    sheet.save(path, optimize=True)
    return sheet.size


def main():
    args = sys.argv[1:]
    if not args or args[0].startswith("--"):
        sys.exit(__doc__)
    if "--legacy-emoji" in args:
        sys.exit("--legacy-emoji is gone: the icons use only our own vector symbols (augment_symbols.py)")
    out_dir = args[0]
    flags = {a for a in args[1:] if a in ("--overwrite",)}
    rest = [a for a in args[1:] if a not in flags]
    opt = dict(zip(rest[0::2], rest[1::2]))
    overwrite = "--overwrite" in flags
    only = set(opt["--only"].split(",")) if "--only" in opt else None
    os.makedirs(out_dir, exist_ok=True)
    perks, ammo, field = read_perks(), read_aug("AMMO"), read_aug("FIELD")
    assert len(perks) >= 200 and len(ammo) >= 10 and len(field) >= 18, (len(perks), len(ammo), len(field))
    man = {"_about": "Blackwing Station icons for BO7's Augments page. Values are image names = file names without .png, "
                     "in kronos\\Assets\\Images\\blackwing_augments\\ (256 x 256 RGBA). Made by tools\\make_augment_icons.py. "
                     "All art is ours: source 'original_vector' = a symbol drawn in code by tools\\augment_symbols.py "
                     "(no font, no emoji); art 'reused' = our own existing perk badge.",
           "folder": os.path.join(KRONOS, "Assets", "Images", "blackwing_augments"), "size": OUT,
           "perk": {}, "perk_by_idx": {}, "ammo": {}, "ammo_by_n": {}, "field": {}, "field_by_n": {},
           "slot": {}, "slot_alias": {}, "detail": {},
           "_slot_lookup": "for a research slot: slot[gsc_effect] or slot_alias[gsc_effect], else slot[icon_hint] or "
                           "slot_alias[icon_hint]; an icon_hint 'bw_perk_<id>' = perk[<id>]; else the item's own picture "
                           "or slot.generic. slot.major / slot.minor / slot.locked are general marks."}
    added, redrawn, skipped, problems = [], [], [], []

    def save(name, im, detail):
        man["detail"][name] = detail
        p = os.path.join(out_dir, name + ".png")
        if only is not None and detail["id"] not in only:
            return
        there = os.path.exists(p)
        if there and not (overwrite and detail["art"] == "generated"):
            skipped.append(p)
            return
        im().save(p, optimize=True)
        (redrawn if there else added).append(p)

    def sym_art(name, mono=False):
        # 12-01 perk_icon_check: an unknown name used to fall back to
        # "sparkles" and ship the wrong icon; fail loudly instead.
        art = augment_symbols.render(name, mono)
        if art is None:
            raise ValueError("no vector symbol named " + name)
        return art

    for r in perks:
        pid, col = r["id"], rgb(r["rgb"])
        name = "bw_aug_perk_" + pid
        man["perk"][pid] = name
        man["perk_by_idx"][str(r["idx"])] = name
        src = os.path.join(MOD_IMAGES, "bw_perk_%s.png" % pid)
        if pid in REUSE and os.path.exists(src) and pid not in PERK_SYMBOL_PICKED:
            def make(src=src, col=col):
                art = Image.open(src).convert("RGBA")
                return emblem(col, art.crop(art.getchannel("A").getbbox()), "perk", art_side=292)
            save(name, make, {"kind": "perk", "id": pid, "name": r["name"], "art": "reused", "source": src})
        else:
            ch = PERK_SYMBOL.get(pid)
            if ch is None:
                problems.append("no symbol chosen for perk " + pid)
                ch = "sparkles"
            save(name, lambda ch=ch, col=col: emblem(col, sym_art(ch), "perk"),
                 {"kind": "perk", "id": pid, "name": r["name"], "art": "generated", "source": "original_vector", "symbol": ch})
    for kind, rows, art in (("ammo", ammo, AMMO_ART), ("field", field, FIELD_ART)):
        for e in rows:
            sid = slug(e["name"])
            if e["n"] not in art:
                problems.append("no symbol chosen for %s %s" % (kind, sid))
            ch, colv = art.get(e["n"], ("sparkles", 0x95a5a6))
            name = "bw_aug_%s_%s" % (kind, sid)
            man[kind][sid] = name
            man[kind + "_by_n"][str(e["n"])] = name
            save(name, lambda ch=ch, colv=colv, kind=kind: emblem(rgb(colv), sym_art(ch), kind, art_side=250),
                 {"kind": kind, "id": sid, "n": e["n"], "name": e["name"], "art": "generated", "source": "original_vector",
                  "symbol": ch, "colour": "%06x" % colv, "replaces": e["old_img"]})
    for k, (ch, colv) in SLOT_ART.items():
        name = "bw_aug_slot_" + k
        man["slot"][k] = name
        save(name, lambda ch=ch, colv=colv: emblem(rgb(colv), sym_art(ch, mono=True), "slot", art_side=210, flat=True),
             {"kind": "slot", "id": k, "art": "generated", "source": "original_vector", "symbol": ch, "colour": "%06x" % colv})
    for a, k in SLOT_ALIAS.items():
        man["slot_alias"][a] = man["slot"][k]
    det = man["detail"].values()
    man["counts"] = {"perk": len(man["perk"]), "ammo": len(man["ammo"]), "field": len(man["field"]), "slot": len(man["slot"]),
                     "reused_art": sum(1 for v in det if v["art"] == "reused"),
                     "generated": sum(1 for v in det if v["art"] == "generated"),
                     "original_vector": sum(1 for v in det if v.get("source") == "original_vector"),
                     "emoji_font": 0}
    if "--manifest" in opt:
        os.makedirs(os.path.dirname(opt["--manifest"]), exist_ok=True)
        json.dump(man, open(opt["--manifest"], "w", encoding="utf-8"), indent=1, ensure_ascii=True)
    if "--added" in opt and added:
        with open(opt["--added"], "a", encoding="utf-8") as f:
            f.write("\n".join(added) + "\n")
    print("added %d, drawn again %d, skipped (already there) %d, counts %s" % (len(added), len(redrawn), len(skipped), man["counts"]))
    used = {v["symbol"] for v in det if v.get("source") == "original_vector"}
    print("vector symbols: %d in the library, %d different ones used" % (len(augment_symbols.NAMES), len(used)))
    n, how, bad = research_coverage(man)
    print("research slots: %d, pictures by rule %s, without a picture %d" % (n, how, len(bad)))
    problems += ["research slot without a picture: " + b for b in bad[:20]]
    if "--contact" in opt:
        print("contact sheet %s %s" % (opt["--contact"], contact_sheet(man, out_dir, opt["--contact"])))
    for p in sorted(set(problems)):
        print("PROBLEM:", p)
    # 12-01 perk_icon_check: a perk / ammo / field item with no symbol chosen
    # used to ship with "sparkles" art. Refuse to finish cleanly instead;
    # research-slot picture problems stay warnings (printed above).
    unpicked = [p for p in problems if p.startswith("no symbol chosen for")]
    if unpicked:
        print("REFUSED: %d item(s) have no symbol chosen: %s" % (len(unpicked), "; ".join(sorted(set(unpicked))[:5])))
        sys.exit(1)


if __name__ == "__main__":
    main()
