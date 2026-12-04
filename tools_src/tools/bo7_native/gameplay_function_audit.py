"""Offline function inventory for Nacht, Kino and Harvest map scripts.

This uses editable files only and the existing evidence-gated script analyzer.
It does not extract/decompile protected fastfiles and does not claim BO7 runtime
support. Stock-map source absence is recorded as ``not_possible``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from .gameplay_modules import MODULES, analyze_gameplay_modules
from .script_compat_layer import analyze_external_calls


ROOT = Path(__file__).resolve().parents[2]
_DEFINITION = re.compile(
    r"^\s*(?:private\s+|autoexec\s+)*function\s+(?P<name>[A-Za-z_]\w*)\s*\(",
    re.IGNORECASE | re.MULTILINE,
)
_USING = re.compile(r"^\s*#using\s+([^;\s]+)\s*;", re.IGNORECASE | re.MULTILINE)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _status(finding: dict) -> str:
    return "translated" if finding.get("status") in ("verified_catalog_mapping", "source_macro_expansion") else "missing"


def _include_stem(reference: str) -> str:
    normalized = reference.replace("/", "\\").strip("\\")
    if normalized.lower().startswith("scripts\\zm\\"):
        normalized = normalized[len("scripts\\zm\\"):]
    elif normalized.lower().startswith("scripts\\"):
        normalized = normalized[len("scripts\\"):]
    return Path(normalized.replace("\\", "/")).stem.lower()


def _dependency_closure(main_source: Path, source_roots: list[Path]) -> tuple[list[Path], list[str]]:
    """Resolve editable #using files beneath explicit source roots only."""
    roots = [Path(root).resolve() for root in source_roots]
    pending = [Path(main_source).resolve()]
    visited: set[Path] = set()
    missing: set[str] = set()
    while pending:
        path = pending.pop()
        if path in visited or not path.is_file():
            continue
        visited.add(path)
        text = path.read_text(encoding="utf-8", errors="ignore")
        for reference in _USING.findall(text):
            stem = _include_stem(reference)
            candidates = [root / f"{stem}.gsc" for root in roots]
            candidate = next((candidate for candidate in candidates if candidate.is_file()), None)
            if candidate is None:
                missing.add(reference)
            elif candidate.resolve() not in visited:
                pending.append(candidate.resolve())
    return sorted(visited), sorted(missing)


def _source_inventory(paths: list[Path], missing_includes=None, catalog_path=None, api_db_path=None) -> dict:
    functions: dict[tuple[str, str, str], dict] = {}
    file_rows = []
    catalogs = set()
    api_errors = set()
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="ignore")
        analysis = analyze_external_calls(text, catalog_path=catalog_path, api_db_path=api_db_path)
        file_rows.append({"path": str(path), "sha256": _sha256(path)})
        if analysis.get("catalog_error"):
            catalogs.add(analysis["catalog_error"])
        if analysis.get("stock_api_index_error"):
            api_errors.add(analysis["stock_api_index_error"])
        for match in _DEFINITION.finditer(text):
            symbol = match.group("name")
            key = (symbol.lower(), "local_definition", "missing")
            row = functions.setdefault(key, {
                "symbol": symbol,
                "kind": "local_definition",
                "status": "missing",
                "reason": "no verified target implementation record for this source routine",
                "call_sites": [],
            })
            row["call_sites"].append({"source_file": str(path), "line": text.count("\n", 0, match.start()) + 1})
        for finding in analysis["calls"]:
            status = _status(finding)
            target = str(finding.get("catalog_entry", {}).get("target_symbol") or "")
            key = (finding["source_symbol"].lower(), "external_call", status + "|" + target)
            row = functions.setdefault(key, {
                "symbol": finding["source_symbol"],
                "kind": "external_call",
                "status": status,
                "source_status": finding["status"],
                "target_symbol": target or None,
                "evidence_ref": finding.get("catalog_entry", {}).get("evidence_ref"),
                "regression_fixture": finding.get("catalog_entry", {}).get("regression_fixture"),
                "call_sites": [],
            })
            row["call_sites"].append({"source_file": str(path), "line": finding["line"]})
    for reference in missing_includes or ():
        key = (reference.lower(), "unresolved_include", "missing")
        functions[key] = {
            "symbol": reference,
            "kind": "unresolved_include",
            "status": "missing",
            "reason": "referenced GSC dependency was not found under the supplied editable source roots",
            "call_sites": [],
        }
    rows = sorted(functions.values(), key=lambda row: (row["status"], row["symbol"].lower(), row["kind"]))
    counts = {key: sum(row["status"] == key for row in rows)
              for key in ("translated", "missing", "not_possible")}
    return {
        "status": "editable_source_scanned",
        "source_files": file_rows,
        "function_count": len(rows),
        "status_counts": counts,
        "functions": rows,
        "unresolved_include_count": len(missing_includes or ()),
        "catalog_errors": sorted(catalogs),
        "stock_api_index_errors": sorted(api_errors),
        "semantic_equivalence_inferred": False,
    }


def _category_sources(included_paths: list[Path]) -> list[Path]:
    return sorted({path for path in included_paths
                   if any(spec.matches(path) for spec in MODULES)})


def audit_single_source(main_source: Path, source_roots: list[Path], catalog_path=None, api_db_path=None) -> dict:
    """Analyze one editable map entrypoint and its locally resolvable #using tree."""
    main_source = Path(main_source)
    if not main_source.is_file():
        return {
            "schema": "blackwing_gameplay_source_audit/1",
            "entrypoint": str(main_source),
            "status": "not_possible",
            "reason": "editable source entrypoint was not found",
            "runtime_verified": False,
            "functions": [],
            "reusable_gameplay_modules": analyze_gameplay_modules([])["modules"],
        }
    roots = [Path(root) for root in source_roots]
    included_paths, missing_includes = _dependency_closure(main_source, roots)
    inventory = _source_inventory(included_paths, missing_includes, catalog_path, api_db_path)
    modules = analyze_gameplay_modules(_category_sources(included_paths), catalog_path, api_db_path)["modules"]
    return {
        "schema": "blackwing_gameplay_source_audit/1",
        "entrypoint": str(main_source.resolve()),
        "status": "editable_source_scanned",
        "source_files": inventory["source_files"],
        "function_count": inventory["function_count"],
        "status_counts": inventory["status_counts"],
        "functions": inventory["functions"],
        "unresolved_include_count": inventory["unresolved_include_count"],
        "unresolved_includes": missing_includes,
        "reusable_gameplay_modules": modules,
        "availability": {
            "offline": "local analysis is available without a network connection",
            "online_distribution": "the report can be saved to the configured shared Drive folder",
            "online_execution": "not provided; no remote or live BO7 execution is implied",
        },
        "runtime_verified": False,
        "semantic_equivalence_inferred": False,
    }


def build_audit(map_sources: dict[str, Path], port_sources: dict[str, Path], module_roots: list[Path],
                catalog_path=None, api_db_path=None) -> dict:
    maps = {}
    for name in ("Nacht", "Kino", "Harvest"):
        source = Path(map_sources[name])
        port = Path(port_sources[name])
        if source.is_file():
            included_paths, missing_includes = _dependency_closure(source, module_roots)
            inventory = _source_inventory(included_paths, missing_includes, catalog_path, api_db_path)
            used_module_sources = _category_sources(included_paths)
            modules = analyze_gameplay_modules(used_module_sources, catalog_path, api_db_path)["modules"]
            original = {
                "status": inventory["status"],
                "entrypoint": str(source),
                "source_files": inventory["source_files"],
                "functions": inventory["functions"],
                "status_counts": inventory["status_counts"],
                "unresolved_include_count": inventory["unresolved_include_count"],
                "unresolved_includes": missing_includes,
                "semantic_equivalence_inferred": False,
            }
        else:
            original = {
                "status": "not_possible",
                "path": str(source),
                "reason": "map-specific editable GSC source is not present in the supplied local Mod Tools/user-map source folders; no protected fastfile extraction attempted",
                "functions": [],
                "status_counts": {"translated": 0, "missing": 0, "not_possible": 1},
            }
            modules = [{
                "category": spec.category,
                "status": "not_possible",
                "reason": "cannot establish map use without editable map-specific source",
                "functions": [],
                "source_files": [],
                "runtime_verified": False,
            } for spec in MODULES]

        if port.is_file():
            port_report = _source_inventory([port], catalog_path=catalog_path, api_db_path=api_db_path)
            port_report["source_role"] = "Blackwing-generated map runtime GSC; not original BO3 source"
        else:
            port_report = {"status": "not_possible", "path": str(port), "functions": [],
                           "status_counts": {"translated": 0, "missing": 0, "not_possible": 1}}
        maps[name] = {
            "original_bo3_source": original,
            "blackwing_port_script": port_report,
            "reusable_gameplay_modules": modules,
        }
    return {
        "schema": "blackwing_bo3_gameplay_function_audit/1",
        "created_by": "tools/bo7_native/gameplay_function_audit.py",
        "classification": {
            "translated": "evidence-backed catalog mapping or known source-macro expansion only",
            "missing": "function/call is present in editable source but has no evidence-backed target implementation mapping",
            "not_possible": "map-specific editable source is unavailable; no fastfile extraction was attempted",
        },
        "runtime_verified": False,
        "availability": {
            "offline": "source scan, evidence classification and report generation run locally",
            "online_distribution": "reports and source can be synchronized through the configured shared Drive folder",
            "online_execution": "not implemented by this audit; no hosted or live BO7 execution is claimed",
        },
        "maps": maps,
        "module_categories": [spec.category for spec in MODULES],
        "security_note": "Read-only source analysis; no BO7 launch/install, protected fastfile extraction, or security bypass.",
    }


def _markdown(report: dict) -> str:
    lines = ["# BO3 gameplay function audit — Nacht, Kino, Harvest", "",
             "Offline source inventory using the existing evidence-gated compatibility analyzer. This is not runtime certification.", "",
             "| Map | Editable original source | Original source functions: translated / missing / not possible | Port GSC calls: translated / missing / not possible |",
             "|---|---|---:|---:|"]
    for name in ("Nacht", "Kino", "Harvest"):
        row = report["maps"][name]
        original = row["original_bo3_source"]
        port = row["blackwing_port_script"]
        oc = original.get("status_counts", {})
        pc = port.get("status_counts", {})
        lines.append(f"| {name} | {original['status']} | {oc.get('translated',0)} / {oc.get('missing',0)} / {oc.get('not_possible',0)} | {pc.get('translated',0)} / {pc.get('missing',0)} / {pc.get('not_possible',0)} |")
    lines += ["", "## Reusable category modules", "", "The five adapters inventory existing source modules and use the shared script compatibility catalog. They do not invent BO7 behavior; unverified functions remain `missing`.", ""]
    for name in ("Nacht", "Kino", "Harvest"):
        lines += [f"### {name}", ""]
        for module in report["maps"][name]["reusable_gameplay_modules"]:
            counts = module.get("status_counts", {})
            files = ", ".join(Path(p).name for p in module.get("source_files", [])) or "none"
            lines.append(f"- **{module['category']}** — {module['status']}; translated {counts.get('translated',0)}, missing {counts.get('missing',0)}; sources: {files}")
    lines += ["", "## Limits", "", "Nacht and Kino are stock BO3 maps whose map-specific GSC is not present in the editable Mod Tools/user-map source directories checked. Their generated Blackwing GSC is inventoried separately and is not presented as the original BO3 function list. Claude remains the only live BO7 tester.", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--nacht-source", type=Path, required=True)
    p.add_argument("--kino-source", type=Path, required=True)
    p.add_argument("--harvest-source", type=Path, required=True)
    p.add_argument("--nacht-port", type=Path, required=True)
    p.add_argument("--kino-port", type=Path, required=True)
    p.add_argument("--harvest-port", type=Path, required=True)
    p.add_argument("--module-root", type=Path, action="append", default=[])
    p.add_argument("--catalog", type=Path, default=None)
    p.add_argument("--api-db", type=Path, default=None)
    p.add_argument("--json-out", type=Path, required=True)
    p.add_argument("--markdown-out", type=Path, required=True)
    args = p.parse_args(argv)
    maps = {"Nacht": args.nacht_source, "Kino": args.kino_source, "Harvest": args.harvest_source}
    ports = {"Nacht": args.nacht_port, "Kino": args.kino_port, "Harvest": args.harvest_port}
    report = build_audit(maps, ports, args.module_root, args.catalog, args.api_db)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    args.markdown_out.write_text(_markdown(report), encoding="utf-8")
    print(_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
