"""Blackwing Bot Brain validation (offline, stdlib only).

Hardened checks for data/bots/brain.json plus named-error wrappers for the
files the Bot Brain touches. Companion to tools/bot_brain_core.py -- it does
NOT import bot_brain_core (so it runs anywhere, including this test box), and
bot_brain_core.py does NOT need it: the same checks are also supplied as a
patch that adds them into core.problems() (see patches/bot_brain_core.patch).

What was wrong (all verified live against the public dev repo, main):
  * core.load() on a corrupt brain.json raised a raw json.JSONDecodeError
    traceback; normalize() on {"profiles": "nope"} raised a raw
    AttributeError, and it assumed d["assign"] / d["chat"] are dicts.
  * core.problems() returned ZERO problems on plainly wrong data: an era
    key "NOT_AN_ERA", a role list of length 1, a profile mix of -3
    (store_values silently clamps it), a duplicate perk in one profile's
    perk order, a personality_order entry "not_a_personality", a wall gun
    with from=0 and cost=-5. When characters.json was unreadable,
    heroes() returned [] and problems() silently skipped ALL hero checks.
  * write_vo_table() opened the brain GSC unguarded (raw FileNotFoundError
    when the GSC is missing); set_move_file() shutil.copyfile raised a raw
    FileNotFoundError when the experimental move source was absent.
  * The Maker's save() wrote brain.json with NO validation at all.
  * Registry JSONs bot_brain_maker.json, map_pick.json, map_test_tools.json
    are invalid JSON (single-backslash Windows paths) -- fixed copies in
    registry/ + diffs in patches/.

Era keys -- VERIFIED, not guessed: the Maker's bulk_era dialog writes
numeric keys str(0..8) (bot_brain_maker.pyw bulk_era), store_values() passes
the key through verbatim as "as_era_<key>", and the GSC looks the value up
as bwbb_i("as_era_" + <hero era NUMBER from hero_era>, fallback) -- see
mods/blackwing_menu/gsc_src/zm_blackwing_botbrain.gsc, bwbb_pick_profile().
So an era key must be the number "0".."8" (0=CALL OF DUTY ... 8=LEGO). A
name key such as "CALL OF DUTY" would be written as as_era_CALL OF DUTY,
which the GSC never reads -- silently ignored, falling back to the "all"
profile. That is why era names are an ERROR here, not an accepted alias.

Rules: offline only, no BO7 launch, no anti-tamper bypass, no injection,
never publish game assets. None of this makes BO7 load new bot models --
bots use existing BO7 bodies/skins; this only validates the data that
drives them.

CLI:
  py -3 bot_brain_validate.py check <brain.json> [--heroes <characters.json>]
  py -3 bot_brain_validate.py registry <file.json> [...]
"""

import json
import os
import shutil
import sys

# Kept in sync with bot_brain_core.py (copied, not imported, on purpose).
ERA_NAMES = ["CALL OF DUTY", "THE OLD REPUBLIC", "THE CLONE WARS", "REIGN OF THE EMPIRE",
             "AGE OF REBELLION", "THE NEW REPUBLIC", "RISE OF THE FIRST ORDER", "HOLIDAY", "LEGO"]
ERA_KEYS = {str(i) for i in range(len(ERA_NAMES))}  # "0".."8" -- the only keys the GSC reads
PERSONALITIES = ["deal", "chatty", "hothead", "careful", "quiet"]
EVENTS = ["joined", "round_start", "player_down", "player_revived", "perk_bought", "computer_down",
          "powerup", "pap", "door", "retreat"]


class BotBrainError(Exception):
    """Named bot-brain error: bad brain.json, or a missing GSC / move source.

    Raised (or reported) instead of a raw traceback (JSONDecodeError,
    AttributeError, FileNotFoundError) so the CLI / Maker can show the file
    and what to do about it.
    """


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


# ===================================================================================================== structure
def validate_structure(d):
    """[error text, ...] for grossly wrong shapes. [] means structurally OK.

    This is the gate normalize() / problems() never had: wrong types here
    used to raise raw AttributeError / TypeError. Valid-but-incomplete data
    (missing keys that normalize() fills with defaults) is NOT an error.
    """
    errs = []
    if not isinstance(d, dict):
        return ["brain.json: top level must be an object {...}, got %s" % type(d).__name__]
    for key, want in (("profiles", list), ("globals", dict), ("assign", dict), ("chat", dict),
                      ("perks", list), ("walls", list)):
        if key in d and not isinstance(d[key], want):
            errs.append("brain.json: '%s' must be %s, got %s"
                        % (key, want.__name__, type(d[key]).__name__))
    if isinstance(d.get("profiles"), list):
        for i, p in enumerate(d["profiles"]):
            if not isinstance(p, dict):
                errs.append("brain.json: profiles[%d] must be an object {...}, got %s"
                            % (i, type(p).__name__))
    if isinstance(d.get("assign"), dict):
        for key in ("era", "slots", "heroes"):
            if key in d["assign"] and not isinstance(d["assign"][key], dict):
                errs.append("brain.json: assign.%s must be an object {...}, got %s"
                            % (key, type(d["assign"][key]).__name__))
        if "role" in d["assign"] and not isinstance(d["assign"]["role"], list):
            errs.append("brain.json: assign.role must be a list of 4 profile names, got %s"
                        % type(d["assign"]["role"]).__name__)
    if isinstance(d.get("chat"), dict):
        for ev, lines in d["chat"].items():
            if not isinstance(lines, list):
                errs.append("brain.json: chat.%s must be a list of lines, got %s"
                            % (ev, type(lines).__name__))
    if isinstance(d.get("walls"), list):
        for i, w in enumerate(d["walls"]):
            if not isinstance(w, dict):
                errs.append("brain.json: walls[%d] must be an object {...}, got %s"
                            % (i, type(w).__name__))
    if isinstance(d.get("perks"), list):
        for i, x in enumerate(d["perks"]):
            if not isinstance(x, dict):
                errs.append("brain.json: perks[%d] must be an object {...}, got %s"
                            % (i, type(x).__name__))
    return errs


def load_checked(path):
    """Read + structurally validate a brain.json. Returns the dict.

    Raises BotBrainError (never a raw traceback) for: missing file,
    unreadable file, invalid JSON (with line/col), top level not a dict,
    and every wrong-type case in validate_structure().
    Missing keys are fine -- core.normalize() fills the defaults in.
    """
    if not os.path.isfile(path):
        raise BotBrainError("brain.json not found: %s -- run: py -3 bot_brain_core.py defaults "
                            "to (re)make it from the built-in defaults" % path)
    try:
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
    except OSError as e:
        raise BotBrainError("brain.json cannot be read: %s (%s)" % (path, e))
    try:
        d = json.loads(text)
    except json.JSONDecodeError as e:
        raise BotBrainError("brain.json is not valid JSON: %s (line %d, column %d) -- fix that "
                            "spot, or delete the file and run: py -3 bot_brain_core.py defaults"
                            % (e.msg, e.lineno, e.colno))
    except UnicodeDecodeError as e:
        raise BotBrainError("brain.json is not valid UTF-8: %s -- re-save it as UTF-8" % e)
    errs = validate_structure(d)
    if errs:
        raise BotBrainError("brain.json has the wrong shape: " + "; ".join(errs))
    return d


def load_heroes(characters_json_path):
    """(set of hero idx, unreadable bool) from data/characters/characters.json.

    unreadable=True is exactly the case core.heroes() used to hide by
    returning [] -- the caller must warn instead of skipping hero checks.
    """
    try:
        with open(characters_json_path, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return set(), True
    out = set()
    for h in d.get("heroes", []) if isinstance(d, dict) else []:
        if not isinstance(h, dict):
            continue
        row = h.get("row") or {}
        i = h.get("idx", row.get("idx") if isinstance(row, dict) else None)
        if isinstance(i, int) and i >= 1:
            out.add(i)
    return out, False


# ===================================================================================================== extra checks
def extra_problems(d, heroes_available=None, heroes_unreadable=False):
    """[(level, text)] -- the checks core.problems() used to miss.

    d: a brain dict (ideally after load_checked / normalize, so the gross
    type errors are already caught -- this function still guards every
    access so a wrong type yields an error, never a traceback).
    heroes_available: set/list of hero idx from characters.json, or None to
    skip hero-id checks. heroes_unreadable: True when characters.json
    could not be read at all -- then, if any heroes ARE assigned, warn
    that the assignments were not checked instead of silently passing.
    """
    out = []
    # grossly wrong shapes are errors, never silence and never a traceback
    # (load_checked() reports these first in normal use; extra_problems()
    # must still not silently pass when called directly, e.g. by the Maker)
    for key, want in (("globals", dict), ("assign", dict), ("chat", dict),
                      ("perks", list), ("walls", list)):
        if key in d and not isinstance(d[key], want):
            out.append(("error", "brain.json: '%s' must be %s, got %s"
                                 % (key, want.__name__, type(d[key]).__name__)))
    profiles = d.get("profiles") if isinstance(d, dict) else None
    if not isinstance(profiles, list):
        out.append(("error", "profiles must be a list of profile objects"))
        return out
    names = [p.get("name") for p in profiles if isinstance(p, dict)]

    # --- per-profile: mix range + duplicate perk in one profile's order ---
    perk_ids = set()
    if isinstance(d.get("perks"), list):
        perk_ids = {x.get("id") for x in d["perks"] if isinstance(x, dict)}
    for p in profiles:
        if not isinstance(p, dict):
            continue
        n = p.get("name", "?")
        mix = p.get("mix")
        if not _is_int(mix) or not 0 <= mix <= 99:
            out.append(("error", "%s: mix = %r (allowed 0..99; random mode weights by it, "
                                 "and the store silently clamps negatives to 0)" % (n, mix)))
        perks = p.get("perks", [])
        if isinstance(perks, list):
            seen = set()
            for pid in perks:
                if pid in seen:
                    out.append(("error", "%s: perk order lists '%s' twice" % (n, pid)))
                seen.add(pid)
            # (unknown perk ids are already an error in core.problems(); not repeated here)

    # --- personality_order: entries must be real personalities ---
    po = d.get("personality_order")
    if po is None:
        pass  # missing = core.normalize() fills the default; not an error
    elif not isinstance(po, list):
        out.append(("error", "personality_order must be a list of personalities, got %s"
                             % type(po).__name__))
    else:
        for pers in po:
            if pers not in PERSONALITIES:
                out.append(("error", "personality_order names unknown personality '%s' "
                                     "(one of %s)" % (pers, ", ".join(PERSONALITIES))))

    # --- assign: era keys numeric, role exactly 4 ---
    a = d.get("assign")
    if isinstance(a, dict):
        for _k in ("era", "slots", "heroes"):
            if _k in a and not isinstance(a[_k], dict):
                out.append(("error", "brain.json: assign.%s must be an object {...}, got %s"
                                     % (_k, type(a[_k]).__name__)))
        era = a.get("era")
        if isinstance(era, dict):
            for k in era:
                if str(k) not in ERA_KEYS:
                    out.append(("error", "assign era key '%s': use the era number 0..%d "
                                         "(%s) -- the GSC looks up as_era_<number>, so a name "
                                         "key is silently ignored" %
                                         (k, len(ERA_NAMES) - 1,
                                          ", ".join("%d=%s" % (i, n) for i, n in enumerate(ERA_NAMES)))))
        role = a.get("role")
        if role is not None:
            if not isinstance(role, list) or len(role) != 4:
                out.append(("error", "assign role must be a list of exactly 4 profiles "
                                     "(one per squad position), got %r" % (role,)))
        # --- hero assignments: unknown hero, or roster unreadable ---
        heroes = a.get("heroes")
        if isinstance(heroes, dict) and heroes:
            if heroes_unreadable:
                out.append(("warn", "characters.json unreadable: hero assignments not checked"))
            elif heroes_available is not None:
                have = set(heroes_available)
                for k, v in heroes.items():
                    if not _is_int(v) or v not in have:
                        out.append(("error", "computer %s: hero %r is not in characters.json"
                                             % (k, v)))

    # --- walls: cost / dmg >= 0, from in 1..100 ---
    if isinstance(d.get("walls"), list):
        for w in d["walls"]:
            if not isinstance(w, dict):
                continue
            n = w.get("name", "?")
            for k in ("cost", "dmg"):
                if _is_int(w.get(k)) and w[k] < 0:
                    out.append(("error", "wall gun %s: %s = %s (must be >= 0)" % (n, k, w[k])))
            if _is_int(w.get("from")) and not 1 <= w["from"] <= 100:
                out.append(("error", "wall gun %s: from = %s (must be 1..100)" % (n, w["from"])))
    return out


def check_file(path, heroes_available=None, heroes_unreadable=False):
    """(ok, [(level, text)]) for a brain.json path. Never raises for bad data.

    ok is False when there is any error-level problem. A load failure
    (missing / invalid JSON / wrong shape) is one error naming the file.
    """
    try:
        d = load_checked(path)
    except BotBrainError as e:
        return False, [("error", str(e))]
    probs = extra_problems(d, heroes_available, heroes_unreadable)
    ok = not any(lv == "error" for lv, _t in probs)
    return ok, probs


# ===================================================================================================== named file wrappers
def check_gsc_present(path, what="brain GSC"):
    """Raise BotBrainError (never FileNotFoundError) when a needed file is absent."""
    if not os.path.isfile(path):
        raise BotBrainError("%s not found: %s -- re-fetch the mod (or run: py -3 gsc_bundle.py "
                            "install) so the file exists before writing to it" % (what, path))
    return path


def write_vo_table_checked(brain_gsc_path, vo_table, log=print, backup=None):
    """Standalone equivalent of core.write_vo_table() with named errors.

    vo_table: {hero idx: full 64-bit alias hash} (core.vo_table()).
    backup: optional fn([path], tag, tool=...) called before overwriting.
    Returns True when the file changed, False when nothing to do.
    Raises BotBrainError when the GSC is missing / unreadable, never a raw
    FileNotFoundError.
    """
    check_gsc_present(brain_gsc_path, "brain GSC")
    try:
        with open(brain_gsc_path, encoding="utf-8") as fh:
            t = fh.read()
    except OSError as e:
        raise BotBrainError("brain GSC cannot be read: %s (%s)" % (brain_gsc_path, e))
    a, b = t.find("// BEGIN BWBB VO TABLE"), t.find("// END BWBB VO TABLE")
    if a < 0 or b < 0:
        log("warn  no generated VO block in the brain GSC")
        return False
    body = ["// BEGIN BWBB VO TABLE", "bwbb_vo_table()", "{", "    level.bwbb_vo = [];"]
    for idx in sorted(vo_table):
        body.append('    level.bwbb_vo[%d] = #"hash_%s";' % (idx, vo_table[idx]))
    body.append("}")
    new = t[:a] + "\n".join(body) + "\n" + t[b:]
    if new == t:
        return False
    if backup is not None:
        backup([brain_gsc_path], "botbrain_vo", tool="bot_brain_maker")
    with open(brain_gsc_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)
    log("OK    hero voice table: %d heroes have a spawn line (Voice Maker packs installed)"
        % len(vo_table))
    return True


def set_move_file_checked(move_src, move_gsc, on, log=print):
    """Standalone equivalent of core.set_move_file() with a named error.

    Copies the experimental move probe into gsc_src when on=True and it is
    not there yet. Raises BotBrainError naming the missing source file
    instead of a raw FileNotFoundError; on=False is always a no-op.
    """
    if on and not os.path.isfile(move_gsc):
        if not os.path.isfile(move_src):
            raise BotBrainError("move probe source not found: %s -- the experimental move GSC "
                                "is absent; turn the move probe off, or re-fetch "
                                "data\\bots\\experimental\\%s" % (move_src, os.path.basename(move_src)))
        shutil.copyfile(move_src, move_gsc)
        log("move probe copied into gsc_src (run gsc_bundle.py install): " + move_gsc)
    return None


# ===================================================================================================== CLI
def main(argv):
    if not argv or argv[0] not in ("check", "registry"):
        print(__doc__)
        return 2
    if argv[0] == "registry":
        ok = True
        for path in argv[1:]:
            try:
                with open(path, encoding="utf-8-sig") as fh:
                    json.load(fh)
                print("OK    %s: valid JSON" % path)
            except FileNotFoundError:
                print("ERROR %s: file not found" % path)
                ok = False
            except json.JSONDecodeError as e:
                print("ERROR %s: invalid JSON: %s (line %d, column %d)"
                      % (path, e.msg, e.lineno, e.colno))
                ok = False
        return 0 if ok else 1
    # check <brain.json> [--heroes <characters.json>]
    path = argv[1] if len(argv) > 1 else "data/bots/brain.json"
    heroes_available, heroes_unreadable = None, False
    if "--heroes" in argv:
        i = argv.index("--heroes")
        if i + 1 < len(argv):
            heroes_available, heroes_unreadable = load_heroes(argv[i + 1])
    ok, probs = check_file(path, heroes_available, heroes_unreadable)
    if not probs:
        print("OK    %s: no problems" % path)
    for lv, t in probs:
        print(("ERROR " if lv == "error" else "warn  ") + t)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
