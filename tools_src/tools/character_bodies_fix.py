"""character_bodies_fix.py - Blackwing upgrade: Route B body re-match.

Companion module for tools_src/tools/character_maker.pyw /
character_maker_core.py / character_roster.py /
tools/match_heroes_to_bo7_bodies.py. It does NOT rewrite Character
Maker: main-pc Claude wires it in with the patches in patches/
(see INTEGRATION.md).

The problem (real roster, 738 heroes, verified 2026-12-01)
----------------------------------------------------------
Route A (BO7 operator skins) was fixed by character_skins_fix
(17 wrong skins re-picked, wrong 17 -> 0). Route B (the BO7
stand-in body a hero falls back to when the skin is refused, or
for the 3 skinless creatures) is still bad:

  * 399 human heroes in zombie bodies (a rotting zombie variant
    of a human outfit - e.g. Anakin = rotting robed zombie).
  * 6 headless bodies (a body with no head mesh at all).
  * 115 bodies not in the Zombies model pool at all (the fallback
    cannot load in Zombies, so the hero plays as the stock
    operator instead).
  * 10 heroes below 50 confidence (lowest 40, KHEM VAL).
  * 13 heroes on obvious junk/test bodies - 7 on
    c_t10_usa_pl_poodle_turd_gem_* bodies, 6 on
    c_t10_pl_base_*_viewlegs (first-person leg models).
  * 3 characters.json <-> hero_bodies.json mismatches (idx 130
    Rakghoul, 242 Force Zombie, 250 Wampa - the skins tool
    overrode the body to a map-safe creature body after the
    scoring run; characters.json is what the Maker uses).
  * 7 male heroes are classified FEMALE by the matcher's
    FEMALE_NAMES ("reva" inside "revan", "val" in KHEM VAL,
    "morgan" in MORGAN KATARN, "cere" inside "ceremony") -
    their recorded scores used the wrong gender, and DARTH
    REVAN was re-matched to a girl's body. Fixed here too.

Why the matcher did this (read from the repo code, not guessed)
--------------------------------------------------------------
tools/match_heroes_to_bo7_bodies.py score() penalises a zombie
body on a human hero by only -8, while a category fit is worth
+50, colour +15, gender +10 and "loads in Zombies" +10. A robed
zombie (50 + 15 + 10 + 10 - 8 = 77 raw) beats a clean operator
body (18 + 0 + 10 + 10 + 5 = 43 raw) every time. The -8 is the
bug: a rotting corpse is a wrong look, not a minor deduction.
usable_body() also lets junk through: "viewlegs" is not in
PART_TOKENS, and there is no blocklist for test bodies, so
poodle_turd_gem and viewlegs bodies pass as candidates.
character_roster.py even notes it: "No auto-fix for zombie_body
/ headless_body / low_confidence: re-picking with the same
scoring can return another zombie body, so the owner picks".
This module is that auto-fix, with corrected scoring, so a
re-pick can never return another zombie body.

What this module does
---------------------
1. check - audit a roster (counts + mismatches + junk list).
   Reuses character_look_confidence.assess_roster() when that
   module is importable next to this one; otherwise it uses the
   same flag rules implemented locally (identical definitions:
   zombie tokens {"zmb", "zombie"}, headless in the name,
   in_zombies False, score < 50).
2. rematch - re-match every hero that needs it, with the
   CORRECTED rules (see eligible_body()):
   * a zombie-token body is never picked for a non-creature hero
   * a headless body is never picked for a non-creature hero
   * a body that does not load in Zombies is never picked
   * a junk/test body is never picked (any hero)
   * a swap is applied only when the new body scores >= 50 on
     the ORIGINAL 0-100 scale ("fair" band or better, same scale
     as the recorded body_score, recomputed with the matcher's
     own score()). Below 50 the hero is labelled
     "no good body in pool" and keeps its old body - a bad
     clean body (e.g. Anakin in a pink poodle-gem body, score
     31) is worse than a labelled zombie body.
   Greedy assignment, most-constrained first, reuse penalty 6 -
   the same algorithm as the matcher, so results are comparable.
3. fix - write the accepted swaps to a copy of
   characters.json (+ .bak) and to hero_bodies.json, and align
   the 3 mismatch rows to characters.json (characters.json wins).
4. report - a markdown review, worst first.

Pools
-----
--pool observed (default offline): the bodies already in the
repo data (333 distinct bodies in characters.json /
hero_bodies.json). This pool is BIASED: it only contains bodies
the OLD matcher chose, so clean bodies that lost by a few
points under the -8 penalty never appear here. On the real
roster it fixes 252 of 527 needy heroes and labels 275
"no good body in pool" (214 robed, 61 helmet - the two cats
with almost no clean in-Zombies body in the observed pool).
--pool-lua <zm_builder_models_post.lua>: the real Forge model
pool from Matthew's PC. THIS is the mode Claude runs: with the
full pool and the patched matcher, clean robed/weaver bodies
that lost to zombie robes by a few points under -8 win under
the corrected rules. Expect far more than 252 fixes there;
this module reports the observed-pool numbers as a floor,
never as the full-pool result.

What it will NOT do
-------------------
* It will NOT make BO7 load any BO7/BO3 character body in-game.
  Kronos v1.42 cannot load new models, materials, zones or
  world textures; that waits for a supported loader (Kronos /
  Hina / official). This only maps heroes to EXISTING BO7
  bodies correctly.
* It will not invent a body or a score. Every candidate comes
  from a real pool file; every score is the matcher's own
  score() on the original 0-100 scale.
* It will not touch Route A skins (already fixed, separate
  zip), will not auto-decide HOLIDAY #326 or the civilian rule
  (owner decisions), and will not run --prefer-base (owner call).
* It will not publish game assets.

CLI:
  py -3.12 character_bodies_fix.py check <characters.json>
      [--hero-bodies hero_bodies.json] [--out report.md]
  py -3.12 character_bodies_fix.py rematch <characters.json>
      [--hero-bodies hero_bodies.json]
      [--pool observed | --pool-lua zm_builder_models_post.lua]
      [--out report.md] [--fix-out characters_fixed.json]
      [--bodies-out hero_bodies_fixed.json]
  py -3.12 character_bodies_fix.py report <characters.json>
      [--hero-bodies hero_bodies.json] [--out report.md]
Exit codes: 0 ok, 1 problems found by check / bad input, 2 usage.
``fix`` writes a characters.json.bak next to the input file.
"""
import json
import logging
import os
import re
import sys
import time
from collections import Counter

LOW_THRESHOLD = 50          # "fair" band floor: a swap must score >= 50
REUSE_PENALTY = 6           # same as match_heroes_to_bo7_bodies.py
MAX_RAW = 90                # 50 + 15 + 10 + 10 + 5, same as the matcher
ZOMBIE_TOKENS = {"zmb", "zombie"}
JUNK_BODY_TOKENS = {"poodle", "turd", "viewlegs", "invisible", "dst", "upleg"}  # merge 12-01: + invisible / destroyed (dst) / leg-part bodies
MISMATCH_IDX = (130, 242, 250)

# ------------------------------------------------------------------ vendored
# scoring (identical to tools/match_heroes_to_bo7_bodies.py at
# commit c2f86e7, copied here so this module works standalone in
# tools/ before the patch lands; the patch in patches/ makes the
# repo file behave the same way - see _verify_patched_matcher()).
CAT_RULES = [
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
HERO_RULES = [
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
                r"qi'ra|qira|enfys|omega|fennec|cara dune|koska|elsbeth|shin hati|handmaiden|hondo-less|steela|riyo|ketsu|asajj|jocasta|depa|yaddle|adi gallia|stass|mother|lady|duchess|satine|"
                r"\bshe\b|\bher\b|woman|girl|female|vette|kira|mira\b|visas|brianna|atton-less|lana|jaesa|"
                r"senya|arcann-less|vaylin|shae vizla|lana beniko|theron-less|mara jade|jaina|ochi-less|zorii|"
                r"jannah|rose\b|paige|kaydel|beaumont-less|tallie|\biden\b|zay|del meeko-less|nightsister")
# NOTE: FEMALE_NAMES differs from the repo file in four places (see
# README "gender bug"): "reva" is anchored (\breva\b) so it no
# longer matches REVAN / REVANITE; "cere" is anchored so it no
# longer matches CEREMONY (Luke); "iden" is anchored so it no
# longer matches HANDMAIDEN by accident (handmaiden is a real
# female-only word, so it is listed on its own); "morgan" and
# "val" are REMOVED - Morgan Katarn is male and Khem Val is a
# male Dashade, and no female hero in the roster is named Morgan
# or Val (Morgan Elsbeth is covered by "elsbeth"). The repo
# classifier marks 7 male heroes female (Revan x3, Revanite
# Zealot, Khem Val, Morgan Katarn, Luke Ceremony); the patch in
# patches/ carries the same fix into the matcher.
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
CAT_FIT = {
    "helmet":   {"helmet": 50, "heavy": 38, "operator": 22, "robot": 10, "civilian": 5},
    "heavy":    {"heavy": 50, "helmet": 35, "robot": 25, "operator": 10},
    "robot":    {"robot": 50, "heavy": 30, "helmet": 20, "creature": 10},
    "creature": {"creature": 50, "heavy": 15, "robed": 15, "civilian": 5},
    "robed":    {"robed": 50, "civilian": 22, "operator": 18, "helmet": 5},
    "civilian": {"civilian": 50, "operator": 38, "robed": 15, "helmet": 10},
    "operator": {"operator": 45, "civilian": 40, "helmet": 30},
}
# The corrected zombie penalty: -30, not the matcher's -8. A rotting
# zombie variant is a wrong look, not a minor deduction. This is
# the same value the patch in patches/ puts into the repo file.
ZOMBIE_PENALTY_FIXED = 30
ZOMBIE_PENALTY_OLD = 8


def _tokens(name):
    return set((name or "").lower().split("_"))


def classify_body(name):
    t = (name or "").lower().split("_")
    ts = set(t)
    cat = None
    for c, words in CAT_RULES:
        if ts & set(words.split()):
            cat = c
            break
    if cat is None and ("zombie" in ts or "zmb" in ts):
        cat = "creature" if not ({"pl", "hero"} & ts) else "civilian"
    if cat is None:
        cat = "operator"
    colors = {c for c, w in COLOR_WORDS.items() if ts & set(w.split())}
    g = "f" if ts & FEMALE_TOK else ("m" if ts & MALE_TOK else "")
    return {"cat": cat, "colors": colors, "g": g, "tok": ts}


def classify_hero(h):
    text = " ".join([h.get("name", ""), h.get("cap", ""), h.get("desc", ""), h.get("source", ""),
                     h.get("bo3_export", ""), h.get("bo3_text", "")]).lower()
    name = h.get("name", "").lower()
    cat, col, why = "operator", "", "no keyword hit: default operator"
    for c, colour, pat in HERO_RULES:
        m = re.search(pat, name)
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


def score_matcher(hc, bc, in_zm, name, zombie_penalty=ZOMBIE_PENALTY_OLD):
    """The matcher's score() verbatim (c2f86e7), with the zombie
    penalty as a parameter so the old and fixed values can be
    compared on the same inputs. -> (raw, [why, ...])."""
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
        s -= 4
    if in_zm:
        s += 10
        why.append("loads in Zombies")
    else:
        s -= 10
    if name.startswith("body_"):
        s += 5
    if hc["cat"] != "creature" and ("zmb" in bc["tok"] or "zombie" in bc["tok"]) and bc["cat"] != "creature":
        s -= zombie_penalty
    return s, why


def to_conf(raw, explicit=True):
    c = max(0, min(100, round(100 * raw / MAX_RAW)))
    return c if explicit else min(c, 60)


# ------------------------------------------------------------------ flags
def is_zombie_body(body):
    return bool(_tokens(body) & ZOMBIE_TOKENS)


def is_headless_body(body):
    b = (body or "").lower()
    return "headless" in b or "nohead" in b or "no_head" in b


def is_junk_body(body):
    """True for obvious test/joke/first-person-only bodies.

    In the real roster: c_t10_usa_pl_poodle_turd_gem_* (7 heroes)
    and c_t10_pl_base_*_viewlegs (6 heroes, first-person leg
    models). "gem" alone is NOT a junk token - it only appears
    in the poodle bodies here, and a future legit body could
    use it; "poodle" and "turd" are the markers."""
    return bool(_tokens(body) & JUNK_BODY_TOKENS)


def is_creature_hero(hero_cat, name=""):
    if (hero_cat or "").lower() == "creature":
        return True
    if hero_cat:
        return False
    return False


def hero_class(hero, entry=None):
    """-> classify_hero() result, with the recorded hero_cat from
    hero_bodies.json preferred (the original run had the BO3
    sheet text, which is not in the repo)."""
    row = hero.get("row") if isinstance(hero.get("row"), dict) else {}
    hc = classify_hero({"name": row.get("name", "") or hero.get("name", ""),
                        "cap": row.get("cap", ""), "desc": row.get("desc", ""),
                        "source": "", "bo3_export": "", "bo3_text": "",
                        "era": row.get("era")})
    entry = entry or {}
    if entry.get("hero_cat"):
        hc = dict(hc)
        hc["cat"] = entry["hero_cat"]
    return hc


def hero_name(hero):
    row = hero.get("row") if isinstance(hero.get("row"), dict) else {}
    return str(row.get("name") or hero.get("name") or "")


def parse_body_score(raw):
    """-> (score or None, basis). Non-numeric values ("map-safe
    creature (skins tool)", "owner pick", "") are overrides, not
    zeroes - same rule as character_look_confidence.py."""
    s = "" if raw is None else str(raw).strip()
    if not s:
        return None, "no score recorded"
    if s.isdigit():
        n = int(s)
        if 0 <= n <= 100:
            return n, "computed Route B score"
        return max(0, min(100, n)), "computed Route B score (clamped from %s)" % s
    return None, "no computed score (%s)" % s


# ------------------------------------------------------------------ pool
B62 = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def parse_forge_pool(path):
    """-> (pool, zm) from a Forge zm_builder_models_post.lua,
    using the matcher's own load_models() logic (same pool split,
    same base-62 section decoding). pool = every model name in
    the pool list; zm = the ones in a Zombies / Every mode
    section."""
    import re as _re
    src = open(path, encoding="utf-8", errors="replace").read()
    pool_txt = src.split("pool=[==[", 1)[1].split("]==]", 1)[0]
    pool = [line.strip() for line in pool_txt.splitlines() if line.strip()]
    zm = set()
    for m in _re.finditer(r'\{"([^"]*)","[^"]*",(\d+),"([0-9a-zA-Z]*)"', src):
        label, ids = m.group(1), m.group(3)
        if not (label.startswith("Zombies") or label == "Every mode"):
            continue
        for i in range(0, len(ids) - 2, 3):
            n = B62.index(ids[i]) * 3844 + B62.index(ids[i + 1]) * 62 + B62.index(ids[i + 2])
            if n < len(pool):
                zm.add(pool[n])
    return pool, zm


def eligible_body(body, hero_cat, in_zm):
    """-> (True, "") or (False, reason). The corrected candidate
    rules - the same rules the patch puts into the matcher.
    Creature heroes keep zombie bodies (a zombie body on a
    creature is the right look); junk bodies are excluded for
    everyone, including creatures."""
    if is_junk_body(body):
        return False, "junk/test body"
    if hero_cat != "creature":
        if is_zombie_body(body):
            return False, "zombie body on a human hero"
        if is_headless_body(body):
            return False, "headless body"
    if in_zm is not True:
        return False, "does not load in Zombies"
    return True, ""


# ------------------------------------------------------------------ files
def load_characters_json(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    heroes = data.get("heroes") if isinstance(data, dict) else data
    out = [h for h in (heroes or []) if isinstance(h, dict) and h.get("idx") != 0]
    return out, data


def load_hero_bodies_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {str(k): v for k, v in (data or {}).items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_observed_pool(heroes, hero_bodies):
    """-> {body: {"cat", "zombies"}} from the bodies already in
    the repo data. Bodies whose zombies flag is unknown (only
    in characters.json, e.g. the 3 mismatch bodies) are recorded
    with zombies None and are never eligible candidates."""
    pool = {}
    for h in heroes:
        b = h.get("body") or ""
        if not b:
            continue
        entry = hero_bodies.get(str(h.get("idx"))) or {}
        pool.setdefault(b, {"cat": entry.get("body_cat") or classify_body(b)["cat"],
                            "zombies": entry.get("zombies")})
    for key, entry in hero_bodies.items():
        b = (entry or {}).get("body") or ""
        if b and b not in pool:
            pool[b] = {"cat": entry.get("body_cat") or classify_body(b)["cat"],
                       "zombies": entry.get("zombies")}
    return pool


def load_lua_pool(path):
    """-> {body: {"cat", "zombies"}} from a Forge pool lua."""
    pool, zm = parse_forge_pool(path)
    out = {}
    for b in pool:
        out[b] = {"cat": classify_body(b)["cat"], "zombies": b in zm}
    return out


# ------------------------------------------------------------------ audit
def needs_rematch(hero, entry):
    """-> [reason, ...] (empty = this hero's body is fine).
    Creature heroes are never re-matched: a zombie body on a
    creature is correct, and their bodies were hand-overridden
    to map-safe ones by the skins tool."""
    entry = entry or {}
    if (entry.get("hero_cat") or "").lower() == "creature":
        return []
    reasons = []
    body = hero.get("body") or ""
    if not body:
        return []
    if is_zombie_body(body):
        reasons.append("zombie_body")
    if is_headless_body(body):
        reasons.append("headless_body")
    if entry.get("zombies") is False:
        reasons.append("body_not_in_zm")
    if is_junk_body(body):
        reasons.append("junk_body")
    return reasons


def audit(heroes, hero_bodies):
    """-> (rows, summary). rows: one dict per hero with its
    flags; summary: the counts the report prints. Score bands
    follow character_look_confidence.py (low < 50, fair 50-69,
    good 70-84, strong 85+)."""
    rows = []
    for h in heroes:
        entry = hero_bodies.get(str(h.get("idx"))) or {}
        score, basis = parse_body_score(h.get("body_score"))
        if isinstance(entry.get("score"), int) and score is not None and entry["score"] != score:
            score_note = "characters.json %s vs hero_bodies.json %s" % (score, entry["score"])
        else:
            score_note = ""
        body = h.get("body") or ""
        flags = []
        if needs_rematch(h, entry):
            flags.extend(needs_rematch(h, entry))
        if score is not None and score < LOW_THRESHOLD:
            flags.append("low_confidence")
        if entry.get("body") and body and entry["body"] != body:
            flags.append("body_mismatch")
        if entry.get("body") and not body:
            flags.append("body_missing_in_characters")
        rows.append({"idx": h.get("idx"), "name": hero_name(h), "body": body,
                     "score": score, "score_basis": basis, "score_note": score_note,
                     "hero_cat": entry.get("hero_cat") or "",
                     "body_cat": entry.get("body_cat") or "",
                     "in_zombies": entry.get("zombies"),
                     "flags": flags, "entry": entry})
    scores = [r["score"] for r in rows if r["score"] is not None]
    scores_sorted = sorted(scores)
    median = scores_sorted[len(scores_sorted) // 2] if scores_sorted else None
    summary = {
        "heroes": len(rows),
        "with_body": sum(1 for r in rows if r["body"]),
        "below_50": sum(1 for r in rows if r["score"] is not None and r["score"] < LOW_THRESHOLD),
        "median": median,
        "zombie_body_human": sum(1 for r in rows if "zombie_body" in r["flags"]),
        "headless_body": sum(1 for r in rows if "headless_body" in r["flags"]),
        "not_in_zombies": sum(1 for r in rows if "body_not_in_zm" in r["flags"]),
        "junk_body": sum(1 for r in rows if "junk_body" in r["flags"]),
        "needs_rematch": sum(1 for r in rows if r["flags"] and
                             any(f in r["flags"] for f in ("zombie_body", "headless_body",
                                                          "body_not_in_zm", "junk_body"))),
        "body_mismatch": sum(1 for r in rows if "body_mismatch" in r["flags"]),
        "no_score": sum(1 for r in rows if r["body"] and r["score"] is None),
    }
    return rows, summary


def mismatch_rows(heroes, hero_bodies):
    """-> [{idx, name, characters_body, hero_bodies_body, ...}]
    for heroes whose characters.json body differs from
    hero_bodies.json. characters.json wins (it is what the
    Maker uses); the fix aligns hero_bodies.json to it."""
    out = []
    for h in heroes:
        entry = hero_bodies.get(str(h.get("idx"))) or {}
        if entry.get("body") and h.get("body") and entry["body"] != h["body"]:
            out.append({"idx": h.get("idx"), "name": hero_name(h),
                        "characters_body": h.get("body"),
                        "hero_bodies_body": entry.get("body"),
                        "characters_score": h.get("body_score"),
                        "hero_bodies_score": entry.get("score"),
                        "hero_cat": entry.get("hero_cat"),
                        "body_cat": classify_body(h.get("body") or "")["cat"]})
    return out


def corrected_mismatch_entry(hero, entry):
    """-> the hero_bodies.json row that matches characters.json
    for a mismatched hero. Score is None with a note: the
    recorded score belonged to the OLD body, and the new body
    is a skins-tool override ("map-safe creature"), not a
    computed match. zombies is None (unknown here - verify
    from the Forge pool on the PC)."""
    return {"name": hero_name(hero),
            "era": (hero.get("row") or {}).get("era"),
            "body": hero.get("body"),
            "score": None,
            "hero_cat": (entry or {}).get("hero_cat"),
            "body_cat": classify_body(hero.get("body") or "")["cat"],
            "zombies": None,
            "reason": "map-safe creature (skins tool) override - body taken from "
                      "characters.json; score not computed for this body; "
                      "verify Zombies loading from the Forge pool on the PC"}


# ------------------------------------------------------------------ rematch
def rematch(heroes, hero_bodies, pool, pool_name="observed"):
    """-> (fix, nogood, stats).

    fix: {idx: {"body", "score", "raw", "why", "old_body",
    "old_score", "hero_cat"}} for heroes re-matched to a body
    that passes eligible_body() and scores >= LOW_THRESHOLD on
    the ORIGINAL scale (recomputed with the matcher's own
    score(), zombie penalty -8 - so the new score is directly
    comparable to the recorded body_score).
    nogood: [{idx, name, hero_cat, best_body, best_score, reason}]
    for heroes where no candidate reaches 50: they keep their
    old body and are labelled "no good body in pool" - a bad
    clean body is worse than a labelled zombie body.
    Greedy, most-constrained first (explicit category first,
    then idx), reuse penalty 6 - the matcher's own algorithm.
    Creature heroes are never re-matched.
    """
    bcls = {b: classify_body(b) for b in pool}
    hcls = {}
    for h in heroes:
        hcls[h["idx"]] = hero_class(h, hero_bodies.get(str(h.get("idx"))))
    need = []
    for h in heroes:
        entry = hero_bodies.get(str(h.get("idx"))) or {}
        if needs_rematch(h, entry):
            need.append(h)
    need_ids = {h["idx"] for h in need}
    uses = Counter(h.get("body") for h in heroes
                   if h.get("body") and h["idx"] not in need_ids)
    order = sorted(need, key=lambda h: (not hcls[h["idx"]]["explicit"], h["idx"]))
    fix, nogood = {}, []
    for h in order:
        hc = hcls[h["idx"]]
        best = None
        for b, info in pool.items():
            ok, _why = eligible_body(b, hc["cat"], info["zombies"])
            if not ok:
                continue
            s, why = score_matcher(hc, bcls[b], True, b,
                                   zombie_penalty=ZOMBIE_PENALTY_OLD)
            s2 = s - REUSE_PENALTY * uses[b]
            if best is None or s2 > best[0]:
                best = (s2, s, b, why)
        if best is None:
            nogood.append({"idx": h["idx"], "name": hero_name(h), "hero_cat": hc["cat"],
                           "best_body": None, "best_score": None,
                           "reason": "no eligible body in the %s pool at all" % pool_name})
            continue
        _s2, raw, b, why = best
        conf = to_conf(raw, hc["explicit"])
        old_score, _basis = parse_body_score(h.get("body_score"))
        if conf >= LOW_THRESHOLD:
            fix[h["idx"]] = {"body": b, "score": conf, "raw": raw, "why": why,
                             "old_body": h.get("body"), "old_score": old_score,
                             "hero_cat": hc["cat"]}
            uses[b] += 1
        else:
            nogood.append({"idx": h["idx"], "name": hero_name(h), "hero_cat": hc["cat"],
                           "best_body": b, "best_score": conf,
                           "reason": "best eligible body scores %d (< %d) - no good body in pool"
                                     % (conf, LOW_THRESHOLD)})
    stats = {"pool": pool_name, "pool_bodies": len(pool),
             "need": len(need), "fixed": len(fix), "no_good": len(nogood),
             "no_good_by_cat": dict(Counter(n["hero_cat"] for n in nogood)),
             "fixed_bands": {"strong": sum(1 for v in fix.values() if v["score"] >= 85),
                             "good": sum(1 for v in fix.values() if 70 <= v["score"] < 85),
                             "fair": sum(1 for v in fix.values() if 50 <= v["score"] < 70)},
             "fixed_same_cat": sum(1 for idx, v in fix.items()
                                   if bcls[v["body"]]["cat"] == v["hero_cat"])}
    return fix, nogood, stats


def apply_fix(heroes_data, hero_bodies, fix):
    """-> (new_characters_data, new_hero_bodies, n_changed).
    Applies fix to COPIES. characters.json: only body and
    body_score change for fixed heroes. hero_bodies.json:
    fixed rows get the new body/score/hero_cat/body_cat,
    zombies True and a reason string; the 3 mismatch rows are
    aligned to characters.json (see corrected_mismatch_entry).
    Nothing else in either file changes."""
    import copy
    new_data = copy.deepcopy(heroes_data)
    new_heroes = new_data.get("heroes") if isinstance(new_data, dict) else new_data
    by_idx = {h["idx"]: h for h in new_heroes if isinstance(h, dict)}
    for idx, v in fix.items():
        h = by_idx.get(idx)
        if h is None:
            continue
        h["body"] = v["body"]
        h["body_score"] = str(v["score"])
    new_bodies = copy.deepcopy(hero_bodies)
    for idx, v in fix.items():
        key = str(idx)
        entry = dict(new_bodies.get(key) or {})
        entry.update({"body": v["body"], "score": v["score"],
                      "hero_cat": v["hero_cat"],
                      "body_cat": classify_body(v["body"])["cat"],
                      "zombies": True,
                      "reason": "bodies fix: " + "; ".join(v["why"]) +
                                " (old body %s, old score %s)"
                                % (v["old_body"], v["old_score"])})
        new_bodies[key] = entry
    n_mismatch = 0
    for h in new_heroes:
        if isinstance(h, dict) and h.get("idx") in MISMATCH_IDX:
            entry = hero_bodies.get(str(h.get("idx"))) or {}
            if entry.get("body") and h.get("body") and entry["body"] != h["body"]:
                new_bodies[str(h["idx"])] = corrected_mismatch_entry(h, entry)
                n_mismatch += 1
    return new_data, new_bodies, len(fix), n_mismatch


# ------------------------------------------------------------------ report
def render_report(rows, summary, fix=None, nogood=None, stats=None,
                  mismatches=None, title="Hero -> BO7 body re-match report"):
    lines = [ "# " + title, "",
              "Route B (BO7 stand-in body) only. Route A skins are NOT "
              "touched here - they were fixed separately "
              "(character_skins_fix). Every assignment below is "
              "verified in data only - check it in game before "
              "calling it proven. A body_score is the matcher's own "
              "computed 0-100 score; skins have no numeric score.",
              "",
              "%d heroes: %d below 50 confidence (median %s); %d human "
              "heroes in zombie bodies; %d headless bodies; %d bodies "
              "not in Zombies; %d on junk/test bodies; %d need a "
              "re-match; %d characters.json <-> hero_bodies.json "
              "mismatches."
              % (summary["heroes"], summary["below_50"], summary["median"],
                 summary["zombie_body_human"], summary["headless_body"],
                 summary["not_in_zombies"], summary["junk_body"],
                 summary["needs_rematch"], summary["body_mismatch"]),
              ""]
    if mismatches:
        lines += ["## characters.json <-> hero_bodies.json mismatches",
                  "",
                  "characters.json wins (it is what the Maker uses). "
                  "The fix aligns hero_bodies.json to it; the recorded "
                  "score belonged to the OLD body, so the corrected row "
                  "has no computed score.",
                  ""]
        for m in mismatches:
            lines.append("- %s %s: characters.json `%s` (score %s) vs "
                         "hero_bodies.json `%s` (score %s)"
                         % (m["idx"], m["name"], m["characters_body"],
                            m["characters_score"], m["hero_bodies_body"],
                            m["hero_bodies_score"]))
        lines.append("")
    if stats is not None:
        lines += ["## Re-match (%s pool, %d bodies)" % (stats["pool"], stats["pool_bodies"]),
                  "",
                  "%d heroes needed a re-match: %d fixed (score >= 50: "
                  "%d strong, %d good, %d fair; %d same-category) and "
                  "%d labelled \"no good body in pool\" (%s)."
                  % (stats["need"], stats["fixed"],
                     stats["fixed_bands"]["strong"], stats["fixed_bands"]["good"],
                     stats["fixed_bands"]["fair"], stats["fixed_same_cat"],
                     stats["no_good"],
                     ", ".join("%s %d" % kv for kv in
                               sorted(stats["no_good_by_cat"].items())) or "-"),
                  "",
                  "Gender bug fixed in the classifier (see README): the "
                  "repo FEMALE_NAMES matched 7 male heroes as female - "
                  "DARTH REVAN (x2), REVAN, REVANITE ZEALOT (\"reva\" "
                  "inside \"revan\"), KHEM VAL (\"val\"), MORGAN KATARN "
                  "(\"morgan\"), LUKE SKYWALKER, CEREMONY (\"cere\" inside "
                  "\"ceremony\"). Their recorded scores used the wrong "
                  "gender (+10 / -20); this re-match scores them male. "
                  "The Handmaiden and Iden Versio are still female.",
                  "",
                  "The observed pool only contains bodies the OLD "
                  "matcher chose, so clean bodies that lost by a few "
                  "points under the -8 zombie penalty never appear "
                  "here. Re-run with --pool-lua on the PC (full Forge "
                  "pool + patched matcher) to fix the no-good heroes.",
                  ""]
    if fix:
        lines += ["## Fixed (%d)" % len(fix), "",
                  "| # | hero | old body (score) | new body (score) | why |",
                  "|---|---|---|---|---|"]
        for idx in sorted(fix, key=lambda i: (fix[i]["score"], i)):
            v = fix[idx]
            name = next((r["name"] for r in rows if r["idx"] == idx), str(idx))
            lines.append("| %s | %s | %s (%s) | %s (%s) | %s |"
                         % (idx, name, v["old_body"], v["old_score"],
                            v["body"], v["score"], "; ".join(v["why"])))
        lines.append("")
    if nogood:
        lines += ["## No good body in pool (%d) - old body kept, labelled" % len(nogood), "",
                  "| # | hero | cat | old body | best eligible body (score) |",
                  "|---|---|---|---|---|"]
        by_idx = {r["idx"]: r for r in rows}
        for n in sorted(nogood, key=lambda x: (x["hero_cat"], x["idx"])):
            old = by_idx.get(n["idx"], {})
            lines.append("| %s | %s | %s | %s | %s (%s) |"
                         % (n["idx"], n["name"], n["hero_cat"],
                            old.get("body") or "-",
                            n["best_body"] or "-", n["best_score"] if n["best_score"] is not None else "-"))
        lines.append("")
    lines += ["## Worst heroes still flagged", ""]
    bad = [r for r in rows if r["flags"]]
    bad.sort(key=lambda r: (r["score"] if r["score"] is not None else 999, r["idx"]))
    for r in bad[:120]:
        lines.append("- %3s | %-32s | %-52s | %s | %s"
                     % (r["idx"], r["name"], r["body"],
                        r["score"] if r["score"] is not None else "-",
                        "; ".join(r["flags"])))
    if len(bad) > 120:
        lines.append("- ... and %d more flagged heroes (see the full audit output)" % (len(bad) - 120))
    lines.append("")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ CLI
def _load_inputs(characters_path, hero_bodies_path):
    heroes, data = load_characters_json(characters_path)
    bodies = load_hero_bodies_json(hero_bodies_path) if hero_bodies_path else {}
    return heroes, data, bodies


log = logging.getLogger("character_bodies_fix")


def load_config(path):
    """the --config file: a JSON object, e.g. {"performance": {"profile": true, "timing_report": "t.json"}}"""
    with open(path, encoding="utf-8-sig") as f:
        d = json.load(f)
    if not isinstance(d, dict):
        raise SystemExit("%s is not a settings file (a JSON object is needed)" % path)
    return d


def _cli(argv):
    import argparse
    ap = argparse.ArgumentParser(description="Route B body re-match for Blackwing Character Maker")
    ap.add_argument("--config", help="JSON config file for scoring thresholds and filters")
    ap.add_argument("--profile", action="store_true", help="enable performance profiling")
    ap.add_argument("--timing-report", help="write timing report to JSON file")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ck = sub.add_parser("check", help="audit a roster")
    ck.add_argument("characters")
    ck.add_argument("--hero-bodies")
    ck.add_argument("--out")
    rm = sub.add_parser("rematch", help="re-match heroes that need it")
    rm.add_argument("characters")
    rm.add_argument("--hero-bodies")
    rm.add_argument("--pool", choices=["observed"], default="observed")
    rm.add_argument("--pool-lua", help="Forge zm_builder_models_post.lua (full pool, PC mode)")
    rm.add_argument("--out")
    rm.add_argument("--fix-out", help="write fixed characters.json here")
    rm.add_argument("--bodies-out", help="write fixed hero_bodies.json here")
    rp = sub.add_parser("report", help="write the audit report")
    rp.add_argument("characters")
    rp.add_argument("--hero-bodies")
    rp.add_argument("--out")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    
    # Load config
    config = load_config(a.config) if a.config else None
    
    # Apply profile settings from config
    if config and config.get("performance", {}).get("profile"):
        a.profile = True
    if config and config.get("performance", {}).get("timing_report"):
        a.timing_report = config["performance"]["timing_report"]
    
    timing = {}
    def timed(name, func, *args, **kwargs):
        start = time.perf_counter()
        result = func(*args, **kwargs)
        elapsed = time.perf_counter() - start
        timing[name] = elapsed
        if a.profile:
            log.info(f'TIMING: {name} took {elapsed:.3f}s')
        return result
    
    heroes, data, bodies = timed("load_inputs", _load_inputs, a.characters, getattr(a, "hero_bodies", None))
    rows, summary = timed("audit", audit, heroes, bodies)
    mismatches = timed("mismatch_rows", mismatch_rows, heroes, bodies)

    if a.cmd == "check":
        text = render_report(rows, summary, mismatches=mismatches)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
            print("wrote %s" % a.out)
        print("%d heroes, %d below 50 (median %s), %d human heroes in zombie bodies, "
              "%d headless, %d not in Zombies, %d junk, %d need re-match, %d mismatches"
              % (summary["heroes"], summary["below_50"], summary["median"],
                 summary["zombie_body_human"], summary["headless_body"],
                 summary["not_in_zombies"], summary["junk_body"],
                 summary["needs_rematch"], summary["body_mismatch"]))
        _output_timing(a, timing)
        return 1 if summary["needs_rematch"] or summary["body_mismatch"] else 0

    if a.cmd == "report":
        text = render_report(rows, summary, mismatches=mismatches)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
            print("wrote %s" % a.out)
        else:
            print(text, end="")
        _output_timing(a, timing)
        return 0

    # rematch
    if getattr(a, "pool_lua", None):
        pool = timed("load_lua_pool", load_lua_pool, a.pool_lua)
        pool_name = "forge-pool"
    else:
        pool = timed("load_observed_pool", load_observed_pool, heroes, bodies)
        pool_name = "observed"
    fix, nogood, stats = timed("rematch", rematch, heroes, bodies, pool, pool_name)
    # After-summary must audit against the FIXED hero_bodies too:
    # a fixed hero's old entry still says zombies False / old body.
    new_data, new_bodies, n_changed, n_mis = timed("apply_fix", apply_fix, data, bodies, fix)
    fixed_heroes = new_data.get("heroes") if isinstance(new_data, dict) else new_data
    _rows_after, after = timed("audit_after", audit, [h for h in fixed_heroes if isinstance(h, dict) and h.get("idx") != 0],
                               new_bodies)
    text = render_report(rows, summary, fix=fix, nogood=nogood,
                         stats=stats, mismatches=mismatches)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        print("wrote %s" % a.out)
    if a.fix_out:
        bak = a.characters + ".bak"
        with open(bak, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        with open(a.fix_out, "w", encoding="utf-8") as f:
            json.dump(new_data, f, indent=1)
        print("wrote %s (%d heroes changed, backup %s)" % (a.fix_out, n_changed, bak))
        if a.bodies_out:
            with open(a.bodies_out, "w", encoding="utf-8") as f:
                json.dump(new_bodies, f, indent=1)
            print("wrote %s (%d mismatch rows aligned)" % (a.bodies_out, n_mis))
    print("pool %s (%d bodies): %d need re-match, %d fixed, %d no good body in pool"
          % (pool_name, stats["pool_bodies"], stats["need"], stats["fixed"], stats["no_good"]))
    print("after: below 50: %d (was %d), median %s (was %s), human heroes in zombie bodies: "
          "%d (was %d), headless: %d (was %d), not in Zombies: %d (was %d)"
          % (after["below_50"], summary["below_50"], after["median"], summary["median"],
             after["zombie_body_human"], summary["zombie_body_human"],
             after["headless_body"], summary["headless_body"],
             after["not_in_zombies"], summary["not_in_zombies"]))
    _output_timing(a, timing)
    return 0


def _output_timing(a, timing):
    """Output timing report if requested."""
    if a.profile or a.timing_report:
        timing_report = {
            "total_time": sum(timing.values()),
            "breakdown": timing,
            "config_used": a.config is not None,
        }
        if a.timing_report:
            with open(a.timing_report, 'w', encoding='utf-8') as f:
                json.dump(timing_report, f, indent=2)
            log.info(f'Timing report written to {a.timing_report}')
        if a.profile:
            log.info(f'Total time: {timing_report["total_time"]:.3f}s')
            for name, t in timing.items():
                log.info(f'  {name}: {t:.3f}s ({t/timing_report["total_time"]*100:.1f}%)')


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
