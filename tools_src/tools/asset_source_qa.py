"""Thin adapters that expose existing source analyzers through Asset Hub.

All modes are local/offline. They do not install assets or register anything in BO7.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def run_source_qa(kind: str, source_path: str, report_path: str) -> dict[str, Any]:
    source = Path(source_path).expanduser().resolve(strict=True)
    report = Path(report_path).expanduser().resolve()
    if os.path.normcase(str(source)) == os.path.normcase(str(report)):
        raise ValueError("Report output must not overwrite the selected source file.")

    if kind == "materials":
        import bw_material_converter
        result = bw_material_converter.convert_materials_file(str(source), str(report))
        return {"kind": kind, "source": str(source), "report": str(report), **result,
                "mode": "offline_source_mapping_only", "native_bo7_verified": False}
    if kind == "animation":
        import bw_animation_converter
        result = bw_animation_converter.inspect_glb_rig(str(source), str(report))
        return {"kind": kind, "source": str(source), "report": str(report), **result,
                "mode": "offline_structure_check_only", "native_bo7_verified": False}
    if kind == "lighting":
        import bw_lighting_converter
        result = bw_lighting_converter.convert_lighting_from_map_ents(str(source), str(report))
        return {"kind": kind, "source": str(source), "report": str(report), **result,
                "mode": "offline_source_extraction_only", "native_bo7_verified": False}
    raise ValueError("Unsupported source QA kind: %s" % kind)
