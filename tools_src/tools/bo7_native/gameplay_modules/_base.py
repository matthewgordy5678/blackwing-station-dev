"""Evidence-gated inventory adapters shared by the gameplay category modules."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Iterable


@dataclass(frozen=True)
class ModuleSpec:
    category: str
    source_stems: frozenset[str]

    def matches(self, path: Path) -> bool:
        return path.stem.lower() in self.source_stems


_DEFINITION = re.compile(
    r"^\s*(?:private\s+|autoexec\s+)*function\s+(?P<name>[A-Za-z_]\w*)\s*\(",
    re.IGNORECASE | re.MULTILINE,
)


def _status(finding: dict) -> str:
    status = finding.get("status")
    if status in ("verified_catalog_mapping", "source_macro_expansion"):
        return "translated"
    return "missing"


def analyze_module(spec: ModuleSpec, source_paths: Iterable[Path], catalog_path=None, api_db_path=None) -> dict:
    """Inventory one category without treating names or compilation as proof.

    A module with no editable source is ``not_possible`` for this audit. When
    source exists, each local routine is ``missing`` until a target behavior is
    backed by a catalog mapping with evidence and a regression fixture. External
    calls use the same strict evidence contract as script_compat_layer.py.
    """
    from ..script_compat_layer import analyze_external_calls

    paths = sorted({Path(p).resolve() for p in source_paths if spec.matches(Path(p))})
    if not paths:
        return {
            "category": spec.category,
            "status": "not_possible",
            "reason": "no editable source module with a registered source stem was supplied",
            "functions": [],
            "source_files": [],
            "runtime_verified": False,
        }

    functions = []
    source_files = []
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="ignore")
        source_files.append(str(path))
        for match in _DEFINITION.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            functions.append({
                "symbol": match.group("name"),
                "kind": "local_definition",
                "source_file": str(path),
                "line": line,
                "status": "missing",
                "reason": "source routine has no evidence-backed target implementation record",
            })
        analysis = analyze_external_calls(text, catalog_path=catalog_path, api_db_path=api_db_path)
        for finding in analysis["calls"]:
            functions.append({
                "symbol": finding["source_symbol"],
                "kind": "external_call",
                "source_file": str(path),
                "line": finding["line"],
                "status": _status(finding),
                "source_status": finding["status"],
                "target_symbol": finding.get("catalog_entry", {}).get("target_symbol"),
                "evidence_ref": finding.get("catalog_entry", {}).get("evidence_ref"),
                "regression_fixture": finding.get("catalog_entry", {}).get("regression_fixture"),
            })
    counts = {key: sum(item["status"] == key for item in functions)
              for key in ("translated", "missing", "not_possible")}
    return {
        "category": spec.category,
        "status": "source_analyzed",
        "source_files": source_files,
        "function_count": len(functions),
        "status_counts": counts,
        "functions": functions,
        "runtime_verified": False,
    }
