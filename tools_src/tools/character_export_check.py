#!/usr/bin/env python3
"""Blackwing CHARACTER MAKER - save-chain verifier (regression guard).

Verifies, OFFLINE, that a Character Maker save round-trips: every field in
data/characters/characters.json reaches the Lua block Character Maker's save
would write, the stored ``blocks`` sha fingerprints match the rendered
blocks, and the rendered blocks parse back to the same heroes.

What it checks (each reported per-table as PASS / FAIL / SKIP):

  idx_order         heroes are idx 0..N-1 in order, no gaps or duplicates,
                    hero idx == row idx, heroes-block row count == hero count.
  blocks_sha        stored blocks[<table>] == sha1("\\n".join(render(table)))
                    for all six tables (heroes, sig, outfits, bodies,
                    era_picks, bo3_era_picks).
  field_accounting  every hero-level key and every row key is accounted for:
                    written to a block, or documented lookup-only (bo3_id,
                    voice). Anything else is an ERROR "field dropped by save".
  round_trip        render every block, then re-import it with the same
                    parse rules the core uses (parse_hero_row, SIG/OUT/BODY
                    row regexes, HERO_TAB lines) and compare with the JSON.
  lua_blocks        (only with --lua-dir) the marked block inside each real
                    Lua file is line-for-line the rendered block.

Engine: if character_maker_core.py is importable (same folder, or on
sys.path) the checker uses the REAL formatters/parsers from it, so it can
never drift from the save code. Otherwise it uses the faithful stdlib
re-implementation embedded below (FALLBACK_*), copied line-for-line from
tools_src/tools/character_maker_core.py (commit c2f86e7 era, 2026-12-01).
The test suite proves fallback == core on the real 739-hero roster and on
synthetic edge cases. The engine in use is printed in every report.

This does NOT make BO7 load new character bodies or skins, and never
touches BO7, Kronos, or any game file. It only verifies the offline save
chain. It writes nothing; it only reads the JSON and (optionally) the Lua.

Usage:
    py -3.12 character_export_check.py check <characters.json> [--lua-dir DIR]
           [--bo3-sections FILE] [--json]

Exit codes: 0 pass (warnings allowed), 1 fail (an ERROR finding),
            2 bad input (missing/unreadable/invalid JSON, bad CLI use).

For Claude to merge: NOTHING. This is a standalone checker; no patch to
character_maker.pyw, character_maker_core.py or any other file is needed.
Drop this file next to character_maker_core.py (so it can import the real
formatters) or run it anywhere standalone (fallback engine).
"""

import hashlib
import json
import os
import re
import sys

VERSION = "1.0.0"

# ------------------------------------------------------------------ engine
# Try the real core first; fall back to the faithful re-implementation.
ENGINE = "fallback"
_CORE = None
try:
    _here = os.path.dirname(os.path.abspath(__file__))
    if _here not in sys.path:
        sys.path.insert(0, _here)
    import character_maker_core as _CORE  # noqa: F401
    ENGINE = "core"
except Exception:  # noqa: BLE001 - core absent (or its optional deps); use fallback
    _CORE = None


# --- faithful re-implementation of the core's formatters/parsers --------
# Copied from tools_src/tools/character_maker_core.py (2026-12-01).
# Do NOT "improve" these: they must stay byte-identical to the save code.
# The test suite (tests/test_character_export_check.py) proves them equal
# to the real core on the real roster and on synthetic edge cases.

def FALLBACK_lua_str(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def FALLBACK_lua_num(v):
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int):
        return str(v)
    return repr(float(v))


def FALLBACK_lua_val(v):
    return FALLBACK_lua_str(v) if isinstance(v, str) else FALLBACK_lua_num(v)


_FALLBACK_TOK = re.compile(r'\s*(?:"((?:[^"\\]|\\.)*)"|(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?))\s*(,|$)')
_FALLBACK_FIELD = re.compile(r'(\w+)=(?:"((?:[^"\\]|\\.)*)"|(-?\d+(?:\.\d+)?))')
FALLBACK_HERO_ROW = re.compile(r"^    \{ (.*) \},$")
FALLBACK_SIG_ROW = re.compile(r"^    \[(\d+)\] = \{ (.*) \},$")
FALLBACK_OUT_ROW = re.compile(r"^    \[(\d+)\] = \{ (.*) \},(?: -- (.*))?$")
FALLBACK_BODY_ROW = re.compile(r'^    \[(\d+)\] = "((?:[^"\\]|\\.)*)",(?: -- (.*))?$')
FALLBACK_ERA_ROW = re.compile(r'^[ \t]*HERO_TAB\["((?:[^"\\]|\\.)*)"\] = (S_\w+)')
FALLBACK_ERA_CONST = ["S_COD", "S_OR", "S_CW", "S_DT", "S_REB", "S_NR", "S_FO", "S_HOL", "S_LEGO"]
FALLBACK_BLOCKS = {
    "heroes": ("blackwing_heroes_data_post.lua", "  local HEROES = {", "    ", None),
    "sig": ("blackwing_hero_extras_data_post.lua", "  local SIG = {", "    ", None),
    "outfits": ("blackwing_hero_extras_data_post.lua", "  local OUTFITS = {", "    ", None),
    "bodies": ("blackwing_hero_bodies_data_post.lua", "  local BODIES = {", "    ", None),
    "era_picks": ("blackwing_hero_sections_data_post.lua", None, "  ",
                  ("  -- any other Star Wars hero", "  local SW_WORDS")),
    "bo3_era_picks": ("outbreak_char_sections.lua", None, "",
                      ("-- any other Star Wars hero", "local SW_WORDS")),
}
FALLBACK_MARK_NOTE = (": generated by blackwing_bo7_prototype\\tools\\character_maker.pyw "
                      "from data\\characters\\characters.json - edit there, not here")


def FALLBACK_unescape(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            n = s[i + 1]
            out.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"', "'": "'"}.get(n, "\\" + n))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def FALLBACK_num_of(tok):
    return float(tok) if ("." in tok or "e" in tok or "E" in tok) else int(tok)


def FALLBACK_parse_list(body):
    out, pos, body = [], 0, body.strip()
    while pos < len(body):
        m = _FALLBACK_TOK.match(body, pos)
        if not m:
            raise ValueError("cannot read Lua list: " + body[pos:pos + 60])
        out.append(FALLBACK_unescape(m.group(1)) if m.group(1) is not None
                   else FALLBACK_num_of(m.group(2)))
        pos = m.end()
    return out


def FALLBACK_fmt_hero_row(row):
    return "    { " + ", ".join("%s=%s" % (k, FALLBACK_lua_val(v)) for k, v in row.items()) + " },"


def FALLBACK_parse_hero_row(line):
    m = FALLBACK_HERO_ROW.match(line)
    if not m:
        raise ValueError("hero row not in the expected format: " + line[:120])
    row = {}
    for f in _FALLBACK_FIELD.finditer(m.group(1)):
        row[f.group(1)] = FALLBACK_unescape(f.group(2)) if f.group(2) is not None else FALLBACK_num_of(f.group(3))
    if FALLBACK_fmt_hero_row(row) != line:
        raise ValueError("hero row does not read back the same: " + line[:120])
    return row


def FALLBACK_fmt_sig(idx, s):
    return "    [%d] = { %s }," % (idx, ", ".join(FALLBACK_lua_val(v) for v in s))


def FALLBACK_fmt_outfits(idx, of, name):
    return "    [%d] = { %s }, -- %s" % (idx, ", ".join(FALLBACK_lua_str(v) for v in of),
                                          str(name).replace("\n", " "))


def FALLBACK_fmt_body(idx, body, name, score):
    return '    [%d] = %s, -- %s (%s)' % (idx, FALLBACK_lua_str(body),
                                          str(name).replace("\n", " "), score)


def FALLBACK_sha(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def FALLBACK_find_block(text, table):
    """-> (start, end, marked) offsets of the block CONTENT, or None. Core copy."""
    _fname, opener, indent, anchors = FALLBACK_BLOCKS[table]
    b = re.search(r"^[ \t]*-- CHARACTER MAKER BEGIN %s\b.*\n" % table, text, re.M)
    if b:
        e = re.search(r"^[ \t]*-- CHARACTER MAKER END %s\b.*(\n|$)" % table, text[b.end():], re.M)
        if not e:
            raise ValueError("block %s has a BEGIN line but no END line" % table)
        return b.end(), b.end() + e.start(), True
    if opener:
        i = text.find("\n" + opener + "\n")
        if i < 0:
            return None
        start = i + len(opener) + 2
        j = text.find("\n  }\n", start - 1)
        if j < 0:
            return None
        return start, j + 1, False
    for a in anchors:
        i = text.find("\n" + a)
        if i >= 0:
            return i + 1, i + 1, False
    return None


def FALLBACK_block_lines(text, table):
    r = FALLBACK_find_block(text, table)
    if r is None:
        return None
    s, e, _ = r
    return [l for l in text[s:e].split("\n")[:-1]] if e > s else []


# --- engine dispatch (core if present, else the fallback above) ----------

def _fn(name):
    if _CORE is not None:
        return getattr(_CORE, name)
    return globals()["FALLBACK_" + name]


def _re(name):
    if _CORE is not None:
        return getattr(_CORE, name)
    return globals()["FALLBACK_" + name]


BLOCKS = _CORE.BLOCKS if _CORE is not None else FALLBACK_BLOCKS
ERA_CONST = _CORE.ERA_CONST if _CORE is not None else FALLBACK_ERA_CONST
TABLES = ("heroes", "sig", "outfits", "bodies", "era_picks", "bo3_era_picks")
# table -> Lua file name inside --lua-dir (bo3_era_picks lives in the BO3
# companion-mod file, not the BO7 Lua dir; see --bo3-sections).
TABLE_FILE = {t: (BLOCKS[t][0] if _CORE is None else
                  {"heroes": "blackwing_heroes_data_post.lua",
                   "sig": "blackwing_hero_extras_data_post.lua",
                   "outfits": "blackwing_hero_extras_data_post.lua",
                   "bodies": "blackwing_hero_bodies_data_post.lua",
                   "era_picks": "blackwing_hero_sections_data_post.lua",
                   "bo3_era_picks": "outbreak_char_sections.lua"}[t])
              for t in TABLES}

# hero-level keys the save chain knows about, and where each one goes.
# "lookup-only" keys reach no Lua block BY DESIGN (see README): bo3_id links
# the hero to its BO3 row (sheets/player_characters.json); voice is the
# built voice-pack op, set by Model._first_links from the voice packs.
LOOKUP_ONLY = {
    "bo3_id": "lookup-only by design: links the hero to its BO3 row; never written to Lua",
    "voice": "lookup-only by design: the built voice-pack op (Model._first_links); never written to Lua",
}
KNOWN_HERO_KEYS = {"idx", "row", "sig", "outfits", "body", "body_score",
                   "era_pick", "bo3_era_pick", "crlf", "new"} | set(LOOKUP_ONLY)


# ------------------------------------------------------------------ render
def render(heroes, table):
    """Same rules as Model.render() in character_maker_core.py."""
    fmt_hero_row = _fn("fmt_hero_row")
    fmt_sig = _fn("fmt_sig")
    fmt_outfits = _fn("fmt_outfits")
    fmt_body = _fn("fmt_body")
    hs = sorted(heroes, key=lambda h: h.get("idx", 0))
    if table == "heroes":
        return [fmt_hero_row(h["row"]) + ("\r" if h.get("crlf") else "") for h in hs]
    if table == "sig":
        return [fmt_sig(h["idx"], h["sig"]) for h in hs if h.get("sig")]
    if table == "outfits":
        return [fmt_outfits(h["idx"], h["outfits"], h["row"].get("name"))
                for h in hs if h.get("outfits")]
    if table == "bodies":
        return [fmt_body(h["idx"], h["body"], h["row"].get("name"), h.get("body_score") or "owner pick")
                for h in hs if h.get("body")]
    if table in ("era_picks", "bo3_era_picks"):
        key = "era_pick" if table == "era_picks" else "bo3_era_pick"
        ind = BLOCKS[table][2]
        lua_str = _fn("lua_str")
        out, seen = [], set()
        for h in hs:
            e = h.get(key)
            n = str(h["row"].get("name", "")).upper()
            if e and n not in seen:
                seen.add(n)
                out.append('%sHERO_TAB[%s] = %s' % (ind, lua_str(n), ERA_CONST[int(e) - 1]))
        return out
    raise KeyError(table)


def blocks_sha(heroes):
    sha = _fn("sha")
    return {t: sha("\n".join(render(heroes, t))) for t in TABLES}


# ------------------------------------------------------------------ findings
class Finding:
    def __init__(self, level, table, idx, field, message):
        self.level = level      # ERROR / WARN / INFO
        self.table = table      # check name, e.g. "blocks_sha"
        self.idx = idx          # hero idx or None
        self.field = field      # field name or None
        self.message = message

    def as_dict(self):
        return {"level": self.level, "check": self.table, "idx": self.idx,
                "field": self.field, "message": self.message}

    def __str__(self):
        where = ""
        if self.idx is not None:
            where = " hero %s" % self.idx
        if self.field:
            where += " field '%s'" % self.field
        return "%s [%s]%s: %s" % (self.level, self.table, where, self.message)


# ------------------------------------------------------------------ checks
def check_idx_order(heroes):
    out = []
    n = len(heroes)
    idxs = [h.get("idx") for h in heroes]
    if idxs != list(range(n)):
        seen, dups, gaps = set(), [], []
        for i in idxs:
            if i in seen:
                dups.append(i)
            seen.add(i)
        gaps = [i for i in range(n) if i not in seen]
        out.append(Finding("ERROR", "idx_order", None, "idx",
                           "hero idx values are not 0..%d in order (dups %s, gaps %s); "
                           "the menu needs idx == place" % (n - 1, dups[:10], gaps[:10])))
    for h in heroes:
        if h.get("idx") != (h.get("row") or {}).get("idx"):
            out.append(Finding("ERROR", "idx_order", h.get("idx"), "idx",
                               "hero idx %s != row idx %s" % (h.get("idx"), (h.get("row") or {}).get("idx"))))
    if not out:
        out.append(Finding("INFO", "idx_order", None, None,
                           "%d heroes, idx 0..%d in order, no gaps or duplicates" % (n, n - 1)))
    return out


def check_blocks_sha(doc, heroes):
    out = []
    stored = doc.get("blocks") or {}
    rendered = blocks_sha(heroes)
    for t in TABLES:
        want = rendered[t]
        got = stored.get(t)
        if got is None:
            out.append(Finding("ERROR", "blocks_sha", None, t,
                               "no stored blocks sha for table '%s' (expected %s)" % (t, want)))
        elif got != want:
            out.append(Finding("ERROR", "blocks_sha", None, t,
                               "stored blocks sha %s != rendered blocks sha %s: "
                               "characters.json is stale vs the rendered blocks" % (got, want)))
    if not out:
        out.append(Finding("INFO", "blocks_sha", None, None,
                           "all %d stored blocks sha values match the rendered blocks" % len(TABLES)))
    return out


def check_field_accounting(heroes):
    """Every hero-level key and every row key must reach a Lua block, or be
    documented lookup-only. Anything else is a field the save drops."""
    out = []
    seen_names = {"era_pick": {}, "bo3_era_pick": {}}  # dedup is per-table in render()
    for h in heroes:
        idx = h.get("idx")
        row = h.get("row")
        if not isinstance(row, dict):
            out.append(Finding("ERROR", "field_accounting", idx, "row",
                               "hero row is not an object (%r)" % type(row).__name__))
            continue
        for key in h:
            if key in LOOKUP_ONLY:
                continue
            if key == "new":
                out.append(Finding("WARN", "field_accounting", idx, "new",
                                   "transient 'new' flag present in the file; "
                                   "json_text drops it on save (by design)"))
            elif key not in KNOWN_HERO_KEYS:
                out.append(Finding("ERROR", "field_accounting", idx, key,
                                   "field dropped by save: '%s' is in characters.json but "
                                   "reaches no Lua block and is not lookup-only" % key))
        # row keys: fmt_hero_row writes every row key verbatim, so all are
        # accounted for - the round-trip check proves it. What can still go
        # wrong here is a row whose idx disagrees with the hero (see
        # idx_order) and non-scalar row values the Lua writer cannot spell.
        for key, val in row.items():
            if not isinstance(val, (str, int, float, bool)) and val is not None:
                out.append(Finding("ERROR", "field_accounting", idx, key,
                                   "row value of type %s cannot be written to a Lua row"
                                   % type(val).__name__))
        # body_score only survives as the bodies-block comment; without a
        # body there is no comment line to carry it.
        if not h.get("body") and h.get("body_score"):
            out.append(Finding("ERROR", "field_accounting", idx, "body_score",
                               "field dropped by save: body_score %r has no bodies row "
                               "to carry it (body is null)" % (h.get("body_score"),)))
        # era picks: render() writes one HERO_TAB line per UPPER NAME, first
        # pick wins; a second hero with the same name loses its pick.
        for key, table in (("era_pick", "era_picks"), ("bo3_era_pick", "bo3_era_picks")):
            e = h.get(key)
            if e is None:
                continue
            if not isinstance(e, int) or isinstance(e, bool) or not 1 <= e <= len(ERA_CONST):
                out.append(Finding("ERROR", "field_accounting", idx, key,
                                   "era pick %r is not 1..%d (render would fail)"
                                   % (e, len(ERA_CONST))))
                continue
            name = str(row.get("name", "")).upper()
            if name in seen_names[key]:
                out.append(Finding("ERROR", "field_accounting", idx, key,
                                   "field dropped by save: %s=%d lost - hero %s already "
                                   "writes the HERO_TAB line for name %r (render dedups by name)"
                                   % (key, e, seen_names[key][name], row.get("name"))))
            else:
                seen_names[key][name] = idx
        # sig / outfits / body: None means "no row", which is the core's own
        # rule (render skips them); a wrong type means the save would crash.
        if h.get("sig") is not None and not isinstance(h.get("sig"), list):
            out.append(Finding("ERROR", "field_accounting", idx, "sig",
                               "sig is not a list (%r)" % type(h.get("sig")).__name__))
        if h.get("outfits") is not None and not isinstance(h.get("outfits"), list):
            out.append(Finding("ERROR", "field_accounting", idx, "outfits",
                               "outfits is not a list (%r)" % type(h.get("outfits")).__name__))
        if h.get("body") is not None and not isinstance(h.get("body"), str):
            out.append(Finding("ERROR", "field_accounting", idx, "body",
                               "body is not a string (%r)" % type(h.get("body")).__name__))
        if h.get("crlf") is not None and not isinstance(h.get("crlf"), bool):
            out.append(Finding("WARN", "field_accounting", idx, "crlf",
                               "crlf flag is %r, not true/false; only a true value adds \\r"
                               % (h.get("crlf"),)))
    if not [f for f in out if f.level == "ERROR"]:
        n_lookup = sum(1 for h in heroes for k in LOOKUP_ONLY if h.get(k) is not None)
        out.append(Finding("INFO", "field_accounting", None, None,
                           "every field accounted for: %d heroes, %d lookup-only values "
                           "(bo3_id / voice, by design, reach no Lua)" % (len(heroes), n_lookup)))
    return out


def _parse_body_score_comment(com, name):
    """The core's _import bodies rule: cut the known name off first, else
    take the last (...) group."""
    nm = str(name or "").replace("\n", " ")
    if nm and com.startswith(nm + " (") and com.endswith(")"):
        return com[len(nm) + 2:-1]
    m = re.search(r"\(([^()]*)\)$", com)
    return m.group(1) if m else ""


def check_round_trip(heroes):
    """Render every block, re-import it with the core's parse rules, and
    compare with the JSON. This is the save, run backwards."""
    out = []
    parse_hero_row = _fn("parse_hero_row")
    parse_list = _fn("parse_list")
    unescape = _fn("unescape")
    sig_re = _re("SIG_ROW")
    out_re = _re("OUT_ROW")
    body_re = _re("BODY_ROW")
    era_re = _re("ERA_ROW")

    by_idx = {h.get("idx"): h for h in heroes}

    # heroes: parse_hero_row enforces byte-identical read-back itself.
    for line in render(heroes, "heroes"):
        crlf = line.endswith("\r")
        try:
            row = parse_hero_row(line.rstrip("\r"))
        except ValueError as e:
            out.append(Finding("ERROR", "round_trip", None, None,
                               "hero row does not read back: %s" % e))
            continue
        h = by_idx.get(row.get("idx"))
        if h is None:
            out.append(Finding("ERROR", "round_trip", row.get("idx"), None,
                               "rendered hero row idx %s is not in characters.json" % row.get("idx")))
            continue
        if row != h.get("row"):
            for k in set(row) | set(h.get("row") or {}):
                if row.get(k) != (h.get("row") or {}).get(k):
                    out.append(Finding("ERROR", "round_trip", h.get("idx"), k,
                                       "hero row field %r reads back as %r, expected %r"
                                       % (k, row.get(k), (h.get("row") or {}).get(k))))
        if bool(h.get("crlf")) != crlf:
            out.append(Finding("ERROR", "round_trip", h.get("idx"), "crlf",
                               "crlf flag is %r but the rendered row %s end in \\r"
                               % (h.get("crlf"), "does" if crlf else "does not")))
    if len(render(heroes, "heroes")) != len(heroes):
        out.append(Finding("ERROR", "round_trip", None, "heroes",
                           "heroes block has %d rows, characters.json has %d heroes"
                           % (len(render(heroes, "heroes")), len(heroes))))

    # sig
    rendered_sig = {}
    for line in render(heroes, "sig"):
        m = sig_re.match(line.rstrip("\r"))
        if not m:
            out.append(Finding("ERROR", "round_trip", None, "sig",
                               "SIG row not in the expected format: %s" % line[:100]))
            continue
        try:
            rendered_sig[int(m.group(1))] = parse_list(m.group(2))
        except ValueError as e:
            out.append(Finding("ERROR", "round_trip", int(m.group(1)), "sig",
                               "SIG row does not parse: %s" % e))
    for h in heroes:
        if h.get("sig") is None:
            continue
        got = rendered_sig.get(h["idx"], "MISSING")
        if got == "MISSING":
            out.append(Finding("ERROR", "round_trip", h["idx"], "sig",
                               "sig list has no rendered row"))
        elif got != list(h["sig"]):
            out.append(Finding("ERROR", "round_trip", h["idx"], "sig",
                               "sig reads back as %r, expected %r" % (got, h["sig"])))
    for idx in rendered_sig:
        if idx not in by_idx:
            out.append(Finding("ERROR", "round_trip", idx, "sig",
                               "SIG row for hero %d, who is not in characters.json" % idx))

    # outfits
    rendered_out = {}
    for line in render(heroes, "outfits"):
        m = out_re.match(line.rstrip("\r"))
        if not m:
            out.append(Finding("ERROR", "round_trip", None, "outfits",
                               "OUTFITS row not in the expected format: %s" % line[:100]))
            continue
        try:
            rendered_out[int(m.group(1))] = ([str(x) for x in parse_list(m.group(2))], m.group(3))
        except ValueError as e:
            out.append(Finding("ERROR", "round_trip", int(m.group(1)), "outfits",
                               "OUTFITS row does not parse: %s" % e))
    for h in heroes:
        if h.get("outfits") is None:
            continue
        got = rendered_out.get(h["idx"])
        if got is None:
            out.append(Finding("ERROR", "round_trip", h["idx"], "outfits",
                               "outfits list has no rendered row"))
        else:
            if got[0] != list(h["outfits"]):
                out.append(Finding("ERROR", "round_trip", h["idx"], "outfits",
                                   "outfits read back as %r, expected %r" % (got[0], h["outfits"])))
            if got[1] != str(h["row"].get("name", "")).replace("\n", " "):
                out.append(Finding("ERROR", "round_trip", h["idx"], "outfits",
                                   "outfits comment is %r, expected hero name %r"
                                   % (got[1], h["row"].get("name"))))

    # bodies (note the core's own quirk: an empty body_score renders as
    # "owner pick", so re-import reads "owner pick" back - a WARN, not a
    # save bug, because the core itself does it on every load).
    rendered_body = {}
    for line in render(heroes, "bodies"):
        m = body_re.match(line.rstrip("\r"))
        if not m:
            out.append(Finding("ERROR", "round_trip", None, "body",
                               "BODIES row not in the expected format: %s" % line[:100]))
            continue
        rendered_body[int(m.group(1))] = (unescape(m.group(2)), m.group(3) or "")
    for h in heroes:
        if h.get("body") is None:
            continue
        got = rendered_body.get(h["idx"])
        if got is None:
            out.append(Finding("ERROR", "round_trip", h["idx"], "body",
                               "body has no rendered row"))
            continue
        if got[0] != h["body"]:
            out.append(Finding("ERROR", "round_trip", h["idx"], "body",
                               "body reads back as %r, expected %r" % (got[0], h["body"])))
        score_back = _parse_body_score_comment(got[1], h["row"].get("name"))
        want = h.get("body_score") or ""
        if score_back != want:
            if not want:
                out.append(Finding("WARN", "round_trip", h["idx"], "body_score",
                                   "empty body_score renders as 'owner pick' and reads back "
                                   "as 'owner pick' (core's own default, not a save bug)"))
            else:
                out.append(Finding("ERROR", "round_trip", h["idx"], "body_score",
                                   "body_score reads back as %r, expected %r" % (score_back, want)))

    # era picks (both tables): HERO_TAB lines keyed by UPPER NAME.
    for table, key in (("era_picks", "era_pick"), ("bo3_era_picks", "bo3_era_pick")):
        rendered_era = {}
        for line in render(heroes, table):
            m = era_re.match(line.rstrip("\r"))
            if not m:
                out.append(Finding("ERROR", "round_trip", None, key,
                                   "%s line not in the expected format: %s" % (table, line[:100])))
                continue
            rendered_era[unescape(m.group(1))] = m.group(2)
        seen = set()
        for h in heroes:
            e = h.get(key)
            if not e:
                continue
            name = str(h["row"].get("name", "")).upper()
            if name in seen:
                continue  # already flagged as dropped in field_accounting
            seen.add(name)
            want_const = ERA_CONST[int(e) - 1]
            got = rendered_era.get(name)
            if got is None:
                out.append(Finding("ERROR", "round_trip", h["idx"], key,
                                   "%s pick %d (%s) has no HERO_TAB line" % (key, e, want_const)))
            elif got != want_const:
                out.append(Finding("ERROR", "round_trip", h["idx"], key,
                                   "%s reads back as %s, expected %s" % (key, got, want_const)))
        names_with_pick = {str(h["row"].get("name", "")).upper() for h in heroes if h.get(key)}
        for name in rendered_era:
            if name not in names_with_pick:
                out.append(Finding("ERROR", "round_trip", None, key,
                                   "HERO_TAB line for %r, who has no %s pick" % (name, key)))

    if not [f for f in out if f.level == "ERROR"]:
        out.append(Finding("INFO", "round_trip", None, None,
                           "all rendered blocks parse back to the same heroes "
                           "(%d warnings, all core defaults)" % len([f for f in out if f.level == "WARN"])))
    return out


def check_lua_dir(lua_dir, heroes, bo3_sections=None):
    """Compare each rendered block with the marked block in the real Lua
    file. Without --lua-dir this whole check SKIPs (the Lua files live on
    Matthew's PC, not in the repo)."""
    out = []
    if not lua_dir:
        out.append(Finding("INFO", "lua_blocks", None, None,
                           "SKIP: no --lua-dir given (the Lua files live on Matthew's PC, "
                           "not in the repo); run with --lua-dir after a Character Maker save"))
        return out, True
    if not os.path.isdir(lua_dir):
        out.append(Finding("ERROR", "lua_blocks", None, None,
                           "--lua-dir %r is not a directory" % lua_dir))
        return out, False
    block_lines = _fn("block_lines")
    for table in TABLES:
        if table == "bo3_era_picks":
            path = bo3_sections
            if not path:
                out.append(Finding("INFO", "lua_blocks", None, "bo3_era_picks",
                                   "SKIP: BO3 sections file not supplied (--bo3-sections); "
                                   "it lives in the BO3 companion mod, not the BO7 Lua dir"))
                continue
        else:
            path = os.path.join(lua_dir, TABLE_FILE[table])
        if not os.path.isfile(path):
            # The core's save only writes files that exist (outputs()
            # skips a missing file), so a missing file means this table
            # would silently NOT be written by the save.
            out.append(Finding("ERROR", "lua_blocks", None, table,
                               "Lua file missing: %s - the save would silently skip "
                               "the %s table" % (path, table)))
            continue
        try:
            text = open(path, encoding="utf-8", newline="").read()
        except OSError as e:
            out.append(Finding("ERROR", "lua_blocks", None, table,
                               "cannot read %s: %s" % (path, e)))
            continue
        try:
            lines = block_lines(text, table)
        except ValueError as e:
            out.append(Finding("ERROR", "lua_blocks", None, table,
                               "%s: %s" % (os.path.basename(path), e)))
            continue
        if lines is None:
            out.append(Finding("ERROR", "lua_blocks", None, table,
                               "%s: no marked %s block and no opener anchor to put it in"
                               % (os.path.basename(path), table)))
            continue
        rendered = render(heroes, table)
        if lines != rendered:
            first = next((i for i, (a, b) in enumerate(zip(lines, rendered)) if a != b), None)
            detail = ""
            if first is not None:
                detail = " first difference at row %d: file %r vs rendered %r" % (
                    first, lines[first][:120], rendered[first][:120])
            elif len(lines) != len(rendered):
                detail = " same prefix, but file has %d lines vs rendered %d" % (len(lines), len(rendered))
            out.append(Finding("ERROR", "lua_blocks", None, table,
                               "%s block differs from the rendered block "
                               "(file %d lines, rendered %d lines).%s"
                               % (table, len(lines), len(rendered), detail)))
    if not [f for f in out if f.level == "ERROR"]:
        out.append(Finding("INFO", "lua_blocks", None, None,
                           "every marked block in the Lua files is line-for-line the rendered block"))
    return out, False  # the check ran (only the BO3 table may have skipped)


# ------------------------------------------------------------------ driver
CHECK_NAMES = ("idx_order", "blocks_sha", "field_accounting", "round_trip", "lua_blocks")


def run_check(json_path, lua_dir=None, bo3_sections=None):
    """-> (report dict, exit code). Raises ValueError on bad input."""
    if not os.path.isfile(json_path):
        raise ValueError("characters.json not found: %s" % json_path)
    try:
        with open(json_path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError("cannot read %s as JSON: %s" % (json_path, e))
    if not isinstance(doc, dict) or not isinstance(doc.get("heroes"), list):
        raise ValueError("%s is not a characters.json document (no 'heroes' list)" % json_path)
    heroes = doc["heroes"]
    if not heroes:
        raise ValueError("%s has an empty 'heroes' list" % json_path)
    for h in heroes:
        if not isinstance(h, dict) or not isinstance(h.get("row"), dict) or "idx" not in h:
            raise ValueError("hero entry is not an object with 'idx' and 'row': %r" % (h,)[:200])

    findings = []
    findings += check_idx_order(heroes)
    findings += check_blocks_sha(doc, heroes)
    findings += check_field_accounting(heroes)
    findings += check_round_trip(heroes)
    lua_findings, lua_skipped = check_lua_dir(lua_dir, heroes, bo3_sections)
    findings += lua_findings

    checks = {}
    for name in CHECK_NAMES:
        fs = [f for f in findings if f.table == name]
        if name == "lua_blocks" and lua_skipped:
            status = "SKIP"  # no --lua-dir: nothing to compare against
        elif any(f.level == "ERROR" for f in fs):
            status = "FAIL"
        else:
            status = "PASS"
        checks[name] = {"status": status,
                        "errors": len([f for f in fs if f.level == "ERROR"]),
                        "warnings": len([f for f in fs if f.level == "WARN"]),
                        "findings": [f.as_dict() for f in fs]}
    overall = "FAIL" if any(f.level == "ERROR" for f in findings) else "PASS"
    report = {"tool": "character_export_check", "version": VERSION, "engine": ENGINE,
              "characters_json": os.path.abspath(json_path),
              "lua_dir": os.path.abspath(lua_dir) if lua_dir else None,
              "heroes": len(heroes),
              "overall": overall,
              "checks": checks}
    return report, 0 if overall == "PASS" else 1


def format_text(report):
    lines = ["character_export_check v%s (engine: %s - %s)" % (
        report["version"], report["engine"],
        "real character_maker_core formatters" if report["engine"] == "core"
        else "faithful stdlib re-implementation of the core formatters"),
        "characters.json: %s (%d heroes)" % (report["characters_json"], report["heroes"])]
    if report["lua_dir"]:
        lines.append("lua dir: %s" % report["lua_dir"])
    lines.append("")
    for name in CHECK_NAMES:
        c = report["checks"][name]
        lines.append("%-18s %s  (%d errors, %d warnings)" % (name, c["status"], c["errors"], c["warnings"]))
        for f in c["findings"]:
            if f["level"] == "INFO" and c["status"] in ("PASS", "SKIP"):
                lines.append("    %s" % f["message"])
            elif f["level"] != "INFO":
                where = ""
                if f["idx"] is not None:
                    where = " hero %s" % f["idx"]
                if f["field"]:
                    where += " field '%s'" % f["field"]
                lines.append("    %s%s: %s" % (f["level"], where, f["message"]))
    lines.append("")
    lines.append("OVERALL: %s" % report["overall"])
    return "\n".join(lines) + "\n"


def main(argv):
    if len(argv) < 3 or argv[1] != "check":
        sys.stderr.write("usage: character_export_check.py check <characters.json> "
                         "[--lua-dir DIR] [--bo3-sections FILE] [--json]\n")
        return 2
    json_path, lua_dir, bo3_sections, as_json = argv[2], None, None, False
    i = 3
    while i < len(argv):
        a = argv[i]
        if a == "--lua-dir" and i + 1 < len(argv):
            lua_dir = argv[i + 1]; i += 2
        elif a == "--bo3-sections" and i + 1 < len(argv):
            bo3_sections = argv[i + 1]; i += 2
        elif a == "--json":
            as_json = True; i += 1
        else:
            sys.stderr.write("unknown argument: %s\n" % a)
            return 2
    try:
        report, code = run_check(json_path, lua_dir, bo3_sections)
    except ValueError as e:
        sys.stderr.write("bad input: %s\n" % e)
        return 2
    if as_json:
        print(json.dumps(report, indent=1, ensure_ascii=False))
    else:
        print(format_text(report), end="")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
