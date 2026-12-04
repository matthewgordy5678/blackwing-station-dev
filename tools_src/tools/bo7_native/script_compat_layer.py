"""BO3 -> BO7 Gameplay Script Compatibility Layer (connected to the BO7 Native Pipeline).

Translates common BO3 (T7) GSC gameplay constructs into BO7 Kronos-compatible GSC while checking
for Kronos-specific constraints (zero literal 0 / GetZero safety, #namespace removal, IS_TRUE
expansion, flag::wait translation) and flagging any T7-only APIs that require manual adaptation.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re


_T7_REPLACEMENTS = [
    (re.compile(r"^\s*#namespace\s+\w+;\s*$", re.MULTILINE), "// [bo7_compat] removed T7 #namespace"),
    (re.compile(r"^\s*function\s+([a-zA-Z_]\w*\s*\()", re.MULTILINE), r"\1"),
    (re.compile(r"\bIS_TRUE\s*\(([^()]+)\)"), r"(isdefined(\1) && \1)"),
    (re.compile(r"\bflag::wait_till\s*\("), "level waittill("),
    (re.compile(r"\blevel\.weaponNone\b"), "undefined"),
]

_UNSUPPORTED_T7_APIS = (
    "zm_usermap::main",
    "zm_weapons::include_zombie_weapon",
    "zm_perks::register_perk_basic_info",
    "REGISTER_SYSTEM_EX",
)


def translate_bo3_gsc_to_bo7(source_text: str) -> dict:
    out = source_text
    applied = []
    for pat, repl in _T7_REPLACEMENTS:
        new_out, n = pat.subn(repl, out)
        if n:
            applied.append({"pattern": pat.pattern, "replacements": n})
            out = new_out

    warnings = []
    for api in _UNSUPPORTED_T7_APIS:
        if api in out:
            warnings.append(f"T7-only API '{api}' detected; requires BO7 Kronos equivalent or manual rewrite.")

    # Check for standalone literal 0 (Kronos GetZero hazard)
    zero_hits = len(re.findall(r"(?<![A-Za-z0-9_.\"])0(?![A-Za-z0-9_.\"])", out))
    if zero_hits:
        warnings.append(f"Found {zero_hits} standalone literal 0 token(s); replace with int(\"0\") before acts.exe compile.")

    return {
        "schema": "bo7_script_compat_report/1",
        "translated_gsc": out,
        "rules_applied": applied,
        "warnings": warnings,
        "kronos_getzero_clean": zero_hits == 0,
        "verified_in_game": False,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="BO3 (T7) -> BO7 Kronos Gameplay Script Compatibility Layer")
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    txt = Path(args.src).read_text(encoding="utf-8", errors="ignore")
    rep = translate_bo3_gsc_to_bo7(txt)
    if args.out:
        Path(args.out).write_text(rep["translated_gsc"], encoding="utf-8")
    print(json.dumps({k: v for k, v in rep.items() if k != "translated_gsc"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
