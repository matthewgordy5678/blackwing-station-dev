"""Operation Blackwing — Godot 4.3 Synchronized Original Audio Preservation Engine.

Implements deterministic, non-overlapping spatial audio playback for standalone
Godot 4.3 Zombies maps (`zm_theater`, `zm_factory`, `zm_tomb`, `is_bo7_native: False`):
- Synchronized weapon reload sound timelines (M1911, Ray Gun, Blundergat)
- Synchronized zombie footsteps, attacks, and barrier-climbing events
- Perk jingles, round start/end music, Mystery Box jingle, and environmental ambience
- Spatial 3D distance attenuation (`unit_size`, `max_distance`), volume clamping,
  loop validation, and voice-cooldown deduplication (prevents duplicate or
  interrupted playback).
- Strict `private_use_only=True` for Activision-owned game audio; zero native
  BO7 sound bank writers.
"""
from __future__ import annotations

import pathlib
from typing import Any, Dict, List, Optional

PRIORITY_WEAPONS_RELOAD_TRACKS: Dict[str, List[Dict[str, Any]]] = {
    # Exact ORIGINAL-RECOVERED timestamps from Claude 2's BO3 GLB animations[0].extras.notetracks
    "m1911": [
        {"time_s": 0.333333, "alias": "sndnt#fly_1911_mag_out", "event": "mag_out", "bus": "Weapons"},
        {"time_s": 0.700000, "alias": "sndnt#fly_1911_mag_in", "event": "mag_in", "bus": "Weapons"},
        {"time_s": 0.933333, "alias": "rmbnt#reload_large", "event": "slide_release", "bus": "Weapons"},
    ],
    "ray_gun": [
        {"time_s": 0.433333, "alias": "sndnt#wpn_ray_reload_open", "event": "open", "bus": "Weapons"},
        {"time_s": 1.033333, "alias": "sndnt#wpn_ray_reload_battery_out", "event": "battery_out", "bus": "Weapons"},
        {"time_s": 1.833333, "alias": "sndnt#wpn_ray_reload_battery_in", "event": "battery_in", "bus": "Weapons"},
    ],
    "blundergat": [
        {"time_s": 0.033333, "alias": "sndnt#fly_reload_cloth_med", "event": "cloth", "bus": "Weapons"},
        {"time_s": 0.400000, "alias": "sndnt#fly_blundergat_open", "event": "open", "bus": "Weapons"},
        {"time_s": 1.166667, "alias": "sndnt#fly_blundergat_insert", "event": "insert", "bus": "Weapons"},
        {"time_s": 2.400000, "alias": "sndnt#fly_blundergat_close", "event": "close", "bus": "Weapons"},
    ],
}

MAP_AUDIO_PRESETS: Dict[str, Dict[str, Any]] = {
    "zm_theater": {
        "round_start": "mus_kino_round_start",
        "round_end": "mus_kino_round_end",
        "special_round": "OG Special Round Music",
        "mystery_box": "zmb_box_jingle_classic",
        "ambience_loop": "amb_theater_projector_loop",
        "perk_jingles": ["jingle_juggernog", "jingle_speedcola", "jingle_quickrevive", "jingle_doubletap"],
    },
    "zm_factory": {
        "round_start": "mus_giant_round_start",
        "round_end": "mus_giant_round_end",
        "special_round": "OG Special Round Music",
        "mystery_box": "zmb_box_jingle_classic",
        "ambience_loop": "amb_factory_generator_loop",
        "perk_jingles": ["jingle_juggernog", "jingle_speedcola", "jingle_quickrevive", "jingle_doubletap", "jingle_mulekick"],
    },
    "zm_tomb": {
        "round_start": "mus_origins_round_start",
        "round_end": "mus_origins_round_end",
        "special_round": "OG Special Round Music",
        "mystery_box": "zmb_box_jingle_origins",
        "ambience_loop": "amb_origins_rain_trenches_loop",
        "perk_jingles": ["jingle_juggernog", "jingle_speedcola", "jingle_quickrevive", "jingle_staminup"],
    },
    "zm_prototype": {
        "round_start": "mus_nacht_round_start",
        "round_end": "mus_nacht_round_end",
        "special_round": "stock_fallback",
        "mystery_box": "zmb_box_jingle_classic",
        "ambience_loop": "amb_nacht_bunker_wind_loop",
        "perk_jingles": ["jingle_mulekick"],
    },
}

ZOMBIE_ACTION_EVENTS: Dict[str, Dict[str, Any]] = {
    "footstep": {"alias": "zmb_footstep_concrete", "cooldown_s": 0.28, "max_distance_m": 18.0},
    "attack": {"alias": "zmb_melee_swipe", "cooldown_s": 0.45, "max_distance_m": 14.0},
    "climb": {"alias": "zmb_barrier_climb", "cooldown_s": 0.60, "max_distance_m": 22.0},
}


class GodotAudioSyncEngine:
    """Deterministic spatial audio scheduler & Godot 4.3 controller generator."""

    def __init__(self, max_voices: int = 32) -> None:
        self.max_voices = int(max_voices)
        self._last_played: Dict[str, float] = {}
        self.active_loops: Dict[str, Dict[str, Any]] = {}

    def get_weapon_reload_timeline(self, weapon_id: str) -> List[Dict[str, Any]]:
        w = weapon_id.strip().lower()
        if w not in PRIORITY_WEAPONS_RELOAD_TRACKS:
            raise KeyError(f"Unknown priority weapon: {weapon_id}")
        return list(PRIORITY_WEAPONS_RELOAD_TRACKS[w])

    def get_map_audio_preset(self, map_name: str) -> Dict[str, Any]:
        m = map_name.strip().lower()
        if m not in MAP_AUDIO_PRESETS:
            raise KeyError(f"Unknown priority map: {map_name}")
        return {
            "map_name": m,
            **MAP_AUDIO_PRESETS[m],
            "private_use_only": True,
            "is_bo7_native": False,
        }

    def load_notetracks_from_glb(self, glb_path: pathlib.Path | str) -> Dict[str, Any]:
        """Parse ORIGINAL-RECOVERED notetracks directly from a BO3 viewmodel GLB's animations[0].extras.notetracks."""
        import json
        import struct

        p = pathlib.Path(glb_path)
        if not p.is_file():
            return {"exists": False, "path": str(p), "notetracks": [], "provenance": "MISSING"}
        data = p.read_bytes()
        if len(data) < 20 or data[:4] != b"glTF":
            return {"exists": True, "path": str(p), "notetracks": [], "provenance": "INVALID_GLB"}
        clen, _ = struct.unpack_from("<I4s", data, 12)
        j = json.loads(data[20 : 20 + clen].decode("utf-8"))
        anims = j.get("animations", [])
        raw_nts = anims[0].get("extras", {}).get("notetracks", []) if anims else []
        parsed = [
            {"time_s": float(nt[0]), "alias": str(nt[1]), "bus": "Weapons"}
            for nt in raw_nts
            if isinstance(nt, (list, tuple)) and len(nt) >= 2
        ]
        nodes = [n.get("name", "") for n in j.get("nodes", [])]
        return {
            "exists": True,
            "path": str(p),
            "node_count": len(nodes),
            "has_hands": any(k in n.lower() for n in nodes for k in ("hand", "wrist", "arm", "j_elbow")),
            "has_mag_or_batt": any(k in n.lower() for n in nodes for k in ("mag", "clip", "bat", "cell", "ammo", "shell")),
            "notetracks": parsed,
            "provenance": "ORIGINAL-RECOVERED" if parsed else "NO_NOTETRACKS",
            "is_bo7_native": False,
            "private_use_only": True,
        }

    def build_p0_weapon_notetrack_bundle(self, weapon_id: str = "m1911") -> Dict[str, Any]:
        """P0 Yellow-Path bundle: real BO3 .ogg audio + reload notetracks + VFX preset (Godot standalone)."""
        ogg = self.bind_real_weapon_ogg_tracks(weapon_id)
        timeline = self.get_weapon_reload_timeline(weapon_id)
        return {
            "weapon_id": weapon_id,
            "audio_files": ogg,
            "reload_notetracks": timeline,
            "vfx_preset_id": f"{weapon_id}_muzzle" if weapon_id != "ray_gun" else "ray_gun_plasma",
            "vfx_provenance": "RECREATED-APPROXIMATION",
            "audio_provenance": "ORIGINAL-RECOVERED" if ogg.get("reload_ogg") else "MISSING",
            "is_bo7_native": False,
            "private_use_only": True,
        }

    def trigger_zombie_spatial_sound(
        self, zombie_id: str, action: str, distance_m: float, now_s: float
    ) -> Dict[str, Any]:
        if action not in ZOMBIE_ACTION_EVENTS:
            raise KeyError(f"Unknown zombie action: {action}")
        spec = ZOMBIE_ACTION_EVENTS[action]
        key = f"{zombie_id}:{action}"
        prev = self._last_played.get(key)
        if prev is not None and (float(now_s) - prev) < float(spec["cooldown_s"]):
            return {"played": False, "reason": "deduplicated_within_cooldown", "alias": spec["alias"]}
        max_d = float(spec["max_distance_m"])
        if float(distance_m) >= max_d:
            return {"played": False, "reason": "culled_beyond_max_distance", "alias": spec["alias"], "gain": 0.0}
        gain = round(max(0.0, 1.0 - (float(distance_m) / max_d)), 3)
        self._last_played[key] = float(now_s)
        return {"played": True, "alias": spec["alias"], "distance_m": float(distance_m), "gain": gain}

    def start_loop(self, channel_id: str, alias: str, volume: float = 0.7) -> Dict[str, Any]:
        if channel_id in self.active_loops and self.active_loops[channel_id]["alias"] == alias:
            return {"started": False, "reason": "already_looping_no_duplicate", "channel_id": channel_id}
        self.active_loops[channel_id] = {
            "alias": alias,
            "volume": max(0.0, min(1.0, float(volume))),
            "looping": True,
        }
        return {"started": True, "channel_id": channel_id, **self.active_loops[channel_id]}

    def export_godot_audio_controller_gd(self, out_path: pathlib.Path) -> pathlib.Path:
        gd = """extends Node
# Blackwing Godot 4.3 Synchronized Spatial Audio Controller (is_bo7_native = false)
var _cooldowns: Dictionary = {}

func play_spatial_3d(player: AudioStreamPlayer3D, key: String, cooldown_s: float, max_dist_m: float = 20.0) -> bool:
\tvar now_s := Time.get_ticks_msec() / 1000.0
\tif _cooldowns.has(key) and (now_s - float(_cooldowns[key])) < cooldown_s:
\t\treturn false
\tplayer.max_distance = max_dist_m
\tplayer.unit_size = 4.0
\tif not player.playing:
\t\tplayer.play()
\t_cooldowns[key] = now_s
\treturn true
"""
        out = pathlib.Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(gd, encoding="utf-8")
        return out

    def bind_real_weapon_ogg_tracks(
        self,
        gun_id: str,
        gun_sounds_dir: pathlib.Path = pathlib.Path(r"E:\zm_bo7_custom_ff\_gun_sounds\bw_guns"),
        calibration_dir: pathlib.Path = pathlib.Path(r"C:\BO7 Kronos\blackwing_bo7_prototype\data\weapon_calibration"),
    ) -> Dict[str, Any]:
        """Bind real GrayWolf BO3 .ogg files + weapon_calibration reload timing (private local use only)."""
        import json

        g = gun_id.strip().lower().replace(" ", "_")
        fire_ogg = gun_sounds_dir / f"bw_gs_{g}_f.ogg"
        idle_ogg = gun_sounds_dir / f"bw_gs_{g}_i.ogg"
        reload_ogg = gun_sounds_dir / f"bw_gs_{g}_r.ogg"
        cal_file = calibration_dir / f"{g}.json"
        reload_frames = None
        if cal_file.is_file():
            data = json.loads(cal_file.read_text(encoding="utf-8"))
            states = data.get("states", {})
            rel_state = states.get("reload") or states.get("reload_empty") or {}
            if isinstance(rel_state, dict):
                reload_frames = rel_state.get("frames") or rel_state.get("frame_count")
        return {
            "gun_id": g,
            "fire_ogg": str(fire_ogg) if fire_ogg.is_file() else None,
            "idle_ogg": str(idle_ogg) if idle_ogg.is_file() else None,
            "reload_ogg": str(reload_ogg) if reload_ogg.is_file() else None,
            "reload_duration_s": round(float(reload_frames) / 30.0, 2) if reload_frames else None,
            "private_use_only": True,
            "is_bo7_native": False,
        }

    def load_notetracks_from_glb(self, glb_path: pathlib.Path | str) -> Dict[str, Any]:
        """Parse ORIGINAL-RECOVERED notetracks directly from a BO3 viewmodel GLB's animations[0].extras.notetracks."""
        import json
        import struct

        p = pathlib.Path(glb_path)
        if not p.is_file():
            return {"exists": False, "path": str(p), "notetracks": [], "provenance": "MISSING"}
        data = p.read_bytes()
        if len(data) < 20 or data[:4] != b"glTF":
            return {"exists": True, "path": str(p), "notetracks": [], "provenance": "INVALID_GLB"}
        clen, _ = struct.unpack_from("<I4s", data, 12)
        j = json.loads(data[20 : 20 + clen].decode("utf-8"))
        anims = j.get("animations", [])
        raw_nts = anims[0].get("extras", {}).get("notetracks", []) if anims else []
        parsed = [
            {"time_s": float(nt[0]), "alias": str(nt[1]), "bus": "Weapons"}
            for nt in raw_nts
            if isinstance(nt, (list, tuple)) and len(nt) >= 2
        ]
        nodes = [n.get("name", "") for n in j.get("nodes", [])]
        return {
            "exists": True,
            "path": str(p),
            "node_count": len(nodes),
            "has_hands": any(k in n.lower() for n in nodes for k in ("hand", "wrist", "arm", "j_elbow")),
            "has_mag_or_batt": any(k in n.lower() for n in nodes for k in ("mag", "clip", "bat", "cell", "ammo", "shell")),
            "notetracks": parsed,
            "provenance": "ORIGINAL-RECOVERED" if parsed else "NO_NOTETRACKS",
            "is_bo7_native": False,
            "private_use_only": True,
        }

    def build_p0_weapon_notetrack_bundle(self, weapon_id: str = "m1911") -> Dict[str, Any]:
        """P0 Yellow-Path bundle: real BO3 .ogg audio + reload notetracks + VFX preset (Godot standalone)."""
        ogg = self.bind_real_weapon_ogg_tracks(weapon_id)
        timeline = self.get_weapon_reload_timeline(weapon_id)
        return {
            "weapon_id": weapon_id,
            "audio_files": ogg,
            "reload_notetracks": timeline,
            "vfx_preset_id": f"{weapon_id}_muzzle" if weapon_id != "ray_gun" else "ray_gun_plasma",
            "vfx_provenance": "RECREATED-APPROXIMATION",
            "audio_provenance": "ORIGINAL-RECOVERED" if ogg.get("reload_ogg") else "MISSING",
            "is_bo7_native": False,
            "private_use_only": True,
        }
