"""Bot Brain results analyzer — turn a raw last-match results.json into a
readable per-profile report.

Reads the file the Bot Brain writes every few seconds:
    kronos\\blackwing_botbrain_out\\results.json
(see tools_src/tools/bot_brain_core.py, read_results(), L928-953 in the
public dev repo matthewgordy5678/blackwing-station-dev, main).

What this fixes vs read_results():
  * a missing file is reported as "no results yet", a corrupt file as a
    named BotResultsError — never silently the same (None, [], None);
  * slot rows with too few fields (or non-numeric numbers) are SKIPPED BUT
    COUNTED and reported, never silently dropped;
  * non-numeric totals are warned about by key instead of flowing through
    as raw strings;
  * keys that are not in RESULT_KEYS / "slots" are reported as unknown,
    never used.

Only the fields the brain actually writes are used:
  RESULT_KEYS (totals) and SLOT_COLS (per-slot rows), copied verbatim from
  bot_brain_core.py. Anything else in a results file is reported as an
  unknown key, not used. No results fields, GSC functions or dvars are
  invented here.

This is an OFFLINE analyzer. It never touches BO7, never launches the
game, and does not make BO7 load new bot models — bots use existing BO7
bodies/skins. It only reads a results.json the brain already wrote.

Usage (CLI):
    py -3 bot_results_report.py report <results.json>
        [--brain data\\bots\\brain.json] [--md OUT.md] [--json OUT.json]
        [--compare <older-results.json>]

Usage (library):
    from bot_results_report import parse_results, summarize
    parsed = parse_results("results.json")      # raises BotResultsError
    report = summarize(parsed["totals"], parsed["rows"])

Thresholds used for flags are HEURISTICS (see README.md), not game facts.
"""

import argparse
import json
import os
import sys

__version__ = "1.0.0"

# Copied verbatim from tools_src/tools/bot_brain_core.py (RESULT_KEYS L922-924,
# SLOT_COLS L925) — the only fields the brain writes.
RESULT_KEYS = ["time", "round", "computers", "revives", "spent", "deaths", "stuck", "teleports", "retreats", "kites",
               "targets", "misses", "doors", "perks", "walls", "pap", "box", "powerups", "ee_steps_aside",
               "explore_goals", "chat", "saves", "medics", "shares", "ammo_drops", "boss_calls", "stalls", "thinks", "warn"]
SLOT_COLS = ["slot", "profile", "revives", "spent", "stuck", "deaths", "wallet", "perks", "pap", "personality"]

# Totals keys that are text, not numbers. "time" is a clock string, "warn" is
# a free-text warning from the brain.
TEXT_KEYS = ("time", "warn")

# Per-slot numeric columns (everything in SLOT_COLS except profile/personality).
SLOT_NUMERIC = ("slot", "revives", "spent", "stuck", "deaths", "wallet", "perks", "pap")

# --- flag thresholds: HEURISTICS, not game facts (see README.md) ------------
# A bot that spent this many points but bought no perk and no PaP is flagged
# as "buying not working". Points scale with round/kills, so this is a rough
# cut, not a rule the game states anywhere.
SPENT_NO_BUY_MIN = 5000
# Teleport-heavy: at least this many unstuck teleports AND teleports at least
# this fraction of think cycles (i.e. the brain kept having to rescue bots).
TELEPORT_HEAVY_MIN = 5
TELEPORT_HEAVY_FRACTION = 0.05


class BotResultsError(Exception):
    """A results file that cannot be used. kind is "missing" or "corrupt".

    A missing file means "no results yet" (the brain has not written one).
    A corrupt file is a real problem with the file — never the same answer.
    """

    def __init__(self, message, kind):
        super().__init__(message)
        self.kind = kind


# ===================================================================================================== parsing

def _to_int(value):
    """Parse an int from a JSON number or a numeric string; None if not numeric."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            return int(s)
        except ValueError:
            try:
                f = float(s)
            except ValueError:
                return None
            return int(f) if f.is_integer() else None
    return None


def _profile_names(brain_path):
    """Profile names in order from a brain.json, or [] if it cannot be read.

    brain.json profiles are Rookie / Veteran / Elite / Custom
    (tools_src/data/bots/brain.json). A bad brain file here is NOT fatal:
    slot rows keep their raw numeric profile index instead.
    """
    if not brain_path or not os.path.isfile(brain_path):
        return []
    try:
        with open(brain_path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    names = []
    for p in data.get("profiles", []) or []:
        if isinstance(p, dict) and p.get("name"):
            names.append(str(p["name"]))
    return names


def parse_results(path, brain_path=None):
    """Parse a results.json the Bot Brain wrote.

    Returns a dict:
        totals        {key: int | None} for every RESULT_KEYS entry
                      (None where the value was missing or non-numeric;
                      "time"/"warn" keep their strings)
        raw_totals    {key: raw value} exactly as written, for reference
        rows          [slot row dicts] — numeric fields parsed to int,
                      profile resolved to a name when brain.json is given
        skipped_rows  int — slot rows dropped because they were malformed
        skipped_detail [str] — one human-readable reason per dropped row
        warnings      [str] — non-numeric totals, extra fields, unknown keys
        unknown_keys  [str] — keys in the file that are not RESULT_KEYS/"slots"
        mtime         file mtime (seconds), or None
        source        the path that was read

    Raises BotResultsError:
        kind "missing" — file does not exist ("no results yet")
        kind "corrupt" — invalid JSON, or top level is not a dict, or
                         "values" is not a dict. The message names the file
                         and the JSON error position; no raw traceback.
    """
    if not os.path.isfile(path):
        raise BotResultsError("no results yet: %s does not exist" % path, "missing")
    try:
        with open(path, encoding="utf-8") as fh:
            raw_text = fh.read()
    except OSError as exc:
        raise BotResultsError("cannot read results file %s: %s" % (path, exc), "corrupt")
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise BotResultsError(
            "corrupt results file %s: invalid JSON at line %d column %d (%s)"
            % (path, exc.lineno, exc.colno, exc.msg), "corrupt")
    if not isinstance(data, dict):
        raise BotResultsError(
            "corrupt results file %s: top level is %s, expected a JSON object"
            % (path, type(data).__name__), "corrupt")
    values = data.get("values", {})
    if not isinstance(values, dict):
        raise BotResultsError(
            "corrupt results file %s: \"values\" is %s, expected a JSON object"
            % (path, type(values).__name__), "corrupt")

    warnings = []
    unknown_keys = sorted(k for k in values if k not in RESULT_KEYS and k != "slots")
    if unknown_keys:
        warnings.append("unknown keys ignored: %s" % ", ".join(unknown_keys))

    # --- totals: numeric validation, non-numeric values warned by key --------
    totals = {}
    raw_totals = {}
    for key in RESULT_KEYS:
        raw = values.get(key, "")
        raw_totals[key] = raw
        if key in TEXT_KEYS:
            totals[key] = raw if isinstance(raw, str) else ("" if raw is None else str(raw))
            continue
        n = _to_int(raw)
        if raw in ("", None):
            totals[key] = None
        elif n is None:
            totals[key] = None
            warnings.append("non-numeric total %r: %r (ignored)" % (key, raw))
        else:
            totals[key] = n

    # --- slot rows: validate field counts and numbers, COUNT what is skipped -
    names = _profile_names(brain_path)
    rows = []
    skipped_detail = []
    slots_raw = values.get("slots", "")
    if not isinstance(slots_raw, str):
        warnings.append("\"slots\" is %s, expected a string (ignored)" % type(slots_raw).__name__)
        slots_raw = ""
    for part in slots_raw.split(";"):
        if part == "":
            continue
        fields = part.split(",")
        if len(fields) < len(SLOT_COLS):
            skipped_detail.append(
                "slot row skipped: too few fields (%d of %d): %r" % (len(fields), len(SLOT_COLS), part))
            continue
        if len(fields) > len(SLOT_COLS):
            warnings.append(
                "slot row has %d fields, expected %d — extra fields ignored: %r"
                % (len(fields), len(SLOT_COLS), part))
            fields = fields[:len(SLOT_COLS)]
        row = dict(zip(SLOT_COLS, fields))
        bad = None
        for col in SLOT_NUMERIC:
            n = _to_int(row[col])
            if n is None:
                bad = "slot row skipped: non-numeric %s %r: %r" % (col, row[col], part)
                break
            row[col] = n
        if bad:
            skipped_detail.append(bad)
            continue
        # Resolve a numeric profile index to a name, like bot_brain_core does.
        try:
            pi = int(str(row["profile"]).strip())
            if names and 1 <= pi <= len(names):
                row["profile"] = names[pi - 1]
        except ValueError:
            pass
        rows.append(row)
    rows.sort(key=lambda r: r["slot"])
    if skipped_detail:
        warnings.append("%d slot row(s) skipped: see skipped_detail" % len(skipped_detail))

    return {
        "totals": totals,
        "raw_totals": raw_totals,
        "rows": rows,
        "skipped_rows": len(skipped_detail),
        "skipped_detail": skipped_detail,
        "warnings": warnings,
        "unknown_keys": unknown_keys,
        "mtime": os.path.getmtime(path),
        "source": path,
    }


# ===================================================================================================== summary

def _num(value):
    """A totals value as an int, treating missing/non-numeric as 0."""
    return value if isinstance(value, int) else 0


def summarize(totals, rows, profiles=None):
    """Build the per-profile report from parsed totals + slot rows.

    Returns a dict with:
        totals       the parsed totals (as passed in)
        per_profile  {profile: {bots, revives, deaths, stuck, spent, perks,
                      pap, wallet, avg_wallet}} — one entry per profile seen
                      in the rows (plus any names in `profiles` with 0 bots)
        slots        the per-slot table (rows, sorted by slot)
        leaders      {most_revives, most_deaths, most_stuck} profile names
                      (None when no rows / all zero)
        flags        [{level, code, message, slot?, profile?}] — see README
                      for what each flag means and its threshold
        totals_notes [str] — plain-language notes on the match totals
    """
    per_profile = {}
    for name in (profiles or []):
        per_profile[name] = {"bots": 0, "revives": 0, "deaths": 0, "stuck": 0,
                             "spent": 0, "perks": 0, "pap": 0, "wallet": 0, "avg_wallet": 0}
    for row in rows:
        prof = str(row.get("profile", "?"))
        agg = per_profile.setdefault(
            prof, {"bots": 0, "revives": 0, "deaths": 0, "stuck": 0,
                   "spent": 0, "perks": 0, "pap": 0, "wallet": 0, "avg_wallet": 0})
        agg["bots"] += 1
        for key in ("revives", "deaths", "stuck", "spent", "perks", "pap", "wallet"):
            agg[key] += row.get(key, 0) if isinstance(row.get(key), int) else 0
    for agg in per_profile.values():
        agg["avg_wallet"] = agg["wallet"] // agg["bots"] if agg["bots"] else 0

    def _leader(key):
        best = None
        for name, agg in per_profile.items():
            if agg["bots"] and agg[key] > 0 and (best is None or agg[key] > per_profile[best][key]):
                best = name
        return best

    leaders = {"most_revives": _leader("revives"),
               "most_deaths": _leader("deaths"),
               "most_stuck": _leader("stuck")}

    flags = []
    # Stuck bots, named by slot + profile (the observable symptom of bots
    # stuck on imported maps; the unstuck logic teleports a computer that
    # "hardly moved for N s while away from its leader").
    for row in rows:
        if row.get("stuck", 0) > 0:
            flags.append({"level": "warn", "code": "stuck_bot",
                          "slot": row["slot"], "profile": str(row.get("profile", "?")),
                          "message": "slot %d (%s) stuck %d time(s) — check where it "
                                     "was standing; stuck bots on imported maps usually "
                                     "mean a navmesh gap or a wall the bot cannot path around"
                                     % (row["slot"], row.get("profile", "?"), row["stuck"])})
    # Teleport-heavy match: the brain kept having to rescue bots.
    teleports = _num(totals.get("teleports"))
    thinks = _num(totals.get("thinks"))
    if teleports >= TELEPORT_HEAVY_MIN and thinks > 0 and teleports >= thinks * TELEPORT_HEAVY_FRACTION:
        flags.append({"level": "warn", "code": "teleport_heavy",
                      "message": "teleport-heavy match: %d unstuck teleports in %d think "
                                 "cycles (%.1f%%) — bots kept getting stuck, not just once"
                                 % (teleports, thinks, 100.0 * teleports / thinks)})
    # A profile that never revived anyone but died itself.
    for name, agg in per_profile.items():
        if agg["bots"] and agg["revives"] == 0 and agg["deaths"] > 0:
            flags.append({"level": "warn", "code": "no_revive_with_deaths", "profile": name,
                          "message": "%s: 0 revives across %d bot(s) but %d death(s) — "
                                     "it died without helping anyone up" % (name, agg["bots"], agg["deaths"])})
    # A computer that spent a lot but bought nothing (buying not working).
    for row in rows:
        if (row.get("spent", 0) >= SPENT_NO_BUY_MIN and row.get("perks", 0) == 0
                and row.get("pap", 0) == 0):
            flags.append({"level": "warn", "code": "spent_no_buy",
                          "slot": row["slot"], "profile": str(row.get("profile", "?")),
                          "message": "slot %d (%s) spent %d points but bought 0 perks and "
                                     "0 Pack-a-Punch — buying may not be working for this bot"
                                     % (row["slot"], row.get("profile", "?"), row["spent"])})
    # Brain loop restarts.
    if _num(totals.get("stalls")) > 0:
        flags.append({"level": "warn", "code": "stalls",
                      "message": "brain loop stalled %d time(s) — the brain restarted "
                                 "its loop; check the log around those moments" % _num(totals.get("stalls"))})
    # The brain's own warning text.
    warn_text = totals.get("warn")
    if isinstance(warn_text, str) and warn_text.strip():
        flags.append({"level": "warn", "code": "brain_warn",
                      "message": "brain warn field set: %s" % warn_text.strip()})

    notes = []
    if rows:
        notes.append("%d computer(s) across %d profile(s), round %s"
                     % (len(rows), len(per_profile), totals.get("round") if totals.get("round") is not None else "?"))
    if _num(totals.get("stuck")) > 0:
        notes.append("match total: stuck %d, teleports %d, retreats %d, kites %d"
                     % (_num(totals.get("stuck")), teleports, _num(totals.get("retreats")), _num(totals.get("kites"))))
    targets = _num(totals.get("targets"))
    misses = _num(totals.get("misses"))
    if targets > 0:
        notes.append("aim: %d targets, %d misses (%.1f%% miss rate)"
                     % (targets, misses, 100.0 * misses / targets))
    if _num(totals.get("explore_goals")) > 0 or _num(totals.get("ee_steps_aside")) > 0:
        notes.append("exploring: %d explore goals, %d Easter-egg steps helped"
                     % (_num(totals.get("explore_goals")), _num(totals.get("ee_steps_aside"))))

    return {"totals": totals, "per_profile": per_profile, "slots": rows,
            "leaders": leaders, "flags": flags, "totals_notes": notes}


def compare_summaries(older, newer):
    """Deltas per profile (and match totals) between two summaries.

    `older` / `newer` are summarize() results, older match first.
    Returns {"per_profile": {name: {key: delta, ...}}, "totals": {key: delta}}.
    Profiles present in only one match still appear (delta vs 0).
    """
    keys = ("bots", "revives", "deaths", "stuck", "spent", "perks", "pap", "wallet")
    total_keys = ("round", "revives", "spent", "deaths", "stuck", "teleports",
                  "retreats", "kites", "targets", "misses", "doors", "perks",
                  "walls", "pap", "box", "powerups", "stalls", "thinks", "warn")
    out_profiles = {}
    for name in sorted(set(older["per_profile"]) | set(newer["per_profile"])):
        old = older["per_profile"].get(name, {})
        new = newer["per_profile"].get(name, {})
        out_profiles[name] = {k: _num(new.get(k)) - _num(old.get(k)) for k in keys}
    out_totals = {}
    for k in total_keys:
        if k == "warn":
            continue
        out_totals[k] = _num(newer["totals"].get(k)) - _num(older["totals"].get(k))
    return {"per_profile": out_profiles, "totals": out_totals}


# ===================================================================================================== rendering

def _fmt_delta(n):
    return "%+d" % n


def squad_coop_grade(totals):
    """Compute a quick S/A/B/C Squad Cooperation Grade from revives, saves, medics, shares, ammo drops & chat."""
    score = (
        _num(totals.get("revives")) * 15
        + _num(totals.get("saves")) * 8
        + _num(totals.get("medics")) * 12
        + _num(totals.get("shares")) * 10
        + _num(totals.get("ammo_drops")) * 10
        + _num(totals.get("boss_calls")) * 6
        + _num(totals.get("chat")) * 2
        - _num(totals.get("stalls")) * 20
        - _num(totals.get("stuck")) * 2
    )
    if score >= 80:
        return "S", score
    if score >= 45:
        return "A", score
    if score >= 15:
        return "B", score
    return "C", score


def render_text(summary, parsed=None, compare=None):
    """Short plain-text summary for the terminal."""
    lines = []
    totals = summary["totals"]
    lines.append("Bot Brain — last match results")
    if totals.get("time"):
        lines.append("  time: %s   round: %s   computers: %s"
                     % (totals.get("time"), totals.get("round"), totals.get("computers")))
    if parsed is not None:
        lines.append("  source: %s" % parsed["source"])
        if parsed["skipped_rows"]:
            lines.append("  WARNING: %d slot row(s) skipped (malformed) — see warnings below"
                         % parsed["skipped_rows"])
        for w in parsed["warnings"]:
            lines.append("  warning: %s" % w)
    lines.append("")
    lines.append("Per profile:")
    if not summary["per_profile"]:
        lines.append("  (no slot rows)")
    for name in sorted(summary["per_profile"]):
        a = summary["per_profile"][name]
        lines.append("  %-9s bots=%d revives=%d deaths=%d stuck=%d spent=%d perks=%d pap=%d wallet~%d"
                     % (name, a["bots"], a["revives"], a["deaths"], a["stuck"],
                        a["spent"], a["perks"], a["pap"], a["avg_wallet"]))
    lines.append("")
    lines.append("Per slot:")
    if not summary["slots"]:
        lines.append("  (no slot rows)")
    for r in summary["slots"]:
        lines.append("  slot %d %-9s revives=%d spent=%d stuck=%d deaths=%d wallet=%d perks=%d pap=%d (%s)"
                     % (r["slot"], r.get("profile", "?"), r["revives"], r["spent"], r["stuck"],
                        r["deaths"], r["wallet"], r["perks"], r["pap"], r.get("personality", "?")))
    lines.append("")
    for key, label in (("most_revives", "most revives"), ("most_deaths", "most deaths"),
                       ("most_stuck", "most stuck")):
        who = summary["leaders"][key]
        if who:
            lines.append("  %s: %s" % (label, who))
    for note in summary["totals_notes"]:
        lines.append("  " + note)
    t = summary["totals"]
    grade, gscore = squad_coop_grade(t)
    lines.append("  Squad Co-op Grade: %s (score %d) | saves=%d medics=%d shares=%d ammo_drops=%d boss_calls=%d chat=%d"
                 % (grade, gscore, _num(t.get("saves")), _num(t.get("medics")), _num(t.get("shares")),
                    _num(t.get("ammo_drops")), _num(t.get("boss_calls")), _num(t.get("chat"))))
    lines.append("")
    if summary["flags"]:
        lines.append("Flags:")
        for f in summary["flags"]:
            lines.append("  [%s] %s" % (f["level"].upper(), f["message"]))
    else:
        lines.append("Flags: none — no stuck bots, no stalls, no brain warnings.")
    if compare is not None:
        lines.append("")
        lines.append("Compared with the older match (delta = this match - older):")
        for name in sorted(compare["per_profile"]):
            d = compare["per_profile"][name]
            lines.append("  %-9s bots=%s revives=%s deaths=%s stuck=%s spent=%s perks=%s pap=%s"
                         % (name, _fmt_delta(d["bots"]), _fmt_delta(d["revives"]), _fmt_delta(d["deaths"]),
                            _fmt_delta(d["stuck"]), _fmt_delta(d["spent"]), _fmt_delta(d["perks"]),
                            _fmt_delta(d["pap"])))
        interesting = {k: v for k, v in compare["totals"].items() if v != 0}
        if interesting:
            lines.append("  match totals: " + ", ".join("%s=%s" % (k, _fmt_delta(v))
                                                        for k, v in sorted(interesting.items())))
        else:
            lines.append("  match totals: no change")
    if parsed is not None and parsed["skipped_detail"]:
        lines.append("")
        lines.append("Skipped slot rows:")
        for detail in parsed["skipped_detail"]:
            lines.append("  - " + detail)
    return "\n".join(lines) + "\n"


def render_markdown(summary, parsed=None, compare=None, compare_label=None):
    """Markdown version of the same report (for --md)."""
    lines = ["# Bot Brain — last match results", ""]
    totals = summary["totals"]
    if totals.get("time") or totals.get("round") is not None:
        lines.append("- **Time:** %s  ·  **Round:** %s  ·  **Computers:** %s"
                     % (totals.get("time") or "?", totals.get("round") if totals.get("round") is not None else "?",
                        totals.get("computers") if totals.get("computers") is not None else "?"))
    if parsed is not None:
        lines.append("- **Source:** `%s`" % parsed["source"])
    grade, gscore = squad_coop_grade(totals)
    lines.append("- **Squad Co-op Grade:** **%s** (score %d) — saves: %d · medics: %d · shares: %d · ammo drops: %d · boss calls: %d · chat: %d"
                 % (grade, gscore, _num(totals.get("saves")), _num(totals.get("medics")), _num(totals.get("shares")),
                    _num(totals.get("ammo_drops")), _num(totals.get("boss_calls")), _num(totals.get("chat"))))
    lines.append("")
    if parsed is not None and (parsed["skipped_rows"] or parsed["warnings"]):
        lines.append("## File warnings")
        lines.append("")
        if parsed["skipped_rows"]:
            lines.append("- **%d slot row(s) skipped** (malformed — counted, not silently dropped)." % parsed["skipped_rows"])
            for detail in parsed["skipped_detail"]:
                lines.append("  - %s" % detail)
        for w in parsed["warnings"]:
            lines.append("- %s" % w)
        lines.append("")
    lines.append("## Per profile")
    lines.append("")
    lines.append("| Profile | Bots | Revives | Deaths | Stuck | Spent | Perks | PaP | Avg wallet |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    if not summary["per_profile"]:
        lines.append("| *(no slot rows)* | | | | | | | | |")
    for name in sorted(summary["per_profile"]):
        a = summary["per_profile"][name]
        lines.append("| %s | %d | %d | %d | %d | %d | %d | %d | %d |"
                     % (name, a["bots"], a["revives"], a["deaths"], a["stuck"],
                        a["spent"], a["perks"], a["pap"], a["avg_wallet"]))
    lines.append("")
    lines.append("## Per slot")
    lines.append("")
    lines.append("| Slot | Profile | Revives | Spent | Stuck | Deaths | Wallet | Perks | PaP | Personality |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    if not summary["slots"]:
        lines.append("| *(no slot rows)* | | | | | | | | | |")
    for r in summary["slots"]:
        lines.append("| %d | %s | %d | %d | %d | %d | %d | %d | %d | %s |"
                     % (r["slot"], r.get("profile", "?"), r["revives"], r["spent"], r["stuck"],
                        r["deaths"], r["wallet"], r["perks"], r["pap"], r.get("personality", "?")))
    lines.append("")
    lines.append("## Leaders")
    lines.append("")
    for key, label in (("most_revives", "Most revives"), ("most_deaths", "Most deaths"),
                       ("most_stuck", "Most stuck")):
        who = summary["leaders"][key]
        lines.append("- **%s:** %s" % (label, who if who else "—"))
    for note in summary["totals_notes"]:
        lines.append("- %s" % note)
    lines.append("")
    lines.append("## Flags")
    lines.append("")
    if summary["flags"]:
        for f in summary["flags"]:
            lines.append("- **[%s]** %s" % (f["level"].upper(), f["message"]))
    else:
        lines.append("- None — no stuck bots, no stalls, no brain warnings.")
    if compare is not None:
        lines.append("")
        lines.append("## Compared with %s (delta = this match − older)" % (compare_label or "the older match"))
        lines.append("")
        lines.append("| Profile | Bots | Revives | Deaths | Stuck | Spent | Perks | PaP |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for name in sorted(compare["per_profile"]):
            d = compare["per_profile"][name]
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |"
                         % (name, _fmt_delta(d["bots"]), _fmt_delta(d["revives"]), _fmt_delta(d["deaths"]),
                            _fmt_delta(d["stuck"]), _fmt_delta(d["spent"]), _fmt_delta(d["perks"]),
                            _fmt_delta(d["pap"])))
        lines.append("")
        interesting = {k: v for k, v in compare["totals"].items() if v != 0}
        if interesting:
            lines.append("Match totals that changed: " + ", ".join("**%s** %s" % (k, _fmt_delta(v))
                                                                   for k, v in sorted(interesting.items())))
        else:
            lines.append("Match totals: no change.")
    lines.append("")
    lines.append("_Thresholds are heuristics, not game facts — see the README in bot_results_report._")
    return "\n".join(lines)


def to_json_dict(summary, parsed=None, compare=None):
    """JSON-serialisable version of the report (for --json)."""
    out = {"per_profile": summary["per_profile"], "slots": summary["slots"],
           "leaders": summary["leaders"], "flags": summary["flags"],
           "totals_notes": summary["totals_notes"],
           "totals": {k: v for k, v in summary["totals"].items()}}
    if parsed is not None:
        out["source"] = parsed["source"]
        out["skipped_rows"] = parsed["skipped_rows"]
        out["skipped_detail"] = parsed["skipped_detail"]
        out["warnings"] = parsed["warnings"]
        out["unknown_keys"] = parsed["unknown_keys"]
    if compare is not None:
        out["compare"] = compare
    return out


# ===================================================================================================== CLI

def main(argv):
    parser = argparse.ArgumentParser(
        prog="bot_results_report.py",
        description="Bot Brain results analyzer — readable per-profile report from a results.json.")
    sub = parser.add_subparsers(dest="cmd")
    rep = sub.add_parser("report", help="print a per-profile report for a results.json")
    rep.add_argument("results", help="path to results.json (kronos\\blackwing_botbrain_out\\results.json)")
    rep.add_argument("--brain", default=None,
                     help="path to data\\bots\\brain.json, to resolve profile numbers to names "
                          "(default: keep the raw profile index)")
    rep.add_argument("--md", default=None, help="also write a Markdown report to this file")
    rep.add_argument("--json", default=None, help="also write the full report as JSON to this file")
    rep.add_argument("--compare", default=None,
                     help="an older results.json — add per-profile deltas vs this match")
    args = parser.parse_args(argv)
    if args.cmd != "report":
        parser.print_help()
        return 2

    try:
        parsed = parse_results(args.results, brain_path=args.brain)
    except BotResultsError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1 if exc.kind == "missing" else 2

    names = _profile_names(args.brain)
    summary = summarize(parsed["totals"], parsed["rows"], profiles=names or None)

    compare = None
    compare_label = None
    if args.compare:
        try:
            older_parsed = parse_results(args.compare, brain_path=args.brain)
        except BotResultsError as exc:
            print("ERROR (compare file): %s" % exc, file=sys.stderr)
            return 1 if exc.kind == "missing" else 2
        older_summary = summarize(older_parsed["totals"], older_parsed["rows"], profiles=names or None)
        compare = compare_summaries(older_summary, summary)
        compare_label = args.compare

    sys.stdout.write(render_text(summary, parsed=parsed, compare=compare))

    if args.md:
        try:
            with open(args.md, "w", encoding="utf-8") as fh:
                fh.write(render_markdown(summary, parsed=parsed, compare=compare,
                                         compare_label=compare_label))
            print("wrote %s" % args.md)
        except OSError as exc:
            print("ERROR: cannot write %s: %s" % (args.md, exc), file=sys.stderr)
            return 3
    if args.json:
        try:
            with open(args.json, "w", encoding="utf-8") as fh:
                json.dump(to_json_dict(summary, parsed=parsed, compare=compare), fh, indent=1)
            print("wrote %s" % args.json)
        except OSError as exc:
            print("ERROR: cannot write %s: %s" % (args.json, exc), file=sys.stderr)
            return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
