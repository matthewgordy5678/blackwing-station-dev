#!/usr/bin/env python3
"""bw_build_guard.py — fail-closed Gaming Mode guard for heavy build entry points.

Why this module exists separately from `bw_gaming_mode.py`
-----------------------------------------------------------
The first version of the guard imported `bw_gaming_mode` inside a `try/except ImportError: return`.
That is fail-OPEN: if the module failed to load for any reason, a heavy build would run straight
through an active Gaming Mode. That is exactly backwards.

This module is deliberately tiny and standard-library only, and it never imports `bw_gaming_mode`.
It reads the authoritative state file directly. Call sites import it with **no** try/except, so:

  * a missing/corrupt guard module  -> ImportError -> the build fails  (fail closed)
  * Gaming Mode active              -> RuntimeError -> the build fails (fail closed)
  * Gaming Mode off                 -> returns normally

State file: data/perf/gaming_mode.json (written only by bw_gaming_mode.py).
  absent           -> Gaming Mode is off (the default)
  {"active": true} -> refuse
  {"active": false}-> allow
  unreadable/corrupt -> refuse, with the remedy printed: this is a deliberate fail-closed choice,
  because a build running through an unknown Gaming Mode state is worse than a build that waits.

Override: none. Clearing a stuck state is `py tools\\bw_gaming_mode.py exit`, which rewrites the file.
"""
from __future__ import annotations

import json
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "data" / "perf" / "gaming_mode.json"
# A second marker at a stable ABSOLUTE path, outside the tools tree. The state file is located
# relative to this module, so relocating/copying tools/ (a Drive mirror, a packaged EXE) would make
# the state file "absent" — and absent means "Gaming Mode off". That is the one way a missing state
# could silently permit heavy builds. The marker closes it: either signal saying active is enough.
MARKERS = (Path(r"E:\Blackwing_Temp\gaming_mode.active"),)
REMEDY = "Gaming Mode may be active. End it with: py tools\\bw_gaming_mode.py exit"


class BuildBlockedByGamingMode(RuntimeError):
    """Raised when heavy work is attempted while Gaming Mode is active (or its state cannot be read)."""


def state() -> dict:
    """The raw state. Raises BuildBlockedByGamingMode if the file exists but cannot be understood.

    An absent state file is only "off" when no marker says otherwise.
    """
    for m in MARKERS:
        try:
            if m.is_file():
                return {"active": True, "source": str(m),
                        "reason": "active marker present (marker takes precedence over state file)"}
        except OSError as exc:
            raise BuildBlockedByGamingMode(
                "Gaming Mode marker at %s is unreadable (%s). Refusing heavy work rather than guessing. %s"
                % (m, exc, REMEDY)) from None
    if not STATE.is_file():
        return {"active": False, "reason": "no state file and no marker (Gaming Mode off)"}
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BuildBlockedByGamingMode(
            "Gaming Mode state at %s is unreadable (%s). Refusing heavy work rather than guessing. %s"
            % (STATE, exc, REMEDY)) from None
    if not isinstance(data, dict) or "active" not in data:
        raise BuildBlockedByGamingMode(
            "Gaming Mode state at %s has no 'active' flag. Refusing heavy work rather than guessing. %s"
            % (STATE, REMEDY))
    if not isinstance(data["active"], bool):    # null / 0 / [] / "" must not read as "off" (corrupt = refuse)
        raise BuildBlockedByGamingMode(
            "Gaming Mode state at %s has a non-boolean 'active' value (%r). Refusing heavy work rather than guessing. %s"
            % (STATE, data["active"], REMEDY))
    return data


def is_active() -> bool:
    """True when either canonical state or stable marker positively says Gaming Mode is on."""
    return bool(state().get("active"))


def assert_build_allowed(what: str = "build") -> None:
    """Raise BuildBlockedByGamingMode when heavy work must not start. Call WITHOUT try/except."""
    st = state()
    if st.get("active"):
        raise BuildBlockedByGamingMode(
            "Gaming Mode is active: %s refused until the BO7 session ends. %s" % (what, REMEDY))
