"""Crash-code lookup for Log Doctor (12-01 lessons). Standalone, stdlib only.

log_doctor.pyw's crash branch calls crash_diagnosis(code, rules) and uses the returned
cause / fix / lesson when the crashed exception code is in rules["crash_codes"]
(the table merged from rules_additions.json). Unknown codes return None and the caller
keeps its existing generic text. No file or game access.
"""
import re


def crash_diagnosis(code, rules):
    """-> {"cause", "fix", "kind", "lesson", "severity"} or None. `code` like "C0000374"."""
    if not code:
        return None
    table = (rules or {}).get("crash_codes") or {}
    entry = table.get(str(code).upper())
    if not entry:
        return None
    return {"cause": entry.get("cause", ""),
            "fix": entry.get("fix", ""),
            "kind": entry.get("kind", "Crash"),
            "lesson": entry.get("lesson", ""),
            "severity": int(entry.get("severity", 100))}


def code_of(crash_line):
    """First 'CRASH code <hex>' in a crash.txt line -> 'C0000374' or None."""
    m = re.search(r"CRASH code (\w+)", crash_line or "")
    return m.group(1).upper() if m else None
