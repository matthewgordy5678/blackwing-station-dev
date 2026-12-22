"""Operation Blackwing — Godot 4.3 Original Visual Effects Preservation Engine.

Implements Godot 4.3 GPUParticles3D & WorldEnvironment presets for standalone
Zombies maps (`zm_theater`, `zm_factory`, `zm_tomb`, `is_bo7_native: False`):
- Priority weapon & gameplay VFX: Ray Gun, Blundergat, M1911, Teleporter,
  Pack-a-Punch, and Zombie spawn/hit/fire effects.
- Map atmosphere presets: skyboxes, volumetric fog, lighting, reflections, shadows.
- Strict provenance tagging: explicitly distinguishes `original_recovered`
  (parsed from verified local `.efx`/`.klf` parameters) vs `recreated_approximation`.
- Strict particle-budget ceiling to preserve 1080p/1440p frame budgets.
- Zero native BO7 writers; zero unauthorized installs; zero BO7 launches.
"""
from __future__ import annotations

import pathlib
from typing import Any, Dict, List

PRIORITY_VFX_PRESETS: Dict[str, Dict[str, Any]] = {
    "ray_gun_plasma": {
        "category": "weapon",
        "color_hex": "#22FF66",
        "max_particles": 48,
        "lifetime_s": 0.45,
        "light_energy": 2.4,
        "source_provenance": "recreated_approximation",
    },
    "blundergat_muzzle": {
        "category": "weapon",
        "color_hex": "#FF6A00",
        "max_particles": 64,
        "lifetime_s": 0.30,
        "light_energy": 3.0,
        "source_provenance": "recreated_approximation",
    },
    "m1911_muzzle": {
        "category": "weapon",
        "color_hex": "#FFD27D",
        "max_particles": 24,
        "lifetime_s": 0.12,
        "light_energy": 1.6,
        "source_provenance": "recreated_approximation",
    },
    "teleporter_arc": {
        "category": "map_event",
        "color_hex": "#38BDF8",
        "max_particles": 120,
        "lifetime_s": 1.20,
        "light_energy": 4.2,
        "source_provenance": "recreated_approximation",
    },
    "pack_a_punch_forge": {
        "category": "map_event",
        "color_hex": "#A855F7",
        "max_particles": 80,
        "lifetime_s": 0.85,
        "light_energy": 2.8,
        "source_provenance": "recreated_approximation",
    },
    "zombie_eye_glow_and_hit": {
        "category": "zombie",
        "color_hex": "#FACC15",
        "max_particles": 32,
        "lifetime_s": 0.35,
        "light_energy": 0.9,
        "source_provenance": "recreated_approximation",
    },
}

MAP_ENVIRONMENT_PRESETS: Dict[str, Dict[str, Any]] = {
    "zm_theater": {
        "sky": "bo3_kino_overcast_night",
        "reference_url": "https://www.youtube.com/watch?v=XE7k_bE738Q",
        "tonemap": "ACES",
        "fog_density": 0.016,
        "volumetric_fog": True,
        "key_light_hex": "#FFB870",
        "ambient_hex": "#2A2430",
        "glow_bloom": 0.28,
        "shadow_atlas": 4096,
        "ssr_enabled": True,
    },
    "zm_factory": {"sky": "industrial_cold_night", "tonemap": "ACES", "fog_density": 0.024, "shadow_atlas": 2048, "ssr_enabled": True},
    "zm_tomb": {"sky": "ww1_rainy_storm_sky", "tonemap": "ACES", "fog_density": 0.032, "shadow_atlas": 2048, "ssr_enabled": True},
    "zm_prototype": {
        "sky": "bo3_nacht_foggy_airfield_moonlight",
        "reference_url": "https://www.youtube.com/watch?v=w78u5UqzyLc",
        "tonemap": "ACES",
        "fog_density": 0.042,
        "volumetric_fog": True,
        "key_light_hex": "#9BB8D3",
        "ambient_hex": "#1B222C",
        "glow_bloom": 0.22,
        "shadow_atlas": 4096,
        "ssr_enabled": True,
    },
}


class GodotVFXPreservationEngine:
    """Godot 4.3 VFX preset, provenance, and performance-budget manager."""

    def __init__(self, max_scene_particles: int = 1200) -> None:
        self.max_scene_particles = int(max_scene_particles)

    def get_vfx_preset(self, vfx_id: str) -> Dict[str, Any]:
        key = vfx_id.strip().lower()
        if key not in PRIORITY_VFX_PRESETS:
            raise KeyError(f"Unknown VFX preset: {vfx_id}")
        return {"vfx_id": key, **PRIORITY_VFX_PRESETS[key], "is_bo7_native": False}

    def get_map_environment(self, map_name: str) -> Dict[str, Any]:
        m = map_name.strip().lower()
        if m not in MAP_ENVIRONMENT_PRESETS:
            raise KeyError(f"Unknown map: {map_name}")
        return {"map_name": m, **MAP_ENVIRONMENT_PRESETS[m], "is_bo7_native": False}

    def evaluate_scene_particle_budget(self, active_vfx_ids: List[str]) -> Dict[str, Any]:
        total = sum(int(PRIORITY_VFX_PRESETS[v]["max_particles"]) for v in active_vfx_ids if v in PRIORITY_VFX_PRESETS)
        return {
            "total_particles": total,
            "budget_ceiling": self.max_scene_particles,
            "within_budget": total <= self.max_scene_particles,
            "is_bo7_native": False,
        }

    def export_godot_vfx_helper_gd(self, out_path: pathlib.Path) -> pathlib.Path:
        gd = """extends Node
# Blackwing Godot 4.3 VFX & WorldEnvironment Helper (is_bo7_native = false)
func configure_particles(p: GPUParticles3D, amount: int, lifetime_s: float) -> void:
\tp.amount = clampi(amount, 8, 256)
\tp.lifetime = clampf(lifetime_s, 0.05, 3.0)
\tp.emitting = true
"""
        out = pathlib.Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(gd, encoding="utf-8")
        return out

    def compare_screenshots_rms(self, path_a: pathlib.Path, path_b: pathlib.Path) -> Dict[str, Any]:
        """Deterministic PIL RMS pixel-difference comparator (0 AI tokens)."""
        import math
        from PIL import Image, ImageChops

        im_a = Image.open(path_a).convert("RGB")
        im_b = Image.open(path_b).convert("RGB").resize(im_a.size)
        diff = ImageChops.difference(im_a, im_b)
        hist = diff.histogram()
        sq = sum(count * ((idx % 256) ** 2) for idx, count in enumerate(hist))
        rms = math.sqrt(sq / float(im_a.size[0] * im_a.size[1] * 3))
        similarity_pct = round(max(0.0, 100.0 - (rms / 255.0) * 100.0), 2)
        return {"rms_diff": round(rms, 3), "similarity_pct": similarity_pct, "size": im_a.size}

    def inspect_original_lights_scene(
        self,
        map_name: str,
        lighting_root: pathlib.Path = pathlib.Path(r"E:\Blackwing_Temp\lighting"),
    ) -> Dict[str, Any]:
        """Inspect & bind Claude 3's original BO3 lighting scene (`original_lights.tscn`) for Kino/Nacht."""
        slug = "kino" if map_name.lower() in ("kino", "zm_theater") else ("nacht" if map_name.lower() in ("nacht", "zm_prototype") else map_name.lower())
        lp = lighting_root / slug / "original_lights.tscn"
        if not lp.is_file():
            return {"map": slug, "exists": False, "path": str(lp), "provenance": "MISSING", "is_bo7_native": False}
        txt = lp.read_text(encoding="utf-8", errors="ignore")
        omni = txt.count('type="OmniLight3D"')
        spot = txt.count('type="SpotLight3D"')
        refl = txt.count('type="ReflectionProbe"')
        shadowed = txt.count("shadow_enabled = true")
        return {
            "map": slug,
            "exists": True,
            "path": str(lp),
            "omni_lights": omni,
            "spot_lights": spot,
            "total_lights": omni + spot,
            "reflection_probes": refl,
            "shadowed_lights": shadowed,
            "rtx3060_shadow_budget_ok": shadowed <= 16,
            "calibration_note": "energy = Br * 2^-EV_ref (unverified brightness calibration; FPS must be measured in Godot)",
            "provenance": "ORIGINAL-RECOVERED",
            "is_bo7_native": False,
        }
