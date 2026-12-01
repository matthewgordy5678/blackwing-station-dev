"""character_roster_audit.py -- headless roster data-quality audit + proposed fixes.

Upgrade 2 of 3 for Blackwing Station Character Maker. Companion to
tools_src/tools/character_maker.pyw / character_maker_core.py /
character_roster.py. It does NOT replace the GUI Roster: the GUI
Roster.problems() also checks things that only exist on Matthew's PC
(portrait files in mods\\blackwing_menu\\images, voice packs, the BO3
project, the Forge model pool). This module runs on the JSON alone,
offline, with stdlib only, so it can run anywhere -- including here.

What it checks (per hero, idx 0 RANDOM excluded unless noted):
  duplicates: duplicate names, duplicate idx, idx gaps
  portraits: empty img (the menu shows the fallback picture)
  text: empty desc / perk, cap longer than 13 chars
  look: missing bo7_skin (the 3 skinless creatures are by design),
        missing body, no skin AND no body (no look at all)
  bodies: hero_bodies.json coverage (idx 1-738 exactly), orphan keys,
        body disagreement, body_score string-vs-numeric agreement
  BO3 link: bo3_export missing / empty, source empty
  outfits: outfits coverage (BO3-vs-BO7 outfit comparison needs the
        BO3 project on the PC, so that half is reported as unknown)
  era: era_pick / bo3_era_pick null -- BY DESIGN, never a finding
        (null = automatic by name, core set_era ~L747)

What it proposes (never silently applied -- see --apply):
  pic_sibling: reuse a sibling version's portrait, ONLY where a
        sibling with the same base name (Roster.person) has an img
        value. No portrait is ever invented.
  source: fill an empty source ONLY where the hero's exact trailing
        name tag maps to exactly ONE source value among the rows that
        already have a source (attested mapping, learned from the
        roster itself). A raw tag is NEVER written into source: the
        tag is a display label (source_game() already returns it),
        while source is provenance ('Star Wars', 'LEGO Star Wars',
        'DICE / EA', Sketchfab attribution). Tags with no attested
        mapping (bare years like '2005', 'KOTOR', no tag at all)
        get no proposal -- owner / PC data needed.
  bo3_export: a candidate ONLY from one of two honest routes:
        (a) --bo3-chars <sheets/player_characters.json> from the BO3
            project: guess_bo3's by-name rule, exact -- the matched
            BO3 row's body becomes the proposed bo3_export;
        (b) without that file: the bo3_id pattern. Every hero whose
            bo3_id starts 'model_<slug>' and whose row already has a
            bo3_export attests the pattern
            model_<slug> -> zm_outbreak_hero_<slug> (419/421 rows on
            the 2026-12-01 roster; the 2 exceptions are named in the
            report). Pattern candidates are labelled as such and need
            a PC check against player_characters.json before applying.
        A bo3_export string is NEVER synthesised from a hero name:
        the attested slugs do not follow the name (CHEWBACCA ->
        'chewie', LIEUTENANT PIERCE -> 'pierce', T7-O1 -> 't7').

--apply writes the proposed fixes to <name>.fixed.json (a COPY --
the input file is never written) plus a .diff.md report listing
every change old -> new. By default --apply covers pic_sibling +
source only; bo3_export candidates need --include-bo3-export,
because the pattern route is 419/421, not exact.

Exit code: 0 when there is no ERROR finding, 1 when there is one
(duplicates, missing body entries, heroes with no look at all).
WARN/INFO findings do not fail the run.

Cross-checks: --skins-review / --bodies-review point at the
review .md files (hero_skins_review.md / hero_bodies_review.md);
the counts parsed from their headers are compared with the audit
and reported as agree / disagree / unparsable.

This does NOT make BO7 load new character bodies or skins. Kronos
v1.42 cannot load new models; that waits for a supported loader
(Kronos / Hina / official). It only audits and proposes edits to
the roster JSON.

Usage:
  python3 character_roster_audit.py <characters.json>
      [--hero-bodies hero_bodies.json]
      [--skins-review hero_skins_review.md]
      [--bodies-review hero_bodies_review.md]
      [--bo3-chars sheets/player_characters.json]
      [--out DIR] [--json FILE] [--md FILE]
      [--apply] [--include-bo3-export] [--fixed FILE] [--diff FILE]
"""

import argparse
import copy
import hashlib
import json
import os
import re
import sys

VERSION = "1.0.0"

# The 3 skinless creatures: body-only by design (skins fix, upgrade #1).
CREATURE_NO_SKIN = {130, 242, 250}

# source_game() tag exclusions, copied from character_maker_core.py.
SOURCE_TAG_EXCLUDED = ("PRIMIS", "ULTIMIS", "SHADOWS", "FEMALE")

# ------------------------------------------------------------------ helpers
# (base_name / person / tag_of / source_game are verbatim copies of the
#  rules in character_maker_core.py ~L1159/~L1197 and
#  character_roster.py ~L75/~L82, so the audit agrees with the Maker.)


def base_name(shown):
    return re.sub(r"\s*\(.*\)\s*$", "", str(shown)).strip()


def norm(s):
    return re.sub(r"[^A-Z0-9]+", " ", str(s or "").upper()).strip()


def person(name):
    """'LUKE SKYWALKER (BATTLEFRONT II 2017)' -> 'LUKE SKYWALKER'."""
    b = base_name(name)
    b = re.sub(r",\s*(FEMALE|MALE|NO HAT).*$", "", b, flags=re.I)
    return norm(b)


def tag_of(name):
    m = re.search(r"\(([^()]*)\)\s*$", str(name or ""))
    return m.group(1).upper().strip() if m else ""


def source_game(row):
    """Display source, exactly as character_maker_core.source_game().

    NOTE: this prefers the trailing name tag over the source field, so
    it is a display value, not the provenance in row['source']. The
    two disagreeing for a row is normal, not a finding.
    """
    m = re.search(r"\(([^()]*)\)\s*$", str(row.get("name", "")))
    tag = m.group(1) if m else ""
    if tag and (re.search(r"\d{4}", tag) or tag.isupper() and len(tag) > 3
                and tag not in SOURCE_TAG_EXCLUDED):
        return tag
    src = row.get("source", "")
    if src and len(src) < 40:
        return src
    if "LEGO" in str(row.get("name", "")).upper():
        return "LEGO Star Wars"
    return src[:40] if src else ""


def short_cap(name):
    name = str(name).upper()
    return name if len(name) <= 13 else name[:12].rstrip() + "."


def file_sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _int_keys(mapping):
    out = []
    for k in mapping:
        try:
            out.append(int(k))
        except (TypeError, ValueError):
            pass
    return out


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_characters(path):
    """Return (data_dict, heroes list). Accepts {"heroes": [...]} or a list."""
    data = load_json(path)
    if isinstance(data, dict) and isinstance(data.get("heroes"), list):
        return data, data["heroes"]
    if isinstance(data, list):
        return {"heroes": data}, data
    raise ValueError("characters file has no hero list: %s" % path)


def load_hero_bodies(path):
    if not path:
        return {}
    data = load_json(path)
    if not isinstance(data, dict):
        raise ValueError("hero_bodies file is not an object: %s" % path)
    return {str(k): v for k, v in data.items()}


def load_bo3_chars(path):
    """BO3 player_characters.json -> (by_body, by_name), as core does.

    Only rows with kind in (model, slot) and a shown_name are indexed,
    exactly like Model._load_side_data.
    """
    by_body, by_name = {}, {}
    for r in load_json(path):
        if r.get("kind") in ("model", "slot") and r.get("shown_name"):
            if r.get("body"):
                by_body.setdefault(r["body"], r["id"])
            by_name.setdefault(str(r["shown_name"]).upper(), r["id"])
    rows = {r["id"]: r for r in load_json(path)
            if r.get("kind") in ("model", "slot") and r.get("shown_name")}
    return by_body, by_name, rows


def guess_bo3(row, bo3_by_body, bo3_by_name):
    """Exact copy of Model.guess_bo3 (core ~L535)."""
    if row.get("bo3_export") and row["bo3_export"] in bo3_by_body:
        return bo3_by_body[row["bo3_export"]]
    return bo3_by_name.get(str(row.get("name", "")).upper())


# ------------------------------------------------------------------ audit

def audit(heroes, hero_bodies=None, bo3=None, skins_review=None,
          bodies_review=None):
    """Run every headless check. Returns a report dict (JSON-able).

    heroes: list of hero dicts as stored in characters.json (each has
        'idx', 'row', 'outfits', 'body', 'body_score', ...).
    hero_bodies: {str(idx): {...}} from hero_bodies.json, or {}.
    bo3: (by_body, by_name, rows) from load_bo3_chars, or None.
    skins_review / bodies_review: raw text of the review .md files, or None.
    """
    hero_bodies = hero_bodies or {}
    report = {"version": VERSION, "heroes_total": len(heroes)}
    issues_by_idx = {}   # idx -> [issue dicts]
    proposed = []        # proposed-fix dicts
    findings = []        # summary-level findings (not per hero)

    def add(idx, level, code, detail, fix=None):
        issues_by_idx.setdefault(idx, []).append(
            {"level": level, "code": code, "detail": detail,
             "fix": fix or None})

    # --- roster shape -------------------------------------------------
    names, idxs = {}, {}
    for h in heroes:
        idx = h.get("idx")
        row = h.get("row") or {}
        name = row.get("name", "")
        if idx is None:
            add(-1, "ERROR", "missing_idx", "hero row has no idx: %r" % (name,))
            continue
        if idx in idxs:
            add(idx, "ERROR", "dup_idx",
                "idx %s appears %d times (first: %s)" % (idx, idxs[idx] + 1, name))
        idxs[idx] = idxs.get(idx, 0) + 1
        if not name:
            add(idx, "ERROR", "missing_name", "idx %s has no name" % idx)
        elif name in names:
            add(idx, "ERROR", "dup_name",
                "name %r already used by idx %s" % (name, names[name]))
        else:
            names[name] = idx
    idx_set = set(idxs)
    expect = set(range(len(heroes)))
    if idx_set != expect:
        missing = sorted(expect - idx_set)
        extra = sorted(idx_set - expect)
        findings.append({"level": "WARN", "code": "idx_gap",
                         "detail": "idx values are not 0..%d contiguous%s%s"
                         % (len(heroes) - 1,
                            ("; missing: %s" % missing) if missing else "",
                            ("; extra: %s" % extra) if extra else "")})

    # --- sibling index (Roster.person) --------------------------------
    by_person = {}
    for h in heroes:
        if h.get("idx"):
            by_person.setdefault(person((h.get("row") or {}).get("name")), []).append(h)

    # --- tag -> source mapping, learned from rows that HAVE a source --
    tag_sources = {}
    for h in heroes:
        row = h.get("row") or {}
        src = row.get("source", "")
        if src:
            tag_sources.setdefault(tag_of(row.get("name")), set()).add(src)
    attested_source = {t: next(iter(v)) for t, v in tag_sources.items()
                       if len(v) == 1}

    # --- bo3_id pattern attestation -----------------------------------
    # model_<slug> -> zm_outbreak_hero_<slug>, counted on rows that
    # already have a bo3_export. NEVER applied to a name directly.
    pat_ok, pat_bad, pat_exceptions = 0, 0, []
    for h in heroes:
        row = h.get("row") or {}
        bid = h.get("bo3_id") or ""
        exp = row.get("bo3_export") or ""
        if bid.startswith("model_") and exp:
            pred = "zm_outbreak_hero_" + bid[len("model_"):]
            if pred == exp:
                pat_ok += 1
            else:
                pat_bad += 1
                pat_exceptions.append({"idx": h.get("idx"),
                                       "name": row.get("name"),
                                       "bo3_id": bid, "bo3_export": exp,
                                       "pattern_would_give": pred})
    pattern = {"attested_match": pat_ok, "attested_mismatch": pat_bad,
               "exceptions": pat_exceptions}

    # --- per-hero checks ----------------------------------------------
    for h in heroes:
        idx = h.get("idx")
        if idx is None:
            continue
        row = h.get("row") or {}
        name = row.get("name", "")
        if idx == 0:
            # RANDOM: no portrait, no skin, no body, no body_score --
            # all by design. The only check that applies is that it
            # stays a single row (dup checks above).
            continue
        img = row.get("img") or ""
        if not img:
            sibs = [o for o in by_person.get(person(name), [])
                    if o is not h and (o.get("row") or {}).get("img")]
            if sibs:
                sib = sibs[0]
                detail = ("no picture: the menu shows the fallback; "
                          "sibling %s (idx %s) has portrait %s"
                          % (sib["row"].get("name"), sib["idx"],
                             sib["row"].get("img")))
                add(idx, "WARN", "no_picture", detail, "pic_sibling")
                proposed.append({
                    "idx": idx, "name": name, "kind": "pic_sibling",
                    "field": "row.img", "old": "",
                    "new": sib["row"].get("img"),
                    "basis": "sibling idx %s %s has portrait %s "
                             "(Roster.person / pic_sibling rule)"
                             % (sib["idx"], sib["row"].get("name"),
                                sib["row"].get("img")),
                    "confidence": "high",
                    "needs_pc_check": "verify %s.png exists in "
                                      "mods\\blackwing_menu\\images"
                                      % sib["row"].get("img")})
            else:
                add(idx, "WARN", "no_picture",
                    "no picture: the menu shows the fallback; no sibling "
                    "version has a portrait -- needs a render on the PC, "
                    "not a guess", None)
        if not (row.get("desc") or ""):
            add(idx, "WARN", "empty_desc", "signature description is empty", None)
        if not (row.get("perk") or ""):
            add(idx, "WARN", "empty_perk", "signature perk is empty", None)
        cap = str(row.get("cap", ""))
        if len(cap) > 13:
            add(idx, "WARN", "cap_long",
                "short name %r is %d letters (13 fit under the tile)"
                % (cap, len(cap)), "cap_short")
        skin = row.get("bo7_skin") or ""
        body = h.get("body") or ""
        if not skin and not body:
            add(idx, "ERROR", "no_look",
                "no BO7 skin and no stand-in body: plays as the stock "
                "operator", "body_auto")
        elif not skin:
            if idx in CREATURE_NO_SKIN:
                add(idx, "INFO", "no_skin_creature",
                    "no BO7 operator skin (creature): stand-in body only, "
                    "by design", None)
            else:
                add(idx, "WARN", "no_skin",
                    "no BO7 operator skin (first person): stand-in body "
                    "only", "skin_auto")
        elif not body:
            add(idx, "WARN", "no_body",
                "has a skin but no fallback stand-in body", "body_auto")
        if not (h.get("bo3_id") or ""):
            add(idx, "INFO", "no_bo3_id",
                "no BO3 link id (guess_bo3 has nothing to match on)", None)
        # --- BO3 export / source --------------------------------------
        exp = row.get("bo3_export")
        if exp is None:
            add(idx, "WARN", "no_bo3_export",
                "row has no bo3_export field at all (guess_bo3 falls "
                "back to the weaker by-name match)", "bo3_export")
        elif not exp:
            add(idx, "WARN", "no_bo3_export",
                "bo3_export is present but empty (guess_bo3 falls back "
                "to the weaker by-name match)", "bo3_export")
        if "bo3_export" not in row or not exp:
            if bo3 is not None:
                by_body, by_name, rows = bo3
                hit = by_name.get(str(name).upper())
                if hit and rows.get(hit, {}).get("body"):
                    brow = rows[hit]
                    proposed.append({
                        "idx": idx, "name": name, "kind": "bo3_export",
                        "field": "row.bo3_export", "old": exp or "",
                        "new": brow["body"],
                        "basis": "guess_bo3 by-name rule: hero name "
                                 "matches BO3 row %s (%s), body %s"
                                 % (hit, brow.get("shown_name"),
                                    brow["body"]),
                        "confidence": "high",
                        "needs_pc_check": "confirm in "
                                          "sheets/player_characters.json"})
                # no by-name hit -> no candidate, never invented.
            else:
                bid = h.get("bo3_id") or ""
                if bid.startswith("model_"):
                    cand = "zm_outbreak_hero_" + bid[len("model_"):]
                    proposed.append({
                        "idx": idx, "name": name, "kind": "bo3_export",
                        "field": "row.bo3_export", "old": exp or "",
                        "new": cand,
                        "basis": "bo3_id pattern model_<slug> -> "
                                 "zm_outbreak_hero_<slug>, attested "
                                 "%d/%d rows with both fields "
                                 "(%d known exceptions -- see report)"
                                 % (pat_ok, pat_ok + pat_bad, pat_bad),
                        "confidence": "medium",
                        "needs_pc_check": "MUST check against "
                                          "sheets/player_characters.json "
                                          "on the PC before applying; "
                                          "pattern is %d/%d, not exact"
                                          % (pat_ok, pat_ok + pat_bad)})
                # slot-style bo3_id (dempsey, nikolai, ...) or no
                # bo3_id: no candidate -- the export name cannot be
                # derived from a slot id or a hero name.
        src = row.get("source", "")
        if "source" not in row or not src:
            disp = source_game(row)
            detail = ("source field is %s; display source from the name "
                      "is %r (source_game rule)"
                      % ("missing" if "source" not in row else "empty",
                         disp))
            add(idx, "WARN", "empty_source", detail, "source")
            tag = tag_of(name)
            if tag in attested_source:
                proposed.append({
                    "idx": idx, "name": name, "kind": "source",
                    "field": "row.source", "old": src or "",
                    "new": attested_source[tag],
                    "basis": "name tag (%s) maps to exactly one source "
                             "value among rows that have a source: %r "
                             "(attested %d rows)"
                             % (tag, attested_source[tag],
                                sum(1 for o in heroes
                                    if tag_of((o.get("row") or {}).get("name")) == tag
                                    and (o.get("row") or {}).get("source"))),
                    "confidence": "high",
                    "needs_pc_check": ""})
            # else: no proposal -- a bare year ('2005'), a game word
            # with no attested mapping ('KOTOR'), or no tag at all
            # cannot be turned into provenance without guessing.
        # --- outfits ----------------------------------------------------
        if not h.get("outfits"):
            add(idx, "INFO", "no_outfits",
                "no outfits listed (BO3 outfit comparison needs the BO3 "
                "project on the PC -- unknown offline)", None)
        # --- era picks: null is BY DESIGN, never a finding -------------
        # (documented in the summary; set_era stores None = automatic.)

    # --- hero_bodies.json cross-check ---------------------------------
    if hero_bodies:
        body_keys = set()
        for k in hero_bodies:
            try:
                body_keys.add(int(k))
            except (TypeError, ValueError):
                add(-1, "ERROR", "bodies_bad_key",
                    "hero_bodies.json key %r is not an idx" % (k,))
        hero_idx = {h["idx"] for h in heroes if h.get("idx")}
        for idx in sorted(hero_idx - body_keys):
            add(idx, "ERROR", "bodies_missing",
                "idx %s has no entry in hero_bodies.json" % idx, None)
        for idx in sorted(body_keys - hero_idx):
            findings.append({"level": "WARN", "code": "bodies_orphan",
                             "detail": "hero_bodies.json has idx %s, which "
                                       "is not in characters.json" % idx})
        for h in heroes:
            idx = h.get("idx")
            if not idx or str(idx) not in hero_bodies:
                continue
            brow = hero_bodies[str(idx)]
            row = h.get("row") or {}
            if (h.get("body") or "") != (brow.get("body") or ""):
                add(idx, "WARN", "body_mismatch",
                    "characters.json body %r != hero_bodies.json body %r "
                    "(do not auto-fix: see the skins-tool override note "
                    "in the report)"
                    % (h.get("body"), brow.get("body")), None)
            cs, bs = h.get("body_score"), brow.get("score")
            if isinstance(cs, str) and not cs.isdigit():
                # Non-numeric override string, e.g. the skins tool's
                # 'map-safe creature (skins tool)'. Report the values;
                # do not guess why they differ.
                add(idx, "INFO", "score_override",
                    "body_score is the override string %r in "
                    "characters.json; hero_bodies.json has numeric %r"
                    % (cs, bs), None)
            elif cs is not None and cs != "" and bs is not None:
                try:
                    if int(cs) != int(bs):
                        add(idx, "WARN", "score_mismatch",
                            "body_score %r != hero_bodies.json score %r"
                            % (cs, bs), None)
                except (TypeError, ValueError):
                    add(idx, "WARN", "score_mismatch",
                        "body_score %r cannot be compared with "
                        "hero_bodies.json score %r" % (cs, bs), None)

    # --- per-hero severity ---------------------------------------------
    sev_rank = {"ERROR": 3, "WARN": 2, "INFO": 1}
    hero_rows = []
    for h in heroes:
        idx = h.get("idx")
        if idx is None:
            continue
        iss = issues_by_idx.get(idx, [])
        sev = "clean"
        for i in iss:
            if sev_rank[i["level"]] > sev_rank.get(sev, 0):
                sev = i["level"]
        hero_rows.append({"idx": idx,
                          "name": (h.get("row") or {}).get("name", ""),
                          "severity": sev, "issues": iss})

    # --- summary counts -------------------------------------------------
    heroes_ex = [h for h in heroes if h.get("idx")]
    rows_ex = [(h.get("row") or {}) for h in heroes_ex]

    def count(pred):
        return sum(1 for h in heroes_ex if pred(h))

    summary = {
        "rows_total": len(heroes),
        "heroes_excl_random": len(heroes_ex),
        "no_bo3_export_field": sum(1 for r in rows_ex if "bo3_export" not in r),
        "no_bo3_export_field_incl_random": sum(
            1 for h in heroes if "bo3_export" not in (h.get("row") or {})),
        "bo3_export_empty": sum(1 for r in rows_ex
                                if "bo3_export" in r and not r.get("bo3_export")),
        "no_usable_bo3_export": sum(1 for r in rows_ex if not r.get("bo3_export")),
        "source_empty": sum(1 for r in rows_ex if not r.get("source")),
        "source_empty_incl_random": sum(
            1 for h in heroes if not (h.get("row") or {}).get("source")),
        "source_missing_field": sum(1 for r in rows_ex if "source" not in r),
        "source_values": {k: v for k, v in
                          sorted(__import__("collections").Counter(
                              r.get("source", "") for r in rows_ex).items())},
        "no_picture": sum(1 for r in rows_ex if not r.get("img")),
        "no_picture_idx": [r["idx"] for r in rows_ex if not r.get("img")],
        "outfits_present": count(lambda h: bool(h.get("outfits"))),
        "outfits_missing": count(lambda h: not h.get("outfits")),
        "cap_over_13": sum(1 for r in rows_ex if len(str(r.get("cap", ""))) > 13),
        "dup_names": sum(1 for n, c in
                         __import__("collections").Counter(
                             r.get("name") for r in rows_ex).items() if c > 1),
        "missing_bo7_skin": [r["idx"] for r in rows_ex if not r.get("bo7_skin")],
        "empty_desc": sum(1 for r in rows_ex if not r.get("desc")),
        "empty_perk": sum(1 for r in rows_ex if not r.get("perk")),
        "era_pick_null": sum(1 for h in heroes if h.get("era_pick") is None),
        "bo3_era_pick_null": sum(1 for h in heroes if h.get("bo3_era_pick") is None),
        "body_score_string": sum(1 for h in heroes
                                 if isinstance(h.get("body_score"), str)),
        "body_score_numeric_agree": None,
        "body_score_diff_idx": [],
        "hero_bodies_keys": sorted(_int_keys(hero_bodies)) if hero_bodies else [],
        "hero_bodies_missing_idx": sorted(
            {h["idx"] for h in heroes_ex} - set(_int_keys(hero_bodies)))
        if hero_bodies else [],
        "distinct_skins_used": len({r.get("bo7_skin") for r in rows_ex
                                    if r.get("bo7_skin")}),
        "severity_counts": {s: sum(1 for hr in hero_rows if hr["severity"] == s)
                            for s in ("ERROR", "WARN", "INFO", "clean")},
        "error_count": sum(1 for iss in issues_by_idx.values()
                           for i in iss if i["level"] == "ERROR"),
        "warn_count": sum(1 for iss in issues_by_idx.values()
                          for i in iss if i["level"] == "WARN"),
        "info_count": sum(1 for iss in issues_by_idx.values()
                          for i in iss if i["level"] == "INFO"),
        "proposed_fixes": {k: sum(1 for p in proposed if p["kind"] == k)
                           for k in ("pic_sibling", "source", "bo3_export")},
        "bo3_export_pattern": pattern,
        "attested_source_tags": attested_source,
    }
    if hero_bodies:
        agree, diff = 0, []
        for h in heroes_ex:
            brow = hero_bodies.get(str(h["idx"]))
            if not brow:
                continue
            cs, bs = h.get("body_score"), brow.get("score")
            try:
                if int(cs) == int(bs):
                    agree += 1
                else:
                    diff.append(h["idx"])
            except (TypeError, ValueError):
                diff.append(h["idx"])
        summary["body_score_numeric_agree"] = agree
        summary["body_score_diff_idx"] = diff

    # --- summary-level findings (not-a-bug notes + cross-checks) ------
    findings.extend([
        {"level": "INFO", "code": "era_pick_by_design",
         "detail": "era_pick / bo3_era_pick are null for all %d rows: "
                   "BY DESIGN (null = automatic by name, core set_era). "
                   "Not a bug, no fix proposed." % len(heroes)},
        {"level": "INFO", "code": "body_score_type",
         "detail": "body_score is stored as a STRING in characters.json "
                   "for all %d heroes while hero_bodies.json stores it "
                   "numeric; they agree numerically for %s heroes and "
                   "differ for %s (idx %s). The type is left alone: the "
                   "Maker writes it as a Lua-comment string."
                   % (len(heroes), summary["body_score_numeric_agree"],
                      len(summary["body_score_diff_idx"]),
                      summary["body_score_diff_idx"])},
        {"level": "INFO", "code": "source_game_note",
         "detail": "source_game() prefers the trailing name tag over "
                   "the source field, so the two disagreeing for a row "
                   "is normal: source is provenance, the tag is the "
                   "display label. No finding is raised for that."},
        {"level": "INFO", "code": "outfits_note",
         "detail": "%d/%d heroes have outfits listed; whether BO3 has "
                   "outfits the BO7 list lacks (Roster outfits_missing) "
                   "needs the BO3 project on the PC and is unknown "
                   "offline." % (summary["outfits_present"],
                                 len(heroes_ex))},
    ])
    if bo3 is None:
        findings.append({
            "level": "INFO", "code": "bo3_index_missing",
            "detail": "No BO3 character index was supplied, so "
                      "bo3_export candidates use the bo3_id pattern "
                      "(attested %d/%d). Pass --bo3-chars "
                      "sheets/player_characters.json from the BO3 "
                      "project on the PC for exact guess_bo3 by-name "
                      "candidates." % (pat_ok, pat_ok + pat_bad)})
    if pat_bad:
        findings.append({
            "level": "WARN", "code": "bo3_pattern_exceptions",
            "detail": "The bo3_id pattern fails on %d attested row(s): %s. "
                      "Pattern candidates must be checked on the PC."
                      % (pat_bad, ", ".join(
                          "%s (idx %s): bo3_id %s -> real export %s, "
                          "pattern would give %s"
                          % (e["name"], e["idx"], e["bo3_id"],
                             e["bo3_export"], e["pattern_would_give"])
                          for e in pat_exceptions))})

    report["summary"] = summary
    report["findings"] = findings
    report["heroes"] = hero_rows
    report["proposed_fixes"] = proposed
    report["cross_checks"] = cross_check_reviews(
        summary, hero_bodies, skins_review, bodies_review)
    report["open_owner_decisions"] = [
        "HOLIDAY (idx 326): no name rule matches her; the skins fix "
        "left her alone. Owner to say what she is (Jedi / smuggler / "
        "civilian) before any skin re-pick.",
        "Civilian rule: 14 unused skins are civilian (c); there is no "
        "civilian name rule in the matcher. Owner to say which heroes "
        "are civilians before one is added.",
        "--prefer-base: 103 variant (_bc/_bp) skins have a base twin "
        "with identical tags. Owner call, off by default in the skins "
        "fix; this audit does not decide it.",
        "Portraits for idx 735 CASSIAN ANDOR, 736 JYN ERSO, "
        "737 POE DAMERON: no sibling version has a portrait, so no "
        "fix is proposed. They need renders on Matthew's PC, not "
        "guesses. (Idx 738 REY does have a sibling portrait -- see "
        "the pic_sibling proposal.)",
        "Source for the 279 empty-source heroes with no attested "
        "tag mapping (bare years, KOTOR/JEDI ACADEMY/etc. tags, no "
        "tag): no provenance is proposed. Owner / PC data needed.",
        "bo3_export for the 9 heroes with no pattern candidate "
        "(slot-style bo3_id or none): the export name cannot be "
        "derived offline. Check sheets/player_characters.json.",
    ]
    report["limitations"] = [
        "Portrait FILE existence cannot be checked headless: an img "
        "value in the roster does not prove the .png is in "
        "mods\\blackwing_menu\\images. The GUI Roster checks that.",
        "Voice packs, the Forge model pool (body map safety), and BO3 "
        "outfits all live on Matthew's PC and are not checked here.",
        "body_score agreement is numeric only; it says nothing about "
        "whether the body looks right in game (see upgrade #3, "
        "look-confidence).",
    ]
    return report


# ------------------------------------------------------------------ review cross-checks

def cross_check_reviews(summary, hero_bodies, skins_text, bodies_text):
    out = {}
    if skins_text is None:
        out["skins_review"] = {"status": "not_provided"}
    else:
        m = re.search(r"(\d+)\s+heroes:\s*(\d+)\s+with a skin,\s*(\d+)\s+"
                      r"creatures.*?,\s*(\d+)\s+skins used",
                      skins_text)
        if not m:
            out["skins_review"] = {"status": "unparsable",
                                   "detail": "header line not recognised"}
        else:
            total, with_skin, creatures, used = (int(x) for x in m.groups())
            mine_total = summary["heroes_excl_random"]
            mine_skin = mine_total - len(summary["missing_bo7_skin"])
            mine_used = summary["distinct_skins_used"]
            checks = {"heroes": (total, mine_total),
                      "with_skin": (with_skin, mine_skin),
                      "creatures_no_skin": (creatures, len(summary["missing_bo7_skin"])),
                      "skins_used": (used, mine_used)}
            out["skins_review"] = {
                "status": "agree" if all(a == b for a, b in checks.values())
                          else "disagree",
                "review_vs_audit": {k: {"review": a, "audit": b}
                                    for k, (a, b) in checks.items()}}
            m105 = re.search(r"from the (\d+) real BO7 skin refs", skins_text)
            if m105 and int(m105.group(1)) != 101:
                out["skins_review"]["note"] = (
                    "review header says %s skin refs; the skins fix "
                    "(upgrade #1) counted 101. Not re-verified here -- "
                    "see that upgrade." % m105.group(1))
    if bodies_text is None:
        out["bodies_review"] = {"status": "not_provided"}
    else:
        m = re.search(r"(\d+)\s+heroes,\s*(\d+)\s+below 50", bodies_text)
        if not m:
            out["bodies_review"] = {"status": "unparsable",
                                    "detail": "header line not recognised"}
        else:
            total, below = (int(x) for x in m.groups())
            mine_below = (sum(1 for v in (hero_bodies or {}).values()
                              if isinstance(v.get("score"), (int, float))
                              and v["score"] < 50)
                          if hero_bodies else None)
            out["bodies_review"] = {
                "status": ("agree" if (total == summary["heroes_excl_random"]
                                       and below == mine_below)
                           else "disagree"),
                "review_vs_audit": {
                    "heroes": {"review": total,
                               "audit": summary["heroes_excl_random"]},
                    "below_50": {"review": below, "audit": mine_below}}}
    return out


# ------------------------------------------------------------------ rendering

def render_json(report):
    return json.dumps(report, indent=1, ensure_ascii=False) + "\n"


def render_markdown(report):
    s = report["summary"]
    L = []
    L.append("# Character roster audit -- headless data-quality report")
    L.append("")
    L.append("Generated by `character_roster_audit.py` v%s (stdlib only, "
             "offline, JSON only -- no PC paths needed). The GUI Roster "
             "still owns the checks that need the PC (portrait files, "
             "voice packs, model pool, BO3 outfits)." % report["version"])
    L.append("")
    L.append("## Summary")
    L.append("")
    L.append("| check | count |")
    L.append("|---|---|")
    L.append("| rows (incl. idx 0 RANDOM) | %d |" % s["rows_total"])
    L.append("| heroes (excl. RANDOM) | %d |" % s["heroes_excl_random"])
    L.append("| no bo3_export field | %d (excl. RANDOM; %d incl. RANDOM) |" % (
        s["no_bo3_export_field"], s["no_bo3_export_field_incl_random"]))
    L.append("| bo3_export present but empty | %d |" % s["bo3_export_empty"])
    L.append("| no usable bo3_export | %d |" % s["no_usable_bo3_export"])
    L.append("| empty source field | %d (excl. RANDOM; %d incl. RANDOM) |" % (
        s["source_empty"], s["source_empty_incl_random"]))
    L.append("| no portrait img | %d (idx %s) |" % (
        s["no_picture"], ", ".join(str(i) for i in s["no_picture_idx"])))
    L.append("| outfits present | %d / %d |" % (
        s["outfits_present"], s["heroes_excl_random"]))
    L.append("| cap over 13 chars | %d |" % s["cap_over_13"])
    L.append("| duplicate names | %d |" % s["dup_names"])
    L.append("| missing bo7_skin | %d (idx %s) |" % (
        len(s["missing_bo7_skin"]),
        ", ".join(str(i) for i in s["missing_bo7_skin"])))
    L.append("| empty desc | %d |" % s["empty_desc"])
    L.append("| empty perk | %d |" % s["empty_perk"])
    L.append("| era_pick null (by design) | %d |" % s["era_pick_null"])
    L.append("| bo3_era_pick null (by design) | %d |" % s["bo3_era_pick_null"])
    L.append("| body_score stored as string | %d |" % s["body_score_string"])
    L.append("| body_score agrees with hero_bodies.json | %s |" %
             s["body_score_numeric_agree"])
    L.append("| body_score differs (idx) | %s |" %
             (", ".join(str(i) for i in s["body_score_diff_idx"]) or "none"))
    L.append("| hero_bodies.json keys | %s |" % (
        ("idx %d-%d, %d entries" % (s["hero_bodies_keys"][0],
                                    s["hero_bodies_keys"][-1],
                                    len(s["hero_bodies_keys"])))
        if s["hero_bodies_keys"] else "not supplied"))
    L.append("| hero_bodies.json missing idx | %s |" % (
        ", ".join(str(i) for i in s["hero_bodies_missing_idx"]) or "none"))
    L.append("| distinct skins used | %d |" % s["distinct_skins_used"])
    L.append("| ERROR / WARN / INFO issues | %d / %d / %d |" % (
        s["error_count"], s["warn_count"], s["info_count"]))
    L.append("| heroes by severity | ERROR %d, WARN %d, INFO %d, clean %d |" % (
        s["severity_counts"]["ERROR"], s["severity_counts"]["WARN"],
        s["severity_counts"]["INFO"], s["severity_counts"]["clean"]))
    L.append("")
    L.append("Source values in the roster: " +
             ", ".join("%s: %d" % (repr(k) if k else "(empty)", v)
                       for k, v in s["source_values"].items()))
    L.append("")
    L.append("## Findings (summary level)")
    L.append("")
    for f in report["findings"]:
        L.append("- **%s %s**: %s" % (f["level"], f["code"], f["detail"]))
    L.append("")
    L.append("## Cross-checks against the review files")
    L.append("")
    for key, cc in report["cross_checks"].items():
        if cc["status"] in ("not_provided", "unparsable"):
            L.append("- %s: %s%s" % (key, cc["status"],
                                     (" -- " + cc["detail"]) if "detail" in cc else ""))
        else:
            bits = ", ".join("%s: review %s vs audit %s" % (k, v["review"], v["audit"])
                             for k, v in cc["review_vs_audit"].items())
            L.append("- %s: **%s** (%s)" % (key, cc["status"], bits))
            if "note" in cc:
                L.append("  - Note: %s" % cc["note"])
    L.append("")
    L.append("## Proposed fixes (%d total -- proposed only, never applied by "
             "this report)" % len(report["proposed_fixes"]))
    L.append("")
    L.append("| kind | count |")
    L.append("|---|---|")
    for kind in ("pic_sibling", "source", "bo3_export"):
        L.append("| %s | %d |" % (kind, s["proposed_fixes"][kind]))
    L.append("")
    L.append("No fix is proposed for: era_pick / bo3_era_pick (by "
             "design); the 3 body/score disagreements (skins-tool "
             "override -- see upgrade #3); body_score's string type; "
             "the 3 no-sibling portraits (need renders); the 279 "
             "empty-source heroes with no attested tag mapping; the 9 "
             "bo3_export heroes with no pattern candidate.")
    L.append("")
    for p in report["proposed_fixes"]:
        L.append("- idx %s %s -- **%s**: `%s` %r -> %r. Basis: %s. "
                 "Confidence: %s.%s" % (
                     p["idx"], p["name"], p["kind"], p["field"],
                     p["old"], p["new"], p["basis"], p["confidence"],
                     (" PC check: " + p["needs_pc_check"])
                     if p.get("needs_pc_check") else ""))
    L.append("")
    L.append("## Per-hero issues (ERROR and WARN only)")
    L.append("")
    L.append("| idx | name | severity | issues |")
    L.append("|---|---|---|---|")
    for hr in report["heroes"]:
        if hr["severity"] not in ("ERROR", "WARN"):
            continue
        codes = "; ".join("%s:%s" % (i["code"], i["detail"])
                          for i in hr["issues"] if i["level"] in ("ERROR", "WARN"))
        L.append("| %s | %s | %s | %s |" % (
            hr["idx"], hr["name"].replace("|", "/"), hr["severity"],
            codes.replace("|", "/")))
    L.append("")
    L.append("## Open owner decisions (not auto-decided here)")
    L.append("")
    for d in report["open_owner_decisions"]:
        L.append("- %s" % d)
    L.append("")
    L.append("## Limitations (what this audit cannot check headless)")
    L.append("")
    for d in report["limitations"]:
        L.append("- %s" % d)
    L.append("")
    L.append("This does NOT make BO7 load new character bodies or skins. "
             "Kronos v1.42 cannot load new models; that waits for a "
             "supported loader (Kronos / Hina / official).")
    L.append("")
    return "\n".join(L)


# ------------------------------------------------------------------ --apply

def apply_fixes(data, report, include_bo3_export=False):
    """Apply proposed fixes to a DEEP COPY of the loaded characters data.

    Default kinds: pic_sibling + source. bo3_export only when
    include_bo3_export is True (pattern route is 419/421, not exact).
    Returns (new_data, applied_list). The input data is not modified.
    """
    kinds = {"pic_sibling", "source"}
    if include_bo3_export:
        kinds.add("bo3_export")
    new_data = copy.deepcopy(data)
    by_idx = {h["idx"]: h for h in new_data["heroes"]}
    applied = []
    for p in report["proposed_fixes"]:
        if p["kind"] not in kinds:
            continue
        h = by_idx.get(p["idx"])
        if h is None:
            continue
        row = h["row"]
        field = p["field"].split(".")[-1]
        old = row.get(field, "")
        if old == p["new"]:
            continue
        row[field] = p["new"]
        applied.append({"idx": p["idx"], "name": p["name"],
                        "kind": p["kind"], "field": p["field"],
                        "old": old, "new": p["new"],
                        "basis": p["basis"]})
    return new_data, applied


def render_diff_md(applied, skipped_bo3, src_name):
    L = ["# Proposed-fixes diff report", "",
         "Source file %s was NOT modified. Fixes below were written to "
         "the `.fixed.json` copy only." % src_name, "",
         "## Applied (%d)" % len(applied), ""]
    if applied:
        L.append("| idx | name | kind | field | old | new |")
        L.append("|---|---|---|---|---|---|")
        for a in applied:
            L.append("| %s | %s | %s | %s | %s | %s |" % (
                a["idx"], a["name"], a["kind"], a["field"],
                str(a["old"]).replace("|", "/") or "(empty)",
                str(a["new"]).replace("|", "/")))
    else:
        L.append("(none)")
    L.append("")
    L.append("## Skipped (%d bo3_export candidates -- not applied)" % len(skipped_bo3))
    L.append("")
    if skipped_bo3:
        L.append("Re-run with --include-bo3-export to apply these, "
                 "after checking each against "
                 "sheets/player_characters.json on the PC. The bo3_id "
                 "pattern is attested 419/421, not exact (2 known "
                 "exceptions are listed in the audit report).")
        L.append("")
        for p in skipped_bo3:
            L.append("- idx %s %s: %r -> %r (%s)" % (
                p["idx"], p["name"], p["old"], p["new"], p["basis"]))
    else:
        L.append("(none)")
    L.append("")
    return "\n".join(L)


# ------------------------------------------------------------------ CLI

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Headless Character Maker roster audit + proposed fixes.")
    ap.add_argument("characters", help="characters.json (never modified)")
    ap.add_argument("--hero-bodies", default=None,
                    help="hero_bodies.json (default: <same dir>/hero_bodies.json if present)")
    ap.add_argument("--skins-review", default=None,
                    help="hero_skins_review.md for cross-checks")
    ap.add_argument("--bodies-review", default=None,
                    help="hero_bodies_review.md for cross-checks")
    ap.add_argument("--bo3-chars", default=None,
                    help="BO3 sheets/player_characters.json (PC file) for "
                         "exact guess_bo3 by-name candidates")
    ap.add_argument("--out", default=None,
                    help="output directory (default: alongside --json/--md, else .)")
    ap.add_argument("--json", default=None, help="JSON report path")
    ap.add_argument("--md", default=None, help="Markdown report path")
    ap.add_argument("--apply", action="store_true",
                    help="write proposed fixes to a COPY (<name>.fixed.json), "
                         "never the input")
    ap.add_argument("--include-bo3-export", action="store_true",
                    help="with --apply, also apply bo3_export candidates")
    ap.add_argument("--fixed", default=None, help="fixed-copy output path")
    ap.add_argument("--diff", default=None, help="diff report path")
    args = ap.parse_args(argv)

    data, heroes = load_characters(args.characters)
    hb_path = args.hero_bodies
    if hb_path is None:
        cand = os.path.join(os.path.dirname(os.path.abspath(args.characters)),
                            "hero_bodies.json")
        hb_path = cand if os.path.isfile(cand) else None
    hero_bodies = load_hero_bodies(hb_path) if hb_path else {}
    bo3 = load_bo3_chars(args.bo3_chars) if args.bo3_chars else None
    skins_text = (open(args.skins_review, encoding="utf-8").read()
                  if args.skins_review and os.path.isfile(args.skins_review) else None)
    bodies_text = (open(args.bodies_review, encoding="utf-8").read()
                   if args.bodies_review and os.path.isfile(args.bodies_review) else None)

    report = audit(heroes, hero_bodies, bo3, skins_text, bodies_text)
    report["inputs"] = {
        "characters": args.characters,
        "characters_sha1": file_sha1(args.characters),
        "hero_bodies": hb_path,
        "hero_bodies_sha1": file_sha1(hb_path) if hb_path else None,
        "bo3_chars": args.bo3_chars,
        "skins_review": args.skins_review,
        "bodies_review": args.bodies_review,
    }

    outdir = args.out or "."
    os.makedirs(outdir, exist_ok=True)
    json_path = args.json or os.path.join(outdir, "roster_audit.json")
    md_path = args.md or os.path.join(outdir, "roster_audit.md")
    with open(json_path, "w", encoding="utf-8") as f:
        f.write(render_json(report))
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_markdown(report))

    s = report["summary"]
    print("roster audit: %d rows, %d heroes" % (s["rows_total"], s["heroes_excl_random"]))
    print("  no usable bo3_export: %d | empty source: %d | no picture: %d "
          "| outfits: %d/%d | cap>13: %d | dup names: %d"
          % (s["no_usable_bo3_export"], s["source_empty"], s["no_picture"],
             s["outfits_present"], s["heroes_excl_random"],
             s["cap_over_13"], s["dup_names"]))
    print("  body_score differs: %s | missing skin idx: %s"
          % (s["body_score_diff_idx"], s["missing_bo7_skin"]))
    print("  issues: %d ERROR, %d WARN, %d INFO"
          % (s["error_count"], s["warn_count"], s["info_count"]))
    print("  proposed fixes: %s" % s["proposed_fixes"])
    print("  wrote %s and %s" % (json_path, md_path))

    if args.apply:
        fixed_path = args.fixed or os.path.join(
            outdir, os.path.splitext(os.path.basename(args.characters))[0] + ".fixed.json")
        new_data, applied = apply_fixes(data, report, args.include_bo3_export)
        skipped = [p for p in report["proposed_fixes"]
                   if p["kind"] == "bo3_export" and not args.include_bo3_export]
        with open(fixed_path, "w", encoding="utf-8") as f:
            json.dump(new_data, f, indent=1, ensure_ascii=False)
            f.write("\n")
        diff_path = args.diff or os.path.splitext(fixed_path)[0] + ".diff.md"
        with open(diff_path, "w", encoding="utf-8") as f:
            f.write(render_diff_md(applied, skipped, args.characters))
        print("  --apply: %d fixes written to COPY %s (input untouched)"
              % (len(applied), fixed_path))
        print("  diff report: %s (%d bo3_export skipped)"
              % (diff_path, len(skipped)))
    print("  exit: %s" % ("1 (ERROR findings)" if s["error_count"] else "0"))
    return 1 if s["error_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
