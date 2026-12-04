"""Multi-Backend Runtime SDK & Runtime Plugin Manager for Blackwing Universal SDK.

Provides a modular, plugin-extensible registry of interchangeable runtime backends so Blackwing
tools can switch cleanly between supported engines and fallback paths without rebuilding every tool:
  - bo7_kronos_overlay       : Available (scripts/Lua/2D UI/look-alike props; NO custom 3D models)
  - bo7_native_runtime       : Blocked (requires REQ-01..REQ-05 verified BO7 runtime interface)
  - bo3_t7_modtools          : Available offline (native Radiant .map, XModels, APE/GDT, linker)
  - waw_t4_modtools          : Available offline (native Radiant .map, XModels, Asset Manager)
  - bo1_t5_modtools          : Available offline (native Radiant .map, XModels, Asset Manager)
  - cod4_iw3_modtools        : Available offline (MP Radiant .map, XModels, Asset Manager)
  - cod2_iw2_modtools        : Available offline (MP Radiant .map, XModels, .iwd)
  - plutonium_t6_bo2         : Available offline (script-only Zombies/MP GSC)
  - iw4x_mw2 / plutonium_iw5 : Available offline (script-only MP/wave-survival GSC)
  - standalone_viewer_engine : Fallback offline 3D inspection/preview (NEVER misrepresented as BO7 native loading)
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import importlib.util
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


@dataclass(frozen=True)
class RuntimeBackendSpec:
    id: str
    target: str
    kind: str
    status: str
    supports_custom_models: bool
    supports_custom_worlds: bool
    supports_collision_nav: bool
    supports_scripts: bool
    is_bo7_native: bool
    note: str


BUILTIN_BACKENDS: dict[str, RuntimeBackendSpec] = {
    "bo7_kronos_overlay": RuntimeBackendSpec(
        "bo7_kronos_overlay", "bo7", "script_ui_overlay", "available_limited",
        False, False, False, True, False,
        "Documented Kronos offline overlay (64 GSC slots, Lua UI, 2D PNGs). Does not load custom 3D models or worlds.",
    ),
    "bo7_native_runtime": RuntimeBackendSpec(
        "bo7_native_runtime", "bo7", "native_engine", "blocked_missing_runtime_interface",
        False, False, False, False, True,
        "Blocked until verified BO7 runtime registration interfaces (REQ-01..REQ-05) exist.",
    ),
    "bo3_t7_modtools": RuntimeBackendSpec(
        "bo3_t7_modtools", "bo3", "official_mod_tools", "available_offline",
        True, True, True, True, False,
        "Official BO3 T7 Mod Tools (Radiant, APE, linker, Steam Workshop).",
    ),
    "waw_t4_modtools": RuntimeBackendSpec(
        "waw_t4_modtools", "waw", "official_mod_tools", "available_offline",
        True, True, True, True, False,
        "Official WaW T4 Mod Tools (Radiant, Asset Manager, linker).",
    ),
    "bo1_t5_modtools": RuntimeBackendSpec(
        "bo1_t5_modtools", "bo1", "official_mod_tools", "available_offline",
        True, True, True, True, False,
        "Official BO1 T5 Mod Tools (Radiant, Asset Manager, linker).",
    ),
    "cod4_iw3_modtools": RuntimeBackendSpec(
        "cod4_iw3_modtools", "cod4", "official_mod_tools", "available_offline",
        True, True, True, True, False,
        "Official CoD4 IW3 Mod Tools (MP Radiant, Asset Manager, linker).",
    ),
    "cod2_iw2_modtools": RuntimeBackendSpec(
        "cod2_iw2_modtools", "cod2", "official_mod_tools", "available_offline",
        True, True, True, True, False,
        "Official CoD2 IW2 Mod Tools (MP Radiant, .iwd).",
    ),
    "plutonium_t6_bo2": RuntimeBackendSpec(
        "plutonium_t6_bo2", "bo2", "script_only_client", "available_offline",
        False, False, False, True, False,
        "Plutonium T6 private-server/offline GSC scripts.",
    ),
    "iw4x_mw2": RuntimeBackendSpec(
        "iw4x_mw2", "iw4x", "script_only_client", "available_offline",
        False, False, False, True, False,
        "IW4x private-server/offline MP & wave-survival GSC scripts.",
    ),
    "plutonium_iw5_mw3": RuntimeBackendSpec(
        "plutonium_iw5_mw3", "iw5", "script_only_client", "available_offline",
        False, False, False, True, False,
        "Plutonium IW5 private-server/offline MP & wave-survival GSC scripts.",
    ),
    "standalone_viewer_engine": RuntimeBackendSpec(
        "standalone_viewer_engine", "standalone", "standalone_fallback", "available_offline_preview",
        True, True, False, False, False,
        "Offline 3D inspection/fallback rendering outside BO7. Never misrepresented as native BO7 loading.",
    ),
}


def discover_plugin_backends(plugins_dir: Path | None = None) -> dict[str, RuntimeBackendSpec]:
    """Load optional third-party/modular backend plugins from tools/bo7_native/plugins/*.py."""
    pdir = plugins_dir or (Path(__file__).resolve().parent / "plugins")
    found: dict[str, RuntimeBackendSpec] = {}
    if not pdir.is_dir():
        return found
    for py in sorted(pdir.glob("*.py")):
        if py.name.startswith("_"):
            continue
        spec = importlib.util.spec_from_file_location(f"bw_backend_plugin_{py.stem}", py)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "BACKEND_SPEC") and isinstance(mod.BACKEND_SPEC, RuntimeBackendSpec):
                found[mod.BACKEND_SPEC.id] = mod.BACKEND_SPEC
    return found


def list_all_backends() -> list[dict]:
    merged = dict(BUILTIN_BACKENDS)
    merged.update(discover_plugin_backends())
    return [asdict(v) for v in merged.values()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Blackwing Multi-Backend Runtime SDK & Plugin Manager")
    ap.add_argument("--target", default=None)
    args = ap.parse_args(argv)
    rows = list_all_backends()
    if args.target:
        rows = [r for r in rows if r["target"] == args.target.lower()]
    print(json.dumps(rows, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
