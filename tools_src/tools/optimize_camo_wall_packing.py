"""Carrier-minimization planner integrated by Blackwing's hybrid surface compiler.

All catalog dimensions are planning estimates unless a separate live measurement
record says otherwise.  A small object count does not prove coverage or runtime
compatibility.  The experimental parent-scale profile is planning-only.
"""
import json
import math
import os
import re
from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class CarrierProfile:
    profile_id: str
    weapon_string: str
    display_name: str
    tile_length_in: float | None   # catalog face estimate; not necessarily physical bounds
    tile_height_in: float | None
    overlap_margin_in: float
    verified_live: bool
    notes: str
    carrier_kind: str = "weapon"
    dimension_status: str = "catalog_estimate"
    texture_compat_status: str = "unverified"
    production_enabled: bool = False
    parent_scaling: bool = False


# Effective solid tile dimensions (CoD inches) accounting for silhouette fill
CARRIER_PROFILES = [
    CarrierProfile("ak27_baseline", "sat_ar_kite_mp+sat_ammo_762s+sat_bar_ar_kite+sat_grip_ar_kite+sat_ironsights_ar_kite+sat_mag_ar_kite+sat_rec_ar_kite+sat_selectsemi_ar_kite+sat_stock_ar_kite+sat_zm_ar_kite", "AK-27 Assault Rifle (live-tested baseline)", 25.0, 2.6, 0.0, True, "World-camo rendering is live-confirmed. 25x2.6 is the catalog's effective layout tile, not a physical size measurement.", "weapon", "layout_estimate", "slots_0_6_and_21_live_verified_on_this_carrier", True),
    CarrierProfile("riotshield_p34", "sat_me_riotshield_mp_ai", "Riot Shield p34 (experimental)", 48.0, 24.0, 1.0, False, "Flat face and camo binding are not live-confirmed.", "shield", "estimated_from_catalog", "not_live_verified", False),
    CarrierProfile("launcher_fang", "sat_la_fang_mp", "AAROW 109 Rocket Launcher (experimental)", 42.0, 8.5, 0.5, False, "Weapon availability is catalog-reported; world-camo texture and face coverage need live proof.", "launcher", "estimated_from_catalog", "not_live_verified", False),
    CarrierProfile("launcher_polis", "sat_la_polis_mp", "A.R.C. M1 Launcher (experimental)", 42.0, 8.5, 0.5, False, "Separate candidate; catalog face estimate only.", "launcher", "estimated_from_catalog", "not_live_verified", False),
    CarrierProfile("lmg_zeus", "sat_lm_zeus_mp", "XM325 Heavy LMG (experimental)", 38.0, 9.0, 0.5, False, "The missing _mp suffix caused the old identifier miss; live world-camo result is still pending.", "lmg", "estimated_from_catalog", "not_live_verified", False),
    CarrierProfile("lmg_hades", "sat_lm_hades_mp", "MK.78 Heavy LMG (experimental)", 38.0, 9.0, 0.5, False, "Correct _mp weapon ID; no live carrier confirmation yet.", "lmg", "estimated_from_catalog", "not_live_verified", False),
    CarrierProfile("lmg_typhon", "sat_lm_typhon_mp", "Sokol 545 Heavy LMG (experimental)", 38.0, 9.0, 0.5, False, "Correct _mp weapon ID; no live carrier confirmation yet.", "lmg", "estimated_from_catalog", "not_live_verified", False),
    CarrierProfile("sniper_drake", "sat_sn_drake_mp", "VS Recon Heavy Sniper (experimental)", 48.0, 7.5, 0.5, False, "Catalog span estimate only; live world-camo result is pending.", "sniper", "estimated_from_catalog", "not_live_verified", False),
    CarrierProfile("sniper_aden", "sat_sn_aden_mp", "Hawker HX Heavy Sniper (experimental)", 48.0, 7.5, 0.5, False, "Catalog span estimate only; live world-camo result is pending.", "sniper", "estimated_from_catalog", "not_live_verified", False),
    CarrierProfile("shotgun_shepherd", "sat_sh_shepherd_mp", "SG-12 Boxy Shotgun (experimental)", 32.0, 8.0, 0.5, False, "Catalog face estimate only; live world-camo result is pending.", "shotgun", "estimated_from_catalog", "not_live_verified", False),
    CarrierProfile("shotgun_husky", "sat_sh_husky_mp", "Echo 12 Shotgun (experimental)", 32.0, 8.0, 0.5, False, "Catalog face estimate only; live world-camo result is pending.", "shotgun", "estimated_from_catalog", "not_live_verified", False),
    CarrierProfile("linkto_scaled_4x_lmg", "sat_lm_zeus_mp", "XM325 LMG + scaled parent (disabled experiment)", 152.0, 36.0, 2.0, False, "Hypothetical only; parent scaling and link inheritance are not enabled or verified.", "scaled_parent", "hypothetical_only", "not_live_verified", False, True),
    CarrierProfile("turret_camo_carrier", None, "Turret camo carrier (unresolved)", None, None, 0.0, False, "No catalog-backed camo-compatible turret weapon identifier or face dimensions were supplied.", "turret", "missing", "not_live_verified", False),
]

DEFAULT_PROFILE_CONFIG = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "data", "hybrid_surface", "carrier_profiles.json"))


def all_profiles(config_path=None):
    """Return catalog profiles plus user candidates, always experimental.

    A local configuration can add a candidate and estimated footprint, but it
    cannot promote a profile to live-verified or production-enabled. Those
    flags require separately reviewed live evidence.
    """
    profiles = list(CARRIER_PROFILES)
    path = config_path or DEFAULT_PROFILE_CONFIG
    if not os.path.isfile(path):
        return profiles
    with open(path, encoding="utf-8") as fh:
        document = json.load(fh)
    if document.get("schema") != "blackwing.hybrid-carrier-profiles/1":
        raise ValueError("unsupported carrier profile configuration schema")
    known = {p.profile_id for p in profiles}
    for row in document.get("profiles", []):
        profile_id = str(row.get("profile_id", "")).strip().lower()
        if not re.fullmatch(r"custom_[a-z0-9_]{1,48}", profile_id) or profile_id in known:
            raise ValueError("configured profile IDs must be unique custom_<name> values")
        kind = str(row.get("carrier_kind", "weapon")).strip().lower()
        parent_scaling = kind in {"scaled_parent", "parent_scaled"}
        weapon = row.get("weapon_string")
        if weapon is not None:
            weapon = str(weapon).strip()
            if not weapon or not re.fullmatch(r"[a-zA-Z0-9_+.-]+", weapon):
                raise ValueError("configured carrier weapon identifiers contain unsupported characters")
        def dimension(name):
            value = row.get(name)
            if value is None:
                return None
            value = float(value)
            if not math.isfinite(value) or value <= 0 or value > 1000:
                raise ValueError("configured carrier dimensions must be finite and in (0, 1000]")
            return value
        length, height = dimension("tile_length_in"), dimension("tile_height_in")
        if kind != "turret" and (not weapon or length is None or height is None):
            raise ValueError("configured non-turret profiles need an explicit ID and estimated dimensions")
        if kind == "turret" and (weapon or length is not None or height is not None):
            raise ValueError("unresolved turret candidates must not invent weapon IDs or dimensions")
        overlap = float(row.get("overlap_margin_in", 0.0))
        if not math.isfinite(overlap) or overlap < 0 or overlap >= min(length or 1e9, height or 1e9):
            raise ValueError("overlap margin must be non-negative and smaller than carrier dimensions")
        profiles.append(CarrierProfile(
            profile_id=profile_id, weapon_string=weapon,
            display_name=str(row.get("display_name") or profile_id),
            tile_length_in=length, tile_height_in=height, overlap_margin_in=overlap,
            verified_live=False,
            notes="User-configured candidate; live compatibility and dimensions are unverified.",
            carrier_kind=kind, dimension_status="user_estimate" if length and height else "missing",
            texture_compat_status="not_live_verified", production_enabled=False,
            parent_scaling=parent_scaling,
        ))
        known.add(profile_id)
    return profiles


WEAPON_ID_ALIASES = {
    # Antigravity traced the previous failure to weapon IDs without _mp. Keep
    # explicit historical aliases, resolve them to the corrected exact ID, and
    # never substitute another weapon if the result is unavailable in-game.
    "sat_lm_hades": "sat_lm_hades_mp",
    "sat_lm_hades_zm": "sat_lm_hades_mp",
    "sat_lm_zeus": "sat_lm_zeus_mp",
    "sat_lm_typhon": "sat_lm_typhon_mp",
    "sat_la_fang": "sat_la_fang_mp",
    "sat_sn_drake": "sat_sn_drake_mp",
    "sat_sh_shepherd": "sat_sh_shepherd_mp",
}


def resolve_weapon_identifier(value: str, config_path=None) -> tuple[str, bool]:
    """Resolve only catalog IDs or explicit aliases; never fall back to AK-27."""
    raw = str(value or "").strip().lower()
    if not raw:
        raise ValueError("a carrier weapon identifier is required; no AK-27 fallback is performed")
    corrected = WEAPON_ID_ALIASES.get(raw)
    if corrected:
        return corrected, True
    known = {str(p.weapon_string).split("+", 1)[0] for p in all_profiles(config_path) if p.weapon_string}
    if raw not in known:
        raise ValueError("unknown weapon identifier %r; no AK-27 fallback was applied" % value)
    return raw, False


def profile_by_id(profile_id: str, config_path=None) -> CarrierProfile:
    key = str(profile_id or "").strip().lower()
    for profile in all_profiles(config_path):
        if key == profile.profile_id:
            return profile
    raise ValueError("unknown carrier profile %r; choose an explicit catalog profile" % profile_id)


def pack_rect(width: float, height: float, tile_w: float, tile_h: float, overlap: float):
    """Return optimal (count, cols, rows, rotated, placements) for one solid rectangle."""
    width, height, tile_w, tile_h, overlap = map(float, (width, height, tile_w, tile_h, overlap))
    if min(width, height, tile_w, tile_h) <= 0 or overlap < 0:
        raise ValueError("surface and carrier dimensions must be positive and overlap non-negative")
    best = None
    for rotated in (False, True):
        tw = tile_h if rotated else tile_w
        th = tile_w if rotated else tile_h
        step_x = max(1.0, tw - overlap)
        step_y = max(1.0, th - overlap)
        cols = max(1, math.ceil(max(0.0, width - tw) / step_x) + 1)
        rows = max(1, math.ceil(max(0.0, height - th) / step_y) + 1)
        count = cols * rows
        # Place centers so each estimated rectangle reaches the surface edges.
        # Oversized estimated carriers are clipped to the surface in the plan.
        placements = []
        x0 = min(width / 2.0, tw / 2.0)
        y0 = min(height / 2.0, th / 2.0)
        x1 = max(width / 2.0, width - tw / 2.0)
        y1 = max(height / 2.0, height - th / 2.0)
        for r in range(rows):
            for c in range(cols):
                cx = x0 if cols == 1 else x0 + c * (x1 - x0) / (cols - 1)
                cy = y0 if rows == 1 else y0 + r * (y1 - y0) / (rows - 1)
                left, top = max(0.0, cx - tw / 2.0), max(0.0, cy - th / 2.0)
                right, bottom = min(width, cx + tw / 2.0), min(height, cy + th / 2.0)
                placements.append({
                    "cx": round(cx, 2),
                    "cy": round(cy, 2),
                    "roll_deg": 90 if rotated else 0,
                    "width_in": round(right - left, 2),
                    "height_in": round(bottom - top, 2),
                    "bounds_in": [round(left, 2), round(top, 2), round(right, 2), round(bottom, 2)],
                })
        # Tie-break toward the unrotated layout to reduce orientation changes.
        cand = (count, int(rotated), cols, rows, rotated, placements)
        if best is None or cand[0] < best[0]:
            best = cand
    return best[0], best[2], best[3], best[4], best[5]


def pack_doorway_wall(wall_w: float, wall_h: float, door_w: float, door_h: float, profile: CarrierProfile):
    """Decompose a wall with a centered floor-level doorway into 3 minimal rectangles:
    left jamb, right jamb, and top lintel — avoiding any wasted carriers inside the opening."""
    wall_w, wall_h, door_w, door_h = map(float, (wall_w, wall_h, door_w, door_h))
    if min(wall_w, wall_h, door_w, door_h) <= 0 or door_w >= wall_w or door_h >= wall_h:
        raise ValueError("doorway dimensions must be positive and smaller than the wall")
    if profile.tile_length_in is None or profile.tile_height_in is None:
        raise ValueError("carrier profile has no catalog dimensions for packing")
    jamb_w = (wall_w - door_w) / 2.0
    lintel_h = wall_h - door_h
    regions = [
        ("left_jamb", 0.0, 0.0, jamb_w, wall_h),
        ("right_jamb", jamb_w + door_w, 0.0, jamb_w, wall_h),
        ("top_lintel", jamb_w, door_h, door_w, lintel_h),
    ]
    total = 0
    parts = {}
    for name, x0, y0, rw, rh in regions:
        if rw <= 0.1 or rh <= 0.1:
            continue
        cnt, cols, rows, rot, pts = pack_rect(rw, rh, profile.tile_length_in, profile.tile_height_in, profile.overlap_margin_in)
        total += cnt
        parts[name] = {
            "rect_in": [round(rw, 1), round(rh, 1)],
            "count": cnt,
            "grid": f"{cols}x{rows}",
            "orientation": "vertical_90deg" if rot else "horizontal_0deg",
            "placements": [{**p, "x": round(x0 + p["cx"], 2), "y": round(y0 + p["cy"], 2),
                            "bounds_in": [round(x0 + p["bounds_in"][0], 2), round(y0 + p["bounds_in"][1], 2),
                                          round(x0 + p["bounds_in"][2], 2), round(y0 + p["bounds_in"][3], 2)],
                            "region": name} for p in pts],
        }
    return total, parts


def pack_surfaces(surfaces, profile: CarrierProfile):
    """Pack named rectangles; returns placement rows and a budget-aware summary."""
    if profile.tile_length_in is None or profile.tile_height_in is None:
        return {"profile_id": profile.profile_id, "count": None, "fits_cap": False,
                "placements": [], "status": "blocked_missing_dimensions"}
    all_placements, surface_rows = [], []
    for surface in surfaces:
        name = str(surface.get("name") or "surface")
        width, height = float(surface["width_in"]), float(surface["height_in"])
        count, cols, rows, rotated, placements = pack_rect(
            width, height, profile.tile_length_in, profile.tile_height_in, profile.overlap_margin_in)
        for placement in placements:
            all_placements.append({"surface": name, "x": placement["cx"], "y": placement["cy"],
                                   "width_in": placement["width_in"], "height_in": placement["height_in"],
                                   "bounds_in": placement["bounds_in"],
                                   "roll_deg": placement["roll_deg"], "estimated": True})
        surface_rows.append({"name": name, "width_in": width, "height_in": height,
                             "count": count, "columns": cols, "rows": rows, "rotated": rotated})
    return {"profile_id": profile.profile_id, "count": len(all_placements),
            "fits_cap": len(all_placements) <= 32, "cap": 32, "surfaces": surface_rows,
            "placements": all_placements, "dimensions_status": profile.dimension_status,
            "coverage_status": "estimated_grid_only"}


def recommend_profile(surfaces, *, include_experimental=False, cap=32):
    """Choose the smallest estimate; live-verified profiles only unless explicitly opted in."""
    candidates = []
    for profile in all_profiles():
        if profile.tile_length_in is None or profile.tile_height_in is None:
            continue
        if profile.parent_scaling:
            continue
        if not profile.verified_live and not include_experimental:
            continue
        plan = pack_surfaces(surfaces, profile)
        if plan["count"] is not None:
            candidates.append((plan["count"], profile.profile_id, profile, plan))
    if not candidates:
        return {"selected": None, "status": "no_eligible_profile"}
    candidates.sort(key=lambda row: (row[0], row[1]))
    count, _, profile, plan = candidates[0]
    fits = count <= min(int(cap), 32)
    return {"selected": profile.profile_id if fits else None,
            "recommended": profile.profile_id,
            "status": "estimated_fit" if fits else "no_profile_fits_hard_cap",
            "estimated_count": count, "hard_cap": min(int(cap), 32),
            "profile_live_verified": profile.verified_live,
            "dimensions_status": profile.dimension_status,
            "texture_compat_status": profile.texture_compat_status,
            "plan": plan}


def render_coverage_preview(layout, output_path, *, width_px=1000, height_px=600):
    """Render an estimated top-down carrier layout; preview is not runtime evidence."""
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (width_px, height_px), (24, 27, 34))
    draw = ImageDraw.Draw(image)
    surfaces = layout.get("surfaces", [])
    placements = layout.get("placements", [])
    if not surfaces:
        raise ValueError("coverage preview needs at least one surface")
    max_w = max(float(s["width_in"]) for s in surfaces)
    total_h = sum(float(s["height_in"]) for s in surfaces) + max(0, len(surfaces) - 1) * 30.0
    scale = min((width_px - 80) / max_w, (height_px - 110) / total_h)
    offset_x, offset_y = 40, 50
    # Multiple packed surfaces are displayed as stacked bands in a single preview.
    y_cursor = offset_y
    for surface in surfaces:
        sw, sh = float(surface["width_in"]), float(surface["height_in"])
        box = (offset_x, y_cursor, offset_x + sw * scale, y_cursor + sh * scale)
        draw.rectangle(box, fill=(39, 49, 61), outline=(150, 170, 190), width=2)
        draw.text((offset_x, y_cursor - 18), "%s — %.1f x %.1f in" % (surface["name"], sw, sh), fill=(235, 240, 245))
        subset = [p for p in placements if p.get("surface") == surface["name"]]
        for p in subset:
            bounds = p.get("bounds_in")
            if bounds:
                x1, y1, x2, y2 = bounds
                draw.rectangle((offset_x + x1 * scale, y_cursor + y1 * scale,
                                offset_x + x2 * scale, y_cursor + y2 * scale),
                               fill=(42, 112, 156), outline=(100, 205, 255), width=1)
            else:
                x, y = offset_x + float(p["x"]) * scale, y_cursor + float(p["y"]) * scale
                draw.rectangle((x - 3, y - 3, x + 3, y + 3), fill=(56, 189, 248))
        y_cursor += sh * scale + 30
    draw.text((40, height_px - 28), "ESTIMATED CARRIER PLACEMENT — dimensions/UV coverage require live verification",
              fill=(255, 195, 80))
    image.save(output_path)
    return output_path


def run_benchmarks():
    results = {}
    print("=== CARRIER-MINIMIZATION BENCHMARKS (EXACT RECTANGULAR & DOORWAY PACKING) ===\n")
    print(f"{'Profile':24s} | {'Demo Wall+Flr':14s} | {'Savings':8s} | {'120x96 Doorway':15s} | {'Fits MAX=32?':12s}")
    print("-" * 86)
    baseline_demo = None
    for p in all_profiles():
        if p.tile_length_in is None or p.tile_height_in is None:
            results[p.profile_id] = {"profile": asdict(p), "status": "blocked_missing_dimensions"}
            continue
        w_cnt, w_c, w_r, w_rot, _ = pack_rect(100.0, 65.0, p.tile_length_in, p.tile_height_in, p.overlap_margin_in)
        f_cnt, f_c, f_r, f_rot, _ = pack_rect(100.0, 45.0, p.tile_length_in, p.tile_height_in, p.overlap_margin_in)
        demo_tot = w_cnt + f_cnt
        if baseline_demo is None:
            baseline_demo = demo_tot
        savings_pct = (1.0 - demo_tot / baseline_demo) * 100.0

        door_tot, door_parts = pack_doorway_wall(120.0, 96.0, 48.0, 80.0, p)
        fits_32 = "YES" if door_tot <= 32 else "NO"
        print(f"{p.profile_id:24s} | {w_cnt:3d}+{f_cnt:2d} = {demo_tot:3d}   | {savings_pct:6.1f}%  | {door_tot:3d} carriers    | {fits_32:12s}")
        results[p.profile_id] = {
            "profile": asdict(p),
            "demo_100x65_wall_100x45_floor": {
                "wall": w_cnt, "wall_grid": f"{w_c}x{w_r}", "wall_rot": w_rot,
                "floor": f_cnt, "floor_grid": f"{f_c}x{f_r}", "floor_rot": f_rot,
                "total": demo_tot, "reduction_vs_ak27_pct": round(savings_pct, 1),
            },
            "doorway_120x96_opening_48x80": {
                "total": door_tot, "fits_codex_cap_32": door_tot <= 32, "parts": door_parts,
            },
        }
    out_path = r"D:\zm_bo7_staging\antigravity_bo7_investigation\carrier_packing_benchmarks.json"
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)
    print(f"\nSaved exact packing benchmarks -> {out_path}")


if __name__ == "__main__":
    run_benchmarks()
