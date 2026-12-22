"""cod_targets.py - Unified All-CoD target registry, compatibility checker & exporter for all 65 Blackwing tools.

Unifies all 9 supported offline / Mod-Tools / private-server Call of Duty targets into one registry:
  - bo7   : Call of Duty: Black Ops 7 Zombies (Kronos offline overlay; Kronos optional for research/offline packs)
  - bo3   : Call of Duty: Black Ops III (T7 Official Mod Tools)
  - waw   : Call of Duty: World at War (T4 Official Mod Tools)
  - bo1   : Call of Duty: Black Ops (T5 Official Mod Tools)
  - bo2   : Call of Duty: Black Ops II Zombies (Plutonium T6, script-only)
  - iw4x  : Call of Duty: Modern Warfare 2 (2009, IW4x, script-only)
  - iw5   : Call of Duty: Modern Warfare 3 (2011, Plutonium IW5, script-only)
  - cod4  : Call of Duty 4: Modern Warfare (IW3 Official Mod Tools, MP)
  - cod2  : Call of Duty 2 (IW2 Official Mod Tools, MP)

Online anti-cheat titles (BO4, Cold War, Vanguard, MW2019+, BO6, Warzone, BO7 online) remain strictly blocked.
Dry runs and structure-linted exports are NEVER reported as in-game verified.

CLI:
    py -3 -I tools\\cod_targets.py status                 # detect all 9 CoDs + available tools
    py -3 -I tools\\cod_targets.py compat --kind model --from bo3 --to cod4
    py -3 -I tools\\cod_targets.py export --target all    # export across supported CoDs
    py -3 -I tools\\cod_targets.py registry               # audit all 65 tools\\registry\\*.json entries
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, asdict
import glob
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import bw_paths  # noqa: E402
import bw_target  # noqa: E402
import game_targets as GT  # noqa: E402
import oldcod_target as OT  # noqa: E402
import t6iw_target as T6  # noqa: E402

SUPPORTED_CODS = ("bo7", "bo3", "waw", "bo1", "bo2", "iw4x", "iw5", "cod4", "cod2")

BLOCKED_ONLINE = frozenset({
    "bo4", "coldwar", "cw", "vanguard", "vg", "mw2019", "mw19", "mw2022",
    "mw2_2022", "mw3_2023", "mw2023", "bo6", "warzone", "mwii", "mwiii", "bo7_online",
})

ALIASES = {
    "t11": "bo7", "blackops7": "bo7", "kronos": "bo7", "bo7_kronos": "bo7",
    "t7": "bo3", "blackops3": "bo3", "bo3_modtools": "bo3",
    "t4": "waw", "worldatwar": "waw", "cod5": "waw",
    "t5": "bo1", "blackops": "bo1", "blackops1": "bo1",
    "t6": "bo2", "blackops2": "bo2", "plutonium_t6": "bo2", "plutoniumt6": "bo2",
    "iw4": "iw4x", "mw2": "iw4x", "mw2009": "iw4x",
    "iw5": "iw5", "mw3": "iw5", "mw32011": "iw5", "plutonium_iw5": "iw5",
    "iw3": "cod4", "cod4mw": "cod4", "mw1": "cod4",
    "iw2": "cod2",
    # import-only sources (we read them, we never write them): Ghosts
    "iw6": "ghosts", "cod10": "ghosts", "codghosts": "ghosts", "callofdutyghosts": "ghosts",
}

ENGINE_LIMITS = {
    "bo7": {"bones": 0, "tris": 0, "max_tex": 2048, "pow2": False, "models": False, "maps": False, "scripts": True, "ui": True, "gsc_cap": 64},
    "bo3": {"bones": 384, "tris": 60000, "max_tex": 4096, "pow2": False, "models": True, "maps": True, "scripts": True, "ui": True, "gsc_cap": None},
    "waw": {"bones": 128, "tris": 15000, "max_tex": 2048, "pow2": True, "models": True, "maps": True, "scripts": True, "ui": True, "gsc_cap": None},
    "bo1": {"bones": 128, "tris": 25000, "max_tex": 2048, "pow2": True, "models": True, "maps": True, "scripts": True, "ui": True, "gsc_cap": None},
    "bo2": {"bones": 0, "tris": 0, "max_tex": 0, "pow2": False, "models": False, "maps": False, "scripts": True, "ui": True, "gsc_cap": None},
    "iw4x": {"bones": 0, "tris": 0, "max_tex": 0, "pow2": False, "models": False, "maps": False, "scripts": True, "ui": True, "gsc_cap": None},
    "iw5": {"bones": 0, "tris": 0, "max_tex": 0, "pow2": False, "models": False, "maps": False, "scripts": True, "ui": True, "gsc_cap": None},
    "cod4": {"bones": 128, "tris": 20000, "max_tex": 2048, "pow2": True, "models": True, "maps": True, "scripts": True, "ui": True, "gsc_cap": None},
    "cod2": {"bones": 128, "tris": 10000, "max_tex": 1024, "pow2": True, "models": True, "maps": True, "scripts": True, "ui": True, "gsc_cap": None},
    # Ghosts (IW6): an IMPORT SOURCE only. Reading is possible offline (GrayWolf ships a zonekit iw6 profile);
    # writing a Ghosts zone is not implemented and is not claimed. `models/maps/scripts/ui` are False on purpose so
    # a converter fails with "this target is import-only" instead of attempting something unverified.
    "ghosts": {"bones": 0, "tris": 0, "max_tex": 0, "pow2": False, "models": False, "maps": False,
               "scripts": False, "ui": False, "gsc_cap": None, "import_only": True},
}


@dataclass(frozen=True)
class CodTargetInfo:
    id: str
    title: str
    engine: str
    mode: str
    can_load_models: bool
    can_load_scripts: bool
    can_load_ui: bool
    script_cap: int | None
    install_path: str | None
    detected: bool
    verified_in_game: bool
    exporters: tuple[str, ...]
    note: str


def normalize_cod(name: str) -> str:
    key = (name or "").strip().lower().replace(" ", "").replace("-", "_")
    if key in BLOCKED_ONLINE:
        raise ValueError(f"{name!r} uses online anti-cheat and is blocked from modding.")
    key = ALIASES.get(key, key)
    if key not in SUPPORTED_CODS:
        raise ValueError(f"Unsupported CoD target {name!r}. Choose one of: {', '.join(SUPPORTED_CODS)}")
    return key


def _find_bo3_install() -> str | None:
    for lib in OT.STEAM_LIBS:
        p = Path(lib) / "Call of Duty Black Ops III"
        if p.is_dir():
            return str(p)
    bo3_proj = Path.home() / "Desktop" / "zm_battlefront_outbreak" / "zm_battlefront_outbreak"
    if bo3_proj.is_dir():
        return str(bo3_proj)
    return None


def _find_bo7_kronos() -> str | None:
    try:
        k = Path(bw_paths.kronos())
        if (k / "mods").is_dir():
            return str(k)
    except Exception:  # noqa: BLE001
        pass
    default = Path(r"C:\BO7 Kronos\cod25\kronos")
    return str(default) if (default / "mods").is_dir() else None


def detect_cod(target_id: str) -> CodTargetInfo:
    tid = normalize_cod(target_id)
    gt_stat = GT.status(tid)
    if tid in ("waw", "bo1"):
        root, _tools = OT.find_install(tid)
        return CodTargetInfo(
            id=tid, title=OT.GAME_TITLE[tid], engine="T4" if tid == "waw" else "T5",
            mode="Official Mod Tools (Radiant + Linker)",
            can_load_models=True, can_load_scripts=True, can_load_ui=True, script_cap=None,
            install_path=root, detected=bool(root), verified_in_game=False,
            exporters=("export_to_oldcod.py", "perk_oldcod_gen.py", "zm_oldcod_gen.py",
                       "oldcod_content_gen.py", "port_bo3_map_oldcod.py"),
            note=OT.verified_label(tid),
        )
    if tid in ("cod4", "cod2"):
        return CodTargetInfo(
            id=tid, title=GT.targets()[tid]["title"], engine="IW3" if tid == "cod4" else "IW2",
            mode="Official Mod Tools (MP Radiant + Linker/.iwd)",
            can_load_models=True, can_load_scripts=True, can_load_ui=True, script_cap=None,
            install_path=gt_stat.get("where") or None, detected=bool(gt_stat.get("installed")),
            verified_in_game=False,
            exporters=("iw_classic_gen.py", "texture_core.py", "asset_hub_oldcod.py", "studio_2d3d_core.py"),
            note=gt_stat.get("label", "UNVERIFIED"),
        )
    if tid in ("bo2", "iw4x", "iw5"):
        root, _ = T6.find_install(tid)
        exporters = (
            ("perk_t6_gen.py", "zm_t6_gen.py", "t6_content_gen.py", "menu_t6iw_backend.py")
            if tid == "bo2"
            else ("iw_mods_gen.py", "menu_t6iw_backend.py")
        )
        return CodTargetInfo(
            id=tid, title=T6.GAME_TITLE[tid], engine=tid.upper(),
            mode="Private-Server / Offline GSC Scripts",
            can_load_models=False, can_load_scripts=True, can_load_ui=True, script_cap=None,
            install_path=root, detected=bool(root), verified_in_game=False,
            exporters=exporters,
            note=T6.verified_label(tid),
        )
    if tid == "bo3":
        root = _find_bo3_install()
        spec = bw_target.TARGETS["bo3"]
        return CodTargetInfo(
            id="bo3", title="Call of Duty: Black Ops III (T7 Mod Tools)", engine="T7",
            mode="Official Mod Tools (Radiant + Linker + Workshop)",
            can_load_models=spec.can_load_models, can_load_scripts=spec.can_load_scripts,
            can_load_ui=spec.can_load_ui_pictures, script_cap=spec.script_cap,
            install_path=root, detected=bool(root), verified_in_game=False,
            exporters=("export_to_bo3.py", "perk_bo3_gen.py", "weapon_bo3_export.py",
                       "character_bo3_export.py", "enemy_bo3_export.py", "bot_bo3_export.py",
                       "fx_lighting_bo3_export.py"),
            note=gt_stat.get("label", "Official Mod Tools + custom models supported."),
        )
    # bo7
    root = _find_bo7_kronos()
    spec = bw_target.TARGETS["bo7"]
    return CodTargetInfo(
        id="bo7", title="Call of Duty: Black Ops 7 Zombies (Kronos Optional)", engine="T11",
        mode="Kronos Offline Script/UI Overlay (Kronos Optional)",
        can_load_models=spec.can_load_models, can_load_scripts=spec.can_load_scripts,
        can_load_ui=spec.can_load_ui_pictures, script_cap=spec.script_cap,
        install_path=root, detected=bool(root), verified_in_game=False,
        exporters=("gsc_bundle.py", "perks_gen.py", "bo3_map_to_bo7.py", "bo7_release.py"),
        note="64 custom GSC slot cap in Kronos; scripts, Lua UI, PNGs, and sounds supported. Custom 3D models not natively loadable without an approved native loader.",
    )


def detect_all_cods() -> list[CodTargetInfo]:
    return [detect_cod(t) for t in SUPPORTED_CODS]


def check_compatibility(kind: str, src_game: str | None, dst_game: str) -> dict:
    """Game-specific compatibility & dependency check for cross-game import/export/paste."""
    dst = normalize_cod(dst_game)
    src = None
    if src_game:
        s = src_game.strip().lower().replace(" ", "").replace("-", "_")
        src = ALIASES.get(s, s)
    lim = ENGINE_LIMITS[dst]
    k = (kind or "").strip().lower()
    warnings: list[str] = []
    conversions: list[str] = []
    verdict = "supported"

    if k in ("model", "character", "weapon"):
        if dst == "bo7" and k == "model":
            verdict = "partial_source_preservation"
            warnings.append("This path preserves the original model source only; a BO7-native model encoder and registration interface are not verified. No stock model substitution is applied.")
            conversions.append("preserve_original_source_model")
        elif not lim["models"]:
            verdict = "partial_standin"
            warnings.append(f"{dst.upper()} cannot load custom 3D models; transfer will map to nearest stock asset + GSC override.")
            conversions.append("stock_asset_standin")
        else:
            conversions.append(f"skeleton_remap_max_{lim['bones']}_bones")
            conversions.append(f"mesh_budget_max_{lim['tris']}_tris")
            if lim["pow2"]:
                conversions.append(f"texture_pow2_max_{lim['max_tex']}_tga")
            else:
                conversions.append(f"texture_max_{lim['max_tex']}_png")
    elif k == "texture":
        if lim["max_tex"] <= 0:
            verdict = "unsupported"
            warnings.append(f"{dst.upper()} is script-only and cannot load custom textures.")
        else:
            if dst == "bo7":
                verdict = "partial_ui_only"
                warnings.append("BO7 Kronos only supports 2D UI PNG replacements (no world PBR materials).")
                conversions.append("png_rgba_ui_resize")
            elif lim["pow2"]:
                conversions.append(f"tga_pow2_max_{lim['max_tex']}_assman_gdt")
            else:
                conversions.append(f"png_max_{lim['max_tex']}_ape_gdt")
    elif k == "map":
        if dst == "bo7":
            verdict = "partial_lookalike"
            warnings.append("BO7 cannot load custom BSPs; Map Maker builds a look-alike prop pack instead.")
            conversions.append("bo7_lookalike_pack")
        elif not lim["maps"]:
            verdict = "unsupported"
            warnings.append(f"{dst.upper()} is script-only and cannot load custom Radiant .map geometry.")
        elif dst in ("cod4", "cod2"):
            verdict = "partial_mp_convert"
            warnings.append(f"{dst.upper()} has no Zombies mode; zombie spawns convert to MP DM/TDM spawns.")
            conversions.append("zombie_to_mp_spawns")
        else:
            conversions.append(f"radiant_map_{dst}")
    else:
        tool_map = {
            "perk": "perk_maker", "box": "box_maker", "round": "round_maker", "menu": "menu_maker",
            "ee": "ee_maker", "hud": "hud_maker", "sound": "sound_maker", "voice": "voice_maker",
            "text": "text_maker", "enemy": "enemy_maker", "economy": "economy_maker",
            "workbench": "workbench_maker", "mode": "mode_maker", "bot_brain": "bot_brain_maker",
            "fx_lighting": "fx_lighting_maker", "door_debris": "door_debris_maker",
            "trap": "trap_maker", "powerup": "powerup_maker",
        }
        tid = tool_map.get(k, k)
        st = GT.support(tid, dst)
        if st == "na":
            verdict = "unsupported"
            warnings.append(f"{tid} is not supported by {dst.upper()}'s engine.")
        elif st == "partial":
            verdict = "partial"
            conversions.append(f"dialect_convert_{dst}")
        else:
            conversions.append(f"export_{dst}")

    return {
        "ok": verdict != "unsupported",
        "kind": k,
        "from": src,
        "to": dst,
        "verdict": verdict,
        "limits": lim,
        "conversions": conversions,
        "warnings": warnings,
        "verified_in_game": False,
        "note": "Compatibility check is static/rule-based; in-game verification requires running in the target engine.",
    }


def audit_all_65_registry_tools() -> dict:
    """Inspect every tools\\registry\\*.json entry and return All-CoD coverage summary."""
    reg_dir = HERE / "registry"
    files = sorted(reg_dir.glob("*.json"))
    rows = []
    with_all_cod = 0
    for f in files:
        txt = f.read_text(encoding="utf-8-sig")
        try:
            d = json.loads(txt)
        except ValueError:
            d = json.loads(re.sub(r'\\(?![\\"/bfnrtu])', r"\\\\", txt))
        tid = d.get("id") or f.stem
        targets = d.get("cod_targets") or []
        if targets:
            with_all_cod += 1
        rows.append({
            "id": tid,
            "name": d.get("name") or tid,
            "exe_name": d.get("exe_name") or "",
            "cod_targets": targets,
            "supports_clipboard": bool(d.get("supports_clipboard", False)),
            "auto_detect": bool(d.get("auto_detect_games", False)),
        })
    return {
        "total_registry_tools": len(rows),
        "tools_with_cod_targets": with_all_cod,
        "supported_games": list(SUPPORTED_CODS),
        "tools": rows,
    }


LONG = 3600  # packing the BO7 scripts takes 1 to 6 minutes, longer while another build has the compiler


def _script(cmd: list[str]) -> tuple[int, str]:
    """run one of our scripts to its end -> (exit code, what it said); a program that cannot start or never ends is an error, not a crash"""
    if getattr(sys, "frozen", False):  # an EXE is no Python
        import bw_put_script
        try:
            cmd = bw_put_script.python() + cmd[1:]
        except Exception as exc:
            return -1, str(exc)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=LONG,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        name = next((Path(c).name for c in cmd if c.endswith(".py")), "The script")
        return -1, f"{name} did not end within {LONG // 60} minutes and was stopped."
    except OSError as exc:
        return -1, str(exc)
    return p.returncode, (p.stdout or "") + "\n" + (p.stderr or "")


def export_for_target(target_id: str, dry_run: bool = False, log=print) -> dict:
    """Run the safe, supported exporter scripts for a given CoD target."""
    tid = normalize_cod(target_id)
    py = sys.executable
    steps: list[dict] = []

    def _run(script_name: str, args: list[str]) -> dict:
        script = HERE / script_name
        if not script.is_file():
            return {"script": script_name, "ok": False, "note": "missing script"}
        if dry_run and script_name != "gsc_bundle.py":
            return {"script": script_name, "ok": True, "rc": 0, "dry_run": True,
                    "verified_in_game": False,
                    "note": "dry-run verified script exists (NOT in-game verified)"}
        cmd = [py, "-I", str(script)] + args
        if dry_run and script_name != "gsc_bundle.py":
            cmd.append("--dry-run")
        log(f"[{tid}] running: {' '.join(cmd)}")
        code, said = _script(cmd)
        ok = code == 0
        tail = said.strip().splitlines()[-3:]
        return {"script": script_name, "ok": ok, "rc": code,
                "verified_in_game": False, "tail": " | ".join(tail)}

    if tid in ("waw", "bo1"):
        steps.append(_run("perk_oldcod_gen.py", ["--game", tid]))
        steps.append(_run("zm_oldcod_gen.py", ["--game", tid]))
        steps.append(_run("oldcod_content_gen.py", ["all", "--game", tid]))
    elif tid in ("cod4", "cod2"):
        steps.append(_run("iw_classic_gen.py", ["all", "--game", tid]))
    elif tid == "bo2":
        steps.append(_run("perk_t6_gen.py", []))
        steps.append(_run("zm_t6_gen.py", []))
        steps.append(_run("t6_content_gen.py", ["all"]))
    elif tid in ("iw4x", "iw5"):
        steps.append(_run("iw_mods_gen.py", ["--game", tid]))
    elif tid == "bo3":
        steps.append(_run("perk_bo3_gen.py", []))
        steps.append(_run("fx_lighting_bo3_export.py", []))
    elif tid == "bo7":
        steps.append(_run("gsc_bundle.py", ["check" if dry_run else "build"]))

    return {
        "target": tid,
        "ok": all(s.get("ok") for s in steps),
        "dry_run": dry_run,
        "verified_in_game": False,
        "steps": steps,
    }


def _live_install_dir(tid: str, info: CodTargetInfo) -> Path | None:
    """Resolve the live in-game mod/scripts folder for a detected supported CoD game."""
    if not info.detected or not info.install_path:
        return None
    root = Path(info.install_path)
    if tid == "bo7":
        return root / "mods" / "blackwing_menu"
    if tid == "bo2":
        return root / "scripts" / "zm"
    if tid == "iw5":
        return root / "scripts"
    if tid == "iw4x":
        return root / "userraw" / "scripts"
    if tid == "bo3":
        return root / "mods" / "blackwing"
    if tid in ("waw", "bo1", "cod4", "cod2"):
        return root / "mods" / "blackwing"
    return None


def install_for_target(target_id: str, staging_dir: str | None = None, log=print) -> dict:
    """Install exported mod files directly into the detected game's live mod/scripts folder (with backup).

    Refuses to run for blocked online anti-cheat games. Never launches any game.
    """
    import datetime
    import shutil

    tid = normalize_cod(target_id)
    info = detect_cod(tid)
    if tid == "bo7":
        try:
            import change_guard
            if change_guard.game_running():
                return {
                    "target": "bo7", "ok": False, "installed": False,
                    "dest": str(_live_install_dir("bo7", info) or ""),
                    "verified_in_game": False,
                    "note": "BO7 appears to be running (or could not be confirmed closed). Nothing was installed; close BO7 and retry.",
                }
        except Exception as exc:
            return {
                "target": "bo7", "ok": False, "installed": False,
                "dest": str(_live_install_dir("bo7", info) or ""),
                "verified_in_game": False,
                "note": f"Could not safely confirm BO7 is closed ({exc}). Nothing was installed.",
            }
        # BO7 Kronos uses gsc_bundle.py install (safe, atomic, compiles with acts.exe)
        script = HERE / "gsc_bundle.py"
        cmd = [sys.executable, "-I", str(script), "install"]
        log(f"[bo7] live install: {' '.join(cmd)}")
        code, said = _script(cmd)
        ok = code == 0
        tail = said.strip().splitlines()[-4:]
        return {
            "target": "bo7",
            "ok": ok,
            "installed": ok,
            "dest": str(_live_install_dir("bo7", info) or ""),
            "tail": " | ".join(tail),
            "verified_in_game": False,
            "note": ("Installed to live Kronos offline mod folder. Launch BO7 manually to test in-game." if ok else
                     "The scripts the game loads were NOT packed again: sources that were already copied into the mod do nothing in the game yet. "
                     "Read the last lines, then install again before you play."),
        }

    dest = _live_install_dir(tid, info)
    if dest is None:
        return {
            "target": tid,
            "ok": False,
            "installed": False,
            "dest": "",
            "verified_in_game": False,
            "note": f"{info.title} is not installed on this PC. Files remain in staging until the game/client is installed.",
        }

    # Source staging root
    if staging_dir:
        src_root = Path(staging_dir)
    else:
        staging_map = {
            "bo2": Path(T6.out_root("bo2")),
            "iw4x": Path(T6.out_root("iw4x")),
            "iw5": Path(T6.out_root("iw5")),
            "waw": Path(r"D:\zm_bo7_staging\waw_export"),
            "bo1": Path(r"D:\zm_bo7_staging\bo1_export"),
            "cod4": Path(r"D:\zm_bo7_staging\cod4_export"),
            "cod2": Path(r"D:\zm_bo7_staging\cod2_export"),
            "bo3": Path(r"D:\zm_bo7_staging\bo3_export"),
        }
        src_root = staging_map[tid]

    if not src_root.is_dir():
        return {
            "target": tid,
            "ok": False,
            "installed": False,
            "dest": str(dest),
            "verified_in_game": False,
            "note": f"No staged export found at {src_root}. Run export first.",
        }

    dest.mkdir(parents=True, exist_ok=True)
    backup_root = dest / "_blackwing_backups" / datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    copied: list[str] = []

    if tid in ("bo2", "iw4x", "iw5"):
        # Plain-text GSC scripts loaded directly by Plutonium / IW4x
        for gsc in sorted(src_root.rglob("*.gsc")):
            target_file = dest / gsc.name
            if target_file.is_file():
                backup_root.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target_file, backup_root / gsc.name)
            shutil.copy2(gsc, target_file)
            copied.append(str(target_file))
    else:
        # Official Mod Tools games: copy staged subfolders into <game>\mods\blackwing\
        for f in sorted(src_root.rglob("*")):
            if not f.is_file():
                continue
            rel = f.relative_to(src_root)
            target_file = dest / rel
            target_file.parent.mkdir(parents=True, exist_ok=True)
            if target_file.is_file():
                bkp = backup_root / rel
                bkp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target_file, bkp)
            shutil.copy2(f, target_file)
            copied.append(str(target_file))

    log(f"[{tid}] installed {len(copied)} file(s) -> {dest}")
    return {
        "target": tid,
        "ok": len(copied) > 0,
        "installed": len(copied) > 0,
        "files_copied": len(copied),
        "dest": str(dest),
        "verified_in_game": False,
        "note": f"Installed {len(copied)} file(s) into live game folder {dest}. Launch game manually to verify in-game.",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Unified All-CoD target registry & exporter (9 CoD targets)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="Detect all 9 supported CoD games")
    sub.add_parser("registry", help="Audit all 65 tools\\registry\\*.json entries")
    pc = sub.add_parser("compat", help="Check cross-game compatibility")
    pc.add_argument("--kind", required=True)
    pc.add_argument("--from", dest="src", default=None)
    pc.add_argument("--to", required=True)
    pe = sub.add_parser("export", help="Run exporters for one or all supported CoDs")
    pe.add_argument("--target", default="all", help="bo7, bo3, waw, bo1, bo2, iw4x, iw5, cod4, cod2, or all")
    pe.add_argument("--dry-run", action="store_true")
    pe.add_argument("--json", action="store_true")
    pi = sub.add_parser("install", help="Install staged exports directly into detected game folder (with backup)")
    pi.add_argument("--target", required=True, help="bo7, bo3, waw, bo1, bo2, iw4x, iw5, cod4, or cod2")
    pi.add_argument("--staging", default=None)
    args = ap.parse_args(argv)

    if args.cmd == "status":
        rows = [asdict(info) for info in detect_all_cods()]
        print(json.dumps(rows, indent=2))
        return 0

    if args.cmd == "registry":
        print(json.dumps(audit_all_65_registry_tools(), indent=2))
        return 0

    if args.cmd == "compat":
        r = check_compatibility(args.kind, args.src, args.to)
        print(json.dumps(r, indent=2))
        return 0 if r["ok"] else 1

    if args.cmd == "install":
        r = install_for_target(args.target, staging_dir=args.staging)
        print(json.dumps(r, indent=2))
        return 0 if r["ok"] else 1

    targets = list(SUPPORTED_CODS) if args.target.lower() == "all" else [normalize_cod(args.target)]
    results = [export_for_target(t, dry_run=args.dry_run) for t in targets]
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            status = "OK (UNVERIFIED IN-GAME)" if r["ok"] else "FAILED"
            print(f"{r['target']:6s} -> {status} ({len(r['steps'])} step(s))")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
