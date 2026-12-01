"""character_look_confidence.py - Blackwing upgrade #3: look-confidence + 3D body preview.

Companion module for tools_src/tools/character_maker.pyw /
character_maker_core.py / character_roster.py. It does NOT rewrite
Character Maker: main-pc Claude wires it in with the patches in
patches/ (see INTEGRATION.md).

What it does
------------
1. Per-hero look-confidence, computed from data that already exists
   in the repo - nothing is invented:
   * Route B (stand-in body): the 0-100 score from
     tools/match_heroes_to_bo7_bodies.py, as stored in
     data/characters/characters.json ("body_score") or
     data/hero_bodies.json ("score"). The score is a COMPUTED match
     score (category fit + colour + gender + "loads in Zombies"),
     capped at 60 when the hero category was guessed from the
     description instead of the name. It is NOT verified in game.
   * Route A (BO7 operator skin): there is NO numeric score in the
     repo. The skin tags come from the skin NAMES only
     (match_heroes_to_bo7_skins.py) and nobody has looked at each
     skin in game yet. This module therefore reports the skin as
     "unverified" and never invents a number for it.
   * Map-safety: from the Forge model-pool sections, as read by
     character_roster.body_map_table() - a body is "all ZM maps",
     a list of maps, or unknown. Single-map-only bodies are flagged.
   * First vs third person: route A is first person (real BO7 body
     + head + first-person arms); route B is third person, BO7's
     first-person arms stay.
2. Flags the known bad matches, clearly, instead of hiding them
   behind a high score:
   * a human (non-creature) hero whose Route B body is a zombie
     body (name tokens contain "zmb" / "zombie") - e.g. Anakin =
     a rotting robed zombie, score 86. The score stays 86; the flag
     says the look is wrong anyway.
   * a body with no head ("headless" in the name; "body_*" models
     have no head, per match_heroes_to_bo7_skins.py).
   * a body that does not load in Zombies at all, or only on one map.
   * score below 50 (10 heroes in the real roster, lowest 40).
3. A 3D body preview per hero, through model_convert.py output +
   the MERGED repo Model Viewer (model_viewer_core.py, commit
   700d62e). Static mesh only: CAST has no skeleton, so there is
   no pose and no animation. If a hero has no converted BO3 body
   source available offline, the preview says "no body source"
   rather than faking a model.

What it will NOT do
-------------------
* It will NOT make BO7 load any BO3 character in-game. Kronos
  v1.42 cannot load new models, materials, zones or world textures;
  that waits for a supported loader (Kronos / Hina / official).
  The preview is an offline render of a converted file on disk.
* It will not invent a confidence score for a skin, a body, or a
  hero whose score is an owner pick / override ("owner pick",
  "map-safe creature (skins tool)") - those report score None.
* It will not publish game assets. Everything it reads is local
  repo data; renders are written only where the caller asks.

Inputs (all plain dicts, so the tests need no repo checkout)
------------------------------------------------------------
A hero is any dict in one of the shapes the repo already uses:
  * characters.json hero: {"idx", "row": {"name", "bo7_skin", ...},
    "body", "body_score", "bo3_id", ...}
  * hero_bodies.json entry: {"name", "body", "score", "hero_cat",
    "body_cat", "zombies", "reason"}
  * flat: {"idx", "name", "bo7_skin", "body", "body_score"}
"body_maps" is the character_roster.body_map_table() result:
  body name -> {"ALL"} | set of "zm_sat_*" maps | missing = unknown.
  ("ALL" is character_roster.ALL; this module also accepts the
  literal string "ALL" / "all ZM maps".)
"hero_bodies" is hero_bodies.json loaded as {str(idx): entry}.

CLI:
  py -3.12 character_look_confidence.py report <characters.json>
      [--hero-bodies hero_bodies.json] [--body-maps body_maps.json]
      [--bw-models <bw_models dir>] [--out report.md]
  py -3.12 character_look_confidence.py preview --idx 10
      --characters <characters.json> [--bw-models <dir>]
      [--registry hero_body_models.json] [--shot out.png]
      [--lod 0] [--boxes]
  body_maps.json format: {"<body>": ["ALL"] | ["zm_sat_hornet", ...]}
"""
import json
import os
import re
import subprocess
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

LOW_THRESHOLD = 50          # below this the Route B score is "low"
FAIR_THRESHOLD = 70         # 50-69 fair, 70-84 good, 85+ strong
ALL_MAPS = "ALL"

# Creatures stay on creature bodies: a zombie body on one of these
# is correct, not a bad match. Same list as
# match_heroes_to_bo7_skins.KEEP_CREATURE (first alternative wins
# there; here it is only used to suppress the zombie-body flag).
CREATURE_RE = re.compile(
    r"rancor|\bwampa\b|acklay|rakghoul|reek|nexu|dewback|tauntaun|bantha|sarlacc|\bhutt\b|jabba|zombie|"
    r"\bdog\b|beast|monster|creature|kraken|krayt|varactyl|loth-?cat|porg|vulptex|wolf",
    re.IGNORECASE)
# Body-name tokens that mark a zombie / rotting body (same rule as
# match_heroes_to_bo7_bodies.score: "zmb" / "zombie" in the tokens).
_ZOMBIE_TOKENS = {"zmb", "zombie"}


# ------------------------------------------------------------------ heroes
def normalise_hero(h):
    """-> {"idx", "name", "skin", "body", "body_score_raw", "bo3_id",
    "bo3_body", "hero_cat", "body_cat", "in_zombies", "reason"}.

    Accepts characters.json heroes, hero_bodies.json entries and
    flat dicts. Missing fields become "" / None, never an exception.
    """
    h = dict(h or {})
    row = h.get("row") if isinstance(h.get("row"), dict) else {}
    name = h.get("name") or row.get("name") or ""
    body = h.get("body") or ""
    score_raw = h.get("body_score")
    if score_raw is None:
        score_raw = h.get("score")
    if score_raw is None:
        score_raw = ""
    out = {
        "idx": h.get("idx"),
        "name": str(name),
        "skin": str(row.get("bo7_skin") or h.get("bo7_skin") or ""),
        "body": str(body),
        "body_score_raw": score_raw,
        "bo3_id": h.get("bo3_id") or "",
        "bo3_body": h.get("bo3_body") or "",
        "hero_cat": h.get("hero_cat") or "",
        "body_cat": h.get("body_cat") or "",
        "in_zombies": h.get("zombies"),
        "reason": h.get("reason") or "",
    }
    return out


def parse_body_score(raw):
    """-> (score or None, basis text).

    "86" -> (86, "characters.json body_score"). A non-numeric value
    ("owner pick", "map-safe creature (skins tool)", "") is an
    override / no score, not a zero: it returns None and says so.
    Out-of-range numbers are clamped to 0-100 and noted.
    """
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
    """"low" / "fair" / "good" / "strong" / "none" (no score)."""
    if score is None:
        return "none"
    if score < LOW_THRESHOLD:
        return "low"
    if score < FAIR_THRESHOLD:
        return "fair"
    if score < 85:
        return "good"
    return "strong"


# ------------------------------------------------------------------ bodies
def _tokens(body):
    return set((body or "").lower().split("_"))


def is_zombie_body(body):
    """True when the body name marks a zombie / rotting body."""
    return bool(_tokens(body) & _ZOMBIE_TOKENS)


def is_headless_body(body):
    """True when the body literally has no head mesh."""
    b = (body or "").lower()
    return "headless" in b or "nohead" in b or "no_head" in b


def is_creature_hero(hero):
    """True when the hero is a creature (so a zombie/creature body
    is the right look, not a bad match). Prefers the recorded
    hero_cat from hero_bodies.json; falls back to the creature
    name list from the skins tool."""
    if (hero.get("hero_cat") or "").lower() == "creature":
        return True
    if hero.get("hero_cat"):
        return False
    return bool(CREATURE_RE.search(hero.get("name") or ""))


def body_map_status(body, body_maps):
    """-> ("all" | "some" | "one" | "none" | "unknown", text).

    body_maps: {body: {"ALL"} | set/list of maps} or None (unknown:
    the Forge model pool was not read on this PC).
    """
    if not body:
        return "none", "no stand-in body"
    if not body_maps:
        return "unknown", "map list not read (Forge model pool not available here)"
    maps = body_maps.get(body)
    if maps is None:
        return "unknown", "body is not in any Zombies section of the model pool"
    if isinstance(maps, str):
        maps = {maps}
    maps = set(maps)
    if ALL_MAPS in maps or "all ZM maps" in maps:
        return "all", "loads on all ZM maps"
    if not maps:
        return "none", "loads on no ZM map in the pool"
    if len(maps) == 1:
        return "one", "loads only on %s" % sorted(maps)[0]
    return "some", "loads only on %s" % ", ".join(sorted(maps))


def skin_tags(skin):
    """-> set of tags for a BO7 operator skin, or None.

    Tags come from the skin NAME only (match_heroes_to_bo7_skins
    .SKINS); they are not verified in game. None when the match
    module is not importable from here.
    """
    if not skin:
        return None
    try:
        import match_heroes_to_bo7_skins as ms
        tags = ms.SKINS.get(skin)
        return set(tags) if tags is not None else None
    except Exception:  # noqa: BLE001 - module simply not present
        return None


# ------------------------------------------------------------------ assess
def assess_hero(hero, body_maps=None, hero_bodies_entry=None):
    """-> assessment dict for one hero (pure; no file reads).

    hero: any shape normalise_hero() accepts. hero_bodies_entry:
    the hero_bodies.json row for this hero (or None) - used to
    cross-check the body/score and for the "loads in Zombies" bit.
    Flags are (level, code, text); levels ERROR / WARN / INFO.
    """
    h = normalise_hero(hero)
    entry = dict(hero_bodies_entry or {})
    if entry:
        # hero_bodies.json is the record of the scoring run; the
        # characters.json row is what Character Maker actually uses.
        if not h["hero_cat"] and entry.get("hero_cat"):
            h["hero_cat"] = entry["hero_cat"]
        if not h["body_cat"] and entry.get("body_cat"):
            h["body_cat"] = entry["body_cat"]
        if h["in_zombies"] is None and entry.get("zombies") is not None:
            h["in_zombies"] = entry["zombies"]
        if not h["reason"] and entry.get("reason"):
            h["reason"] = entry["reason"]
    score, score_basis = parse_body_score(h["body_score_raw"])
    # hero_bodies.json score is the same scoring run; if the two
    # disagree, the characters.json value wins (it is what the
    # Maker saves) and the disagreement is flagged below.
    entry_score = entry.get("score")
    score_mismatch = None
    if isinstance(entry_score, int) and score is not None and entry_score != score:
        score_mismatch = (score, entry_score)
    body_mismatch = None
    if entry.get("body") and h["body"] and entry["body"] != h["body"]:
        body_mismatch = (h["body"], entry["body"])

    flags = []
    skin = h["skin"]
    body = h["body"]
    creature = is_creature_hero(h)

    if skin:
        # Route A has no numeric score anywhere in the repo.
        flags.append(("INFO", "skin_unverified",
                      "Route A skin %s: tags are from the skin NAME only, "
                      "not checked in game - verify by picking the hero" % skin))
    elif creature:
        flags.append(("INFO", "no_skin",
                      "no BO7 operator skin fits (creature): stand-in body only"))
    elif body:
        flags.append(("WARN", "no_skin",
                      "no BO7 operator skin: stand-in body only (third person); "
                      "a skin would give first person with own head + arms"))
    else:
        flags.append(("WARN", "no_look",
                      "no BO7 skin and no stand-in body: plays as the stock operator"))

    if body:
        if score is None:
            flags.append(("INFO", "score_none",
                          "Route B body %s has %s" % (body, score_basis)))
        elif score < LOW_THRESHOLD:
            flags.append(("WARN", "low_confidence",
                          "Route B confidence %d is below %d (%s; %s)"
                          % (score, LOW_THRESHOLD, confidence_band(score),
                             h["reason"] or score_basis)))
        if is_zombie_body(body) and not creature:
            flags.append(("WARN", "zombie_body",
                          "human hero in a zombie body: %s is a rotting zombie "
                          "variant (score %s does not catch this - check the "
                          "skin, or pick a non-zombie body)"
                          % (body, score if score is not None else "n/a")))
        if is_headless_body(body):
            flags.append(("WARN", "headless_body",
                          "body %s has no head mesh" % body))
        elif body.startswith("body_"):
            flags.append(("INFO", "body_no_head",
                          "body %s is a body_* model, which has no head "
                          "(per match_heroes_to_bo7_skins.py)" % body))
        if h["in_zombies"] is False:
            flags.append(("WARN", "body_not_in_zm",
                          "body %s is not in the Zombies model pool at all" % body))
        map_kind, map_text = body_map_status(body, body_maps)
        if map_kind == "one":
            flags.append(("WARN", "body_one_map",
                          "stand-in body %s %s: on other maps it plays as the "
                          "stock operator" % (body, map_text)))
        elif map_kind == "some":
            flags.append(("INFO", "body_some_maps",
                          "stand-in body %s %s" % (body, map_text)))
        elif map_kind == "none":
            flags.append(("WARN", "body_no_maps",
                          "stand-in body %s %s" % (body, map_text)))
        elif map_kind == "unknown" and body_maps is not None:
            flags.append(("INFO", "body_maps_unknown", map_text))
        if body_mismatch:
            flags.append(("INFO", "body_mismatch",
                          "characters.json body %s differs from hero_bodies.json "
                          "%s (the skins tool overrode it after the scoring run; "
                          "characters.json is what the Maker uses)"
                          % body_mismatch))
        if score_mismatch:
            flags.append(("INFO", "score_mismatch",
                          "characters.json score %s differs from hero_bodies.json "
                          "%s" % score_mismatch))
    elif skin:
        pass  # skin-only hero: nothing more to flag on Route B

    worst = "OK"
    for lv, _c, _t in flags:
        if lv == "ERROR":
            worst = "ERROR"
            break
        if lv == "WARN":
            worst = "WARN"
    person = ("first person (real BO7 skin: own head + arms)"
              if skin else
              "third person (stand-in body; BO7 first-person arms stay)")
    map_kind, map_text = body_map_status(body, body_maps) if body else ("none", "no stand-in body")
    return {
        "idx": h["idx"], "name": h["name"],
        "skin": skin, "skin_verified": False,
        "skin_tags": sorted(skin_tags(skin)) if skin_tags(skin) else None,
        "body": body, "score": score, "score_basis": score_basis,
        "band": confidence_band(score),
        "hero_cat": h["hero_cat"], "body_cat": h["body_cat"],
        "in_zombies": h["in_zombies"],
        "reason": h["reason"],
        "person": person,
        "map_kind": map_kind, "map_text": map_text,
        "flags": flags, "worst": worst,
        "look_text": look_text(h, score, flags),
        "detail": detail_text(h, score, score_basis, person, map_text, flags),
    }


def look_text(h, score, flags):
    """Short text for the main-window tree "look" column.

    "skin (B86)" / "body 69" / "stock", with " !" when any WARN/ERROR
    flag is present. The Route B score is shown as B<n> so it is
    never mistaken for a skin score (skins have none).
    """
    if h["skin"]:
        base = "skin"
        if score is not None:
            base += " (B%d)" % score
        elif h["body"]:
            base += " (B?)"
    elif h["body"]:
        base = "body %s" % (score if score is not None else "?")
    else:
        base = "stock"
    if any(lv in ("WARN", "ERROR") for lv, _c, _t in flags):
        base += " !"
    return base


def detail_text(h, score, score_basis, person, map_text, flags):
    """Multi-line text for the editor's look-confidence card."""
    lines = []
    if h["skin"]:
        lines.append("Route A (tried first): %s - %s. Skin confidence: "
                     "no score - tags from the skin name only, UNVERIFIED in game."
                     % (h["skin"], person))
    else:
        lines.append("Route A: no BO7 operator skin - %s." % person)
    if h["body"]:
        if score is not None:
            lines.append("Route B (fallback body): %s - confidence %d (%s), %s. %s."
                         % (h["body"], score, confidence_band(score), score_basis, map_text))
        else:
            lines.append("Route B (fallback body): %s - no computed confidence (%s). %s."
                         % (h["body"], score_basis, map_text))
        if h["reason"]:
            lines.append("Why: %s." % h["reason"])
    else:
        lines.append("Route B: no stand-in body.")
    bad = [t for lv, _c, t in flags if lv in ("WARN", "ERROR")]
    for t in bad:
        lines.append("! " + t)
    return "\n".join(lines)


def assess_roster(heroes, body_maps=None, hero_bodies=None):
    """-> (assessments, summary).

    assessments are worst-first (ERROR, then WARN, then by score
    ascending, then idx); summary counts the whole roster.
    hero_bodies: {str(idx): entry} or None.
    """
    hero_bodies = hero_bodies or {}
    assessments = []
    for h in heroes:
        nh = normalise_hero(h)
        key = str(nh["idx"]) if nh["idx"] is not None else None
        assessments.append(assess_hero(
            h, body_maps=body_maps,
            hero_bodies_entry=hero_bodies.get(key) if key else None))
    order = {"ERROR": 0, "WARN": 1, "OK": 2}
    assessments.sort(key=lambda a: (
        order.get(a["worst"], 2),
        a["score"] if a["score"] is not None else 999,
        a["idx"] if isinstance(a["idx"], int) else 0))
    codes = Counter(c for a in assessments for _lv, c, _t in a["flags"])
    summary = {
        "heroes": len(assessments),
        "with_skin": sum(1 for a in assessments if a["skin"]),
        "skin_only": sum(1 for a in assessments if a["skin"] and not a["body"]),
        "body_only": sum(1 for a in assessments if a["body"] and not a["skin"]),
        "no_look": sum(1 for a in assessments if not a["skin"] and not a["body"]),
        "below_50": sum(1 for a in assessments
                        if a["score"] is not None and a["score"] < LOW_THRESHOLD),
        "no_score": sum(1 for a in assessments if a["body"] and a["score"] is None),
        "zombie_body_human": sum(1 for a in assessments
                                 if any(c == "zombie_body" for _l, c, _t in a["flags"])),
        "headless_body": sum(1 for a in assessments
                             if any(c == "headless_body" for _l, c, _t in a["flags"])),
        "not_in_zombies": sum(1 for a in assessments
                              if any(c == "body_not_in_zm" for _l, c, _t in a["flags"])),
        "single_map": sum(1 for a in assessments
                          if any(c == "body_one_map" for _l, c, _t in a["flags"])),
        "first_person": sum(1 for a in assessments if a["skin"]),
        "third_person_only": sum(1 for a in assessments if not a["skin"] and a["body"]),
        "worst": dict(Counter(a["worst"] for a in assessments)),
        "bands": dict(Counter(a["band"] for a in assessments if a["body"])),
        "flag_codes": dict(codes),
    }
    return assessments, summary


# ------------------------------------------------------------------ files
def load_characters_json(path):
    """-> [hero, ...] from a characters.json file (idx 0 excluded:
    it is the RANDOM row, not a hero)."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    heroes = data.get("heroes") if isinstance(data, dict) else data
    return [h for h in (heroes or []) if isinstance(h, dict) and h.get("idx") != 0]


def load_hero_bodies_json(path):
    """-> {str(idx): entry} from hero_bodies.json ({} if absent)."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {str(k): v for k, v in (data or {}).items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_body_maps_json(path):
    """-> {body: set(maps)} from {"<body>": ["ALL"] | ["zm_sat_...", ...]}."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    out = {}
    for body, maps in (data or {}).items():
        if isinstance(maps, str):
            maps = [maps]
        out[body] = set(maps or [])
    return out


def render_report(assessments, summary, title="Hero look-confidence report"):
    """Markdown report, same shape as hero_bodies_review.md:
    worst first, lowest confidence first within a level."""
    lines = [ "# " + title, "",
              "Route A (BO7 operator skin) has NO numeric score anywhere: "
              "skin tags come from the skin NAMES only and are UNVERIFIED in game. "
              "Route B scores are the computed match scores from "
              "match_heroes_to_bo7_bodies.py (0-100, capped at 60 when the hero "
              "category was guessed from the description, not the name).",
              "",
              "%d heroes: %d with a skin (first person), %d body-only (third person), "
              "%d with no look; %d below 50 confidence; %d human heroes in zombie "
              "bodies; %d headless bodies; %d bodies not in Zombies; %d single-map bodies."
              % (summary["heroes"], summary["with_skin"], summary["body_only"],
                 summary["no_look"], summary["below_50"], summary["zombie_body_human"],
                 summary["headless_body"], summary["not_in_zombies"], summary["single_map"]),
              "",
              "| # | hero | look | B score | maps | flags |",
              "|---|---|---|---|---|---|"]
    for a in assessments:
        flags = "; ".join("%s %s" % (lv, c) for lv, c, _t in a["flags"] if lv != "INFO") or "-"
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            a["idx"], a["name"], a["look_text"],
            a["score"] if a["score"] is not None else "-",
            a["map_text"], flags))
    lines += ["", "## Worst first (detail)", ""]
    for a in assessments:
        if a["worst"] == "OK" and not any(c in ("zombie_body", "headless_body")
                                          for _l, c, _t in a["flags"]):
            continue
        lines.append("### %s %s (%s)" % (a["idx"], a["name"], a["look_text"]))
        lines.append("")
        for lv, code, text in a["flags"]:
            lines.append("- %s %s: %s" % (lv, code, text))
        lines.append("")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ 3D preview
def load_registry(path):
    """-> {"by_idx": {str: folder}, "by_bo3_id": {...}, "by_bo3_body": {...}}.

    hero_body_models.json: {"_note": "...", "by_idx": {"10": "bw_model_anakin"},
    "by_bo3_id": {"model_anakin": "bw_model_anakin"}, "by_bo3_body": {...}}.
    Values are folder names (under the bw_models dir) or paths.
    """
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for key in ("by_idx", "by_bo3_id", "by_bo3_body"):
        section = (data or {}).get(key) or {}
        if isinstance(section, dict):
            out[key] = {str(k): str(v) for k, v in section.items()}
    return out


def _is_model_folder(path):
    return (os.path.isdir(path) and
            (os.path.isfile(os.path.join(path, "mesh.json")) or
             os.path.isfile(os.path.join(path, "model.json")) or
             (os.path.isfile(path) if path.lower().endswith(".obj") else False)))


def _mesh_names(folder):
    """(name, room) from a bw_model folder's mesh.json, or (None, None)."""
    try:
        with open(os.path.join(folder, "mesh.json"), encoding="utf-8") as f:
            mesh = json.load(f)
        return mesh.get("name"), mesh.get("room")
    except (OSError, ValueError):
        return None, None


def resolve_body_source(hero, bw_models_dir=None, registry=None):
    """-> {"status", "path", "model", "searched", ...}.

    status:
      "found"           a converted model folder for this hero's BO3 body
      "no_body_source"  nothing found - the preview must say this, never
                        fake a model (the normal state until a BO3
                        character model is converted with model_convert.py)
      "not_a_model_folder"  the registry points at a folder with no
                        mesh.json / model.json in it
      "no_bw_models_dir"    no bw_models dir was given / it does not exist
    Resolution order: registry (by idx, then bo3_id, then BO3 body
    name) -> scan the bw_models dir for a folder whose mesh.json
    name/room matches the BO3 body name or bo3_id, or whose folder
    name contains the bo3_id.
    """
    h = normalise_hero(hero)
    reg = registry if isinstance(registry, dict) else load_registry(registry)
    searched = []
    cands = []
    for section, key in (("by_idx", h["idx"]), ("by_bo3_id", h["bo3_id"]),
                         ("by_bo3_body", h["bo3_body"])):
        if key in (None, ""):
            continue
        val = (reg.get(section) or {}).get(str(key))
        if val:
            cands.append(val)
            searched.append("%s[%s] -> %s" % (section, key, val))
    if bw_models_dir and os.path.isdir(bw_models_dir):
        searched.append("bw_models dir: %s" % os.path.abspath(bw_models_dir))
        for name in sorted(os.listdir(bw_models_dir)):
            folder = os.path.join(bw_models_dir, name)
            if not os.path.isdir(folder):
                continue
            mname, room = _mesh_names(folder)
            keys = {str(h["bo3_id"]).lower(), str(h["bo3_body"]).lower(),
                    str(h["name"]).lower().replace(" ", "_")}
            keys.discard("")
            if (mname and mname.lower() in keys) or (room and room.lower() in keys):
                cands.append(folder)
                searched.append("mesh.json match: %s (name=%s room=%s)" % (folder, mname, room))
            elif h["bo3_id"] and h["bo3_id"].lower() in name.lower():
                cands.append(folder)
                searched.append("folder-name match: %s" % folder)
    elif bw_models_dir:
        searched.append("bw_models dir given but missing: %s" % bw_models_dir)
    for cand in cands:
        path = cand if os.path.isabs(cand) else os.path.join(bw_models_dir or "", cand)
        path = os.path.normpath(path)
        if os.path.isfile(path) and path.lower().endswith(".obj"):
            return {"status": "found", "path": path, "model": os.path.basename(path),
                    "kind": "obj", "searched": searched}
        if _is_model_folder(path):
            mname, _room = _mesh_names(path)
            return {"status": "found", "path": path,
                    "model": mname or os.path.basename(path),
                    "kind": "bw_model", "searched": searched}
        if os.path.exists(path):
            return {"status": "not_a_model_folder", "path": path,
                    "model": None, "searched": searched,
                    "reason": "registry points at %s, which has no mesh.json / model.json" % path}
    if not bw_models_dir or not os.path.isdir(bw_models_dir or ""):
        return {"status": "no_bw_models_dir", "path": None, "model": None,
                "searched": searched,
                "reason": "no bw_models dir given or it does not exist - "
                          "convert a BO3 character model with model_convert.py first"}
    return {"status": "no_body_source", "path": None, "model": None,
            "searched": searched,
            "reason": "no converted BO3 body source for %s (bo3_id=%s) in %s - "
                      "nothing to preview; this is expected until a BO3 character "
                      "model is converted" % (h["name"], h["bo3_id"] or "?", bw_models_dir)}


def preview_still(hero, bw_models_dir=None, registry=None, out=None,
                  width=640, height=480, lod=0, boxes=False):
    """Render a headless still of the hero's converted BO3 body.

    Uses the MERGED repo Model Viewer core (model_viewer_core.py):
    load_model + run_checks + Camera/Scene/render. Static mesh only
    - CAST has no skeleton, so there is no pose and no animation.
    Returns {"status", ...}; status "no_body_source" when there is
    nothing to render (never a fake model), "viewer_unavailable"
    when model_viewer_core / numpy / Pillow cannot be imported here.
    """
    resolved = resolve_body_source(hero, bw_models_dir, registry)
    if resolved["status"] != "found":
        resolved["still"] = None
        return resolved
    try:
        import model_viewer_core as core
    except Exception as e:  # noqa: BLE001
        return {"status": "viewer_unavailable", "path": resolved["path"],
                "model": resolved["model"], "still": None,
                "reason": "model_viewer_core could not be imported here (%s); "
                          "open the folder in the Model Viewer on the PC instead"
                          % (e.__class__.__name__,)}
    try:
        model = core.load_model(resolved["path"])
    except Exception as e:  # noqa: BLE001
        return {"status": "load_failed", "path": resolved["path"],
                "model": resolved["model"], "still": None, "reason": str(e)}
    rep = core.run_checks(model)
    passed, verdict = core.verdict(rep)
    cam = core.Camera()
    cam.frame(model.bounds(lod) if lod < len(model.lods) else model.bounds())
    scene = core.Scene(model, lod)
    img, drawn = core.render(scene, cam, width, height, boxes=boxes,
                             label="%s LOD%d" % (model.name, lod))
    still_path = None
    if out:
        img.save(out)
        still_path = os.path.abspath(out)
    return {"status": "ok", "path": resolved["path"], "model": model.name,
            "kind": model.kind, "lod": lod,
            "tris": model.tris(lod), "drawn_tris": drawn,
            "checks_passed": passed, "checks": verdict,
            "check_report": core.format_report(rep),
            "still": still_path,
            "note": "static mesh only - CAST has no skeleton, no pose, no animation"}


def open_in_model_viewer(path, viewer_py=None):
    """Open a model folder in the merged repo Model Viewer window.

    Returns {"ok": True, "cmd": [...]} on launch, or {"ok": False,
    "reason": ...}. Never launches BO7; this is the offline viewer.
    viewer_py defaults to model_viewer.pyw next to this module.
    """
    viewer = viewer_py or os.path.join(HERE, "model_viewer.pyw")
    if not os.path.isfile(viewer):
        # the repo layout: tools/model_viewer.pyw next to this file
        return {"ok": False, "reason": "model_viewer.pyw not found next to %s - "
                "copy this module into tools_src/tools/ (see INTEGRATION.md) "
                "and retry" % __file__}
    if os.name == "nt":
        cmd = ["py", "-3.12", viewer, path]
    else:
        cmd = [sys.executable, viewer, path]
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        return {"ok": False, "reason": str(e)}
    return {"ok": True, "cmd": cmd}


# ------------------------------------------------------------------ CLI
def _cli(argv):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("report", help="assess a whole roster")
    rp.add_argument("characters")
    rp.add_argument("--hero-bodies")
    rp.add_argument("--body-maps")
    rp.add_argument("--bw-models")
    rp.add_argument("--out")
    pv = sub.add_parser("preview", help="render / locate one hero's 3D body preview")
    pv.add_argument("--idx", type=int, required=True)
    pv.add_argument("--characters", required=True)
    pv.add_argument("--bw-models")
    pv.add_argument("--registry")
    pv.add_argument("--shot")
    pv.add_argument("--lod", type=int, default=0)
    pv.add_argument("--boxes", action="store_true")
    pv.add_argument("--open", action="store_true", help="open the folder in the Model Viewer window")
    a = ap.parse_args(argv)
    if a.cmd == "report":
        heroes = load_characters_json(a.characters)
        bodies = load_hero_bodies_json(a.hero_bodies) if a.hero_bodies else {}
        maps = load_body_maps_json(a.body_maps) if a.body_maps else None
        assessments, summary = assess_roster(heroes, body_maps=maps, hero_bodies=bodies)
        text = render_report(assessments, summary)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
            print("wrote %s" % a.out)
        else:
            print(text, end="")
        print("%d heroes, %d below 50, %d human heroes in zombie bodies, "
              "%d headless, %d single-map, %d not in Zombies"
              % (summary["heroes"], summary["below_50"], summary["zombie_body_human"],
                 summary["headless_body"], summary["single_map"], summary["not_in_zombies"]))
        return 0
    heroes = load_characters_json(a.characters)
    hero = next((h for h in heroes if h.get("idx") == a.idx), None)
    if hero is None:
        print("no hero with idx %d in %s" % (a.idx, a.characters))
        return 2
    reg = load_registry(a.registry) if a.registry else {}
    if a.open:
        res = resolve_body_source(hero, a.bw_models, reg)
        if res["status"] != "found":
            print(res["status"] + ": " + res.get("reason", ""))
            return 1
        r = open_in_model_viewer(res["path"])
        print(r)
        return 0 if r["ok"] else 1
    res = preview_still(hero, a.bw_models, reg, out=a.shot, lod=a.lod, boxes=a.boxes)
    print(json.dumps({k: v for k, v in res.items() if k != "check_report"}, indent=1, default=str))
    if res.get("check_report"):
        print("\n".join(res["check_report"]))
    return 0 if res["status"] in ("ok", "no_body_source", "no_bw_models_dir") else 1


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
