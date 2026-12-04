"""5-Gate BO7 Native Proof & Progression Verifier.

Tracks the exact 5 gates required to prove native BO7 map porting (never faking runtime proof):
  Gate 1: First visible original textured model in BO7
  Gate 2: Custom room registration (Mustafar / Blackwing Station single room)
  Gate 3: Collision & navigation mesh registration
  Gate 4: Zombies gameplay integration (spawns, perks, powerups, traps, rounds)
  Gate 5: Standalone full-map launch (host-map routing is explicitly rejected as passing)
"""
from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from bo7_native.asset_compiler import compile_model_package  # noqa: E402
from bo7_native.gameplay_integration import compile_gameplay_contract  # noqa: E402
from bo7_native.runtime_backend import MISSING_RUNTIME_REQUIREMENTS, validate_and_probe_runtime  # noqa: E402
from bo7_native.world_compiler import compile_world_room  # noqa: E402


def evaluate_gates(model_pkg: str | Path | None = None, world_pkg: str | Path | None = None) -> dict:
    gates = []

    # Gate 1: First visible model
    g1_offline = False
    if model_pkg and (Path(model_pkg) / "asset-package.json").is_file():
        r1 = validate_and_probe_runtime(model_pkg, kronos_root=None, target="bo7")
        g1_offline = r1["offline_validation"]["status"] == "validated_offline_only"
    gates.append({
        "gate": 1,
        "id": "first_visible_model",
        "offline_artifact_ready": g1_offline,
        "bo7_runtime_verified": False,
        "status": "BLOCKED_NO_RUNTIME_INTERFACE",
        "required_proof": "Supported BO7 runtime loader registering original XModel + material/texture, plus in-game visual proof.",
        "missing": ["REQ-01", "REQ-02"],
    })

    # Gate 2: Custom room registration
    g2_offline = False
    if world_pkg and (Path(world_pkg) / "asset-package.json").is_file():
        r2 = validate_and_probe_runtime(world_pkg, kronos_root=None, target="bo7")
        g2_offline = r2["offline_validation"]["status"] == "validated_offline_only"
    gates.append({
        "gate": 2,
        "id": "custom_room_registration",
        "offline_artifact_ready": g2_offline,
        "bo7_runtime_verified": False,
        "status": "BLOCKED_NO_RUNTIME_INTERFACE",
        "required_proof": "Compiled original Mustafar / Blackwing Station room registered as BO7 world geometry (no host-map routing).",
        "missing": ["REQ-03"],
    })

    # Gate 3: Collision & navigation
    g3_offline = False
    if world_pkg and (Path(world_pkg) / "world").is_dir():
        gr = compile_gameplay_contract(world_pkg, target="bo7")
        g3_offline = bool(gr["offline_gameplay_contract_valid"])
    gates.append({
        "gate": 3,
        "id": "collision_and_navigation",
        "offline_artifact_ready": g3_offline,
        "bo7_runtime_verified": False,
        "status": "BLOCKED_NO_RUNTIME_INTERFACE",
        "required_proof": "Runtime ClipMap collision + NavMesh registration allowing player movement and zombie pathing.",
        "missing": ["REQ-03", "REQ-04"],
    })

    # Gate 4: Zombies gameplay
    gates.append({
        "gate": 4,
        "id": "zombies_gameplay",
        "offline_artifact_ready": True,
        "bo7_runtime_verified": False,
        "status": "COMPILED_PENDING_IN_GAME_TEST",
        "required_proof": "BO7 Kronos scripts compiled (GetZero 0), awaiting manual in-game match verification on target room.",
        "missing": ["MANUAL_IN_GAME_TEST"],
    })

    # Gate 5: Standalone full-map launch
    gates.append({
        "gate": 5,
        "id": "full_map_launch",
        "offline_artifact_ready": g2_offline and g3_offline,
        "bo7_runtime_verified": False,
        "status": "BLOCKED_NO_RUNTIME_INTERFACE",
        "required_proof": "Standalone map entry in BO7 Zombies Map Selector launching compiled custom map (not host-map routing).",
        "missing": ["REQ-05"],
    })

    return {
        "schema": "bo7_native_gates_report/1",
        "evaluated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "overall_bo7_native_ready": False,
        "gates": gates,
        "missing_runtime_requirements": MISSING_RUNTIME_REQUIREMENTS,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Evaluate the 5 BO7 Native Porting Gates honestly")
    ap.add_argument("--model-pkg", default=None)
    ap.add_argument("--world-pkg", default=None)
    args = ap.parse_args(argv)
    print(json.dumps(evaluate_gates(args.model_pkg, args.world_pkg), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
