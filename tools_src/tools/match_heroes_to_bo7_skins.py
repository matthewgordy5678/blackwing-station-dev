"""Give each Blackwing hero a real BO7 OPERATOR SKIN (route A of zm_blackwing_heroes.gsc), 11-29 CHARACTERS LOAD.

Why: route B (setmodel of a look-alike body) puts many human heroes in ZOMBIE models (Anakin = a rotting robed
zombie, Dempsey = a zombie diner cook), forces third person, keeps BO7's own first-person arms, and a body_* model has
no head. Many of those models are also only loaded on ONE map (e.g. c_sat_zmb_hornet_* = zm_sat_hornet only).
Route A uses the game's own operator call: body + head + first-person arms from a real BO7 skin, any map, first person.

Skin list: the 101 loot refs ending in _skin from BO7's own stringtables (read offline with GrayWolf):
  <bo7_dump>\\data\\bo7\\data\\stringtables\\stringtable_c603012af2037eb.csv (+ stringtable_906204ff0989596.csv).
Tags below come from the skin NAMES only (nobody has looked at each skin in game yet): check a pick in game with the
Phantom menu look page or by picking the hero; fix a row in the Character Maker ("BO7 operator skin" picker).

Writes (through character_maker_core, with its backup + lupa checks):
  row.bo7_skin on every hero that has a fitting skin  -> blackwing_heroes_data_post.lua (h.bo7_skin -> dvar bw_hero_skin)
  data/hero_skins_review.md
The route-B body (h.body) is left as it was: it is the fallback when the game refuses a skin.
Usage: py -3.12 -I match_heroes_to_bo7_skins.py [--dry] [--redo] [--no-zip]
"""
import os, re, sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import character_maker_core as C          # noqa: E402
import match_heroes_to_bo7_bodies as MB   # noqa: E402

# skin ref -> tags (from the name). r=robed/hooded, b=black/dark, h=heavy armour, a=armour/helmet soldier,
# w=white/cold, c=civilian clothes, o=officer/suit, s=smuggler/pirate, m=merc/bounty, t=robot, p=pilot,
# j=jungle/forest, d=desert/wasteland, n=noble/fancy, x=medic/scientist, k=snow/alpine
SKINS = {
    "sat_chn_pl_gold_hooded_skin": "r b", "sat_ind_pl_violet_assassin_skin": "r b", "sat_ind_pl_violet_techcult_skin": "r b",
    "sat_ind_pl_violet_techcult_bc_skin": "r b", "sat_usa_pl_voss_cape_skin": "r", "sat_usa_pl_voss_cape_bc_skin": "r",
    "sat_jpn_pl_scarlet_samurai_skin": "h r", "sat_jpn_pl_scarlet_shepard_skin": "r d",
    "sat_usa_pl_amber_magic_skin": "r", "sat_nzl_pl_rose_toa_skin": "r d", "sat_usa_pl_maroon_shadow_skin": "b a",
    "sat_usa_pl_maroon_shadow_bc_skin": "b a",
    "sat_usa_pl_gray_robot_bc_skin": "t", "sat_usa_pl_gray_robot_bp_skin": "t", "sat_usa_pl_black_bot_skin": "t b",
    "sat_ger_pl_purple_cryo_skin": "w a", "sat_ger_pl_purple_cryo_bc_skin": "w a", "sat_zaf_pl_peach_cryo_skin": "w a",
    "sat_ger_pl_purple_chemicals_skin": "w a", "sat_ger_pl_purple_chemicals_bc_skin": "w a",
    "sat_usa_pl_white_karma_skin": "w a", "sat_usa_pl_white_legacy_bc_skin": "w a",
    "sat_usa_pl_amber_alpine_bc_skin": "k", "sat_usa_pl_amber_alpine_bp_skin": "k",
    "sat_ind_pl_azure_rhino_skin": "h", "sat_usa_pl_black_subject_bp_skin": "h b", "sat_usa_pl_black_virus_skin": "h b",
    "sat_usa_pl_maroon_redacted_skin": "h b", "sat_ger_pl_blue_vein_skin": "h",
    "sat_ind_pl_azure_merc_skin": "m a", "sat_jpn_pl_scarlet_battle_skin": "m a", "sat_usa_pl_red_urban_bc_skin": "a",
    "sat_chn_pl_gold_milsim_skin": "a", "sat_chn_pl_gold_force_skin": "a", "sat_chn_pl_gold_proto_skin": "a",
    "sat_chn_pl_gold_blood_skin": "a b", "sat_chn_pl_gold_jungle_skin": "j a", "sat_chn_pl_gold_jungle_bc_skin": "j a",
    "sat_usa_pl_cyan_trained_skin": "a", "sat_usa_pl_cyan_deadeye_skin": "a m", "sat_usa_pl_cyan_proto_skin": "a",
    "sat_usa_pl_cyan_augment_skin": "a", "sat_usa_pl_orange_countermeasure_skin": "a",
    "sat_usa_pl_orange_countermeasure_bc_skin": "a", "sat_usa_pl_orange_proto_skin": "a", "sat_usa_pl_orange_emea_skin": "a",
    "sat_usa_pl_red_proto_skin": "a", "sat_usa_pl_red_beta_skin": "a", "sat_usa_pl_gray_proto_skin": "a",
    "sat_usa_pl_gray_slugger_skin": "a", "sat_usa_pl_maroon_proto_skin": "a", "sat_ger_pl_blue_proto_skin": "a",
    "sat_ger_pl_blue_active_skin": "a", "sat_ger_pl_blue_fire_skin": "a", "sat_mex_pl_green_proto_skin": "a j",
    "sat_mex_pl_green_beta_skin": "a", "sat_mex_pl_green_phase_skin": "a", "sat_mex_pl_green_corrupted_skin": "b",
    "sat_nzl_pl_rose_proto_skin": "a", "sat_ind_pl_azure_proto_skin": "a", "sat_zaf_pl_peach_proto_skin": "a",
    "sat_usa_pl_raven_altitude_skin": "p", "sat_usa_pl_raven_altitude_bc_skin": "p", "sat_usa_pl_raven_base_skin": "p",
    "sat_usa_pl_raven_base_bc_skin": "p", "sat_zaf_pl_peach_stargazer_skin": "p", "sat_zaf_pl_peach_xo_bc_skin": "p o",
    "sat_usa_pl_director_base_skin": "o", "sat_usa_pl_director_base_bc_skin": "o", "sat_usa_pl_director_vector_skin": "o",
    "sat_usa_pl_director_vector_bc_skin": "o", "sat_usa_pl_overlord_base_alt_skin": "o b",
    "sat_ger_pl_purple_fancy_skin": "n", "sat_ger_pl_blue_caesars_skin": "n", "sat_usa_pl_amber_celtic_skin": "n",
    "sat_mex_pl_indigo_heist_skin": "s", "sat_mex_pl_indigo_pirate_skin": "s", "sat_rus_pl_magenta_handler_bc_skin": "s",
    "sat_rus_pl_magenta_wasteland_skin": "d s", "sat_zaf_pl_peach_mud_skin": "d", "sat_mex_pl_green_lofi_skin": "c",
    "sat_nzl_pl_rose_code_skin": "c", "sat_nzl_pl_rose_covert_skin": "c", "sat_usa_pl_silver_acid_skin": "c",
    "sat_usa_pl_silver_factory_skin": "c", "sat_usa_pl_silver_harsh_skin": "c", "sat_usa_pl_silver_harsh_bc_skin": "c",
    "sat_usa_pl_sunflower_base_skin": "c", "sat_usa_pl_breaker_base_skin": "c", "sat_usa_pl_mozzarella_base_skin": "c",
    "sat_usa_pl_mozzarella_burrata_skin": "c", "sat_usa_pl_amber_quad_skin": "c", "sat_usa_pl_amber_quad_bc_skin": "c",
    "sat_usa_pl_maroon_abstract_skin": "c", "sat_usa_pl_maroon_medic_bp_skin": "x", "sat_ind_pl_azure_surgeon_bc_skin": "x",
    "sat_ind_pl_azure_surgeon_bp_skin": "x", "sat_usa_pl_voss_base_skin": "o", "sat_usa_pl_voss_base_bc_skin": "o",
    "sat_jpn_pl_scarlet_fold_skin": "a", "sat_ind_pl_violet_web_skin": "b",
}
SKINS = {k: set(v.split()) for k, v in SKINS.items() if k.endswith("_skin")}

# what a hero needs, in order of preference (first tag set that has skins wins; reuse spreads inside it)
WANT = {
    "sith": ["r b", "r", "b"], "jedi": ["r !b", "r d", "r"], "trooper_white": ["w a", "w", "a"], "snow": ["k", "w a"],
    "soldier": ["a", "m"], "bounty": ["m", "h", "a"], "mando": ["h", "m"], "heavy_black": ["h b", "b a", "h"],
    "heavy": ["h", "h b"], "robot": ["t"], "pilot": ["p", "a"], "officer": ["o", "n"], "noble": ["n", "o", "c"],
    "smuggler": ["s", "c"], "civilian": ["c", "s", "x"], "scientist": ["x", "c"], "wookiee": ["k"],
    "hooded_small": ["r d", "r !b", "r"], "desert": ["d", "s"], "forest": ["j a", "j"], "operator": ["a"],
}
# hero name rules -> want (first hit wins); creatures not listed keep their route-B creature body
NAME_RULES = [
    ("wookiee", r"wookiee|chewbacca|chewie|krrsantan|tarfful|zaalbar|lowbacca|hanharr|bowdaar"),
    ("robot", r"droid|droideka|\br2-|c-3po|3po|bb-8|bb8|k-2so|ig-\d|ig88|hk-\d|hk-47|magnaguard|\bb1\b|\bb2\b|astromech|"
              r"grievous|bt-1|0-0-0|chopper|\bl3-|bd-1|huyang|robot|\bt3-|kx-|\bgnk|dark trooper|tc-\d|\br4-|\br5-|z0-0m|"
              r"scorpio|treadwell|\bm-ox|\bc2-|\b2-1b|ev-9d9|probe|\bproxy\b"),
    ("heavy_black", r"darth vader|\bvader\b|death trooper|purge trooper|shadow trooper|juggernaut|sith trooper"),
    ("heavy", r"praetorian|royal guard|gamorrean|heavy|wrecker|\bbattery\b|\bruin\b"),
    ("trooper_white", r"stormtrooper|storm trooper|scout trooper|clone|\barc\b|captain rex|commander cody|\bfives\b|"
                      r"\becho\b|wolffe|\bbly\b|\bgree\b|first order trooper|shoretrooper|sandtrooper|\bfn-|phasma|"
                      r"\btk-|beach trooper|death star trooper|range trooper|\bcody\b|\brex\b"),
    ("snow", r"snowtrooper|snow trooper|hoth"),
    ("mando", r"mandalor|boba fett|jango fett|\bfett\b|bo-katan|sabine|din djarin|paz vizsla|beskar|death watch|"
              r"\bgar saxon|pre vizsla|torian|mandalore|\bkoska|axe woves"),
    ("bounty", r"bounty|cad bane|aurra|bossk|dengar|zuckuss|4-lom|embo|\bhunter\b|greedo|\bmerc|hondo|fennec|"
               r"\bmako\b|\bcadera|\bmira\b|qyzen"),
    ("pilot", r"pilot|x-wing|tie fighter|gunner|wedge|biggs|poe dameron|\bpoe\b|snap|jessika|hera|iden|del meeko|"
              r"at-at driver|at-st|\bace\b|jan ors \(dark forces|juno eclipse"),
    ("sith", r"darth|sith|inquisitor|palpatine|sidious|emperor|kylo|knights of ren|\bren\b|\bmaul\b|dooku|tyranus|"
             r"ventress|malak|nihilus|\bsion\b|traya|kreia|vitiate|valkorion|marr\b|\bsister\b|\bbrother\b|reva|baylan|"
             r"shin hati|snoke|nightsister|talzin|savage opress|kallig|praven|tremel|dread master|zakuul|tenebrae|"
             r"arcann|vaylin|thexan|\bscourge\b|\bmalgus\b|\bbane\b|zannah|\bplagueis|\bjaesa|\bkhem val|"
             r"jerec|\bboc\b|sariss|\byun\b|\bpic\b|\bgorc\b|starkiller|maris brood|uthar|yuthura|jorak|ashara|"
             r"\blord\b|acina|broonmark"),   # 12-01 Muse skins fix: Dark Forces II / Force Unleashed / KOTOR / SWTOR
    ("hooded_small", r"jawa|ewok|wicket|treek|yoda|grogu|yaddle|babu frik|\bteebo|\bpaploo"),
    ("jedi", r"jedi|obi-wan|kenobi|skywalker|anakin|\bluke\b|mace windu|windu|qui-gon|plo koon|ki-adi|kit fisto|aayla|"
             r"ahsoka|luminara|barriss|shaak ti|cal kestis|\bcere\b|revan|bastila|satele|padawan|\brey\b|ezra|kanan|"
             r"chirrut|baze|consular|jocasta|depa|ima-gun|quinlan|pong krell|oppo|saesee|even piell|agen kolar|eeth koth|"
             r"knight\b|master\b|\bmonk|orgus|\bnomi|\bmalak\b|\bbela kiwiiks|\bvar suthra|temple guard|guardian|"
             r"kyle katarn(?! \(empire at war)|katarn(?! \(empire at war)|rahm kota|disciple|zez-kai|kira carsen|nadia grell|tol braga|nomen karr|syo bakarn|"
             r"yuon par|atris"),   # 12-01 (Empire at War Kyle Katarn is the pre-Jedi commando: not jedi)
    ("desert", r"tusken|sand people|\bjakku|scavenger|\bunkar|\bnien nunb|\bweequay"),
    ("forest", r"endor|commando|pathfinder|forest|kashyyyk"),
    ("officer", r"officer|admiral|general|\bmoff\b|tarkin|krennic|grand|thrawn|pryde|\bhux\b|ozzel|piett|veers|"
                r"governor|director|\bcommander\b|\bcaptain\b|kallus|\bagent\b|\btavus|\bjorgan|\bvette|malavai quinn|shara jenn"),
    ("noble", r"senator|queen|padme|amidala|\bleia\b|princess|mon mothma|bail|organa|duchess|satine|\bcount\b|"
              r"\bdiplomat|\bqi'ra|\bqira|\blady\b"),
    ("smuggler", r"han solo|\bhan\b|lando|smuggler|scoundrel|\bthief|pirate|\bhondo|\bnikto|\bdj\b|\bbeckett|"
                 r"\bval\b|\bmaz\b|\bunkar|corso|risha|andronikos|akaavi|kai zykken|darmas|skavak|nok drayen|atton|rogun"),
    ("scientist", r"doctor|\bdr\.|scientist|surgeon|medic|richtofen|evazan|\bkix\b|\bdoc\b|tharan cedrax"),
    ("soldier", r"trooper|soldier|guard|marine|sniper|rebel|resistance|vanguard|engineer|marksman|scout|spy|"
                r"havoc|\bfinn\b|cassian|\bjyn\b|bodhi|rose tico|\bdempsey|\bnikolai|\btakeo|\bprice\b|mason|woods|"
                r"\bsoap\b|\bghost\b|\bprophet\b|\bnero\b|\bjack\b|\bjessica\b|\bfloyd\b|campaign|felix iresso|"
                r"lieutenant pierce|bao-dur"),
]
# creatures that stay on their creature body (no humanoid skin fits): giant / non-humanoid monsters
KEEP_CREATURE = r"rancor|\bwampa\b|acklay|rakghoul|reek|nexu|dewback|tauntaun|bantha|sarlacc|\bhutt\b|jabba|zombie|" \
                r"\bdog\b|beast|monster|creature|kraken|krayt|varactyl|loth-?cat|porg|vulptex|wolf"

# creatures with no humanoid skin: a creature body that is loaded on EVERY Zombies map ("Every mode" / "Zombies: all
# maps" sections of the Forge model pool), so setmodel cannot miss on Blackwing (ruby), Mustafar (hornet) or Harvest (firefly)
CREATURE_BODY = [(r"rakghoul|ghoul", "c_t10_zmb_ghoul_body"), (r"zombie", "c_sat_zmb_zombie_toxic_body"),
                 (r"\bwampa\b|snow|ice", "c_sat_zmb_zombie_frost"), (r"rancor|acklay|beast|monster|krayt", "c_t10_zmb_abomination_body")]

COLOUR_HINT = {"black": r"black|dark|shadow|night|sith|vader|kylo|death", "red": r"red\b|crimson|royal guard|praetorian|maul",
               "white": r"white|snow|hoth|clone|storm"}
SKIN_COLOUR = {"black": r"black|shadow|maroon|violet", "red": r"scarlet|red|maroon", "white": r"white|cryo|chemicals|silver"}


def classify(h, text):
    name = str(h["row"].get("name", "")).lower()
    for want, pat in NAME_RULES:
        m = re.search(pat, name)
        if m:
            return want, "name has '%s'" % m.group(0)
    if re.search(KEEP_CREATURE, name):
        return None, "creature, keeps its creature body"
    for want, pat in NAME_RULES:
        m = re.search(pat, text)
        if m:
            return want, "data has '%s'" % m.group(0)
    return "operator", "no keyword: default soldier operator"


def main(argv):
    dry = "--dry" in argv
    m = C.Model()
    for s in m.messages:
        print(s)
    pool, _zm = MB.load_models()
    pool = set(pool)
    uses = Counter()
    rows, kept_creature, changed = [], 0, 0
    heroes = [h for h in m.heroes if h["idx"] != 0]
    # a hero whose row already has bo7_skin (owner pick or earlier run) keeps it unless --redo
    for h in heroes:
        if h["row"].get("bo7_skin") and "--redo" not in argv:
            uses[h["row"]["bo7_skin"]] += 1
    for h in heroes:
        r = h["row"]
        if r.get("bo7_skin") and "--redo" not in argv:
            rows.append((h["idx"], r.get("name"), r["bo7_skin"], "kept (already set; --redo picks again)", h.get("body")))
            continue
        bo3 = m.bo3_rows.get(h.get("bo3_id"), {}) if isinstance(getattr(m, "bo3_rows", None), dict) else {}
        text = " ".join(str(x) for x in (r.get("desc", ""), r.get("source", ""), bo3.get("role", ""), bo3.get("credit", ""))).lower()
        want, why = classify(h, text)
        if want is None:
            kept_creature += 1
            nm = str(r.get("name", "")).lower()
            for pat, cb in CREATURE_BODY:
                if re.search(pat, nm) and cb in pool and h.get("body") != cb:
                    h["body"], h["body_score"] = cb, "map-safe creature (skins tool)"
                    changed += 1
                    break
            rows.append((h["idx"], r.get("name"), "", why, h.get("body")))
            continue
        name = str(r.get("name", "")).lower()
        wcol = [c for c, pat in COLOUR_HINT.items() if re.search(pat, name)]
        pick = None
        for tagset in WANT[want]:
            need = set(x for x in tagset.split() if not x.startswith("!"))
            bad = set(x[1:] for x in tagset.split() if x.startswith("!"))
            cands = [s for s, t in SKINS.items() if need <= t and not (bad & t)]
            if not cands:
                continue

            def key(s):
                col = any(re.search(SKIN_COLOUR[c], s) for c in wcol)
                return (uses[s] - (2 if col else 0), sorted(SKINS).index(s))
            pick = min(cands, key=key)
            break
        if pick is None:
            rows.append((h["idx"], r.get("name"), "", why + "; no skin for " + want, h.get("body")))
            continue
        uses[pick] += 1
        if r.get("bo7_skin") != pick:
            changed += 1
            r["bo7_skin"] = pick
        rows.append((h["idx"], r.get("name"), pick, want + " (" + why + ")", h.get("body")))

    md = ["# Hero -> BO7 operator skin (route A) review, 11-29", "",
          "Made by tools/match_heroes_to_bo7_skins.py from the 101 real BO7 skin refs (game stringtables). Tags are from the",
          "skin NAMES; check in game (pick the hero, or Phantom menu look). Fix a row in the Character Maker: BO7 operator skin.",
          "The route-B body stays as the fallback when the game refuses a skin.", "",
          "%d heroes: %d with a skin, %d creatures on their creature body, %d skins used" %
          (len(rows), sum(1 for x in rows if x[2]), kept_creature, len([s for s in uses if uses[s]])), "",
          "| # | hero | BO7 skin | why | fallback body |", "|---|---|---|---|---|"]
    for idx, nm, sk, why, body in rows:
        md.append("| %d | %s | %s | %s | %s |" % (idx, nm, sk or "-", why, body or "-"))
    md += ["", "## Skin use", ""] + ["- %s: %d" % (s, n) for s, n in uses.most_common()]
    out = os.path.join(m.p.proto, "data", "hero_skins_review.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("review:", out)
    print("heroes %d, skinned %d, creatures kept %d, rows changed %d, distinct skins %d" %
          (len(rows), sum(1 for x in rows if x[2]), kept_creature, changed, len(uses)))
    if dry:
        return 0
    res = m.save(log=print, run_zip="--no-zip" not in argv)
    for e in res.get("errors", []):
        print("ERROR", e)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.exit(main(sys.argv))
