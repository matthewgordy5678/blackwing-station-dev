"""Get the BO7 operator skins (Route A) to work on the characters.

What this is
------------
Character Maker matches each Blackwing hero to a real BO7 operator skin
(route A: the game's own operator call, body + head + first-person arms).
The matcher in tools/match_heroes_to_bo7_skins.py does that from the skin
NAMES only, and it has three offline-fixable problems:

1.  Its NAME_RULES do not know a whole set of heroes (Dark Forces II,
    Force Unleashed, KOTOR, SWTOR), so those heroes fall through to the
    default "operator" want (tag 'a' only) and their real skins get
    flagged as wrong -- or, worse, the verifier cannot tell a right skin
    from a wrong one.  This module extends the name rules with the
    missing people (each pattern is checked against the real roster so
    it matches only its intended heroes) and re-verifies everybody.
2.  17 heroes genuinely wear the wrong skin for who they are (a robed
    skin on a soldier, an armour skin on a Jedi, a smuggler skin on a
    Wookiee, ...).  ``fix`` re-picks those from the same min-use,
    colour-aware rule the matcher itself uses -- never a skin id that
    is not in the 101.
3.  203 heroes wear a _bc / _bp variant skin.  Those are BlackCell /
    Battle Pass variants: whether the game accepts them as standalone
    loot refs is UNVERIFIED, and the GSC valid-check refuses a skin it
    does not accept (falling back to the Route B body).  Where a base
    twin exists with identical tags, ``fix --prefer-base`` swaps to the
    base.  Off by default; it is a safety-vs-variety call for the owner.

What this is NOT
----------------
* It does NOT make BO7 load new skins.  It only maps heroes to the
  existing BO7 operator skins correctly.  A skin still has to pass the
  game's own valid-check in a match; every assignment here stays
  labelled "verified in data only -- needs an in-game check".
* Route A skins still get NO numeric confidence score (same rule as
  the look-confidence upgrade: the score was never verified in game).
* It does NOT touch Route B bodies, voices, perks or portraits.

How the skin gets into the game (verified in the repo, 2026-12-01)
------------------------------------------------------------------
  characters.json row.bo7_skin
    -> blackwing_heroes_data_post.lua hero row (fmt_hero_row writes
       every row key verbatim, so bo7_skin rides along)
    -> blackwing_operators_post.lua heroSkin(h) -> dvar bw_hero_skin
    -> zm_blackwing_heroes.gsc Route A: valid-check, then the operator
       call with the skin ref; if the game refuses it, Route B body.
The write path works: on the 2026-12-01 repo data the json and the lua
agree on all 735 skins (0 mismatches).  ``check --lua`` re-verifies
that, so a json edit that was never rebuilt into the lua is caught
instead of silently dropping the skin in game.

Counts on the 2026-12-01 repo data (738 heroes, idx != 0)
----------------------------------------------------------
  735 with a skin, 3 without (Rakghoul / Force Zombie / Wampa --
  creatures, correctly skinless, on map-safe creature bodies).
  0 invalid skins (every bo7_skin is one of the 101).
  Before this fix, the old name rules flagged 57 heroes as "wrong".
  After the extended rules: 43 of those verify as correct (their
  skins were right, the classifier was wrong), 13 genuinely need a
  new skin, 1 (HOLIDAY) is unclassified and left for the owner.
  The extensions also reclassify 6 more heroes, 4 of which need a
  new skin (Kyle Katarn (Empire at War), Lord Cytharat, Lord Kanoth,
  Lord Dramath).  Total ``fix`` changes: 17 rows.
  ``fix --prefer-base`` additionally swaps 103 variant skins to their
  base twin (all 14 twins have identical tags, verified).

Usage
-----
  py -3.12 character_skins_fix.py check <characters.json>
        [--ms match_heroes_to_bo7_skins.py] [--lua blackwing_heroes_data_post.lua]
        [--json] [--report review.md]
  py -3.12 character_skins_fix.py fix <characters.json> [--out FILE]
        [--ms ...] [--prefer-base] [--dry-run] [--json]
  py -3.12 character_skins_fix.py sync <characters.json> <heroes_data_post.lua>
Exit codes: 0 clean / no changes, 1 problems found / changes made,
2 bad input.  ``fix`` writes a characters.json.bak next to the input
when it writes in place.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter

# ---------------------------------------------------------------- data
# The 101 real BO7 operator skin refs, with the tags the matcher derives
# from their names.  Snapshot of tools/match_heroes_to_bo7_skins.py
# (2026-12-01, commits c2f86e7 + 700d62e).  The module parses the live
# MS file when it can and warns if it differs from this snapshot; the
# snapshot is only a fallback so ``check`` can still run without it.
SKINS_SNAPSHOT = {
 "sat_chn_pl_gold_blood_skin": ["a", "b"],
 "sat_chn_pl_gold_force_skin": ["a"],
 "sat_chn_pl_gold_hooded_skin": ["b", "r"],
 "sat_chn_pl_gold_jungle_bc_skin": ["a", "j"],
 "sat_chn_pl_gold_jungle_skin": ["a", "j"],
 "sat_chn_pl_gold_milsim_skin": ["a"],
 "sat_chn_pl_gold_proto_skin": ["a"],
 "sat_ger_pl_blue_active_skin": ["a"],
 "sat_ger_pl_blue_caesars_skin": ["n"],
 "sat_ger_pl_blue_fire_skin": ["a"],
 "sat_ger_pl_blue_proto_skin": ["a"],
 "sat_ger_pl_blue_vein_skin": ["h"],
 "sat_ger_pl_purple_chemicals_bc_skin": ["a", "w"],
 "sat_ger_pl_purple_chemicals_skin": ["a", "w"],
 "sat_ger_pl_purple_cryo_bc_skin": ["a", "w"],
 "sat_ger_pl_purple_cryo_skin": ["a", "w"],
 "sat_ger_pl_purple_fancy_skin": ["n"],
 "sat_ind_pl_azure_merc_skin": ["a", "m"],
 "sat_ind_pl_azure_proto_skin": ["a"],
 "sat_ind_pl_azure_rhino_skin": ["h"],
 "sat_ind_pl_azure_surgeon_bc_skin": ["x"],
 "sat_ind_pl_azure_surgeon_bp_skin": ["x"],
 "sat_ind_pl_violet_assassin_skin": ["b", "r"],
 "sat_ind_pl_violet_techcult_bc_skin": ["b", "r"],
 "sat_ind_pl_violet_techcult_skin": ["b", "r"],
 "sat_ind_pl_violet_web_skin": ["b"],
 "sat_jpn_pl_scarlet_battle_skin": ["a", "m"],
 "sat_jpn_pl_scarlet_fold_skin": ["a"],
 "sat_jpn_pl_scarlet_samurai_skin": ["h", "r"],
 "sat_jpn_pl_scarlet_shepard_skin": ["d", "r"],
 "sat_mex_pl_green_beta_skin": ["a"],
 "sat_mex_pl_green_corrupted_skin": ["b"],
 "sat_mex_pl_green_lofi_skin": ["c"],
 "sat_mex_pl_green_phase_skin": ["a"],
 "sat_mex_pl_green_proto_skin": ["a", "j"],
 "sat_mex_pl_indigo_heist_skin": ["s"],
 "sat_mex_pl_indigo_pirate_skin": ["s"],
 "sat_nzl_pl_rose_code_skin": ["c"],
 "sat_nzl_pl_rose_covert_skin": ["c"],
 "sat_nzl_pl_rose_proto_skin": ["a"],
 "sat_nzl_pl_rose_toa_skin": ["d", "r"],
 "sat_rus_pl_magenta_handler_bc_skin": ["s"],
 "sat_rus_pl_magenta_wasteland_skin": ["d", "s"],
 "sat_usa_pl_amber_alpine_bc_skin": ["k"],
 "sat_usa_pl_amber_alpine_bp_skin": ["k"],
 "sat_usa_pl_amber_celtic_skin": ["n"],
 "sat_usa_pl_amber_magic_skin": ["r"],
 "sat_usa_pl_amber_quad_bc_skin": ["c"],
 "sat_usa_pl_amber_quad_skin": ["c"],
 "sat_usa_pl_black_bot_skin": ["b", "t"],
 "sat_usa_pl_black_subject_bp_skin": ["b", "h"],
 "sat_usa_pl_black_virus_skin": ["b", "h"],
 "sat_usa_pl_breaker_base_skin": ["c"],
 "sat_usa_pl_cyan_augment_skin": ["a"],
 "sat_usa_pl_cyan_deadeye_skin": ["a", "m"],
 "sat_usa_pl_cyan_proto_skin": ["a"],
 "sat_usa_pl_cyan_trained_skin": ["a"],
 "sat_usa_pl_director_base_bc_skin": ["o"],
 "sat_usa_pl_director_base_skin": ["o"],
 "sat_usa_pl_director_vector_bc_skin": ["o"],
 "sat_usa_pl_director_vector_skin": ["o"],
 "sat_usa_pl_gray_proto_skin": ["a"],
 "sat_usa_pl_gray_robot_bc_skin": ["t"],
 "sat_usa_pl_gray_robot_bp_skin": ["t"],
 "sat_usa_pl_gray_slugger_skin": ["a"],
 "sat_usa_pl_maroon_abstract_skin": ["c"],
 "sat_usa_pl_maroon_medic_bp_skin": ["x"],
 "sat_usa_pl_maroon_proto_skin": ["a"],
 "sat_usa_pl_maroon_redacted_skin": ["b", "h"],
 "sat_usa_pl_maroon_shadow_bc_skin": ["a", "b"],
 "sat_usa_pl_maroon_shadow_skin": ["a", "b"],
 "sat_usa_pl_mozzarella_base_skin": ["c"],
 "sat_usa_pl_mozzarella_burrata_skin": ["c"],
 "sat_usa_pl_orange_countermeasure_bc_skin": ["a"],
 "sat_usa_pl_orange_countermeasure_skin": ["a"],
 "sat_usa_pl_orange_emea_skin": ["a"],
 "sat_usa_pl_orange_proto_skin": ["a"],
 "sat_usa_pl_overlord_base_alt_skin": ["b", "o"],
 "sat_usa_pl_raven_altitude_bc_skin": ["p"],
 "sat_usa_pl_raven_altitude_skin": ["p"],
 "sat_usa_pl_raven_base_bc_skin": ["p"],
 "sat_usa_pl_raven_base_skin": ["p"],
 "sat_usa_pl_red_beta_skin": ["a"],
 "sat_usa_pl_red_proto_skin": ["a"],
 "sat_usa_pl_red_urban_bc_skin": ["a"],
 "sat_usa_pl_silver_acid_skin": ["c"],
 "sat_usa_pl_silver_factory_skin": ["c"],
 "sat_usa_pl_silver_harsh_bc_skin": ["c"],
 "sat_usa_pl_silver_harsh_skin": ["c"],
 "sat_usa_pl_sunflower_base_skin": ["c"],
 "sat_usa_pl_voss_base_bc_skin": ["o"],
 "sat_usa_pl_voss_base_skin": ["o"],
 "sat_usa_pl_voss_cape_bc_skin": ["r"],
 "sat_usa_pl_voss_cape_skin": ["r"],
 "sat_usa_pl_white_karma_skin": ["a", "w"],
 "sat_usa_pl_white_legacy_bc_skin": ["a", "w"],
 "sat_zaf_pl_peach_cryo_skin": ["a", "w"],
 "sat_zaf_pl_peach_mud_skin": ["d"],
 "sat_zaf_pl_peach_proto_skin": ["a"],
 "sat_zaf_pl_peach_stargazer_skin": ["p"],
 "sat_zaf_pl_peach_xo_bc_skin": ["o", "p"],
}

# The snapshot above is generated verbatim from
# tools/match_heroes_to_bo7_skins.py (2026-12-01).  Do not edit it by
# hand; regenerate it from the live file instead.  _load_ms() warns if
# the live file no longer matches it.

WANT_FALLBACK = {
    "sith": ["r b", "r", "b"], "jedi": ["r !b", "r d", "r"], "trooper_white": ["w a", "w", "a"],
    "snow": ["k", "w a"], "soldier": ["a", "m"], "bounty": ["m", "h", "a"],
    "mando": ["h", "m"], "heavy_black": ["h b", "b a", "h"], "heavy": ["h", "h b"],
    "robot": ["t"], "pilot": ["p", "a"], "officer": ["o", "n"], "noble": ["n", "o", "c"],
    "smuggler": ["s", "c"], "civilian": ["c", "s", "x"], "scientist": ["x", "c"],
    "wookiee": ["k"], "hooded_small": ["r d", "r !b", "r"], "desert": ["d", "s"],
    "forest": ["j a", "j"], "operator": ["a"],
}

# Name-rule extensions: people the matcher's NAME_RULES do not know.
# (want, pattern, why).  Each pattern was checked against the real
# 738-hero roster so it matches only its intended heroes -- see the
# tests.  The same extensions go into match_heroes_to_bo7_skins.py
# (patches/match_heroes_to_bo7_skins.patch); this module applies them
# on top of whatever NAME_RULES the live file has, so ``check`` works
# before the patch is merged too.
#
# "jan ors" is deliberately scoped to the Dark Forces II version: the
# Jedi Outcast / Jedi Academy versions wear robed skins that verify as
# jedi, and only the Dark Forces II one wears a pilot skin.
RULE_EXTENSIONS = [
    ("jedi", r"kyle katarn(?! \(empire at war)|katarn(?! \(empire at war)|rahm kota|disciple|zez-kai|kira carsen|nadia grell|tol braga|nomen karr|syo bakarn|yuon par|atris",
     "named Jedi not in NAME_RULES"),
    ("sith", r"jerec|\bboc\b|sariss|\byun\b|\bpic\b|\bgorc\b|starkiller|maris brood|uthar|yuthura|jorak|ashara|\blord\b|acina|broonmark",
     "named Sith / Sith Lords not in NAME_RULES"),
    ("robot", r"\bproxy\b", "PROXY is a droid"),
    ("pilot", r"jan ors \(dark forces|juno eclipse", "named pilots"),
    ("officer", r"malavai quinn|shara jenn", "named Imperial officers"),
    ("smuggler", r"corso|risha|andronikos|akaavi|kai zykken|darmas|skavak|nok drayen|atton|rogun",
     "named smugglers / scoundrels"),
    ("bounty", r"\bmira\b|qyzen", "named bounty hunters"),
    ("soldier", r"felix iresso|lieutenant pierce|bao-dur", "named soldiers"),
    ("scientist", r"\bdoc\b|tharan cedrax", "named medics / scientists"),
    ("wookiee", r"hanharr|bowdaar", "named Wookiees not in NAME_RULES"),
]

NAME_RULES_FALLBACK = [('wookiee', 'wookiee|chewbacca|chewie|krrsantan|tarfful|zaalbar|lowbacca'),
 ('robot',
  'droid|droideka|\\br2-|c-3po|3po|bb-8|bb8|k-2so|ig-\\d|ig88|hk-\\d|hk-47|magnaguard|\\bb1\\b|\\bb2\\b|astromech|grievous|bt-1|0-0-0|chopper|\\bl3-|bd-1|huyang|robot|\\bt3-|kx-|\\bgnk|dark '
  'trooper|tc-\\d|\\br4-|\\br5-|z0-0m|scorpio|treadwell|\\bm-ox|\\bc2-|\\b2-1b|ev-9d9|probe'),
 ('heavy_black',
  'darth vader|\\bvader\\b|death trooper|purge trooper|shadow trooper|juggernaut|sith trooper'),
 ('heavy', 'praetorian|royal guard|gamorrean|heavy|wrecker|\\bbattery\\b|\\bruin\\b'),
 ('trooper_white',
  'stormtrooper|storm trooper|scout trooper|clone|\\barc\\b|captain rex|commander '
  'cody|\\bfives\\b|\\becho\\b|wolffe|\\bbly\\b|\\bgree\\b|first order '
  'trooper|shoretrooper|sandtrooper|\\bfn-|phasma|\\btk-|beach trooper|death star trooper|range '
  'trooper|\\bcody\\b|\\brex\\b'),
 ('snow', 'snowtrooper|snow trooper|hoth'),
 ('mando',
  'mandalor|boba fett|jango fett|\\bfett\\b|bo-katan|sabine|din djarin|paz vizsla|beskar|death '
  'watch|\\bgar saxon|pre vizsla|torian|mandalore|\\bkoska|axe woves'),
 ('bounty',
  'bounty|cad '
  'bane|aurra|bossk|dengar|zuckuss|4-lom|embo|\\bhunter\\b|greedo|\\bmerc|hondo|fennec|\\bmako\\b|\\bcadera'),
 ('pilot',
  'pilot|x-wing|tie fighter|gunner|wedge|biggs|poe dameron|\\bpoe\\b|snap|jessika|hera|iden|del '
  'meeko|at-at driver|at-st|\\bace\\b'),
 ('sith',
  'darth|sith|inquisitor|palpatine|sidious|emperor|kylo|knights of '
  'ren|\\bren\\b|\\bmaul\\b|dooku|tyranus|ventress|malak|nihilus|\\bsion\\b|traya|kreia|vitiate|valkorion|marr\\b|\\bsister\\b|\\bbrother\\b|reva|baylan|shin '
  'hati|snoke|nightsister|talzin|savage opress|kallig|praven|tremel|dread '
  'master|zakuul|tenebrae|arcann|vaylin|thexan|\\bscourge\\b|\\bmalgus\\b|\\bbane\\b|zannah|\\bplagueis|\\bjaesa|\\bkhem '
  'val'),
 ('hooded_small', 'jawa|ewok|wicket|treek|yoda|grogu|yaddle|babu frik|\\bteebo|\\bpaploo'),
 ('jedi',
  'jedi|obi-wan|kenobi|skywalker|anakin|\\bluke\\b|mace windu|windu|qui-gon|plo koon|ki-adi|kit '
  'fisto|aayla|ahsoka|luminara|barriss|shaak ti|cal '
  'kestis|\\bcere\\b|revan|bastila|satele|padawan|\\brey\\b|ezra|kanan|chirrut|baze|consular|jocasta|depa|ima-gun|quinlan|pong '
  'krell|oppo|saesee|even piell|agen kolar|eeth '
  'koth|knight\\b|master\\b|\\bmonk|orgus|\\bnomi|\\bmalak\\b|\\bbela kiwiiks|\\bvar suthra|temple '
  'guard|guardian'),
 ('desert', 'tusken|sand people|\\bjakku|scavenger|\\bunkar|\\bnien nunb|\\bweequay'),
 ('forest', 'endor|commando|pathfinder|forest|kashyyyk'),
 ('officer',
  'officer|admiral|general|\\bmoff\\b|tarkin|krennic|grand|thrawn|pryde|\\bhux\\b|ozzel|piett|veers|governor|director|\\bcommander\\b|\\bcaptain\\b|kallus|\\bagent\\b|\\btavus|\\bjorgan|\\bvette'),
 ('noble',
  'senator|queen|padme|amidala|\\bleia\\b|princess|mon '
  "mothma|bail|organa|duchess|satine|\\bcount\\b|\\bdiplomat|\\bqi'ra|\\bqira|\\blady\\b"),
 ('smuggler',
  'han '
  'solo|\\bhan\\b|lando|smuggler|scoundrel|\\bthief|pirate|\\bhondo|\\bnikto|\\bdj\\b|\\bbeckett|\\bval\\b|\\bmaz\\b|\\bunkar'),
 ('scientist', 'doctor|\\bdr\\.|scientist|surgeon|medic|richtofen|evazan|\\bkix\\b'),
 ('soldier',
  'trooper|soldier|guard|marine|sniper|rebel|resistance|vanguard|engineer|marksman|scout|spy|havoc|\\bfinn\\b|cassian|\\bjyn\\b|bodhi|rose '
  'tico|\\bdempsey|\\bnikolai|\\btakeo|\\bprice\\b|mason|woods|\\bsoap\\b|\\bghost\\b|\\bprophet\\b|\\bnero\\b|\\bjack\\b|\\bjessica\\b|\\bfloyd\\b|campaign')]

KEEP_CREATURE_FALLBACK = 'rancor|\\bwampa\\b|acklay|rakghoul|reek|nexu|dewback|tauntaun|bantha|sarlacc|\\bhutt\\b|jabba|zombie|\\bdog\\b|beast|monster|creature|kraken|krayt|varactyl|loth-?cat|porg|vulptex|wolf'

COLOUR_HINT_FALLBACK = {"black": r"black|dark|shadow|night|sith|vader|kylo|death",
                        "red": r"red\b|crimson|royal guard|praetorian|maul",
                        "white": r"white|snow|hoth|clone|storm"}
SKIN_COLOUR_FALLBACK = {"black": r"black|shadow|maroon|violet",
                        "red": r"scarlet|red|maroon",
                        "white": r"white|cryo|chemicals|silver"}

VARIANT_SUFFIXES = ("_bc_skin", "_bp_skin")


def base_twin(skin):
    """The non-variant twin of a _bc/_bp skin, or None."""
    for suf in VARIANT_SUFFIXES:
        if skin.endswith(suf):
            return skin[:-len(suf)] + "_skin"
    return None


def is_variant(skin):
    return skin.endswith(VARIANT_SUFFIXES)


def op_ref(skin):
    """Operator ref of a skin ref, same rule as zm_blackwing_heroes.gsc
    bwh_op_of(): tokens up to and including the one after 'pl'."""
    toks = skin.split("_")
    out = []
    for i, t in enumerate(toks):
        out.append(t)
        if i >= 1 and toks[i - 1] == "pl":
            return "_".join(out)
    return "_".join(out)


# ---------------------------------------------------------------- MS data
def _load_ms(path):
    """Parse SKINS/WANT/NAME_RULES/... out of match_heroes_to_bo7_skins.py
    without importing it (importing it pulls in character_maker_core,
    which needs lupa).  Returns (data, warnings).  ``data`` has SKINS
    as {ref: set(tags)}."""
    warnings = []
    if not path or not os.path.isfile(path):
        data = {"SKINS": {k: set(v) for k, v in SKINS_SNAPSHOT.items()},
                "WANT": dict(WANT_FALLBACK),
                "NAME_RULES": list(NAME_RULES_FALLBACK),
                "KEEP_CREATURE": KEEP_CREATURE_FALLBACK,
                "COLOUR_HINT": dict(COLOUR_HINT_FALLBACK),
                "SKIN_COLOUR": dict(SKIN_COLOUR_FALLBACK),
                "from_snapshot": True}
        warnings.append("match_heroes_to_bo7_skins.py not found (%s); "
                        "using the embedded 101-skin snapshot and the "
                        "fallback WANT table" % (path or "no path given"))
        return data, warnings
    src = open(path, encoding="utf-8").read()
    lines = src.splitlines()
    try:
        start = next(i for i, l in enumerate(lines) if l.startswith("SKINS = {"))
        stop = next(i for i, l in enumerate(lines) if l.startswith("def classify"))
    except StopIteration:
        raise ValueError("cannot find the SKINS..classify data block in %s" % path)
    ns = {}
    exec("\n".join(lines[start:stop]), ns)  # noqa: S102 -- repo's own data
    skins = {k: set(v) for k, v in ns["SKINS"].items() if k.endswith("_skin")}
    snap = {k: set(v) for k, v in SKINS_SNAPSHOT.items()}
    if skins != snap:
        warnings.append("live SKINS list differs from the embedded "
                        "snapshot (%d live vs %d snapshot; added %s, "
                        "removed %s) -- re-check the snapshot" % (
                            len(skins), len(snap),
                            sorted(set(skins) - set(snap))[:5],
                            sorted(set(snap) - set(skins))[:5]))
    return {"SKINS": skins, "WANT": ns["WANT"], "NAME_RULES": list(ns["NAME_RULES"]),
            "KEEP_CREATURE": ns["KEEP_CREATURE"],
            "COLOUR_HINT": ns["COLOUR_HINT"], "SKIN_COLOUR": ns["SKIN_COLOUR"],
            "from_snapshot": False}, warnings


def _rules(ms):
    """NAME_RULES with this module's extensions prepended."""
    return [(w, p) for w, p, _ in RULE_EXTENSIONS] + list(ms["NAME_RULES"])


def classify(name, text, ms):
    """(want, why, from_rule) -- same shape as the matcher's classify,
    plus from_rule True when a name/text rule hit (False = default)."""
    rules = _rules(ms)
    nm = str(name or "").lower()
    for want, pat in rules:
        m = re.search(pat, nm)
        if m:
            return want, "name has '%s'" % m.group(0), True
    if re.search(ms["KEEP_CREATURE"], nm):
        return None, "creature, keeps its creature body", True
    for want, pat in rules:
        m = re.search(pat, str(text or "").lower())
        if m:
            return want, "data has '%s'" % m.group(0), True
    return "operator", "no keyword: default soldier operator", False


def satisfies(skin, want, ms):
    """The tagset of want that this skin satisfies, or False."""
    tags = ms["SKINS"].get(skin)
    if tags is None:
        return None
    for tagset in ms["WANT"][want]:
        need = set(x for x in tagset.split() if not x.startswith("!"))
        bad = set(x[1:] for x in tagset.split() if x.startswith("!"))
        if need <= tags and not (bad & tags):
            return tagset
    return False


def pick_skin(name, want, ms, uses):
    """The matcher's own pick rule (min use, colour bonus, then first
    in sorted order) for a hero of this want.  Returns (skin, tagset)
    or (None, None).  Never returns a skin outside SKINS."""
    nm = str(name or "").lower()
    wcol = [c for c, pat in ms["COLOUR_HINT"].items() if re.search(pat, nm)]
    for tagset in ms["WANT"][want]:
        need = set(x for x in tagset.split() if not x.startswith("!"))
        bad = set(x[1:] for x in tagset.split() if x.startswith("!"))
        cands = [s for s, t in ms["SKINS"].items() if need <= t and not (bad & t)]
        if not cands:
            continue

        def key(s):
            col = any(re.search(ms["SKIN_COLOUR"][c], s) for c in wcol)
            return (uses.get(s, 0) - (2 if col else 0), sorted(ms["SKINS"]).index(s))

        return min(cands, key=key), tagset
    return None, None


# ---------------------------------------------------------------- roster
def load_roster(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    heroes = [h for h in data.get("heroes", []) if h.get("idx") != 0]
    return data, heroes


def hero_text(h):
    r = h.get("row", {})
    return " ".join(str(x) for x in (r.get("desc", ""), r.get("source", ""))).lower()


def load_lua_skins(path):
    """{idx: bo7_skin} from blackwing_heroes_data_post.lua, or {}."""
    out = {}
    if not path or not os.path.isfile(path):
        return out
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.search(r"\{ idx=(\d+),.*?bo7_skin=\"([^\"]+)\"", line)
            if m:
                out[int(m.group(1))] = m.group(2)
    return out


def audit(heroes, ms, lua_skins=None):
    """Per-hero verdicts + counts.  Verdicts:
    ok / wrong / no_skin / no_skin_creature / skin_on_creature /
    invalid / unclassified (default want, skin does not fit, owner call)."""
    uses = Counter(h["row"].get("bo7_skin") for h in heroes if h["row"].get("bo7_skin"))
    rows = []
    for h in heroes:
        r = h["row"]
        idx, name, skin = h["idx"], r.get("name", ""), r.get("bo7_skin") or ""
        want, why, from_rule = classify(name, hero_text(h), ms)
        row = {"idx": idx, "name": name, "skin": skin, "want": want, "why": why,
               "body": h.get("body") or "", "variant": is_variant(skin),
               "base_twin": base_twin(skin) if is_variant(skin) else None,
               "uses": uses.get(skin, 0) if skin else 0}
        if want is None:
            row["verdict"] = "skin_on_creature" if skin else "no_skin_creature"
            row["detail"] = ("creature wearing a skin" if skin
                             else "creature, correctly skinless")
        elif not skin:
            row["verdict"] = "no_skin"
            pick, tagset = pick_skin(name, want, ms, uses)
            row["suggested"] = pick
            row["detail"] = "no BO7 skin" + ("; suggested %s" % pick if pick else
                                             "; no skin in the 101 fits")
        elif skin not in ms["SKINS"]:
            row["verdict"] = "invalid"
            row["detail"] = "skin %s is not one of the %d BO7 skin refs" % (
                skin, len(ms["SKINS"]))
        else:
            sat = satisfies(skin, want, ms)
            if sat:
                row["verdict"] = "ok"
                row["detail"] = "skin fits want %s (tagset %s)" % (want, sat)
            elif not from_rule:
                row["verdict"] = "unclassified"
                row["detail"] = ("no name rule matches this hero, so the "
                                 "want is the default operator (tag 'a'); "
                                 "the skin does not fit it -- owner call, "
                                 "not an auto re-pick")
            else:
                row["verdict"] = "wrong"
                pick, tagset = pick_skin(name, want, ms,
                                         Counter({k: v - (1 if k == skin else 0)
                                                  for k, v in uses.items()}))
                row["suggested"] = pick
                row["detail"] = ("skin tags %s fit no tagset of want %s; "
                                 "re-pick %s" % (sorted(ms["SKINS"][skin]), want, pick))
        rows.append(row)
    counts = dict(Counter(r["verdict"] for r in rows))
    counts["heroes"] = len(rows)
    counts["with_skin"] = sum(1 for r in rows if r["skin"])
    counts["distinct_skins"] = len(set(r["skin"] for r in rows if r["skin"]))
    counts["variant_heroes"] = sum(1 for r in rows if r["variant"])
    counts["variant_with_base_twin"] = sum(
        1 for r in rows if r["variant"] and r["base_twin"] in ms["SKINS"])
    counts["unused_skins"] = len(ms["SKINS"]) - counts["distinct_skins"]
    if lua_skins is not None:
        mism = [(r["idx"], r["skin"], lua_skins.get(r["idx"], ""))
                for r in rows if r["skin"] != lua_skins.get(r["idx"], "")]
        counts["lua_mismatches"] = len(mism)
        counts["lua_mismatch_rows"] = mism
    return {"counts": counts, "rows": rows}


def fix_roster(heroes, ms, prefer_base=False):
    """Apply the re-picks for verdict 'wrong' (and --prefer-base
    variant swaps).  Returns (changes, skipped).  ``changes`` is a list
    of (idx, name, old, new, reason).  Never touches ok / creature /
    unclassified / invalid rows; never invents a skin id."""
    verdict = audit(heroes, ms)
    uses = Counter(h["row"].get("bo7_skin") for h in heroes if h["row"].get("bo7_skin"))
    by_idx = {r["idx"]: r for r in verdict["rows"]}
    changes, skipped = [], []
    for h in heroes:
        r = h["row"]
        v = by_idx[h["idx"]]
        if v["verdict"] == "wrong" and v.get("suggested"):
            old, new = r["bo7_skin"], v["suggested"]
            r["bo7_skin"] = new
            uses[old] -= 1
            uses[new] = uses.get(new, 0) + 1
            changes.append((h["idx"], r.get("name", ""), old, new,
                            "wrong skin for want %s (%s)" % (v["want"], v["why"])))
        elif v["verdict"] == "unclassified":
            skipped.append((h["idx"], r.get("name", ""), v["skin"],
                            "unclassified hero -- owner call, left alone"))
        elif prefer_base and v["variant"] and v["base_twin"] in ms["SKINS"]:
            # base twin has identical tags (verified in the tests), so
            # the want check cannot change; still re-check it.
            if satisfies(v["base_twin"], v["want"], ms):
                old, new = r["bo7_skin"], v["base_twin"]
                r["bo7_skin"] = new
                uses[old] -= 1
                uses[new] = uses.get(new, 0) + 1
                changes.append((h["idx"], r.get("name", ""), old, new,
                                "variant skin -> base twin (identical tags)"))
    return changes, skipped


def report_md(audit_result, title="Hero -> BO7 operator skin (route A) check"):
    c, rows = audit_result["counts"], audit_result["rows"]
    out = ["# " + title, "",
           "Checked with tools/character_skins_fix.py.  Tags come from the "
           "skin NAMES; every assignment here is verified in data only -- "
           "check it in game (pick the hero, or the Phantom menu look "
           "page) before calling it proven.  Route A skins get no numeric "
           "confidence score.", "",
           "%d heroes: %d with a skin, %d ok, %d wrong, %d unclassified, "
           "%d no skin (creatures), %d invalid, %d on a _bc/_bp variant "
           "skin (%d with a base twin), %d skins never used" % (
               c["heroes"], c["with_skin"], c.get("ok", 0), c.get("wrong", 0),
               c.get("unclassified", 0), c.get("no_skin_creature", 0),
               c.get("invalid", 0), c["variant_heroes"],
               c["variant_with_base_twin"], c["unused_skins"]), "",
           "| # | hero | want | BO7 skin | verdict | detail |",
           "|---|---|---|---|---|---|"]
    for r in rows:
        if r["verdict"] == "ok":
            continue
        out.append("| %d | %s | %s | %s | %s | %s |" % (
            r["idx"], r["name"], r["want"] or "-", r["skin"] or "-",
            r["verdict"], r["detail"]))
    out += ["", "## Skin use", ""]
    uses = Counter(r["skin"] for r in rows if r["skin"])
    out += ["- %s: %d" % (s, n) for s, n in uses.most_common()]
    return "\n".join(out) + "\n"

# ---------------------------------------------------------------- CLI
def _find_ms(explicit):
    if explicit:
        return explicit
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "match_heroes_to_bo7_skins.py"),
                 os.path.join(here, "..", "match_heroes_to_bo7_skins.py")):
        if os.path.isfile(cand):
            return cand
    return None


def _find_lua(explicit, roster_path):
    if explicit:
        return explicit
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "blackwing_heroes_data_post.lua"),
                 os.path.join(here, "..", "..", "mods", "blackwing_menu",
                             "lua", "blackwing_heroes_data_post.lua")):
        if os.path.isfile(cand):
            return cand
    return None


def main(argv):
    ap = argparse.ArgumentParser(prog="character_skins_fix.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "fix", "sync", "report"):
        p = sub.add_parser(name)
        p.add_argument("roster", help="data/characters/characters.json")
        p.add_argument("--ms", default=None,
                       help="match_heroes_to_bo7_skins.py (default: next to this file)")
        if name in ("check", "sync", "report"):
            p.add_argument("--lua", default=None,
                           help="mods/blackwing_menu/lua/blackwing_heroes_data_post.lua")
        if name == "check":
            p.add_argument("--json", action="store_true")
            p.add_argument("--report", default=None, help="write a review .md")
        if name == "fix":
            p.add_argument("--out", default=None)
            p.add_argument("--prefer-base", action="store_true",
                           help="also swap _bc/_bp skins to their base twin (identical tags)")
            p.add_argument("--dry-run", action="store_true")
            p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    ms_path = _find_ms(a.ms)
    try:
        ms, warnings = _load_ms(ms_path)
    except ValueError as e:
        print("ERROR: %s" % e)
        return 2
    for w in warnings:
        print("WARNING: %s" % w)
    try:
        data, heroes = load_roster(a.roster)
    except (OSError, ValueError) as e:
        print("ERROR: cannot read roster %s: %s" % (a.roster, e))
        return 2

    if a.cmd == "sync":
        lua = load_lua_skins(_find_lua(a.lua, a.roster))
        if not lua:
            print("ERROR: no lua file found (pass --lua)")
            return 2
        res = audit(heroes, ms, lua)
        mism = res["counts"].get("lua_mismatch_rows", [])
        print("lua rows: %d, json rows with a skin: %d, mismatches: %d"
              % (len(lua), res["counts"]["with_skin"], len(mism)))
        for idx, jskin, lskin in mism:
            print("  MISMATCH idx %d: json %s / lua %s" % (idx, jskin or "-", lskin or "-"))
        return 1 if mism else 0

    if a.cmd == "check":
        lua = load_lua_skins(_find_lua(a.lua, a.roster))
        res = audit(heroes, ms, lua if lua else None)
        c = res["counts"]
        if a.json:
            print(json.dumps(c, indent=1, sort_keys=True))
        else:
            print("heroes %d, with skin %d, ok %d, wrong %d, unclassified %d, "
                  "no skin (creatures) %d, invalid %d" % (
                      c["heroes"], c["with_skin"], c.get("ok", 0), c.get("wrong", 0),
                      c.get("unclassified", 0), c.get("no_skin_creature", 0),
                      c.get("invalid", 0)))
            print("variant skins: %d heroes (%d with a base twin), "
                  "unused skins: %d, distinct skins used: %d" % (
                      c["variant_heroes"], c["variant_with_base_twin"],
                      c["unused_skins"], c["distinct_skins"]))
            if lua:
                print("lua sync: %d mismatches" % c.get("lua_mismatches", 0))
            for r in res["rows"]:
                if r["verdict"] in ("wrong", "invalid", "unclassified",
                                    "skin_on_creature", "no_skin"):
                    print("  %-14s #%d %-38s want=%s skin=%s -- %s" % (
                        r["verdict"].upper(), r["idx"], r["name"],
                        r["want"] or "-", r["skin"] or "-", r["detail"]))
        if a.report:
            with open(a.report, "w", encoding="utf-8") as f:
                f.write(report_md(res))
            print("report: %s" % a.report)
        bad = (c.get("wrong", 0) + c.get("invalid", 0) + c.get("unclassified", 0)
               + c.get("skin_on_creature", 0) + c.get("no_skin", 0)
               + c.get("lua_mismatches", 0))
        return 1 if bad else 0

    if a.cmd == "report":
        lua = load_lua_skins(_find_lua(a.lua, a.roster))
        res = audit(heroes, ms, lua if lua else None)
        out = a.roster + ".skins_fix_review.md"
        with open(out, "w", encoding="utf-8") as f:
            f.write(report_md(res))
        print("report: %s" % out)
        return 0

    # fix
    before = audit(heroes, ms)
    changes, skipped = fix_roster(heroes, ms, prefer_base=a.prefer_base)
    if a.json:
        print(json.dumps({"changes": changes, "skipped": skipped},
                         indent=1, default=str))
    else:
        for idx, name, old, new, why in changes:
            print("  #%d %-38s %s -> %s (%s)" % (idx, name, old, new, why))
        for idx, name, skin, why in skipped:
            print("  SKIP #%d %-38s %s -- %s" % (idx, name, skin, why))
        print("changes: %d, skipped: %d" % (len(changes), len(skipped)))
    if not changes:
        return 0
    if a.dry_run:
        print("dry run: no files written")
        return 1
    out = a.out or a.roster
    if not a.out:
        bak = a.roster + ".bak"
        with open(a.roster, encoding="utf-8") as f:
            raw = f.read()
        with open(bak, "w", encoding="utf-8") as f:
            f.write(raw)
        print("backup: %s" % bak)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print("wrote: %s" % out)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
