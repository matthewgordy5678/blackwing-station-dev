"""Bot Brain switch preserve (Blackwing Station, offline only).

The bug this fixes
------------------
``bot_brain_core.switch_on()`` used to write a FRESH ``values`` dict to
``kronos/blackwing_botbrain_cfg/settings.json`` every time it ran, with
defaults ``kind=""`` (zombie), ``player_risky="0"``, ``spawn="0"``,
``kinds=""`` -- and no ``prep`` key at all.  So the documented workflow
broke silently:

1. ``py -3 -I player_bots_switch.py exp realbots3`` sets an experiment
   (kind ``player_lobby``, spawn ``3``, test_bots 3).
2. Click "Test in BO7" in the Bot Brain Maker (``bot_brain_maker.pyw``
   ``toggle_test`` calls ``switch_on(looks, move, True, say, spawn=n)``
   with only the spawn number from the UI).
3. Step 2 wiped kind / prep / spawn back to zombie defaults.  The user
   got zombie computers instead of real lobby bots, with no message.

The fix: ``switch_on()`` now MERGES.  It reads the existing
settings.json first and only overwrites the keys the caller explicitly
passes; every other key (``prep``, ``kind``, ``player_risky``, ``spawn``,
``kinds``, and any future/unknown keys) is preserved.  Explicitly-passed
values still win.  A missing file still creates a valid one from the
old defaults; a corrupt file raises the named ``BotSwitchError`` instead
of a raw traceback, and the file is left untouched.

``switch_off()`` has the matching footgun: it deletes settings.json but
leaves ``players/progression.cfg`` ``test_bots`` untouched, so Kronos
still adds lobby bots after the brain is off (``release_check.py``
flags ``test_bots > 0`` as a release blocker).  ``switch_off()`` now
prints a named warning naming that file and the fix
(``py -3 -I player_bots_switch.py off``).  It deliberately does NOT
change ``test_bots`` itself -- warning only, so no behaviour is
silently changed.

This module is stdlib only and never touches BO7.  It does not make BO7
load new bot models -- bots use existing BO7 bodies/skins.  It only
stops one settings file from being clobbered.

Public API
----------
- ``BotSwitchError`` -- named error for an unreadable/corrupt settings file.
- ``DEFAULT_VALUES`` -- the old switch_on defaults, used when no file exists.
- ``read_existing_doc(path)`` -- (doc, values); missing file -> ({}, {}).
- ``merge_switch_on(path, **kwargs)`` -- merged full settings doc; kwargs
  use ``None`` = "not passed, preserve", any other value = explicit win.
  Keyword names match ``bot_brain_core.switch_on`` parameters
  (looks, move, debug, spawn, kinds, kind, risky, rig, rig_body,
  ee_help, zcap, zfill, zomb_team, allperks).  ``run`` is always "1".
- ``write_settings(path, doc)`` -- writes with the on-disk format kept
  identical (indent 4, trailing newline, atomic tmp + replace).
- ``test_bots_value(path)`` -- int, or None if the file / key is absent.
- ``test_bots_warning(progression_path, log=print)`` -- prints and returns
  the warning string when test_bots > 0, else None.
- ``apply_switch_on(cfg_path, progression_path=None, log=print, **kwargs)``
  and ``apply_switch_off(cfg_path, progression_path, log=print)`` --
  path-based versions of the patched core functions, used by the tests
  (no bw_backup / bw_paths dependency, so they run on a fake Kronos dir).
"""

import json
import os

# The old switch_on defaults, used only when no settings file exists yet.
# Keys are exactly the ones switch_on used to write, in the same order.
DEFAULT_VALUES = {
    "run": "1",
    "debug": "1",
    "looks": "0",
    "move": "0",
    "spawn": "0",
    "kinds": "",
    "kind": "",
    "player_risky": "0",
    "looks_rig": "",
    "rig_body": "host",
    "ee_help": "0",
    "zcap": "0",
    "zfill": "0",
    "zomb_team": "",
    "allperks": "0",
}

# Every value in settings.json is a string; these convert caller values
# the same way the old switch_on did (bool -> "1"/"0", int -> str).
_BOOL_KEYS = ("debug", "looks", "move", "risky", "ee_help", "zfill")
_INT_KEYS = ("spawn", "zcap", "zomb_team", "allperks")
_STR_KEYS = ("kinds", "kind", "rig", "rig_body")

# Parameter name -> values-dict key (they differ for a few).
_PARAM_TO_KEY = {
    "looks": "looks",
    "move": "move",
    "debug": "debug",
    "spawn": "spawn",
    "kinds": "kinds",
    "kind": "kind",
    "risky": "player_risky",
    "rig": "looks_rig",
    "rig_body": "rig_body",
    "ee_help": "ee_help",
    "zcap": "zcap",
    "zfill": "zfill",
    "zomb_team": "zomb_team",
    "allperks": "allperks",
}


class BotSwitchError(Exception):
    """Named error: the Bot Brain settings file exists but cannot be read.

    Raised instead of letting a raw json/Unicode traceback escape.
    The file is left untouched so the user can fix or restore it.
    """


def _normalise(param, value):
    """Convert one explicitly-passed switch_on argument to its stored string."""
    if param in _BOOL_KEYS:
        return "1" if value else "0"
    if param in _INT_KEYS:
        if param == "zomb_team" and value is None:
            return ""
        return str(int(value))
    return "" if value is None else str(value)


def explicit_values(**kwargs):
    """Explicitly-passed switch_on args -> {values key: stored string}.

    ``None`` means "not passed": the key is left out, so the merge
    preserves whatever is already in the file.  Unknown kwargs are a
    programming error, not something to silently store.
    """
    out = {}
    for param, value in kwargs.items():
        if value is None:
            continue
        if param not in _PARAM_TO_KEY:
            raise BotSwitchError("unknown switch_on parameter: %r" % (param,))
        out[_PARAM_TO_KEY[param]] = _normalise(param, value)
    return out


def read_existing_doc(path):
    """Read an existing settings.json -> (full doc dict, values dict).

    Missing file -> ({}, {}).  Corrupt JSON, a non-dict top level, or a
    non-dict ``values`` raises BotSwitchError (named, no traceback).
    Unknown top-level / values keys are kept as-is by the caller.
    """
    if not os.path.isfile(path):
        return {}, {}
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise BotSwitchError(
            "Bot Brain settings file is unreadable (corrupt JSON?): %s (%s: %s)"
            % (path, type(exc).__name__, exc))
    if not isinstance(doc, dict):
        raise BotSwitchError(
            "Bot Brain settings file is not a JSON object: %s" % path)
    values = doc.get("values", {})
    if not isinstance(values, dict):
        raise BotSwitchError(
            "Bot Brain settings file 'values' is not an object: %s" % path)
    return doc, values


def merge_switch_on(path, **kwargs):
    """Merge explicitly-passed values over the existing settings file.

    Returns the full doc to write (same shape as before: ``dvars``,
    ``values``, ``version``).  ``run`` is always "1" -- switching on
    means the brain runs.  Existing ``dvars`` / ``version`` / unknown
    keys are preserved; with no existing file the old defaults apply.
    Raises BotSwitchError on a corrupt existing file, without writing.
    """
    doc, existing = read_existing_doc(path)
    merged = dict(DEFAULT_VALUES)
    merged.update({k: str(v) for k, v in existing.items()})
    merged.update(explicit_values(**kwargs))
    merged["run"] = "1"
    out = dict(doc)  # preserve any unknown top-level keys, in order
    out["dvars"] = doc.get("dvars", {}) if isinstance(doc.get("dvars", {}), dict) else {}
    out["values"] = merged
    out["version"] = doc.get("version", 1)
    return out


def write_settings(path, doc):
    """Write a settings doc exactly like the old switch_on did.

    indent 4, trailing newline, atomic tmp + replace, parent dir made.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=4)
        fh.write("\n")
    os.replace(tmp, path)


def test_bots_value(path):
    """Current test_bots from players/progression.cfg -> int or None.

    None = file missing, unreadable, or the key is not set (i.e. 0 in
    effect).  A malformed value is treated as absent, not a crash.
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                f = ln.split()
                if len(f) == 2 and f[0] == "test_bots":
                    try:
                        return int(f[1])
                    except ValueError:
                        return None
    except OSError:
        return None
    return None


def test_bots_warning(progression_path, log=print):
    """Warn if test_bots is still > 0. Returns the warning, or None.

    Warning only -- this never changes progression.cfg.  The fix named
    is ``py -3 -I player_bots_switch.py off``.
    """
    n = test_bots_value(progression_path)
    if n is not None and n > 0:
        msg = ("WARNING: Bot Brain switch is OFF but %s still has test_bots = %d, "
               "so Kronos still adds lobby bots (release_check.py flags this as a "
               "release blocker). Fix: py -3 -I player_bots_switch.py off"
               % (progression_path, n))
        log(msg)
        return msg
    return None


def apply_switch_on(cfg_path, log=print, **kwargs):
    """Path-based switch_on (merge version), for tests / standalone use.

    Returns True on success, False (after logging a named error) when
    the existing file is corrupt -- the file is left untouched then.
    """
    try:
        doc = merge_switch_on(cfg_path, **kwargs)
    except BotSwitchError as exc:
        log("ERROR BotSwitchError: %s (settings file left unchanged)" % exc)
        return False
    write_settings(cfg_path, doc)
    v = doc["values"]
    log("switch ON (merged, kept kind=%s prep=%s spawn=%s): brain%s%s%s -> %s"
        % (v.get("kind") or "zombie", v.get("prep") or "none", v.get("spawn"),
           " + hero looks" if v.get("looks") == "1" else "",
           " + move probe" if v.get("move") == "1" else "",
           (" + spawn %s computers" % v.get("spawn"))
           if v.get("spawn") not in (None, "", "0") else "", cfg_path))
    return True


def apply_switch_off(cfg_path, progression_path=None, log=print):
    """Path-based switch_off: delete the settings file, warn on test_bots."""
    if os.path.isfile(cfg_path):
        os.remove(cfg_path)
    try:
        os.rmdir(os.path.dirname(cfg_path))
    except OSError:
        pass
    log("switch OFF (no %s)" % cfg_path)
    if progression_path:
        test_bots_warning(progression_path, log=log)
    return True
