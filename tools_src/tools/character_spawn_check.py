#!/usr/bin/env python3
"""character_spawn_check.py -- in-game hero spawn-check list for Blackwing Station.

Generates a worst-first check list so Matthew / main-pc Claude can spawn
heroes in BO7 and see exactly which ones look right and which ones still
look wrong, and takes the results back in and summarises them.

What this IS:
  * an offline test plan + list generator, built from the real roster
    (data/characters/characters.json + tools_src/data/hero_bodies.json).
  * worst first: the 10 below-50 heroes, the 6 headless, the 17 heroes
    re-skinned by the skins fix, a 24-hero sample of the zombie-body
    heroes (including an Anakin), the 3 skinless creatures, and 6
    high-score controls. On the real roster that is 62 heroes.

What this is NOT:
  * It does NOT make BO3 character models load in BO7. Heroes spawn
    today only as BO7 operator skins (Route A) or BO7 stand-in bodies
    (Route B). This tool only checks how those existing BO7 skins /
    bodies look when spawned. A hero that looks like its BO3 original
    needs a supported model loader (Kronos / Hina / official tools).
  * Nothing here is "verified" from offline data alone. Every hero on
    the list stays "needs in-game check" until somebody sees it in BO7.

Spawn path (verified in the repo, see README):
  * F7 > HEROES, pick the hero -- blackwing_operators_post.lua
    pickHero() sets bw_hero / bw_hero_grp / bw_hero_skin (= heroSkin(h),
    the row's bo7_skin) / bw_hero_body (= O.bodyFor(h), the body map).
  * In the match, mods/blackwing_menu/gsc_src/zm_blackwing_heroes.gsc
    applies it: Route A (bw_hero_skin) tries the game's own operator
    call and sets bw_hero_path "skin"; if the skin is refused it falls
    back to Route B (detachall + setmodel(body), third person,
    bw_hero_path "body"); if there is no skin and no body,
    bw_hero_path "none" and the player keeps the stock BO7 operator.
    bw_hero_status reports path + hero id. bw_hero_gsc 0 is the kill
    switch (restores the stock operator).

Usage:
  py -3.12 character_spawn_check.py generate <characters.json>
      [--hero-bodies hero_bodies.json] [--skins-review review.md]
      [--bodies-review review.md] [--zombie-sample N] [--controls N]
      [--out-dir DIR]
  py -3.12 character_spawn_check.py record <checklist.json> <results.csv>
      [--out summary.md] [--json-out summary.json]
  py -3.12 character_spawn_check.py show <checklist.json> [--priority P]

Exit codes: 0 ok, 1 no heroes / nothing to check, 2 bad input.

Flag logic (is_zombie_body / is_headless_body / parse_body_score) is
vendored from tools/character_look_confidence.py (repo, commit c2f86e7)
so this module works standalone; the score itself is the repo
matcher's computed 0-100 body_score, never invented here.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys

VERSION = "1.0.0"

# ---------------------------------------------------------------------------
# Provenance / constants
# ---------------------------------------------------------------------------

# The 17 heroes the skins fix re-picked (character_skins_fix.zip,
# character_skins_fix_review.md, 2026-12-01). Verified against the real
# roster: wrong 17 -> 0, ok 717 -> 734. "want" is the matcher want
# (jedi/sith/soldier/smuggler/bounty/scientist/officer/wookiee).
# Kept as a constant so the list works without the review file; if
# --skins-review is given and disagrees, generate() warns and trusts
# the review file.
RESKIN_17 = {
    164: {"name": "ATTON RAND (KOTOR II)", "want": "smuggler",
          "old_skin": "sat_chn_pl_gold_hooded_skin",
          "new_skin": "sat_rus_pl_magenta_wasteland_skin"},
    165: {"name": "BAO-DUR (KOTOR II)", "want": "soldier",
          "old_skin": "sat_ind_pl_violet_assassin_skin",
          "new_skin": "sat_usa_pl_red_proto_skin"},
    167: {"name": "MIRA (KOTOR II)", "want": "bounty",
          "old_skin": "sat_ind_pl_violet_techcult_skin",
          "new_skin": "sat_usa_pl_cyan_deadeye_skin"},
    171: {"name": "HANHARR (KOTOR II)", "want": "wookiee",
          "old_skin": "sat_ind_pl_violet_assassin_skin",
          "new_skin": "sat_usa_pl_amber_alpine_bp_skin"},
    175: {"name": "DOC (SWTOR)", "want": "scientist",
          "old_skin": "sat_jpn_pl_scarlet_shepard_skin",
          "new_skin": "sat_usa_pl_maroon_medic_bp_skin"},
    184: {"name": "MALAVAI QUINN (SWTOR)", "want": "officer",
          "old_skin": "sat_ind_pl_violet_assassin_skin",
          "new_skin": "sat_usa_pl_voss_base_bc_skin"},
    187: {"name": "ANDRONIKOS REVEL (SWTOR)", "want": "smuggler",
          "old_skin": "sat_ind_pl_violet_techcult_skin",
          "new_skin": "sat_rus_pl_magenta_wasteland_skin"},
    188: {"name": "QYZEN FESS (SWTOR)", "want": "bounty",
          "old_skin": "sat_nzl_pl_rose_toa_skin",
          "new_skin": "sat_usa_pl_cyan_deadeye_skin"},
    263: {"name": "RAHM KOTA (FORCE UNLEASHED II)", "want": "jedi",
          "old_skin": "sat_usa_pl_voss_base_skin",
          "new_skin": "sat_usa_pl_amber_magic_skin"},
    319: {"name": "LIEUTENANT PIERCE (SWTOR)", "want": "soldier",
          "old_skin": "sat_chn_pl_gold_hooded_skin",
          "new_skin": "sat_usa_pl_red_proto_skin"},
    325: {"name": "THARAN CEDRAX (SWTOR)", "want": "scientist",
          "old_skin": "sat_nzl_pl_rose_toa_skin",
          "new_skin": "sat_usa_pl_maroon_medic_bp_skin"},
    329: {"name": "FELIX IRESSO (SWTOR)", "want": "soldier",
          "old_skin": "sat_usa_pl_voss_cape_skin",
          "new_skin": "sat_usa_pl_red_proto_skin"},
    350: {"name": "BOWDAAR (SWTOR)", "want": "wookiee",
          "old_skin": "sat_rus_pl_magenta_handler_bc_skin",
          "new_skin": "sat_usa_pl_amber_alpine_bp_skin"},
    494: {"name": "KYLE KATARN (EMPIRE AT WAR)", "want": "jedi",
          "old_skin": "sat_ger_pl_blue_proto_skin",
          "new_skin": "sat_usa_pl_amber_magic_skin"},
    551: {"name": "LORD CYTHARAT (SWTOR)", "want": "sith",
          "old_skin": "sat_usa_pl_red_proto_skin",
          "new_skin": "sat_chn_pl_gold_hooded_skin"},
    552: {"name": "LORD KANOTH (SWTOR)", "want": "sith",
          "old_skin": "sat_usa_pl_red_urban_bc_skin",
          "new_skin": "sat_chn_pl_gold_hooded_skin"},
    694: {"name": "LORD DRAMATH (SWTOR)", "want": "sith",
          "old_skin": "sat_usa_pl_cyan_augment_skin",
          "new_skin": "sat_chn_pl_gold_hooded_skin"},
}

# HOLIDAY (#326) is deliberately NOT in RESKIN_17: no name rule matches
# her, so an auto re-pick would be a guess. Owner decision, not a fix.
HOLIDAY_IDX = 326

LOW_THRESHOLD = 50
DEFAULT_ZOMBIE_SAMPLE = 24
DEFAULT_CONTROLS = 6

RESULTS = ("right", "wrong", "no_spawn", "not_tested")
PATHS = ("skin", "body", "none")

# ---------------------------------------------------------------------------
# Small flag logic (vendored from character_look_confidence.py)
# ---------------------------------------------------------------------------

_ZOMBIE_TOKENS = {"zmb", "zombie", "ghoul", "rotting", "decayed", "undead"}


def _tokens(body):
    return set((body or "").lower().split("_"))


def is_zombie_body(body):
    """True when the body name marks a zombie / rotting body."""
    return bool(_tokens(body) & _ZOMBIE_TOKENS)


def is_headless_body(body):
    """True when the body literally has no head mesh."""
    b = (body or "").lower()
    return "headless" in b or "nohead" in b or "no_head" in b


def parse_body_score(raw):
    """-> (score or None, basis text). Non-numeric is no score, not 0."""
    s = "" if raw is None else str(raw).strip()
    if not s:
        return None, "no score recorded"
    if s.isdigit():
        n = int(s)
        if 0 <= n <= 100:
            return n, "computed Route B score"
        return max(0, min(100, n)), "computed Route B score (clamped from %s)" % s
    return None, "no computed score (%s)" % s


def confidence_band(score):
    if score is None:
        return "none"
    if score < LOW_THRESHOLD:
        return "low"
    if score < 70:
        return "fair"
    if score < 85:
        return "good"
    return "strong"


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------

def load_characters_json(path):
    """-> list of hero dicts {idx, name, skin, body, body_score_raw, ...}.

    Skips idx 0 (RANDOM, not a hero). Never raises on a missing field;
    missing fields become "" / None.
    """
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        rows = data.get("heroes") or data.get("characters") or []
    else:
        rows = data
    heroes = []
    for entry in rows:
        if not isinstance(entry, dict):
            continue
        row = entry.get("row") if isinstance(entry.get("row"), dict) else {}
        idx = entry.get("idx", row.get("idx"))
        if idx is None:
            continue
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            continue
        if idx == 0:
            continue  # RANDOM, not a hero
        heroes.append({
            "idx": idx,
            "name": str(entry.get("name") or row.get("name") or ""),
            "skin": str(row.get("bo7_skin") or entry.get("bo7_skin") or ""),
            "body": str(entry.get("body") or ""),
            "body_score_raw": entry.get("body_score", ""),
            "hero_cat": str(entry.get("hero_cat") or ""),
            "bo3_id": entry.get("bo3_id") or "",
        })
    return heroes


def load_hero_bodies_json(path):
    """hero_bodies.json is a dict keyed by str(idx) -> entry dict."""
    if not path:
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        return data
    return {}


def parse_skins_review(path):
    """-> {idx: new_skin} from a skins-fix review table.

    Rows look like:
      | 164 | ATTON RAND (KOTOR II) | smuggler | sat_chn_..._skin | wrong |
      ... re-pick sat_rus_pl_magenta_wasteland_skin |
    Returns {} when the file is absent (caller decides).
    """
    out = {}
    if not path or not os.path.exists(path):
        return out
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    for line in text.splitlines():
        m = re.match(r"\|\s*(\d+)\s*\|[^|]*\|[^|]*\|[^|]*\|\s*wrong\s*\|.*re-pick\s+(\S+)", line)
        if m:
            out[int(m.group(1))] = m.group(2).strip(" |")
    return out


def parse_bodies_review(path):
    """-> {idx: new_body} from a bodies-fix review "## Fixed" table.

    Rows look like:
      | 210 | IMPERIAL ENGINEER (2005) | c_sat_..._body_2 (44) | body_opforce_... (50) | ... |
    Returns {} when the file is absent or has no Fixed table.
    """
    out = {}
    if not path or not os.path.exists(path):
        return out
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    fixed = text.find("## Fixed")
    if fixed < 0:
        return out
    for line in text[fixed:].splitlines():
        m = re.match(r"\|\s*(\d+)\s*\|[^|]*\|\s*\S+\s*\(\d+\)\s*\|\s*(\S+)\s*\(\d+\)\s*\|", line)
        if m:
            out[int(m.group(1))] = m.group(2)
    return out


# ---------------------------------------------------------------------------
# Assessment
# ---------------------------------------------------------------------------

def assess(hero, hb_entry=None):
    """Assess one hero from roster data. Score is the repo matcher's
    computed body_score; flags are data-derived, never invented."""
    score, basis = parse_body_score(hero.get("body_score_raw"))
    hb = hb_entry or {}
    body = hero.get("body") or ""
    skin = hero.get("skin") or ""
    hero_cat = str(hb.get("hero_cat") or hero.get("hero_cat") or "")
    in_zm = hb.get("zombies")
    # hero_bodies.json wins for the body when characters.json has none,
    # and is the source of hero_cat / in-Zombies. characters.json wins
    # on a mismatch (it is what the Maker uses) -- recorded, not fixed.
    mismatch = None
    if hb.get("body") and hb["body"] != body and body:
        mismatch = (body, hb["body"])
    flags = []
    if not skin and not body:
        flags.append("no_look")
    if not skin:
        flags.append("no_skin")
    if score is None:
        flags.append("score_none")
    elif score < LOW_THRESHOLD:
        flags.append("low_confidence")
    if body and is_zombie_body(body):
        # Creatures are the exception: a zombie/creature body is the
        # right look for them, not a bad match.
        if hero_cat.lower() != "creature" and not _is_creature_name(hero["name"]):
            flags.append("zombie_body")
    if body and is_headless_body(body):
        flags.append("headless_body")
    if in_zm is False:
        flags.append("body_not_in_zm")
    if mismatch:
        flags.append("body_mismatch")
    return {
        "idx": hero["idx"],
        "name": hero["name"],
        "skin": skin,
        "body": body,
        "score": score,
        "score_basis": basis,
        "band": confidence_band(score),
        "hero_cat": hero_cat,
        "in_zombies": in_zm,
        "reason": str(hb.get("reason") or ""),
        "flags": flags,
        "body_mismatch": mismatch,
    }


def _is_creature_name(name):
    n = (name or "").upper()
    return any(k in n for k in ("RAKGHOUL", "FORCE ZOMBIE", "WAMPA"))


def expected_route(a, skin, body):
    """Route the GSC takes: skin first, then body, then none (stock)."""
    if skin:
        return "skin"
    if body:
        return "body"
    return "none"


def expected_look(a, skin, body, route, pending):
    """What the hero should look like in game, and what counts as wrong."""
    parts = []
    if route == "skin":
        parts.append("Route A: BO7 operator skin %s -- first person, "
                     "own head + arms from the skin." % skin)
    elif route == "body":
        parts.append("Route B: BO7 stand-in body %s -- third person "
                     "(bw_hero_cam), first-person arms unchanged." % body)
    else:
        parts.append("No skin and no body: stock BO7 operator "
                     "(bw_hero_path 'none').")
    if "headless_body" in a["flags"]:
        parts.append("WRONG IF: the hero has no head in game -- the "
                     "body is literally headless.")
    if "zombie_body" in a["flags"]:
        parts.append("WRONG IF: the hero looks rotting / decayed -- a "
                     "human hero in a zombie body is a bad match.")
    if "low_confidence" in a["flags"]:
        parts.append("WRONG IF: the look does not read as %s at all "
                     "(Route B confidence %d, below 50)." % (a["name"], a["score"]))
    if "body_not_in_zm" in a["flags"]:
        parts.append("WRONG IF: the body does not load in Zombies -- "
                     "expect the stock operator instead (path 'none').")
    if "no_skin" in a["flags"] and route == "body":
        parts.append("Creature / skinless hero: the body IS the look -- "
                     "check it reads as the creature, not a generic zombie.")
    if "skins_fix" in pending:
        parts.append("SKINS FIX: this hero was re-skinned (old skin was "
                     "wrong for its want) -- the NEW skin above is what "
                     "should show.")
    if "skins_fix_differs" in pending or "bodies_fix_differs" in pending:
        parts.append("ROSTER CHANGED SINCE THE FIX REVIEW: the installed "
                     "skin/body above differs from the review's pick -- "
                     "check the installed one, and note which looks right.")
    if "bodies_fix" in pending:
        parts.append("BODIES FIX: this hero was re-matched to a new body "
                     "-- the NEW body above is what should show.")
    parts.append("NOT the BO3 original: no BO3 model loads in BO7 today, "
                 "so 'looks like the BO3 hero' is not the pass bar -- "
                 "'looks like the right BO7 skin/body, no zombie rot, "
                 "has a head' is.")
    return " ".join(parts)


def wrong_if(a, route):
    """Short 'what counts as wrong' for the CSV."""
    bad = []
    if "headless_body" in a["flags"]:
        bad.append("no head")
    if "zombie_body" in a["flags"]:
        bad.append("rotting zombie look on a human hero")
    if "low_confidence" in a["flags"]:
        bad.append("does not read as the hero (score %d)" % a["score"])
    if "body_not_in_zm" in a["flags"]:
        bad.append("body fails to load in Zombies (falls back to stock)")
    if route == "skin":
        bad.append("skin refused in game (path falls back to body)")
    if route == "none":
        bad.append("anything other than the stock operator")
    if not bad:
        bad.append("look does not match the expected skin/body above")
    return "; ".join(bad)


# ---------------------------------------------------------------------------
# Checklist build
# ---------------------------------------------------------------------------

PRIORITIES = [
    ("below_50", "below-50 confidence (worst scores first)"),
    ("headless", "headless body"),
    ("reskinned", "re-skinned by the skins fix (wrong skin before)"),
    ("zombie_sample", "zombie-body sample (lowest scores first)"),
    ("creature", "skinless creature"),
    ("control", "control -- high-score hero, should look right"),
]


def build_checklist(heroes, hero_bodies=None, reskin=None, bodies_fix=None,
                    zombie_sample=DEFAULT_ZOMBIE_SAMPLE,
                    controls=DEFAULT_CONTROLS):
    """-> (entries, summary). Deterministic: same input, same list.

    heroes: load_characters_json() output. hero_bodies: load_hero_bodies_json()
    output. reskin: {idx: new_skin} (default RESKIN_17). bodies_fix:
    {idx: new_body} from the bodies-fix review (default {}).
    """
    hero_bodies = hero_bodies or {}
    reskin = RESKIN_17 if reskin is None else reskin
    bodies_fix = bodies_fix or {}
    assessed = []
    for h in heroes:
        hb = hero_bodies.get(str(h["idx"])) or {}
        assessed.append(assess(h, hb))
    by_idx = {a["idx"]: a for a in assessed}

    groups = {name: [] for name, _ in PRIORITIES}

    # P1: below-50, worst score first, then idx.
    groups["below_50"] = sorted(
        [a for a in assessed if a["score"] is not None and a["score"] < LOW_THRESHOLD],
        key=lambda a: (a["score"], a["idx"]))
    # P2: headless bodies, idx order.
    groups["headless"] = sorted(
        [a for a in assessed if "headless_body" in a["flags"]],
        key=lambda a: a["idx"])
    # P3: re-skinned heroes (skins fix), idx order.
    groups["reskinned"] = sorted(
        [by_idx[i] for i in reskin if i in by_idx],
        key=lambda a: a["idx"])
    # P4: zombie-body sample, lowest score first. Force in the lowest-
    # score Anakin (the named example) if the sample has no Anakin.
    zombies = sorted(
        [a for a in assessed if "zombie_body" in a["flags"]],
        key=lambda a: (a["score"] if a["score"] is not None else 99, a["idx"]))
    sample = zombies[:zombie_sample]
    forced_anakin = None
    if sample and not any(a["name"].startswith("ANAKIN") for a in sample):
        anakins = sorted(
            [a for a in assessed if a["name"].startswith("ANAKIN")],
            key=lambda a: (a["score"] if a["score"] is not None else 99, a["idx"]))
        if anakins:
            forced_anakin = anakins[0]["idx"]
            sample = sample[:-1] + [anakins[0]]
            sample.sort(key=lambda a: (a["score"] if a["score"] is not None else 99, a["idx"]))
    groups["zombie_sample"] = sample
    # P5: skinless creatures (no skin, no computed score, but a body --
    # the body IS the look). A hero with no skin, no body and no score
    # is "no look", not a creature, and belongs on no list.
    groups["creature"] = sorted(
        [a for a in assessed
         if not a["skin"] and a["score"] is None and a["body"]],
        key=lambda a: a["idx"])
    # P6: controls -- highest scores, skin + body, idx order on ties.
    groups["control"] = sorted(
        [a for a in assessed
         if a["score"] is not None and a["score"] >= 85 and a["skin"] and a["body"]],
        key=lambda a: (-a["score"], a["idx"]))[:controls]

    entries = []
    seen = set()
    check_no = 0
    for name, _desc in PRIORITIES:
        for a in groups[name]:
            if a["idx"] in seen:
                continue
            seen.add(a["idx"])
            check_no += 1
            pending = []
            skin = a["skin"]
            # merged f1: the fixes are already in the roster on the main PC. When the
            # installed value matches the review, keep the "re-skinned" note; when it
            # differs (the roster moved on after the review), check what is INSTALLED.
            if a["idx"] in reskin:
                if not skin or skin == reskin[a["idx"]]:
                    skin = reskin[a["idx"]]
                    pending.append("skins_fix")
                else:
                    pending.append("skins_fix_differs")
            body = a["body"]
            if a["idx"] in bodies_fix:
                if not body or body == bodies_fix[a["idx"]]:
                    body = bodies_fix[a["idx"]]
                    pending.append("bodies_fix")
                else:
                    pending.append("bodies_fix_differs")
            route = expected_route(a, skin, body)
            look = expected_look(a, skin, body, route, pending)
            if name == "zombie_sample" and a["idx"] == forced_anakin \
                    and "zombie_body" not in a["flags"]:
                look += (" FORCED INTO THE SAMPLE as the named Anakin "
                         "example (lowest-score Anakin); not itself a "
                         "zombie-body hero.")
            entries.append({
                "check_no": check_no,
                "priority": name,
                "priority_reason": dict(PRIORITIES)[name],
                "idx": a["idx"],
                "name": a["name"],
                "hero_cat": a["hero_cat"],
                "body_score": a["score"],
                "band": a["band"],
                "flags": list(a["flags"]),
                "expected_route": route,
                "expected_skin": skin,
                "expected_body": body,
                "pending_fix": pending,
                "expected_look": look,
                "wrong_if": wrong_if(a, route),
                "screenshot": ("Front + side, third person (Route B) -- "
                               "head, torso, arms; plus first-person arms "
                               "view if Route A skin" if route == "body" else
                               "Front + side, first person -- head, torso, "
                               "arms; check the skin reads as the hero"),
                "spawn_note": ("F7 > HEROES, pick %s (idx %d); in match "
                               "bw_hero_path should read '%s' "
                               "(bw_hero_status in the log). If the skin "
                               "is refused, path falls back to 'body' -- "
                               "record that, do not re-pick."
                               % (a["name"], a["idx"], route)),
            })
    summary = {
        "heroes_total": len(assessed),
        "checklist_total": len(entries),
        "by_priority": {name: len([e for e in entries if e["priority"] == name])
                        for name, _ in PRIORITIES},
        "pending_skins_fix": len([e for e in entries if "skins_fix" in e["pending_fix"]]),
        "pending_bodies_fix": len([e for e in entries if "bodies_fix" in e["pending_fix"]]),
    }
    return entries, summary


# ---------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------

CHECKLIST_FIELDS = ["check_no", "priority", "idx", "name", "hero_cat",
                    "body_score", "band", "flags", "expected_route",
                    "expected_skin", "expected_body", "pending_fix",
                    "expected_look", "wrong_if", "screenshot", "spawn_note"]


def entries_to_json(entries, summary):
    return {
        "version": VERSION,
        "generated": "character_spawn_check.py generate",
        "note": ("Every hero on this list needs an in-game check. Nothing "
                 "here is verified from offline data alone. BO3 models do "
                 "not load in BO7; Route A skins and Route B bodies are "
                 "BO7 stand-ins."),
        "summary": summary,
        "entries": entries,
    }


def write_checklist(entries, summary, outdir):
    """Writes checklist.json / .csv / .md, results_template.csv and
    HOW_TO_RUN.md into outdir. Returns the list of files written."""
    os.makedirs(outdir, exist_ok=True)
    written = []

    data = entries_to_json(entries, summary)
    p = os.path.join(outdir, "checklist.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")
    written.append(p)

    p = os.path.join(outdir, "checklist.csv")
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CHECKLIST_FIELDS,
                           extrasaction="ignore")
        w.writeheader()
        for e in entries:
            row = dict(e)
            row["flags"] = ";".join(e["flags"])
            row["pending_fix"] = ";".join(e["pending_fix"])
            w.writerow(row)
    written.append(p)

    p = os.path.join(outdir, "checklist.md")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("# Character spawn check list\n\n")
        fh.write("Worst first, %d heroes. Every hero needs an in-game "
                 "check -- nothing here is verified from offline data "
                 "alone. BO3 models do not load in BO7; Route A skins "
                 "and Route B bodies are BO7 stand-ins.\n\n" % len(entries))
        for name, desc in PRIORITIES:
            group = [e for e in entries if e["priority"] == name]
            if not group:
                continue
            fh.write("## %s (%d) -- %s\n\n" % (name, len(group), desc))
            for e in group:
                fh.write("### #%d idx %d %s\n\n" % (e["check_no"], e["idx"], e["name"]))
                fh.write("- **Route:** %s (score %s, band %s, flags %s)\n"
                         % (e["expected_route"],
                            e["body_score"] if e["body_score"] is not None else "none",
                            e["band"], ", ".join(e["flags"]) or "none"))
                if e["expected_skin"]:
                    fh.write("- **Skin:** `%s`\n" % e["expected_skin"])
                if e["expected_body"]:
                    fh.write("- **Body:** `%s`\n" % e["expected_body"])
                if e["pending_fix"]:
                    fh.write("- **Pending fix:** %s (not yet merged -- "
                             "check the NEW value above)\n" % ", ".join(e["pending_fix"]))
                fh.write("- **Should look like:** %s\n" % e["expected_look"])
                fh.write("- **Wrong if:** %s\n" % e["wrong_if"])
                fh.write("- **Screenshot:** %s\n" % e["screenshot"])
                fh.write("- **Spawn:** %s\n\n" % e["spawn_note"])
    written.append(p)

    p = os.path.join(outdir, "results_template.csv")
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["check_no", "idx", "name", "result",
                    "path_observed", "notes", "screenshot_file"])
        for e in entries:
            w.writerow([e["check_no"], e["idx"], e["name"], "not_tested", "", "", ""])
    written.append(p)

    p = os.path.join(outdir, "HOW_TO_RUN.md")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(HOW_TO_RUN)
    written.append(p)
    return written


HOW_TO_RUN = """# How to run the character spawn check (in game)

One hero at a time. Main-pc Claude runs the game; never install into
`kronos\\mods` while BO7 runs.

## Before you start

1. Merge the pending fixes first, or the list will not match the game:
   `character_skins_fix.zip` (17 re-skinned heroes) and
   `character_bodies_fix.zip` (Route B re-match). Heroes marked
   `pending_fix` in the list are checked against the NEW skin/body.
2. Install the blackwing_menu mod (already live) and launch a Zombies
   match through Kronos. BO7 must be running; the F7 menu is the only
   way to pick a hero.

## Per hero (checklist order, worst first)

1. F7 > HEROES, pick the hero by name (idx in the list).
   - Picking in the lobby applies when the match starts; picking
     in a match applies immediately (pickHero in
     blackwing_operators_post.lua).
2. Wait for the apply thread (zm_blackwing_heroes.gsc). It sets
   `bw_hero_path`: `skin` (Route A, operator call worked),
   `body` (Route B, detachall + setmodel, third person) or `none`
   (no skin and no body -- stock BO7 operator).
3. Read `bw_hero_path` and `bw_hero_status` from the log/dvar and
   write them in the results file. If the skin is refused, the GSC
   falls back to the body -- record path `body`, do NOT re-pick.
4. Screenshot front + side (Route B: third person; Route A: first
   person, head + torso + arms). Note the file name in the results.
5. Judge it against the list's "Should look like" / "Wrong if":
   - right: the expected skin/body shows, head present, no zombie rot.
   - wrong: headless, rotting zombie look on a human hero, skin
     refused (fell back to body), body did not load (stock operator).
   - no_spawn: the hero could not be picked / the apply thread never
     ran / the match ended first. Say what happened in notes.
6. Move to the next hero. Do NOT change dvars mid-check except the
   kill switch `bw_hero_gsc 0` (restores the stock operator) if a
   hero breaks the match.

## Sending results back

Fill in `results_template.csv` (one row per hero, result =
right / wrong / no_spawn / not_tested, path_observed =
skin / body / none) and run:

  py -3.12 character_spawn_check.py record checklist.json results.csv

It prints a summary: how many passed, how many failed, which route
failed most, and the failed hero list. Nothing is marked verified
from offline data alone -- only a `right` result in game counts.
"""

# ---------------------------------------------------------------------------
# Results intake
# ---------------------------------------------------------------------------

def parse_results(path):
    """-> list of {idx, result, path_observed, notes, screenshot_file}.

    Accepts CSV (the template) or JSON (a list of dicts, or
    {"results": [...]}). Unknown idx values are kept and reported.
    """
    if path.endswith(".json"):
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        rows = data.get("results") if isinstance(data, dict) else data
    else:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
    out = []
    for r in rows:
        try:
            idx = int(r.get("idx"))
        except (TypeError, ValueError):
            continue
        result = str(r.get("result") or "not_tested").strip().lower()
        if result not in RESULTS:
            result = "not_tested"
        path_obs = str(r.get("path_observed") or "").strip().lower()
        if path_obs not in PATHS:
            path_obs = ""
        out.append({
            "idx": idx,
            "result": result,
            "path_observed": path_obs,
            "notes": str(r.get("notes") or ""),
            "screenshot_file": str(r.get("screenshot_file") or ""),
        })
    return out


def summarise_results(entries, results):
    """-> summary dict. A hero counts as tested only with a result of
    right / wrong / no_spawn. Pass rate is right / tested."""
    by_idx = {e["idx"]: e for e in entries}
    seen = {}
    for r in results:
        seen[r["idx"]] = r  # last row wins
    tested = [r for r in seen.values() if r["result"] != "not_tested"]
    right = [r for r in tested if r["result"] == "right"]
    wrong = [r for r in tested if r["result"] == "wrong"]
    no_spawn = [r for r in tested if r["result"] == "no_spawn"]
    unknown = [i for i in seen if i not in by_idx]
    # Pass rate and not_tested count checklist heroes only: a result
    # row for a hero that is not on the list is reported under
    # unknown_idx, it must not inflate the pass rate or shrink
    # not_tested.
    tested_on_list = [r for r in tested if r["idx"] in by_idx]
    right_on_list = [r for r in right if r["idx"] in by_idx]

    def _route_counts(rows):
        counts = {}
        for r in rows:
            route = (by_idx[r["idx"]]["expected_route"]
                     if r["idx"] in by_idx else "unknown")
            counts[route] = counts.get(route, 0) + 1
        return counts

    def _prio_counts(rows):
        counts = {}
        for r in rows:
            prio = (by_idx[r["idx"]]["priority"]
                    if r["idx"] in by_idx else "unknown")
            counts[prio] = counts.get(prio, 0) + 1
        return counts

    return {
        "checklist_total": len(entries),
        "results_rows": len(results),
        "tested": len(tested),
        "right": len(right),
        "wrong": len(wrong),
        "no_spawn": len(no_spawn),
        "not_tested": len(entries) - len(tested_on_list),
        "pass_rate_tested": (len(right_on_list) / len(tested_on_list)
                             if tested_on_list else None),
        "wrong_by_route": _route_counts(wrong),
        "wrong_by_priority": _prio_counts(wrong),
        "no_spawn_by_route": _route_counts(no_spawn),
        "failed_heroes": [
            {"check_no": by_idx[r["idx"]]["check_no"], "idx": r["idx"],
             "name": by_idx[r["idx"]]["name"],
             "expected_route": by_idx[r["idx"]]["expected_route"],
             "path_observed": r["path_observed"], "notes": r["notes"]}
            for r in wrong if r["idx"] in by_idx],
        "no_spawn_heroes": [
            {"check_no": by_idx[r["idx"]]["check_no"], "idx": r["idx"],
             "name": by_idx[r["idx"]]["name"],
             "expected_route": by_idx[r["idx"]]["expected_route"],
             "notes": r["notes"]}
            for r in no_spawn if r["idx"] in by_idx],
        "unknown_idx": sorted(unknown),
    }


def render_summary_md(summary):
    lines = ["# Spawn-check results summary\n"]
    lines.append("- Checklist: %d heroes\n" % summary["checklist_total"])
    lines.append("- Tested: %d (right %d, wrong %d, no_spawn %d, "
                 "not tested %d)\n" % (summary["tested"], summary["right"],
                                       summary["wrong"], summary["no_spawn"],
                                       summary["not_tested"]))
    rate = summary["pass_rate_tested"]
    lines.append("- Pass rate (of tested): %s\n"
                 % ("%.1f%%" % (rate * 100) if rate is not None else "n/a -- nothing tested yet"))
    lines.append("- Wrong by expected route: %s\n" % (summary["wrong_by_route"] or "none"))
    lines.append("- Wrong by priority: %s\n" % (summary["wrong_by_priority"] or "none"))
    if summary["failed_heroes"]:
        lines.append("\n## Failed heroes\n")
        for f in summary["failed_heroes"]:
            lines.append("- #%d idx %d %s (expected %s, observed '%s')%s\n"
                         % (f["check_no"], f["idx"], f["name"],
                            f["expected_route"], f["path_observed"] or "?",
                            (" -- " + f["notes"]) if f["notes"] else ""))
    if summary["no_spawn_heroes"]:
        lines.append("\n## Did not spawn\n")
        for f in summary["no_spawn_heroes"]:
            lines.append("- #%d idx %d %s (expected %s)%s\n"
                         % (f["check_no"], f["idx"], f["name"],
                            f["expected_route"],
                            (" -- " + f["notes"]) if f["notes"] else ""))
    if summary["unknown_idx"]:
        lines.append("\n## Results for heroes not on the list: %s\n"
                     % ", ".join(str(i) for i in summary["unknown_idx"]))
    return "".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _load_checklist(path):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    entries = data.get("entries") if isinstance(data, dict) else data
    return entries


def cmd_generate(args):
    heroes = load_characters_json(args.roster)
    if not heroes:
        print("ERROR: no heroes in %s" % args.roster, file=sys.stderr)
        return 1
    hero_bodies = {}
    if args.hero_bodies:
        hero_bodies = load_hero_bodies_json(args.hero_bodies)
    reskin = dict(RESKIN_17)
    if args.skins_review:
        reviewed = parse_skins_review(args.skins_review)
        if reviewed:
            for idx, skin in reviewed.items():
                if idx in reskin and reskin[idx]["new_skin"] != skin:
                    print("WARNING: skins review disagrees with the built-in "
                          "re-pick for idx %d (%s vs %s); trusting the review"
                          % (idx, reskin[idx]["new_skin"], skin), file=sys.stderr)
                    reskin[idx] = dict(reskin[idx], new_skin=skin)
                elif idx not in reskin:
                    print("WARNING: skins review lists idx %d as re-skinned "
                          "but it is not in the built-in 17; including it"
                          % idx, file=sys.stderr)
                    reskin[idx] = {"name": "", "want": "", "old_skin": "",
                                   "new_skin": skin}
    bodies_fix = {}
    if args.bodies_review:
        bodies_fix = parse_bodies_review(args.bodies_review)
        if bodies_fix:
            print("bodies fix: %d re-matched bodies from %s"
                  % (len(bodies_fix), args.bodies_review))
    # build_checklist wants {idx: new_skin}; RESKIN_17 carries more.
    reskin_skins = {i: v["new_skin"] for i, v in reskin.items()}
    entries, summary = build_checklist(
        heroes, hero_bodies, reskin=reskin_skins, bodies_fix=bodies_fix,
        zombie_sample=args.zombie_sample, controls=args.controls)
    if not entries:
        print("ERROR: checklist is empty", file=sys.stderr)
        return 1
    written = write_checklist(entries, summary, args.out_dir)
    print("heroes: %d  checklist: %d  by priority: %s"
          % (summary["heroes_total"], summary["checklist_total"],
             summary["by_priority"]))
    print("pending skins fix: %d  pending bodies fix: %d"
          % (summary["pending_skins_fix"], summary["pending_bodies_fix"]))
    for p in written:
        print("wrote %s" % p)
    return 0


def cmd_record(args):
    entries = _load_checklist(args.checklist)
    results = parse_results(args.results)
    summary = summarise_results(entries, results)
    md = render_summary_md(summary)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(md)
        print("wrote %s" % args.out)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=1, sort_keys=True)
            fh.write("\n")
        print("wrote %s" % args.json_out)
    print(md, end="")
    return 0


def cmd_show(args):
    entries = _load_checklist(args.checklist)
    if args.priority:
        entries = [e for e in entries if e["priority"] == args.priority]
    for e in entries:
        print("#%d idx %d %s [%s] route=%s score=%s flags=%s"
              % (e["check_no"], e["idx"], e["name"], e["priority"],
                 e["expected_route"],
                 e["body_score"] if e["body_score"] is not None else "-",
                 ",".join(e["flags"]) or "-"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="character_spawn_check",
        description="Generate and record an in-game hero spawn-check list.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="build the check list from the roster")
    g.add_argument("roster", help="data/characters/characters.json")
    g.add_argument("--hero-bodies", default=None,
                   help="tools_src/data/hero_bodies.json")
    g.add_argument("--skins-review", default=None,
                   help="character_skins_fix_review.md (optional)")
    g.add_argument("--bodies-review", default=None,
                   help="character_bodies_fix_review.md (optional)")
    g.add_argument("--zombie-sample", type=int, default=DEFAULT_ZOMBIE_SAMPLE)
    g.add_argument("--controls", type=int, default=DEFAULT_CONTROLS)
    g.add_argument("--out-dir", default="spawn_check")
    g.set_defaults(fn=cmd_generate)

    r = sub.add_parser("record", help="summarise in-game results")
    r.add_argument("checklist", help="checklist.json from generate")
    r.add_argument("results", help="results CSV (template) or JSON")
    r.add_argument("--out", default=None, help="summary .md output")
    r.add_argument("--json-out", default=None, help="summary .json output")
    r.set_defaults(fn=cmd_record)

    s = sub.add_parser("show", help="list checklist entries")
    s.add_argument("checklist", help="checklist.json from generate")
    s.add_argument("--priority", default=None,
                   choices=[n for n, _ in PRIORITIES])
    s.set_defaults(fn=cmd_show)

    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except FileNotFoundError as exc:
        print("ERROR: cannot read %s" % exc.filename, file=sys.stderr)
        return 2
    except (ValueError, json.JSONDecodeError) as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
