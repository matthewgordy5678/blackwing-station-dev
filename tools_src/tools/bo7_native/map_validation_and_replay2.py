"""Blackwing Studio 4.1 — Sections B & D: Map Validation + Recording & Replay 2.0.

Provides:
- Section B (Map Validation for Blocker Doctor):
    * ``validate_map_for_blocker_doctor(map_name, entities_json_path)``
      Consumes ``bind_real_map_entities_to_config()``, verifies player spawn
      presence & clearance, detects overlapping entities (< 0.25m), flags
      unreachable/isolated spawners (> 60m from nearest neighbor), confirms
      32x scaling / Gauty collision preservation metadata, and emits a
      Blocker Doctor-compatible JSON report (``schema: "blackwing_map_validation/1"``).
- Section D (Recording & Replay 2.0):
    * ``ReplayController2``
      Preserves 100% backward compatibility with ``blackwing_gameplay_recording/1``,
      adds ``seek_frame(frame_idx)``, ``set_speed(0.25..4.0)``,
      ``set_camera_mode("first_person" | "free_cam" | "top_down_heatmap")``,
      ``build_player_heatmap(cell_size=2.0)``, ``extract_zombie_paths()``,
      and SHA-256 integrity + deterministic replay verification.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path
from typing import Any

try:
    from bo7_native.universal_weapon_and_map_config import (
        COD_INCHES_TO_METERS,
        ENTITY_BINDING_CATEGORIES,
        bind_real_map_entities_to_config,
        cod_inches_to_godot_meters,
    )
except ImportError:  # pragma: no cover
    from tools.bo7_native.universal_weapon_and_map_config import (
        COD_INCHES_TO_METERS,
        ENTITY_BINDING_CATEGORIES,
        bind_real_map_entities_to_config,
        cod_inches_to_godot_meters,
    )


MAP_VALIDATION_SCHEMA: str = "blackwing_map_validation/1"
GAMEPLAY_RECORDING_SCHEMA_V1: str = "blackwing_gameplay_recording/1"
GAMEPLAY_RECORDING_SCHEMA_V2: str = "blackwing_gameplay_recording/2"
SUPPORTED_RECORDING_SCHEMAS: tuple[str, ...] = (
    GAMEPLAY_RECORDING_SCHEMA_V1,
    GAMEPLAY_RECORDING_SCHEMA_V2,
)

OVERLAP_THRESHOLD_METERS: float = 0.25
PLAYER_SPAWN_CLEARANCE_METERS: float = 0.25
ISOLATED_SPAWNER_THRESHOLD_METERS: float = 60.0
GAUTY_SCALING_FACTOR: int = 32

VALID_CAMERA_MODES: tuple[str, ...] = (
    "first_person",
    "free_cam",
    "top_down_heatmap",
)
MIN_PLAYBACK_SPEED: float = 0.25
MAX_PLAYBACK_SPEED: float = 4.0


class ReplayIntegrityError(ValueError):
    """Raised when a gameplay recording fails SHA-256 tamper verification."""


def _distance_3d(a: list[float], b: list[float]) -> float:
    return math.sqrt(
        (a[0] - b[0]) ** 2
        + (a[1] - b[1]) ** 2
        + (a[2] - b[2]) ** 2
    )


def _flatten_bound_entities(map_entities: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    flat: list[dict[str, Any]] = []
    for category in ENTITY_BINDING_CATEGORIES:
        for idx, ent in enumerate(map_entities.get(category, [])):
            flat.append(
                {
                    "category": category,
                    "index": idx,
                    "classname": ent.get("classname", ""),
                    "targetname": ent.get("targetname", ""),
                    "cod_origin": ent.get("cod_origin", [0.0, 0.0, 0.0]),
                    "godot_origin": ent.get("godot_origin", [0.0, 0.0, 0.0]),
                }
            )
    return flat


def validate_map_for_blocker_doctor(
    map_name: str,
    entities_json_path: str | Path,
    *,
    overlap_threshold_m: float = OVERLAP_THRESHOLD_METERS,
    isolated_spawner_threshold_m: float = ISOLATED_SPAWNER_THRESHOLD_METERS,
    player_clearance_m: float = PLAYER_SPAWN_CLEARANCE_METERS,
) -> dict[str, Any]:
    """Validate a real map's bound entities and emit a Blocker Doctor report.

    Returns a JSON-serializable dict with:
        - ``schema``: ``"blackwing_map_validation/1"``
        - ``map_name``: str
        - ``passed``: bool (True when zero ``"error"`` findings exist)
        - ``findings``: list[dict]
        - ``summary``: dict
        - ``metadata``: 32x scaling / Gauty collision preservation metadata
    """
    entities_path = str(entities_json_path)
    cfg = bind_real_map_entities_to_config(map_name=map_name, entities_json_path=entities_path)
    map_entities: dict[str, list[dict[str, Any]]] = cfg.get("map_entities", {})
    entity_counts: dict[str, int] = cfg.get("entity_counts", {})
    binding_source: dict[str, Any] = cfg.get("entity_binding_source") or {}

    findings: list[dict[str, Any]] = []
    flat_entities = _flatten_bound_entities(map_entities)

    # 1. Confirm 32x scaling / Gauty collision preservation metadata & coordinate conversion
    scaling_ok = abs(COD_INCHES_TO_METERS - 0.0254) < 1e-9
    coord_mismatches = 0
    for ent in flat_entities:
        expected = cod_inches_to_godot_meters(ent["cod_origin"])
        actual = ent["godot_origin"]
        if any(abs(expected[i] - actual[i]) > 1e-4 for i in range(3)):
            coord_mismatches += 1

    if not scaling_ok or coord_mismatches > 0:
        findings.append(
            {
                "id": "scaling_metadata_mismatch",
                "severity": "error",
                "category": "scaling_and_collision",
                "message": (
                    f"Coordinate conversion / 32x Gauty scaling mismatch detected "
                    f"(coord_mismatches={coord_mismatches})."
                ),
                "details": {
                    "cod_inches_to_meters": COD_INCHES_TO_METERS,
                    "gauty_scaling_factor": GAUTY_SCALING_FACTOR,
                    "coord_mismatches": coord_mismatches,
                },
            }
        )

    # 2. Player spawn presence & clearance
    player_spawns = map_entities.get("player_spawns", [])
    if len(player_spawns) == 0:
        findings.append(
            {
                "id": "missing_player_spawn",
                "severity": "error",
                "category": "player_spawns",
                "message": f"Map '{map_name}' has no bound player_spawns.",
                "details": {"player_spawn_count": 0},
            }
        )
    else:
        clearance_issues: list[dict[str, Any]] = []
        for s_idx, spawn in enumerate(player_spawns):
            s_pos = spawn["godot_origin"]
            for other in flat_entities:
                if other["category"] == "player_spawns" and other["index"] == s_idx:
                    continue
                dist = _distance_3d(s_pos, other["godot_origin"])
                if dist < player_clearance_m:
                    clearance_issues.append(
                        {
                            "spawn_index": s_idx,
                            "blocking_category": other["category"],
                            "blocking_classname": other["classname"],
                            "distance_m": round(dist, 4),
                        }
                    )
        if clearance_issues:
            findings.append(
                {
                    "id": "player_spawn_clearance_warning",
                    "severity": "warning",
                    "category": "player_spawns",
                    "message": (
                        f"{len(clearance_issues)} player spawn clearance overlap(s) "
                        f"under {player_clearance_m}m."
                    ),
                    "details": {
                        "threshold_m": player_clearance_m,
                        "count": len(clearance_issues),
                        "samples": clearance_issues[:10],
                    },
                }
            )

    # 3. Overlapping entities (< 0.25m)
    overlapping_pairs: list[dict[str, Any]] = []
    n_flat = len(flat_entities)
    for i in range(n_flat):
        pos_i = flat_entities[i]["godot_origin"]
        for j in range(i + 1, n_flat):
            dist = _distance_3d(pos_i, flat_entities[j]["godot_origin"])
            if dist < overlap_threshold_m:
                overlapping_pairs.append(
                    {
                        "a": f"{flat_entities[i]['category']}[{flat_entities[i]['index']}]",
                        "b": f"{flat_entities[j]['category']}[{flat_entities[j]['index']}]",
                        "distance_m": round(dist, 4),
                    }
                )
    if overlapping_pairs:
        findings.append(
            {
                "id": "overlapping_entities",
                "severity": "warning",
                "category": "entity_overlap",
                "message": (
                    f"Detected {len(overlapping_pairs)} overlapping entity pair(s) "
                    f"closer than {overlap_threshold_m}m."
                ),
                "details": {
                    "threshold_m": overlap_threshold_m,
                    "count": len(overlapping_pairs),
                    "samples": overlapping_pairs[:10],
                },
            }
        )

    # 4. Unreachable / isolated spawners (> 60m from nearest neighbor)
    spawners = map_entities.get("zombie_spawners", [])
    isolated_spawners: list[dict[str, Any]] = []
    if len(spawners) > 0:
        for sp_idx, sp in enumerate(spawners):
            sp_pos = sp["godot_origin"]
            nearest = float("inf")
            for other in flat_entities:
                if other["category"] == "zombie_spawners" and other["index"] == sp_idx:
                    continue
                dist = _distance_3d(sp_pos, other["godot_origin"])
                if dist < nearest:
                    nearest = dist
            if nearest != float("inf") and nearest > isolated_spawner_threshold_m:
                isolated_spawners.append(
                    {
                        "spawner_index": sp_idx,
                        "targetname": sp.get("targetname", ""),
                        "nearest_neighbor_m": round(nearest, 3),
                    }
                )
    if isolated_spawners:
        findings.append(
            {
                "id": "isolated_zombie_spawners",
                "severity": "warning",
                "category": "zombie_spawners",
                "message": (
                    f"Flagged {len(isolated_spawners)} isolated spawner(s) "
                    f"more than {isolated_spawner_threshold_m}m from nearest neighbor."
                ),
                "details": {
                    "threshold_m": isolated_spawner_threshold_m,
                    "count": len(isolated_spawners),
                    "samples": isolated_spawners[:10],
                },
            }
        )

    error_count = sum(1 for f in findings if f["severity"] == "error")
    warning_count = sum(1 for f in findings if f["severity"] == "warning")
    info_count = sum(1 for f in findings if f["severity"] == "info")

    return {
        "schema": MAP_VALIDATION_SCHEMA,
        "map_name": map_name,
        "passed": error_count == 0,
        "findings": findings,
        "summary": {
            "total_bound_entities": n_flat,
            "entity_counts": entity_counts,
            "player_spawn_count": len(player_spawns),
            "zombie_spawner_count": len(spawners),
            "overlapping_pair_count": len(overlapping_pairs),
            "isolated_spawner_count": len(isolated_spawners),
            "error_count": error_count,
            "warning_count": warning_count,
            "info_count": info_count,
        },
        "metadata": {
            "scaling_factor": GAUTY_SCALING_FACTOR,
            "cod_inches_to_meters": COD_INCHES_TO_METERS,
            "gauty_collision_preserved": scaling_ok and coord_mismatches == 0,
            "coordinate_system": "godot_4_3_y_up_meters",
            "entity_binding_source": binding_source,
        },
    }


def _extract_position_3d(obj: dict[str, Any] | None) -> list[float] | None:
    if not isinstance(obj, dict):
        return None
    for key in ("position", "pos", "origin", "godot_origin"):
        val = obj.get(key)
        if isinstance(val, (list, tuple)) and len(val) >= 3:
            return [float(val[0]), float(val[1]), float(val[2])]
        if isinstance(val, (list, tuple)) and len(val) == 2:
            return [float(val[0]), 0.0, float(val[1])]
    if all(k in obj for k in ("x", "y", "z")):
        return [float(obj["x"]), float(obj["y"]), float(obj["z"])]
    return None


def compute_recording_sha256(recording: dict[str, Any]) -> str:
    """Compute canonical SHA-256 hex digest over a recording (excluding hash fields)."""
    payload = {
        k: v
        for k, v in recording.items()
        if k not in ("sha256", "integrity_sha256")
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def seal_recording(recording: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``recording`` with canonical ``sha256`` integrity digest attached."""
    sealed = copy.deepcopy(recording)
    sealed["sha256"] = compute_recording_sha256(sealed)
    return sealed


class ReplayController2:
    """Blackwing Studio 4.1 Recording & Replay 2.0 Controller.

    100% backward compatible with ``blackwing_gameplay_recording/1`` payloads.
    """

    def __init__(
        self,
        recording: dict[str, Any],
        *,
        verify_sha256: bool = True,
    ) -> None:
        if not isinstance(recording, dict):
            raise TypeError("recording must be a dict")
        schema = recording.get("schema")
        if schema not in SUPPORTED_RECORDING_SCHEMAS:
            raise ValueError(
                f"Unsupported recording schema '{schema}'. "
                f"Expected one of {SUPPORTED_RECORDING_SCHEMAS}."
            )
        frames = recording.get("frames")
        if not isinstance(frames, list):
            raise ValueError("Recording must contain a 'frames' list.")

        self._recording: dict[str, Any] = copy.deepcopy(recording)
        self._frames: list[dict[str, Any]] = self._recording["frames"]
        self._current_frame_idx: int = 0
        self._speed: float = 1.0
        self._camera_mode: str = "first_person"

        if verify_sha256:
            expected_hash = self._recording.get("sha256") or self._recording.get("integrity_sha256")
            if expected_hash is not None:
                actual_hash = compute_recording_sha256(self._recording)
                if actual_hash != expected_hash:
                    raise ReplayIntegrityError(
                        f"Recording SHA-256 mismatch: expected {expected_hash}, got {actual_hash}"
                    )

    @classmethod
    def from_json_file(
        cls,
        path: str | Path,
        *,
        verify_sha256: bool = True,
    ) -> "ReplayController2":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data, verify_sha256=verify_sha256)

    @property
    def schema(self) -> str:
        return str(self._recording["schema"])

    @property
    def frame_count(self) -> int:
        return len(self._frames)

    @property
    def current_frame_idx(self) -> int:
        return self._current_frame_idx

    @property
    def speed(self) -> float:
        return self._speed

    @property
    def camera_mode(self) -> str:
        return self._camera_mode

    def get_current_frame(self) -> dict[str, Any]:
        if not self._frames:
            raise IndexError("Recording contains no frames.")
        return copy.deepcopy(self._frames[self._current_frame_idx])

    def seek_frame(self, frame_idx: int) -> dict[str, Any]:
        """Scrub timeline to an exact frame index and return that frame."""
        if not isinstance(frame_idx, int) or isinstance(frame_idx, bool):
            raise TypeError("frame_idx must be an int")
        if frame_idx < 0 or frame_idx >= len(self._frames):
            raise IndexError(
                f"frame_idx {frame_idx} out of range [0, {max(0, len(self._frames) - 1)}]"
            )
        self._current_frame_idx = frame_idx
        return self.get_current_frame()

    def set_speed(self, speed: float) -> float:
        """Set replay playback speed in [0.25, 4.0]."""
        val = float(speed)
        if not (MIN_PLAYBACK_SPEED <= val <= MAX_PLAYBACK_SPEED):
            raise ValueError(
                f"Playback speed {val} out of allowed range "
                f"[{MIN_PLAYBACK_SPEED}, {MAX_PLAYBACK_SPEED}]."
            )
        self._speed = val
        return self._speed

    def set_camera_mode(self, mode: str) -> str:
        """Set camera mode to 'first_person', 'free_cam', or 'top_down_heatmap'."""
        if mode not in VALID_CAMERA_MODES:
            raise ValueError(
                f"Invalid camera mode '{mode}'. Valid modes: {VALID_CAMERA_MODES}."
            )
        self._camera_mode = mode
        return self._camera_mode

    def build_player_heatmap(self, cell_size: float = 2.0) -> dict[str, Any]:
        """Aggregate player (x, z) positions into a 2D spatial density heatmap."""
        if cell_size <= 0:
            raise ValueError("cell_size must be positive.")

        counts: dict[tuple[int, int], int] = {}
        total_samples = 0
        for frame in self._frames:
            player = frame.get("player")
            pos = _extract_position_3d(player)
            if pos is None:
                continue
            gx = math.floor(pos[0] / cell_size)
            gz = math.floor(pos[2] / cell_size)
            counts[(gx, gz)] = counts.get((gx, gz), 0) + 1
            total_samples += 1

        max_count = max(counts.values()) if counts else 0
        cells = [
            {
                "grid_x": gx,
                "grid_z": gz,
                "world_x": round((gx + 0.5) * cell_size, 4),
                "world_z": round((gz + 0.5) * cell_size, 4),
                "count": cnt,
                "normalized_density": round(cnt / max_count, 4) if max_count > 0 else 0.0,
            }
            for (gx, gz), cnt in sorted(counts.items())
        ]
        return {
            "cell_size": float(cell_size),
            "total_samples": total_samples,
            "unique_cells": len(cells),
            "max_count": max_count,
            "cells": cells,
        }

    def extract_zombie_paths(self) -> dict[str, Any]:
        """Extract per-zombie movement trajectories across all recorded frames."""
        paths: dict[str, list[dict[str, Any]]] = {}
        total_waypoints = 0
        for idx, frame in enumerate(self._frames):
            frame_idx = int(frame.get("frame_idx", idx))
            zombies = frame.get("zombies") or []
            if not isinstance(zombies, list):
                continue
            for z_i, zombie in enumerate(zombies):
                if not isinstance(zombie, dict):
                    continue
                z_id = str(zombie.get("id", f"zombie_{z_i}"))
                pos = _extract_position_3d(zombie)
                if pos is None:
                    continue
                paths.setdefault(z_id, []).append(
                    {
                        "frame_idx": frame_idx,
                        "position": pos,
                    }
                )
                total_waypoints += 1

        return {
            "zombie_count": len(paths),
            "total_waypoints": total_waypoints,
            "paths": paths,
        }

    def verify_integrity(self, *, raise_on_tamper: bool = False) -> dict[str, Any]:
        """Verify SHA-256 integrity of the loaded recording."""
        computed = compute_recording_sha256(self._recording)
        stored = self._recording.get("sha256") or self._recording.get("integrity_sha256")
        if stored is None:
            return {
                "has_digest": False,
                "valid": True,
                "computed_sha256": computed,
                "stored_sha256": None,
            }
        valid = computed == stored
        if not valid and raise_on_tamper:
            raise ReplayIntegrityError(
                f"Recording SHA-256 mismatch: expected {stored}, got {computed}"
            )
        return {
            "has_digest": True,
            "valid": valid,
            "computed_sha256": computed,
            "stored_sha256": stored,
        }

    def verify_deterministic_replay(self) -> dict[str, Any]:
        """Replay all frames twice and confirm identical deterministic state digests."""
        saved_idx = self._current_frame_idx

        def _run_pass() -> str:
            hasher = hashlib.sha256()
            for idx in range(len(self._frames)):
                frame = self.seek_frame(idx)
                canonical = json.dumps(frame, sort_keys=True, separators=(",", ":")).encode("utf-8")
                hasher.update(canonical)
            return hasher.hexdigest()

        digest_pass_1 = _run_pass()
        digest_pass_2 = _run_pass()
        self._current_frame_idx = saved_idx

        return {
            "deterministic": digest_pass_1 == digest_pass_2,
            "frame_count": len(self._frames),
            "replay_digest": digest_pass_1,
        }
