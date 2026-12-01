"""Match each Blackwing hero to the closest-looking BO7 character body (for Forge Tools "play as", dvar scr_gb_playas).

Reads (read-only):
  mods/blackwing_menu/lua/blackwing_heroes_data_post.lua   our heroes
  mods/forge_tool/lua/zm_builder_models_post.lua            BO7 model pool + per-mode sections
  zm_battlefront_outbreak/sheets/player_characters.json     BO3 hero data (role / credit text)
Writes:
  data/hero_bodies.json, data/hero_bodies_review.md, staged/lua/blackwing_hero_bodies_data_post.lua

How: every body and hero gets a category (+ colour / gender hints) from name tokens and keywords;
score = category fit + colour + gender + "loads in Zombies" + specificity, minus a reuse penalty so
heroes spread across the good candidates instead of all wearing one body.
"""
import json, os, re, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
ROOT = bw_paths.workbench()
MODS = bw_paths.kronos_mods()
HEROES_LUA = os.path.join(MODS, "blackwing_menu", "lua", "blackwing_heroes_data_post.lua")
MODELS_LUA = os.path.join(MODS, "forge_tool", "lua", "zm_builder_models_post.lua")
BO3_JSON = os.path.join(bw_paths.bo3_project(), "sheets", "player_characters.json")

# ---------------------------------------------------------------- BO7 bodies
PART_TOKENS = set("""head head1 arm arms forearm upperarm shoulder shoulderpad forearmpad thighpad thigh upperleg lowerleg leg
foot shin wrist neck torso chest back gib gibs hitbox chunk chunks corpse dismembered fxanim prop gear armorpiece viewlegs
dmg dest vfx static pose tag bag shards hat cap mask_only hair hands hand glove gloves legs viewhands vm attach
skull reveal spawn stage trap mid front top lod cin
stomach knee elbow pelvis hip waist belt boot boots kneepad elbowpad le ri vest pouch holster backpack""".split())

B62 = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def load_models():
    src = open(MODELS_LUA, encoding="utf-8", errors="replace").read()
    pool_txt = src.split("pool=[==[", 1)[1].split("]==]", 1)[0]
    pool = [l.strip() for l in pool_txt.splitlines() if l.strip()]
    zm = set()
    for m in re.finditer(r'\{"([^"]*)","[^"]*",(\d+),"([0-9a-zA-Z]*)"', src):
        label, ids = m.group(1), m.group(3)
        if not (label.startswith("Zombies") or label == "Every mode"):
            continue
        for i in range(0, len(ids) - 2, 3):
            n = B62.index(ids[i]) * 3844 + B62.index(ids[i + 1]) * 62 + B62.index(ids[i + 2])
            if n < len(pool):
                zm.add(pool[n])
    return pool, zm


CAT_RULES = [  # (category, tokens) first hit wins, order matters
    ("robot", "robot droid juggerbot mech humanoid android cyborg drone bot"),
    ("creature", "mangler abomination amalgam vermin ghoul mimic worm dog mummy onryo gill sunken parasite creature "
                 "hellhound karkinos disciple_zmb crawler"),
    ("heavy", "juggernaut jugg heavy armored hvt brute tank"),
    ("robed", "robed hood hooded robe cultist monk kimono weaver shade priest cloak"),
    ("helmet", "helmet masked mask hazmat opforce grunt soldier milsim tactical ghost proto super sgx armor"),
    ("civilian", "civ scientist dress elderly technician flannel tanktop shirtless diner hotel luxury mechanic farm "
                 "saloon west patron gardener cabin bankrobber cute peanut casual suit"),
]
COLOR_WORDS = {
    "white": "white snow arctic winter ice frost silver pale",
    "black": "black dark obsidian shade shadow night nm midnight charred",
    "tan": "desert tan brown sand jungle peach amber dust",
    "red": "red scarlet maroon crimson blood rose redline",
    "blue": "blue azure indigo cyan",
    "green": "green jungle",
    "gold": "gold orange",
    "grey": "grey gray",
}
FEMALE_TOK = {"fem", "female", "dress", "woman", "girl", "kimono"}
MALE_TOK = {"male"}


def tokens(name):
    return name.lower().split("_")


def classify_body(name):
    t = tokens(name)
    ts = set(t)
    cat = None
    for c, words in CAT_RULES:
        if ts & set(words.split()):
            cat = c
            break
    if cat is None and ("zombie" in ts or "zmb" in ts):
        cat = "creature" if not ({"pl", "hero"} & ts) else "civilian"
    if cat is None:
        cat = "operator"  # stock BO7 operator outfit: tactical clothes, usually no helmet
    colors = {c for c, w in COLOR_WORDS.items() if ts & set(w.split())}
    g = "f" if ts & FEMALE_TOK else ("m" if ts & MALE_TOK else "")
    return {"cat": cat, "colors": colors, "g": g, "tok": ts}


def usable_body(name):
    if not (name.startswith("body_") or name.startswith("c_")):
        return False
    t = tokens(name)
    if set(t) & PART_TOKENS:
        return False
    if name.startswith("c_") and not ({"body", "pl", "hero", "npc", "zombie", "zmb", "mp", "sp"} & set(t)):
        return False
    return True


# 12-01 (Muse character_bodies_fix): bodies that must never be a hero's stand-in, whatever the score says. 7 heroes wore
# poodle_turd_gem test bodies and 6 first-person viewlegs models ("gem" alone is not junk).
JUNK_BODY_TOKENS = {"poodle", "turd", "viewlegs", "invisible", "dst", "upleg"}  # + invisible / destroyed / leg-part


def is_junk_body(name):
    return bool(set((name or "").lower().split("_")) & JUNK_BODY_TOKENS)


def is_headless_body(name):
    b = (name or "").lower()
    return "headless" in b or "nohead" in b or "no_head" in b


def eligible_body(name, hero_cat, in_zm):
    """-> (True, "") or (False, reason). Never a junk/test body; for a non-creature hero never a zombie-token or
    headless body; never a body that does not load in Zombies. Creature heroes keep zombie bodies (right look)."""
    if is_junk_body(name):
        return False, "junk/test body"
    if hero_cat != "creature":
        if set((name or "").lower().split("_")) & {"zmb", "zombie"}:
            return False, "zombie body on a human hero"
        if is_headless_body(name):
            return False, "headless body"
    if in_zm is not True:
        return False, "does not load in Zombies"
    return True, ""


# ---------------------------------------------------------------- heroes
def load_heroes():
    src = open(HEROES_LUA, encoding="utf-8", errors="replace").read()
    heroes = []
    for line in src.splitlines():
        m = re.match(r"\s*\{ idx=(\d+),(.*)\},?\s*$", line)
        if not m:
            continue
        h = {"idx": int(m.group(1))}
        for k, v in re.findall(r'(\w+)="((?:[^"\\]|\\.)*)"', m.group(2)):
            h[k] = v
        for k, v in re.findall(r"(\w+)=(\d+)", m.group(2)):
            h.setdefault(k, int(v))
        heroes.append(h)
    bo3 = {}
    try:
        for r in json.load(open(BO3_JSON, encoding="utf-8")):
            if r.get("kind") == "model":
                bo3[str(r.get("shown_name", "")).upper()] = r
    except Exception as e:  # optional input
        print("BO3 sheet not read:", e)
    for h in heroes:
        r = bo3.get(h.get("name", "").upper(), {})
        h["bo3_text"] = " ".join(str(r.get(k, "")) for k in ("id", "role", "credit", "fit_note"))
    return [h for h in heroes if h["idx"] != 0]


HERO_RULES = [  # (category, colour, keywords) first hit wins
    ("robot", "", r"droid|\bdroideka|\bdroid|r2-|c-3po|3po|bb-8|bb8|k-2so|ig-\d|ig88|hk-47|hk-\d|probe|magnaguard|"
                  r"\bb1\b|\bb2\b|battle droid|commando droid|astromech|grievous|\bbt-1|0-0-0|chopper|\bl3-|bd-1|huyang|"
                  r"\bdroid\b|robot|\bt3-|kx-|mouse droid|\bgnk|super battle|dark trooper|\bseventh sister droid"),
    ("heavy", "black", r"darth vader|\bvader\b|death trooper|dark trooper|purge trooper|shadow trooper|juggernaut|"
                       r"heavy|\bdeath watch heavy|kylo.*(armor)|praetorian|sith trooper|\bsith juggernaut"),
    ("creature", "tan", r"wookiee|chewbacca|chewie|krrsantan|tarfful|zaalbar|\bwampa|rancor|gamorrean|jawa|tusken|"
                        r"ewok|wicket|yoda|grogu|babu frik|hutt|jabba|gungan|jar jar|rakghoul|geonosian|trandoshan|bossk|"
                        r"greedo|nikto|weequay|ugnaught|creature|beast|monster|zombie|nightbrother|savage opress|"
                        r"maul\b.*zombie|dug\b|sebulba|nien nunb|ackbar|mon calamari|dengar|zuckuss|4-lom|embo|"
                        r"\bgreef|plague|infected|reek|acklay"),
    ("helmet", "white", r"stormtrooper|storm trooper|snowtrooper|snow trooper|scout trooper|clone|\barc\b|captain rex|"
                        r"commander cody|fives|echo\b|hunter\b|wrecker|tech\b|crosshair|wolffe|bly\b|gree\b|"
                        r"\bfox\b|first order trooper|shoretrooper|range trooper|sandtrooper|\bfn-|phasma"),
    ("helmet", "", r"mandalor|boba fett|jango fett|\bfett\b|bo-katan|sabine|din djarin|paz vizsla|bounty hunter|"
                   r"cad bane|aurra|\bbane\b|zam wesell|trooper|pilot|gunner|commando|guard|soldier|sniper|"
                   r"x-wing|tie fighter|tie pilot|marine|havoc|imperial agent|bounty|hunter|merc|mercenary|"
                   r"mandalore|beskar|dread|zakuul knight|knights of zakuul|scout|rebel trooper|pathfinder"),
    ("robed", "black", r"darth|sith|inquisitor|palpatine|sidious|emperor|kylo|knights of ren|\bren\b|maul|dooku|"
                       r"tyranus|ventress|revan\b.*dark|malak|nihilus|sion|traya|kreia|vitiate|valkorion|marr|"
                       r"\bsister\b|\bbrother\b|reva|baylan|shin hati|snoke|nightsister|talzin|mother"),
    ("robed", "tan", r"jedi|obi-wan|kenobi|skywalker|anakin|luke|mace windu|windu|qui-gon|plo koon|ki-adi|kit fisto|"
                     r"aayla|ahsoka|luminara|barriss|shaak ti|cal kestis|cere|revan|bastila|satele|padawan|master|"
                     r"rey\b|ezra|kanan|cal\b|knight|monk|chirrut|baze|force|guardian|consular|ahsoka|yaddle|"
                     r"jocasta|depa|ima-gun|quinlan|pong krell|oppo|saesee|even piell|agen kolar|eeth koth"),
    ("civilian", "", r"officer|admiral|general|moff|tarkin|krennic|grand|captain|commander|senator|queen|padme|"
                     r"amidala|leia|princess|han solo|\bhan\b|lando|smuggler|pilot|mechanic|merchant|civilian|"
                     r"thrawn|pryde|hux|poe|finn|jyn|cassian|bodhi|rose tico|holdo|mon mothma|bail|organa|"
                     r"hera|kallus|ozzel|piett|veers|governor|diplomat|agent|spy|scoundrel|thief|"
                     r"dempsey|nikolai|richtofen|takeo|price|mason|woods|soap|ghost|nevermore"),
]
FEMALE_NAMES = (r"leia|padme|amidala|rey\b|ahsoka|aayla|luminara|barriss|shaak ti|ventress|bo-katan|sabine|hera|"
                r"jyn|rose tico|holdo|mon mothma|phasma|aurra|zam wesell|bastila|satele|kreia|traya|\bcere\b|merrin|"
                r"trilla|\breva\b|seventh sister|second sister|fifth|ninth sister|sister|talzin|queen|princess|"
                r"qi'ra|qira|enfys|omega|fennec|cara dune|koska|elsbeth|shin hati|handmaiden|hondo-less|"
                r"steela|riyo|ketsu|asajj|jocasta|depa|yaddle|adi gallia|stass|mother|lady|duchess|satine|"
                r"\bshe\b|\bher\b|woman|girl|female|vette|kira|mira\b|visas|brianna|atton-less|lana|jaesa|"
                r"senya|arcann-less|vaylin|shae vizla|lana beniko|theron-less|mara jade|jaina|ochi-less|zorii|"
                r"jannah|rose\b|paige|kaydel|beaumont-less|tallie|\biden\b|zay|del meeko-less|nightsister")

PALETTE_HINT = {
    "white": r"stormtrooper|snow|clone|white|hoth|first order trooper|shoretrooper|scout trooper|phasma|ghost",
    "black": r"vader|death trooper|black|dark|shadow|sith|kylo|ren\b|inquisitor|night|purge",
    "red": r"red guard|royal guard|praetorian|crimson|red\b|maul|sith trooper|elite praetorian",
    "tan": r"tusken|jawa|sand|desert|tatooine|jedi|kenobi|obi-wan|rey\b|luke|brown|endor",
    "blue": r"blue|501st|rex\b|jesse|kix|hardcase|coruscant guard|\bkamino",
    "gold": r"gold|c-3po|3po|bespin|yellow|212th|cody",
    "green": r"green|yoda|endor|kashyyyk|commando|forest|hunter",
    "grey": r"grey|gray|imperial officer|tarkin|krennic|thrawn",
}


def classify_hero(h):
    text = " ".join([h.get("name", ""), h.get("cap", ""), h.get("desc", ""), h.get("source", ""),
                     h.get("bo3_export", ""), h.get("bo3_text", "")]).lower()
    name = h.get("name", "").lower()
    cat, col, why = "operator", "", "no keyword hit: default operator"
    for c, colour, pat in HERO_RULES:
        m = re.search(pat, name) or None
        if m:
            cat, col, why = c, colour, "name has '%s'" % m.group(0)
            break
    if cat == "operator":
        for c, colour, pat in HERO_RULES:
            m = re.search(pat, text)
            if m:
                cat, col, why = c, colour, "data has '%s'" % m.group(0)
                break
    if h.get("era") == 1 and cat == "operator":
        cat, why = "civilian", "Call of Duty era crew"
    cols = {col} if col else set()
    for c, pat in PALETTE_HINT.items():
        if re.search(pat, name):
            cols.add(c)
    g = "f" if re.search(FEMALE_NAMES, name) or re.search(r"\b(she|her|herself)\b", h.get("desc", "").lower()) else "m"
    return {"cat": cat, "colors": cols, "g": g, "why": why, "explicit": why.startswith("name")}


# similar-look fallbacks: hero category -> {body category: points}
CAT_FIT = {
    "helmet":   {"helmet": 50, "heavy": 38, "operator": 22, "robot": 10, "civilian": 5},
    "heavy":    {"heavy": 50, "helmet": 35, "robot": 25, "operator": 10},
    "robot":    {"robot": 50, "heavy": 30, "helmet": 20, "creature": 10},
    "creature": {"creature": 50, "heavy": 15, "robed": 15, "civilian": 5},
    "robed":    {"robed": 50, "civilian": 22, "operator": 18, "helmet": 5},
    "civilian": {"civilian": 50, "operator": 38, "robed": 15, "helmet": 10},
    "operator": {"operator": 45, "civilian": 40, "helmet": 30},
}
REUSE_PENALTY = 6
MAX_RAW = 50 + 15 + 10 + 10 + 5


def score(hc, bc, in_zm, name):
    s = CAT_FIT[hc["cat"]].get(bc["cat"], -20)
    why = ["%s->%s" % (hc["cat"], bc["cat"])]
    if hc["colors"] and bc["colors"] & hc["colors"]:
        s += 15
        why.append("colour " + "/".join(sorted(bc["colors"] & hc["colors"])))
    elif hc["colors"] and bc["colors"]:
        s -= 5
    if bc["g"]:
        if bc["g"] == hc["g"]:
            s += 10
            why.append("gender match")
        else:
            s -= 20
    elif hc["g"] == "f":
        s -= 4  # unknown-gender bodies are mostly male operators
    if in_zm:
        s += 10
        why.append("loads in Zombies")
    else:
        s -= 10
    if name.startswith("body_"):
        s += 5
    if hc["cat"] != "creature" and ("zmb" in bc["tok"] or "zombie" in bc["tok"]) and bc["cat"] != "creature":
        s -= 30  # rotting zombie variant of a human outfit: a wrong look (12-01: was -8, so a robed zombie at 77 beat a
        #         clean operator body at 43 and 399 human heroes landed on zombie bodies)
    return s, why


def main():
    pool, zm = load_models()
    bodies = sorted({m for m in pool if usable_body(m)})
    bcls = {b: classify_body(b) for b in bodies}
    heroes = load_heroes()
    print("pool %d models, %d usable bodies (%d load in Zombies), %d heroes" %
          (len(pool), len(bodies), sum(b in zm for b in bodies), len(heroes)))
    hcls = {h["idx"]: classify_hero(h) for h in heroes}

    # pre-rank candidates per hero (without reuse), then greedy assign most-constrained first
    uses = Counter()
    out = {}
    order = sorted(heroes, key=lambda h: (not hcls[h["idx"]]["explicit"], h["idx"]))
    for h in order:
        hc = hcls[h["idx"]]
        best = None
        for strict in (True, False):   # 12-01: eligible bodies only; the old pick rule only if NOTHING is eligible
            for b in bodies:
                if strict and not eligible_body(b, hc["cat"], b in zm)[0]:
                    continue
                s, why = score(hc, bcls[b], b in zm, b)
                s2 = s - REUSE_PENALTY * uses[b]
                if best is None or s2 > best[0]:
                    best = (s2, s, b, why if strict else why + ["NO eligible body: old rule"])
            if best is not None:
                break
        _, raw, b, why = best
        uses[b] += 1
        conf = max(0, min(100, round(100 * raw / MAX_RAW)))
        if not hc["explicit"]:
            conf = min(conf, 60)  # category guessed from desc/source, not the name
        out[h["idx"]] = {"name": h.get("name"), "era": h.get("era"), "body": b, "score": conf,
                         "hero_cat": hc["cat"], "body_cat": bcls[b]["cat"], "zombies": b in zm,
                         "reason": hc["why"] + "; " + ", ".join(why)}

    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    data = {str(k): out[k] for k in sorted(out)}
    json.dump(data, open(os.path.join(ROOT, "data", "hero_bodies.json"), "w", encoding="utf-8"), indent=1)

    rows = sorted(out.items(), key=lambda kv: (kv[1]["score"], kv[0]))
    low = [r for r in rows if r[1]["score"] < 50]
    md = ["# Hero -> BO7 body review", "",
          "Lowest confidence first. Test one in game: console `set scr_gb_playas <body>` (`set scr_gb_playas 0` = back to first person).",
          "Fix a row by editing data/hero_bodies.json (or add an override in the tool) and re-run tools/match_heroes_to_bo7_bodies.py.",
          "", "%d heroes, %d below 50 confidence." % (len(rows), len(low)), ""]
    for idx, r in rows:
        md.append("- %3d | %-28s | %-48s | %3d | %s" % (r["score"], "%d %s" % (idx, r["name"]), r["body"],
                                                         r["score"], r["reason"]))
    open(os.path.join(ROOT, "data", "hero_bodies_review.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")

    # staged Lua data file
    L = ["-- Blackwing Station: hero -> BO7 look-alike body for Forge Tools' \"play as\" (dvar scr_gb_playas).",
         "-- Generated by blackwing_bo7_prototype/tools/match_heroes_to_bo7_bodies.py. Review: data/hero_bodies_review.md",
         "-- Fills BLACKWING_OPERATORS.bodyMap (read by O.bodyFor -> dvar bw_hero_body) and h.playas_body on",
         "-- BLACKWING_ALL_HEROES rows, whichever is loaded; also kept as BLACKWING_HERO_BODIES. Locals only otherwise.",
         "do",
         "  local G = _G",
         "  local BODIES = {"]
    for idx in sorted(out):
        L.append('    [%d] = "%s", -- %s (%d)' % (idx, out[idx]["body"],
                                               str(out[idx]["name"]).replace("\n", " "), out[idx]["score"]))
    L += ["  }",
          "  rawset(G, \"BLACKWING_HERO_BODIES\", BODIES)",
          "  local O = rawget(G, \"BLACKWING_OPERATORS\")",
          "  if type(O) == \"table\" then",
          "    O.bodyMap = O.bodyMap or {}",
          "    for k, v in pairs(BODIES) do O.bodyMap[k] = v end",
          "  end",
          "  local H = rawget(G, \"BLACKWING_ALL_HEROES\")",
          "  if type(H) == \"table\" then",
          "    for _, h in ipairs(H) do",
          "      if type(h) == \"table\" and h.idx and BODIES[h.idx] and not h.playas_body then h.playas_body = BODIES[h.idx] end",
          "    end",
          "  end",
          "end", ""]
    lua = "\n".join(L)
    sp = os.path.join(ROOT, "staged", "lua")
    os.makedirs(sp, exist_ok=True)
    open(os.path.join(sp, "blackwing_hero_bodies_data_post.lua"), "w", encoding="utf-8", newline="\n").write(lua)
    try:
        from lupa import LuaRuntime
        err = LuaRuntime().eval("function(s) local f,e=load(s) return e end")(lua)
        print("lupa load check:", "OK" if err is None else err)
    except ImportError:
        print("lupa not installed: syntax not checked")

    print("hero categories:", dict(Counter(v["hero_cat"] for v in out.values())))
    print("body categories used:", dict(Counter(v["body_cat"] for v in out.values())))
    print("distinct bodies:", len(set(v["body"] for v in out.values())), "max reuse:", max(uses.values()))
    print("low confidence (<50):", len(low))


if __name__ == "__main__":
    main()
