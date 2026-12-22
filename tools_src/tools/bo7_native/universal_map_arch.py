"""Blackwing Universal Map Architecture — Engine-Independent Map Spec & Modular Exporter SDK.

Separates map creation (geometry, assets with licensing/compatibility metadata,
collision, navigation, gameplay entities, lighting/environment, Zombies config)
from engine-specific export:
- Godot4StandaloneExporter: working standalone Godot 4.3 exporter (`is_bo7_native: False`)
- FailClosedNativeBO7Exporter: fail-closed native BO7 interface (`status: "RED"`, gated on M1-M6)

Preserves Gauty's collision metadata, 32x scaling, and SHA-256 integrity. Never launches BO7.
"""
from __future__ import annotations

import datetime
import hashlib
import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = "blackwing_universal_map/1"


def create_universal_map_spec(
    map_id: str,
    display_name: str,
    *,
    geometry: Optional[Dict[str, Any]] = None,
    assets: Optional[List[Dict[str, Any]]] = None,
    collision: Optional[Dict[str, Any]] = None,
    navigation: Optional[Dict[str, Any]] = None,
    gameplay_entities: Optional[Dict[str, Any]] = None,
    lighting_environment: Optional[Dict[str, Any]] = None,
    zombies_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Create a versioned, engine-independent Blackwing Universal Map specification."""
    return {
        "schema_version": SCHEMA_VERSION,
        "map_id": map_id,
        "display_name": display_name,
        "created_at": datetime.datetime.now().isoformat(),
        "scaling_factor": 32,
        "gauty_collision_preserved": True,
        "geometry": dict(geometry or {"brushes": [], "world_glb": None}),
        "assets": list(assets or []),
        "collision": dict(collision or {"mode": "gauty_boxes_preserved", "trimesh_standalone": True}),
        "navigation": dict(navigation or {"engine": "recast", "agent_max_climb": 0.55, "agent_max_slope": 48.0}),
        "gameplay_entities": dict(gameplay_entities or {}),
        "lighting_environment": dict(lighting_environment or {"skybox": "procedural", "shadows": True}),
        "zombies_config": dict(zombies_config or {"starting_round": 1, "difficulty": "normal", "max_players": 4}),
    }


def save_universal_map(spec: Dict[str, Any], path: str | Path) -> Dict[str, Any]:
    """Save a Universal Map spec to JSON with embedded SHA-256 integrity hash."""
    clean = {k: v for k, v in spec.items() if k != "spec_sha256"}
    canonical = json.dumps(clean, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sha256 = hashlib.sha256(canonical).hexdigest()
    clean["spec_sha256"] = sha256
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(clean, indent=2), encoding="utf-8")
    return {"ok": True, "path": str(out), "spec_sha256": sha256}


def load_universal_map(path: str | Path) -> Dict[str, Any]:
    """Load and SHA-256 verify a Universal Map spec."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    expected = raw.pop("spec_sha256", None)
    canonical = json.dumps(raw, sort_keys=True, separators=(",", ":")).encode("utf-8")
    actual = hashlib.sha256(canonical).hexdigest()
    if expected and actual != expected:
        raise ValueError("Universal map spec SHA-256 mismatch")
    raw["spec_sha256"] = actual
    return raw


class MapExporterPlugin(ABC):
    """Modular Exporter SDK base class for target game engines."""

    exporter_id: str = "base"
    is_bo7_native: bool = False

    @abstractmethod
    def export(self, spec: Dict[str, Any], out_dir: str | Path) -> Dict[str, Any]:
        raise NotImplementedError


class Godot4StandaloneExporter(MapExporterPlugin):
    """Working standalone Godot 4.3 exporter (`is_bo7_native: False`)."""

    exporter_id = "godot4_standalone"
    is_bo7_native = False

    def export(self, spec: Dict[str, Any], out_dir: str | Path) -> Dict[str, Any]:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        # Write universal spec snapshot alongside Godot project files
        spec_out = out / "universal_map_spec.json"
        saved = save_universal_map(spec, spec_out)

        from bo7_native.studio43_godot_editor import export_studio43_editor_project

        editor_res = export_studio43_editor_project(out)
        return {
            "ok": True,
            "exporter_id": self.exporter_id,
            "is_bo7_native": False,
            "runtime_verified": False,
            "map_id": spec["map_id"],
            "out_dir": str(out),
            "spec_sha256": saved["spec_sha256"],
            "project_godot": str(out / "project.godot"),
            "editor_export": editor_res,
        }


class FailClosedNativeBO7Exporter(MapExporterPlugin):
    """Fail-closed Native BO7 exporter interface (RED until M1-M6 are delivered)."""

    exporter_id = "bo7_native"
    is_bo7_native = True

    def export(self, spec: Dict[str, Any], out_dir: str | Path) -> Dict[str, Any]:
        return {
            "ok": False,
            "exporter_id": self.exporter_id,
            "is_bo7_native": True,
            "status": "RED",
            "reason": "blocked_missing_authorized_bo7_linker_and_loader",
            "required_dependencies": ["M1", "M2", "M3", "M4", "M5", "M6"],
            "map_id": spec.get("map_id"),
            "runtime_verified": False,
        }


class ExporterRegistry:
    """Registry of modular target-engine exporters."""

    def __init__(self) -> None:
        self._plugins: Dict[str, MapExporterPlugin] = {}
        self.register(Godot4StandaloneExporter())
        self.register(FailClosedNativeBO7Exporter())

    def register(self, plugin: MapExporterPlugin) -> None:
        self._plugins[plugin.exporter_id] = plugin

    def list_exporters(self) -> List[str]:
        return sorted(self._plugins.keys())

    def export_map(self, exporter_id: str, spec: Dict[str, Any], out_dir: str | Path) -> Dict[str, Any]:
        if exporter_id not in self._plugins:
            raise KeyError(f"Unknown exporter_id: {exporter_id}")
        return self._plugins[exporter_id].export(spec, out_dir)
