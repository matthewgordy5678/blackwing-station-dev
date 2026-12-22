"""Blackwing Universal AI Development Hub 4.0.

Unified, offline-first interface connecting Blackwing's verified external tool
adapters (GrayWolf v0.15.0 GPL-3.0 external CLI, Atian acts.exe BO7 compiler,
and local knowledge retrieval), restricted MCP tool policy, optional online/local
AI provider registry, and reusable map-gameplay templates for Antigravity, Kilo,
and Claude.

Strict safety guarantees:
- Never launches BO7 or installs into BO7 mod folders.
- Never stores credentials, tokens, or API keys in project files or caches.
- Preserves fail-closed native BO7 gates (`runtime_verified: False`, `is_bo7_native: False`).
- Respects GPL-3.0 by invoking GrayWolf strictly as an external CLI.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_GRAYWOLF_EXE = Path(r"E:\Blackwing_Temp\graywolf_v0_15_0\portable\GrayWolf.exe")
DEFAULT_GLB_CATALOG = Path(r"E:\Blackwing_Temp\glb_asset_catalog.json")
DEFAULT_CACHE_PATH = Path(r"E:\Blackwing_Temp\ai_hub_knowledge_cache.json")


class RestrictedToolPolicy:
    """Allowlist-only policy for Hub 4.0 / MCP tool actions."""

    ALLOWED_ACTIONS = frozenset({
        "query_local_knowledge",
        "inspect_graywolf_profiles",
        "compile_gsc_universal",
        "audit_gsc_dependencies",
        "bind_map_entities",
        "export_standalone_map",
        "run_offline_regression",
    })

    BLOCKED_ACTIONS = frozenset({
        "launch_bo7",
        "bypass_signature_verification",
        "install_mod_while_bo7_running",
        "export_credentials",
        "modify_gauty_collision",
    })

    @classmethod
    def check_action(cls, action: str) -> Dict[str, Any]:
        act = str(action or "").strip()
        if act in cls.BLOCKED_ACTIONS:
            return {"allowed": False, "action": act, "reason": "explicitly_blocked_by_security_policy"}
        if act in cls.ALLOWED_ACTIONS:
            return {"allowed": True, "action": act, "reason": "allowlisted"}
        return {"allowed": False, "action": act, "reason": "not_in_allowlist_fail_closed"}


class GrayWolfAdapter:
    """Isolated external CLI adapter for owner-approved GrayWolf v0.15.0 (GPL-3.0)."""

    def __init__(self, exe_path: Optional[Path] = None):
        env_exe = os.environ.get("BW_GRAYWOLF_EXE")
        if exe_path is not None:
            self.exe_path = Path(exe_path)
        elif env_exe:
            self.exe_path = Path(env_exe)
        else:
            self.exe_path = DEFAULT_GRAYWOLF_EXE

    def status(self) -> Dict[str, Any]:
        exists = self.exe_path.is_file()
        profiles_dir = self.exe_path.parent / "zonekit" / "profiles"
        profiles = sorted(p.name for p in profiles_dir.iterdir() if p.is_dir()) if profiles_dir.is_dir() else []
        sha256 = hashlib.sha256(self.exe_path.read_bytes()).hexdigest() if exists else None
        return {
            "installed": exists,
            "exe_path": str(self.exe_path),
            "sha256": sha256,
            "license": "GPL-3.0 (external CLI only)",
            "profile_count": len(profiles),
            "profiles": profiles,
            "supports_bo7_profile": "bo7" in profiles,
            "supports_t7_profile": "t7" in profiles,
        }


class LocalKnowledgeRetriever:
    """Offline-first local knowledge search with SHA-256-keyed cache."""

    def __init__(self, root: Path = ROOT, cache_path: Path = DEFAULT_CACHE_PATH):
        self.root = Path(root)
        self.cache_path = Path(cache_path)

    def _source_paths(self) -> List[Path]:
        candidates = [
            self.root / "docs" / "PHASE6_RED_BLOCKER_STATUS.md",
            self.root / "docs" / "NATIVE_BO7_ANIM_AND_MATERIAL_AUDIT.md",
            self.root / "docs" / "COMMUNITY_RESEARCH_20261206.md",
            self.root / "docs" / "EXTERNAL_TOOL_RESEARCH_20261206.md",
            self.root / "docs" / "GLB_SKELETON_AND_ASSET_CATALOG.md",
            self.root / "docs" / "REAL_WORLD_ENTITY_ACTIVATION_REPORT.md",
            self.root / "docs" / "REALTIME_COMBAT_SESSION_REPORT.md",
        ]
        return [p for p in candidates if p.is_file()]

    def build_index(self) -> Dict[str, Any]:
        entries = []
        hasher = hashlib.sha256()
        for p in self._source_paths():
            raw = p.read_bytes()
            h = hashlib.sha256(raw).hexdigest()
            hasher.update(h.encode("ascii"))
            text = raw.decode("utf-8", errors="replace")
            entries.append({
                "path": str(p),
                "name": p.name,
                "sha256": h,
                "bytes": len(raw),
                "preview": text[:240].replace("\n", " "),
            })
        payload = {
            "schema": "blackwing_ai_hub_knowledge_cache/1",
            "timestamp": datetime.datetime.now().isoformat(),
            "index_sha256": hasher.hexdigest(),
            "doc_count": len(entries),
            "entries": entries,
        }
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload

    def query(self, keyword: str, limit: int = 5) -> List[Dict[str, Any]]:
        kw = str(keyword or "").strip().casefold()
        if not kw:
            return []
        hits: List[Dict[str, Any]] = []
        for p in self._source_paths():
            text = p.read_text(encoding="utf-8", errors="replace")
            count = text.casefold().count(kw)
            if count > 0:
                hits.append({"path": str(p), "name": p.name, "matches": count})
        hits.sort(key=lambda x: (-x["matches"], x["name"]))
        return hits[:limit]


class AIProviderRegistry:
    """Offline-first AI provider registry (no credentials stored in files)."""

    @staticmethod
    def list_providers() -> Dict[str, Any]:
        return {
            "mode_default": "offline_local",
            "credentials_stored_in_repo": False,
            "providers": [
                {
                    "id": "offline_local_rules",
                    "kind": "offline",
                    "available": True,
                    "requires_network": False,
                    "description": "Deterministic local Blackwing knowledge retriever + compiler/validator pipeline.",
                },
                {
                    "id": "local_ollama_compatible",
                    "kind": "offline_local_model",
                    "available": bool(os.environ.get("OLLAMA_HOST")),
                    "requires_network": False,
                    "description": "Optional local model server (configured via OLLAMA_HOST env var only).",
                },
                {
                    "id": "optional_online_provider",
                    "kind": "online_optional",
                    "available": False,
                    "requires_network": True,
                    "description": "Opt-in online provider; disabled by default and never stores keys in snapshots.",
                },
            ],
        }


class UniversalAIDevHub:
    """Common Hub 4.0 interface for Antigravity, Kilo, and Claude."""

    def __init__(self, root: Path = ROOT):
        self.root = Path(root)
        self.policy = RestrictedToolPolicy()
        self.graywolf = GrayWolfAdapter()
        self.knowledge = LocalKnowledgeRetriever(root=self.root)
        self.providers = AIProviderRegistry()

    def get_hub_status(self) -> Dict[str, Any]:
        import sys
        tools_dir = str(self.root / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        from gsc_compile_checker import GSCCompileChecker

        checker = GSCCompileChecker()
        acts_path = checker.find_acts_tool()
        gsc_tool_path = checker.find_gsc_tool()
        return {
            "hub_version": "4.0",
            "offline_capable": True,
            "online_collaborative_ready": True,
            "bo7_launch_allowed": False,
            "is_bo7_native": False,
            "runtime_verified": False,
            "graywolf": self.graywolf.status(),
            "compilers": {
                "acts_bo7_available": bool(acts_path),
                "acts_path": acts_path,
                "legacy_gsc_tool_available": bool(gsc_tool_path),
                "legacy_gsc_tool_path": gsc_tool_path,
            },
            "providers": self.providers.list_providers(),
            "glb_catalog_available": DEFAULT_GLB_CATALOG.is_file(),
        }

    def get_reusable_gameplay_template(self, map_name: str, entities_json_path: Optional[str] = None) -> Dict[str, Any]:
        import sys
        tools_dir = str(self.root / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        from bo7_native.universal_weapon_and_map_config import build_map_config

        cfg = build_map_config(map_name, entities_json_path=entities_json_path)
        return {
            "hub_version": "4.0",
            "map_name": map_name,
            "is_bo7_native": False,
            "runtime_verified": False,
            "config": cfg,
        }
