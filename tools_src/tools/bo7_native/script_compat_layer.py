"""BO3 -> BO7 GSC syntax draft with evidence-gated API mapping.

This module can rewrite a small set of known syntax forms and can rename a call only when the
shared translation catalog contains a target symbol, an evidence reference, and a regression
fixture. It does not infer semantic equivalence from matching names. All other external calls are
reported with original source locations for review. A generated draft is not proof of BO7 runtime
behavior.
"""
from __future__ import annotations

import argparse
from functools import lru_cache
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CATALOG = ROOT / "data" / "gsc_translation_catalog.json"
DEFAULT_API_DB = ROOT / "data" / "gsc_port" / "bo7_api.json"
_CALL = re.compile(r"(?<![A-Za-z0-9_])(?P<symbol>(?:[A-Za-z_]\w*::)*[A-Za-z_]\w*)\s*\(")
_IDENTIFIER = re.compile(r"^(?:[A-Za-z_]\w*::)*[A-Za-z_]\w*$")
_CONTROL = {"if", "while", "for", "foreach", "switch", "function", "case", "else", "do", "thread",
            "childthread", "return", "sizeof", "waittillframeend"}
_SOURCE_MACROS = {"is_true"}
_GAMEPLAY_CATEGORY_ORDER = ("trap", "special_round", "boss", "song", "easter_egg_step")
_GAMEPLAY_CATEGORY_PATTERNS = {
    "trap": re.compile(r"(?:^|_)trap(?:_|$)"),
    "special_round": re.compile(r"(?:^|_)special_?round(?:_|$)"),
    "boss": re.compile(r"(?:^|_)boss(?:_|$)"),
    "song": re.compile(r"(?:^|_)(?:song|music)(?:_|$)"),
}
_EE_MARKER = re.compile(r"(?:^|_)(?:easter_?egg|ee)(?:_|$)")
_EE_STEP_MARKER = re.compile(r"(?:^|_)(?:step|stage)(?:_|$)")


def classify_gameplay_call(symbol: str) -> list[str]:
    """Conservatively classify an API call from its symbol spelling only.

    These labels help organize reports and evidence-backed catalog entries; they
    do not establish behavior or imply a BO7 equivalent.
    """
    normalized = re.sub(r"[^a-z0-9]+", "_", str(symbol).casefold()).strip("_")
    found = {category for category, pattern in _GAMEPLAY_CATEGORY_PATTERNS.items()
             if pattern.search(normalized)}
    if _EE_MARKER.search(normalized) and _EE_STEP_MARKER.search(normalized):
        found.add("easter_egg_step")
    return [category for category in _GAMEPLAY_CATEGORY_ORDER if category in found]


_T7_REPLACEMENTS = [
    (re.compile(r"^\s*#namespace\s+\w+;\s*$", re.MULTILINE), "// [bo7_compat] removed T7 #namespace"),
    (re.compile(r"^\s*function\s+([a-zA-Z_]\w*\s*\()", re.MULTILINE), r"\1"),
    (re.compile(r"\bIS_TRUE\s*\(([^()]+)\)"), r"(isdefined(\1) && \1)"),
    (re.compile(r"\blevel\.weaponNone\b"), "undefined"),
]

_UNSUPPORTED_T7_APIS = (
    "zm_usermap::main",
    "zm_weapons::include_zombie_weapon",
    "zm_perks::register_perk_basic_info",
    "REGISTER_SYSTEM_EX",
)


def translate_bo3_gsc_to_bo7(source_text: str, catalog_path=None, api_db_path=None) -> dict:
    return _translate(source_text, catalog_path=catalog_path, api_db_path=api_db_path)


def _mask_comments_and_strings(source_text: str) -> str:
    """Blank comments and literals without changing offsets or line numbers."""
    chars = list(source_text)
    i = 0
    state = "code"
    quote = ""
    while i < len(source_text):
        ch = source_text[i]
        nxt = source_text[i + 1] if i + 1 < len(source_text) else ""
        if state == "line_comment":
            if ch == "\n":
                state = "code"
            else:
                chars[i] = " "
        elif state == "block_comment":
            if ch == "*" and nxt == "/":
                chars[i] = chars[i + 1] = " "
                i += 1
                state = "code"
            elif ch != "\n":
                chars[i] = " "
        elif state == "string":
            if ch == "\\":
                if ch != "\n":
                    chars[i] = " "
                if i + 1 < len(source_text):
                    if source_text[i + 1] != "\n":
                        chars[i + 1] = " "
                    i += 1
            elif ch == quote:
                chars[i] = " "
                state = "code"
            elif ch != "\n":
                chars[i] = " "
        elif ch == "/" and nxt == "/":
            chars[i] = chars[i + 1] = " "
            i += 1
            state = "line_comment"
        elif ch == "/" and nxt == "*":
            chars[i] = chars[i + 1] = " "
            i += 1
            state = "block_comment"
        elif ch in ('"', "'"):
            chars[i] = " "
            quote = ch
            state = "string"
        i += 1
    return "".join(chars)


def _load_catalog(catalog_path=None):
    path = Path(catalog_path) if catalog_path else DEFAULT_CATALOG
    if not path.is_file():
        return {}, f"Translation catalog not found: {path}"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return {}, f"Translation catalog could not be read: {exc}"
    mappings = data.get("mappings", {}) if isinstance(data, dict) else None
    if not isinstance(mappings, dict):
        return {}, "Translation catalog has no valid mappings object."
    return mappings, None


def _catalog_entry(mappings, symbol):
    row = mappings.get(symbol)
    if row is None:
        row = next((value for key, value in mappings.items() if str(key).lower() == symbol.lower()), None)
    if not isinstance(row, dict):
        if symbol.lower() in _SOURCE_MACROS:
            return None, "source_macro_expansion"
        return None, "no_verified_equivalent"
    target = str(row.get("target_symbol", "")).strip()
    evidence = str(row.get("evidence_ref") or row.get("evidence") or "").strip()
    fixture = str(row.get("regression_fixture", "")).strip()
    if not (_IDENTIFIER.fullmatch(target) and evidence and fixture):
        return row, "catalog_entry_incomplete"
    return row, "verified_catalog_mapping"


def _load_stock_api_names(api_db_path=None):
    """Index names observed in the local BO7 script-call database, without treating them as equivalents."""
    path = Path(api_db_path) if api_db_path else DEFAULT_API_DB
    try:
        stat = path.stat()
    except OSError:
        return {}, f"Stock BO7 API call index not found: {path}"
    return _load_stock_api_names_cached(str(path.resolve()), stat.st_mtime_ns, stat.st_size)


@lru_cache(maxsize=8)
def _load_stock_api_names_cached(path_text, _mtime_ns, _size):
    path = Path(path_text)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return {}, f"Stock BO7 API call index could not be read: {exc}"
    if not isinstance(data, dict):
        return {}, "Stock BO7 API call index has an invalid root."
    names, spaces = data.get("names", {}), data.get("spaces", {})
    functions, builtins = data.get("functions", {}), data.get("builtins", {})
    if not all(isinstance(value, dict) for value in (names, spaces, functions, builtins)):
        return {}, "Stock BO7 API call index is missing a required object."
    observed = {}

    def add(symbol, zones=(), kind="stock_call"):
        entry = observed.setdefault(symbol.lower(), {"zones": set(), "kinds": set()})
        entry["zones"].update(str(zone) for zone in zones if zone)
        entry["kinds"].add(kind)

    for namespace_hash, rows in functions.items():
        if not isinstance(rows, dict):
            continue
        namespace = str(spaces.get(namespace_hash, namespace_hash)).lower()
        for function_hash, details in rows.items():
            function_name = names.get(function_hash)
            if not isinstance(function_name, str) or not function_name:
                continue
            zones = details.get("z", ()) if isinstance(details, dict) else ()
            add(f"{namespace}::{function_name}", zones)
            add(function_name, zones)
    for function_hash in builtins:
        function_name = names.get(function_hash)
        if isinstance(function_name, str) and function_name:
            add(function_name, kind="stock_builtin")
    normalized = {
        key: {"zones": sorted(value["zones"]), "kinds": sorted(value["kinds"])}
        for key, value in observed.items()
    }
    return normalized, None


def analyze_external_calls(source_text: str, catalog_path=None, api_db_path=None) -> dict:
    """Return call-site evidence without assuming that a matching name has matching behavior."""
    mappings, catalog_error = _load_catalog(catalog_path)
    stock_names, stock_api_error = _load_stock_api_names(api_db_path)
    masked = _mask_comments_and_strings(source_text)
    namespace_match = re.search(r"^\s*#namespace\s+([A-Za-z_]\w*)\s*;", masked, re.MULTILINE)
    local_namespace = namespace_match.group(1).lower() if namespace_match else ""
    definitions = set()
    declaration = re.compile(
        r"\bfunction\s+(?:(?:private|autoexec)\s+)*([A-Za-z_]\w*)\s*\(", re.IGNORECASE
    )
    for match in declaration.finditer(masked):
        definitions.add(match.group(1).lower())

    findings = []
    for match in _CALL.finditer(masked):
        symbol = match.group("symbol")
        name = symbol.rsplit("::", 1)[-1].lower()
        if name in _CONTROL:
            continue
        prefix = masked[max(0, match.start() - 40):match.start()]
        if re.search(r"\bfunction\s+(?:(?:private|autoexec)\s+)*$", prefix, re.IGNORECASE):
            continue
        qualifier = symbol.rsplit("::", 1)[0].lower() if "::" in symbol else ""
        if name in definitions and (not qualifier or qualifier == local_namespace):
            continue
        row, status = _catalog_entry(mappings, symbol)
        gameplay_categories = classify_gameplay_call(symbol)
        if status == "verified_catalog_mapping" and gameplay_categories:
            catalog_category = str(row.get("gameplay_category", "")).strip().lower()
            if not catalog_category:
                status = "catalog_gameplay_category_missing"
            elif catalog_category not in gameplay_categories:
                status = "catalog_gameplay_category_mismatch"
        stock_match = stock_names.get(symbol.lower()) or stock_names.get(name)
        if status == "no_verified_equivalent" and stock_match:
            status = "same_name_seen_semantics_unverified"
        line = source_text.count("\n", 0, match.start()) + 1
        line_start = source_text.rfind("\n", 0, match.start()) + 1
        finding = {
            "source_symbol": symbol,
            "line": line,
            "column": match.start() - line_start + 1,
            "status": status,
            "translation_applied": False,
            "gameplay_categories": gameplay_categories,
            "category_evidence": "symbol_name_heuristic" if gameplay_categories else None,
            "category_semantics_verified": False,
        }
        if row is not None:
            finding["catalog_entry"] = {
                "target_symbol": row.get("target_symbol"),
                "evidence_ref": row.get("evidence_ref") or row.get("evidence"),
                "regression_fixture": row.get("regression_fixture"),
                "gameplay_category": row.get("gameplay_category"),
            }
        if stock_match:
            finding["stock_name_evidence"] = {
                "status": "name_seen_in_stock_bo7_script_call_index",
                "zones": stock_match["zones"],
                "kinds": stock_match["kinds"],
                "semantics_verified": False,
            }
        if status == "verified_catalog_mapping":
            finding["target_symbol"] = row["target_symbol"].strip()
            finding["translation_applied"] = True
            finding["_start"] = match.start("symbol")
            finding["_end"] = match.end("symbol")
        findings.append(finding)
    return {
        "calls": findings,
        "external_call_count": len(findings),
        "verified_mapping_count": sum(1 for row in findings if row["status"] == "verified_catalog_mapping"),
        "verified_gameplay_mapping_count": sum(1 for row in findings if row["status"] == "verified_catalog_mapping"
                                                and row["gameplay_categories"]),
        "gameplay_category_counts": {category: sum(1 for row in findings if category in row["gameplay_categories"])
                                     for category in _GAMEPLAY_CATEGORY_ORDER},
        "unverified_call_count": sum(1 for row in findings if row["status"] not in
                                      ("verified_catalog_mapping", "source_macro_expansion")),
        "catalog_error": catalog_error,
        "stock_api_index_error": stock_api_error,
        "local_namespace": local_namespace,
        "local_functions": sorted(definitions),
        "semantic_equivalence_inferred": False,
    }


def _translate(source_text: str, catalog_path=None, api_db_path=None) -> dict:
    analysis = analyze_external_calls(source_text, catalog_path, api_db_path)
    out = source_text
    applied = []
    applied_api = []
    for finding in analysis["calls"]:
        if finding["status"] == "source_macro_expansion":
            finding["translation_applied"] = True
    # Apply only exact call-site mappings that meet the catalog evidence contract.
    for finding in reversed(analysis["calls"]):
        if finding["status"] != "verified_catalog_mapping":
            continue
        start, end = finding.pop("_start"), finding.pop("_end")
        out = out[:start] + finding["target_symbol"] + out[end:]
        finding["translation_applied"] = True
        applied_api.append({"source_symbol": finding["source_symbol"], "target_symbol": finding["target_symbol"],
                            "line": finding["line"],
                            "evidence_ref": finding["catalog_entry"]["evidence_ref"],
                            "regression_fixture": finding["catalog_entry"]["regression_fixture"],
                            "gameplay_categories": finding.get("gameplay_categories", []),
                            "catalog_gameplay_category": finding["catalog_entry"].get("gameplay_category")})
    for pat, repl in _T7_REPLACEMENTS:
        new_out, n = pat.subn(repl, out)
        if n:
            applied.append({"pattern": pat.pattern, "replacements": n})
            out = new_out

    warnings = []
    if analysis["unverified_call_count"]:
        warnings.append(
            f"{analysis['unverified_call_count']} external call(s) lack a catalog-verified BO7 equivalent; "
            "see api_findings for original line numbers."
        )
    if analysis["catalog_error"]:
        warnings.append(analysis["catalog_error"])
    if analysis["stock_api_index_error"]:
        warnings.append(analysis["stock_api_index_error"])

    # Check for standalone literal 0 (Kronos GetZero hazard)
    zero_hits = len(re.findall(r"(?<![A-Za-z0-9_.\"])0(?![A-Za-z0-9_.\"])", out))
    if zero_hits:
        warnings.append(f"Found {zero_hits} standalone literal 0 token(s); replace with int(\"0\") before acts.exe compile.")

    return {
        "schema": "bo7_script_compat_report/2",
        "translated_gsc": out,
        "rules_applied": applied,
        "verified_api_mappings_applied": applied_api,
        "api_findings": analysis["calls"],
        "external_call_count": analysis["external_call_count"],
        "verified_mapping_count": analysis["verified_mapping_count"],
        "verified_gameplay_mapping_count": analysis["verified_gameplay_mapping_count"],
        "gameplay_category_counts": analysis["gameplay_category_counts"],
        "unverified_call_count": analysis["unverified_call_count"],
        "stock_api_index_error": analysis["stock_api_index_error"],
        "semantic_equivalence_inferred": False,
        "warnings": warnings,
        "kronos_getzero_clean": zero_hits == 0,
        "verified_in_game": False,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="BO3 (T7) -> BO7 Kronos Gameplay Script Compatibility Layer")
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--catalog", default=None, help="evidence-backed translation catalog (default: shared project catalog)")
    ap.add_argument("--api-db", default=None, help="read-only BO7 call index (default: shared local index)")
    ap.add_argument("--report", default=None, help="write the compatibility report JSON separately from translated GSC")
    args = ap.parse_args(argv)
    txt = Path(args.src).read_text(encoding="utf-8", errors="ignore")
    rep = _translate(txt, args.catalog, args.api_db)
    if args.out:
        Path(args.out).write_text(rep["translated_gsc"], encoding="utf-8")
    report = {k: v for k, v in rep.items() if k != "translated_gsc"}
    if args.report:
        Path(args.report).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
