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
    if not entry:  # ALLEN-SALVAGE-141: "0x1338" / "00001338" / "1338" are the same code
        want = norm_code(code)
        entry = next((v for k, v in table.items() if not k.startswith("_") and norm_code(k) == want), None)
    if not entry:
        return None
    return {"cause": entry.get("cause", ""),
            "fix": entry.get("fix", ""),
            "kind": entry.get("kind", "Crash"),
            "lesson": entry.get("lesson", ""),
            "severity": int(entry.get("severity", 100))}


def norm_code(code):
    """'0x1338' / '00001338' / '1338' -> '1338'; 'c0000374' -> 'C0000374'"""
    s = str(code or "").strip().upper()
    if s.startswith("0X"):
        s = s[2:]
    return s.lstrip("0") or "0"


def code_of(crash_line):
    """First 'CRASH code <hex>' in a crash.txt line -> 'C0000374' or None."""
    m = re.search(r"CRASH code (\w+)", crash_line or "")
    return m.group(1).upper() if m else None
