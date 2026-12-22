r"""cod_clipboard.py - Unified Cross-Game Copy & Paste System for Blackwing Studio (all 9 CoD targets).

Allows copying maps, characters, weapons, models, textures, and maker content (perks, box, rounds,
menus, EE, HUD, sounds, voices, text, enemies, economy, workbench, modes, bots, fx_lighting,
doors, traps, powerups) from any supported Call of Duty game and pasting them into any other
supported target game with automatic dependency conversion and game-specific compatibility checks.

Supported targets: bo7, bo3, waw, bo1, bo2, iw4x, iw5, cod4, cod2.
Online anti-cheat titles are strictly blocked.
Outputs are truthfully marked UNVERIFIED until compiled and tested in the target game.

CLI:
    py -3 -I tools\cod_clipboard.py copy --kind texture --from bo3 --name metal_wall --path C:\path\tex.png
    py -3 -I tools\cod_clipboard.py list
    py -3 -I tools\cod_clipboard.py paste --to cod4 [--id <clip_id>] [--out <dir>] [--check-only]
    py -3 -I tools\cod_clipboard.py clear
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cod_targets as CT  # noqa: E402
import game_targets as GT  # noqa: E402

CLIPBOARD_PATH = Path(os.environ.get("BW_CLIPBOARD_FILE") or (ROOT / "data" / "cod_clipboard.json"))
DEFAULT_PASTE_ROOT = Path(os.environ.get("BW_CLIPBOARD_OUT") or r"D:\zm_bo7_staging\clipboard_pastes")

SUPPORTED_KINDS = (
    "auto",
    "map", "character", "weapon", "model", "texture",
    "perk", "box", "round", "menu", "ee", "hud", "sound", "voice", "text",
    "enemy", "economy", "workbench", "mode", "bot_brain", "fx_lighting",
    "door_debris", "trap", "powerup",
)

AUTO_KIND_MAP = {"map_source": "map", "model": "model", "texture": "texture"}


def _load_clipboard() -> dict:
    if CLIPBOARD_PATH.is_file():
        try:
            data = json.loads(CLIPBOARD_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                return data
        except (OSError, ValueError):
            pass
    return {"version": 1, "active_id": None, "items": []}


def _save_clipboard(data: dict) -> None:
    CLIPBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CLIPBOARD_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, CLIPBOARD_PATH)


def copy_asset(
    kind: str,
    src_game: str,
    name: str,
    path: str | None = None,
    meta: dict | None = None,
    licence: str = "auto",
) -> dict:
    """Copy an asset or maker item into the unified cross-game clipboard."""
    k = (kind or "").strip().lower()
    detected = None
    if path and not Path(path).expanduser().exists():
        raise FileNotFoundError(f"Asset source path does not exist: {path}")
    if k == "auto":
        if not path:
            raise ValueError("Auto Detect needs a source file. For a map folder, choose Map as the kind and select the project folder.")
        from bw_compat import detect_asset
        detected = detect_asset(path)
        k = AUTO_KIND_MAP.get(detected.get("kind"), "")
        if not k:
            detected_name = detected.get("kind", "unknown")
            raise ValueError(f"Detected {detected_name} ({detected.get('format') or 'no extension'}), but this clipboard has no direct transfer adapter for it yet. Choose a supported kind or use its dedicated Blackwing tool.")
    if k not in SUPPORTED_KINDS:
        raise ValueError(f"Unsupported clipboard kind {kind!r}. Choose from: {', '.join(SUPPORTED_KINDS)}")
    s = (src_game or "").strip().lower().replace(" ", "").replace("-", "_")
    s = CT.ALIASES.get(s, s)
    # Source may be any supported game OR a source-only Greyhound/Blender export ('own', 'bo4', etc.)
    if s not in CT.SUPPORTED_CODS and s not in ("own", "blender", "bo4", "cw", "vg", "mw2019", "mw2022", "mw2023", "bo6"):
        raise ValueError(f"Unknown source game {src_game!r}")

    item = {
        "id": uuid.uuid4().hex[:10],
        "kind": k,
        "from": s,
        "name": (name or "untitled").strip(),
        "path": str(Path(path).resolve()) if path else "",
        "meta": dict(meta or {}),
        "licence": licence,
        "copied_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    if detected:
        item["meta"].setdefault("detected_source_kind", detected.get("kind"))
        item["meta"].setdefault("detected_source_format", detected.get("format"))
    cb = _load_clipboard()
    cb["items"].insert(0, item)
    cb["items"] = cb["items"][:50]  # keep latest 50 entries
    cb["active_id"] = item["id"]
    _save_clipboard(cb)
    return item


def list_clipboard() -> dict:
    return _load_clipboard()


def clear_clipboard() -> None:
    _save_clipboard({"version": 1, "active_id": None, "items": []})


def _get_item(clip_id: str | None = None) -> dict:
    cb = _load_clipboard()
    items = cb.get("items") or []
    if not items:
        raise RuntimeError("Clipboard is empty. Copy an asset first with cod_clipboard.py copy ...")
    if not clip_id:
        aid = cb.get("active_id")
        for it in items:
            if it.get("id") == aid:
                return it
        return items[0]
    for it in items:
        if it.get("id") == clip_id or it.get("name", "").lower() == clip_id.lower():
            return it
    raise KeyError(f"Clipboard item {clip_id!r} not found")


def _bo3_real_source(item: dict, dst: str) -> str | None:
    """Original BO3 files that become BO7 model zones. "model" = GrayWolf folder of one model (*.cast + images), "character" = the same with bones,
    "room" = GrayWolf map export (.glb) with meta box + origin, "whole_map" = the .glb alone, "name" = no files: meta fetch, the name is looked up in BO3."""
    src = Path(item.get("path") or "-")
    if dst != "bo7" or item.get("from") != "bo3":
        return None
    meta = item.get("meta") or {}
    if meta.get("fetch") and not item.get("path") and item["kind"] in ("map", "character", "weapon", "model"):
        return "name"
    if item["kind"] in ("model", "weapon", "character") and src.is_dir() and any(src.glob("*.cast")):
        return "character" if item["kind"] == "character" else "model"
    if item["kind"] == "map" and src.suffix.lower() == ".glb" and src.is_file():
        return "room" if len(meta.get("box") or []) == 6 and len(meta.get("origin") or []) == 3 else "whole_map"
    return None


def _paste_real_bo3(item: dict, how: str, out: Path, log=print, progress=None, cancel=None) -> dict:
    """The ORIGINAL BO3 look as BO7 model zones (mod folders with mod.ff). Built only: not installed, no collision, needs Stock Mod Zones."""
    import re
    name = "bw_" + (re.sub(r"[^a-z0-9_]+", "_", item["name"].lower()).strip("_") or "paste")[:40].strip("_")
    meta, path, ok = item.get("meta") or {}, item.get("path"), True
    srcs = [path] + list(meta.get("parts") or [])
    if how == "name":
        import bo3_fetch
        log("Getting %s out of Black Ops III..." % item["name"])
        s = bo3_fetch.Source()
        try:
            got = s.get(item["kind"], item["name"])
        finally:
            s.close()
        srcs, path = (got, got[0]) if isinstance(got, list) else ([got], got)
        how = {"map": "whole_map", "character": "character"}.get(item["kind"], "model")
    models = name
    if how == "model":
        import bo3_gun_to_ff as B
        mod = B.build(path, name, name, str(out), shown=item["name"], log=log)
    elif how == "character":
        import bo3_character_to_ff as B
        mod = B.build(srcs, name, name, str(out), shown=item["name"], log=log)
    elif how == "room":
        import bo3_map_room_to_ff as B
        mod, models = B.build(path, name, meta["box"][:3], meta["box"][3:], meta["origin"], str(out), shown=item["name"], log=log), name + "_01 ..."
    else:
        import bo3_whole_map_to_ff as B
        p = B.plan(path, name, most=int(meta.get("pieces") or 8), log=log)
        bad = []
        for i, r in enumerate(p["pieces"]):                                  # piece by piece: cancel works, finished ones are kept
            if cancel and cancel():
                log("Stopped. Finished pieces are kept, the next paste goes on from there.")
                ok = False
                break
            if progress:
                progress(i, len(p["pieces"]), "map piece %d" % r["id"])
            bad += B.build(path, p, str(out), {r["id"]}, log=log)
        mod, models, ok = out / ("_map_" + name), "%d pieces, %d models" % (sum(r["built"] for r in p["pieces"]), p["models"]), ok and not bad
    limits = {"character": "Uses BO7's skeleton, whether it moves right is not tested in the game yet. No face movement.",
              "whole_map": "Many pieces at the same time are not tested in the game yet."}.get(how, "")
    return {"ok": ok, "out": str(out), "details": {
        "mod_folder": str(mod), "models": models, "kind": "original BO3 geometry and textures",
        "limits": ("Look only: no collision, no navmesh, see-through parts are solid or left out. Needs Nebula's Stock Mod Zones. Not installed. " + limits).strip()}}


def paste_asset(
    dst_game: str,
    clip_id: str | None = None,
    out_dir: str | None = None,
    check_only: bool = False,
    install_live: bool = False,
    log=print,
    progress=None,
    cancel=None,
) -> dict:
    """Paste a clipboard item into dst_game with automatic compatibility checks & dependency conversion."""
    item = _get_item(clip_id)
    if str(dst_game or "").strip().lower() in ("godot", "godot4", "standalone"):
        base_out = Path(out_dir) if out_dir else (Path(r"D:\zm_bo7_staging\standalone_godot") / item["name"])
        base_out.mkdir(parents=True, exist_ok=True)
        src_path = item.get("path") or ""
        if item["kind"] != "map" or not src_path or not os.path.isfile(src_path):
            return {"ok": False, "error": "Provide a valid editable .map file path to copy & paste into Godot 4 Standalone."}
        from bo7_native.world_compiler import compile_world_room
        from bo7_native.independent_engine_export import export_godot4_project
        wdir = base_out / "_compiled_world"
        compile_world_room(item["name"], src_path, wdir)
        grep = export_godot4_project(wdir, base_out, project_title=f"{item['name']} (Blackwing Standalone)")
        res = {"ok": True, "clip_id": item["id"], "kind": "map", "name": item["name"], "from": item["from"],
               "to": "godot4", "out": str(base_out), "details": grep, "verified_in_game": False}
        (base_out / "clipboard_paste_report.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        return res
    dst = CT.normalize_cod(dst_game)
    compat = CT.check_compatibility(item["kind"], item["from"], dst)
    result = {
        "ok": False,
        "clip_id": item["id"],
        "kind": item["kind"],
        "name": item["name"],
        "from": item["from"],
        "to": dst,
        "compat": compat,
        "check_only": check_only,
        "verified_in_game": False,
        "out": "",
        "details": {},
    }
    if not compat["ok"]:
        result["error"] = "; ".join(compat["warnings"]) or f"{item['kind']} is not compatible with {dst}"
        return result
    if check_only:
        result["ok"] = True
        return result

    base_out = Path(out_dir) if out_dir else (DEFAULT_PASTE_ROOT / f"{item['name']}_{item['from']}_to_{dst}")
    base_out.mkdir(parents=True, exist_ok=True)
    result["out"] = str(base_out)

    k = item["kind"]
    src_path = item.get("path") or ""
    meta = item.get("meta") or {}

    real = _bo3_real_source(item, dst)
    if real:
        result.update(_paste_real_bo3(item, real, base_out, log, progress, cancel))
        compat["conversions"], compat["warnings"] = ["original_model_zone"], [result["details"]["limits"]]
        result["conversion_status"] = "original_asset_zone_package_built_not_installed" if result["ok"] else "original_asset_zone_package_not_complete"
        (Path(result["out"]) / "clipboard_paste_report.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        return result

    if k == "texture":
        if not src_path or not os.path.exists(src_path):
            raise FileNotFoundError(f"Texture source path not found: {src_path!r}")
        import texture_core as TC
        r = TC.process([src_path], str(base_out), options={"target": dst, "prefix": meta.get("prefix", "")})
        result["details"] = {"processed": len(r.get("results") or []) if isinstance(r, dict) else 1}
        result["ok"] = True

    elif k in ("character", "weapon", "model"):
        import cross_porter_core as CP
        os.environ["BW_PORTS_OUT"] = str(base_out)
        if k == "character":
            r = CP.port_character(
                item["name"], item["from"], dst,
                body=src_path or None,
                head=meta.get("head"),
                hands=meta.get("hands"),
                hints=meta.get("hints", item["name"]),
                licence=item.get("licence", "auto"),
            )
            result["details"] = {"port_dir": r.get("out") if isinstance(r, dict) else str(base_out)}
            result["ok"] = bool(r.get("ok", True)) if isinstance(r, dict) else True
            result["conversion_status"] = "target_adapter_exported" if result["ok"] else "target_adapter_failed"
        elif k == "weapon":
            r = CP.port_weapon(
                item["name"], item["from"], dst,
                view=src_path or None,
                world=meta.get("world"),
                gun_key=meta.get("gun_key") or "",
                cls=meta.get("class", "ar"),
                licence=item.get("licence", "auto"),
            )
            result["details"] = {"port_dir": r.get("out") if isinstance(r, dict) else str(base_out)}
            result["ok"] = bool(r.get("ok", True)) if isinstance(r, dict) else True
            result["conversion_status"] = "target_adapter_exported" if result["ok"] else "target_adapter_failed"
        else:
            # Generic models without a target-specific encoder are preserved as
            # source assets, never represented as native game model exports.
            copied = []
            if src_path and os.path.isfile(src_path):
                target_file = base_out / Path(src_path).name
                shutil.copy2(src_path, target_file)
                copied.append(str(target_file))
            elif src_path and os.path.isdir(src_path):
                target_dir = base_out / Path(src_path).name
                shutil.copytree(src_path, target_dir, dirs_exist_ok=True)
                copied.extend(str(p) for p in target_dir.rglob("*") if p.is_file())
            manifest = {
                "schema": "blackwing.preserved_asset_package/1",
                "kind": "model",
                "name": item["name"],
                "from": item["from"],
                "to": dst,
                "source_file": src_path,
                "preserved_files": copied,
                "native_target_export_created": False,
                "conversion_status": "preserved_intermediate_no_target_model_converter",
                "limits": compat["limits"],
                "conversions": compat["conversions"],
                "warnings": compat["warnings"],
                "verified_in_game": False,
                "runtime_status": "unverified_target_runtime",
            }
            (base_out / "paste_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            result["details"] = manifest
            result["ok"] = True
            result["conversion_status"] = manifest["conversion_status"]

    elif k == "map":
        source = Path(src_path).expanduser() if src_path else None
        has_editable_project = bool(source and (
            (source.is_dir() and any(source.rglob("*.map"))) or
            (source.is_file() and source.suffix.casefold() == ".map")
        ))
        if has_editable_project:
            # One shared path handles a single Radiant map or a complete source
            # project. Keep the source read-only and put per-map packages plus the
            # target compatibility report in the selected output folder.
            import bw_batch_convert
            import bw_compat

            project_root = source if source.is_dir() else source.parent
            roots = bw_compat.auto_asset_roots(project_root)
            converted = base_out / "converted_maps"
            batch = bw_batch_convert.convert_project(
                project_root, converted, cancel=cancel, progress=progress,
                dependency_roots=roots,
                selected_maps=[source] if source.is_file() else None,
            )
            rows = batch.get("maps", [])
            failed = [row for row in rows if row.get("status") not in {"converted", "unchanged"}]
            if not rows:
                failed.append({"status": "failed", "error": "No editable Radiant .map files were found in the selected project."})
            registration, registration_error = None, None
            if rows and not failed and not (cancel and cancel()):
                # Stage the one-entry catalog record beside the packages (never in the game
                # folder), so the quick path produces the same registration output as copy_project.
                try:
                    import bw_map_copy_paste
                    meta = batch.get("selector_registration") or bw_compat.selector_registration(
                        project_root, batch.get("selected_map_paths", []))
                    # The catalog entry is named after what the user typed in the tool, not after the
                    # (often temporary or copied) project folder.
                    import re as _re
                    typed = str(item.get("name") or "").strip()
                    typed_id = _re.sub(r"[^a-z0-9_.-]+", "_", typed.casefold()).strip("_.-")
                    if typed_id:
                        meta = dict(meta, id=typed_id, name=typed)
                    registration = bw_map_copy_paste.register_converted(
                        project_root.resolve(), base_out / "staged_registration", converted, batch, meta)
                except Exception as exc:  # noqa: BLE001 - reported, packages are kept
                    registration_error = f"{type(exc).__name__}: {exc}"
            transfer = {
                "schema": "blackwing.cross_game_map_transfer/1",
                "name": item["name"],
                "from": item["from"],
                "to": dst,
                "source_root": str(project_root.resolve()),
                "converted_map_count": len(rows) - len(failed),
                "failed_map_count": len(failed),
                "source_inventory_counts": batch.get("inventory_counts", {}),
                "batch_manifest": str(converted / "batch_manifest.json"),
                "package_directory": str(converted),
                "dependency_roots": [str(Path(root).resolve()) for root in roots],
                "asset_substitutions": [],
                "compatibility": CT.check_compatibility("map", item["from"], dst),
                "delivery": "blackwing_intermediate_packages",
                "destination_native_export_created": False,
                "destination_loadability": "not_verified",
                "runtime_ready": False,
                "verified_in_game": False,
                "source_modified": False,
                "runtime_status": (
                    "blocked_no_verified_native_world_loader" if dst == "bo7" else
                    "target_game_build_and_runtime_not_verified"
                ),
                "failed_maps": failed,
                "staged_registration": {
                    "catalog": str(base_out / "staged_registration" / "data" / "client_state.json") if registration else None,
                    "map_id": ((registration or {}).get("selector_registration") or {}).get("id"),
                    "in_game_menu_visible": False,
                    "installed_to_game": False,
                    "error": registration_error,
                },
            }
            (base_out / "cross_game_map_transfer.json").write_text(
                json.dumps(transfer, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            result["details"] = transfer
            result["ok"] = not failed and not (cancel and cancel())
            result["conversion_status"] = "offline_intermediate_packages" if result["ok"] else "incomplete_or_cancelled"
            if result["ok"] and registration_error:
                result["conversion_status"] = "offline_intermediate_packages_registration_failed"
                result["registration_warning"] = registration_error
            if not result["ok"]:
                result["error"] = ("Conversion was cancelled." if cancel and cancel()
                                   else f"{len(failed)} map package(s) failed; inspect failed_maps in the report.")
        elif dst == "bo7":
            # Offline preservation of BO3/Mod-Tools Radiant map + referenced assets; never fake BO7 native loading.
            collected: dict[str, list[str]] = {
                "maps": [], "prefabs": [], "models": [], "gdt": [],
                "textures": [], "scripts": [], "lighting": [], "collision_nav": [],
            }
            if src_path and os.path.exists(src_path):
                sp = Path(src_path)
                scan_root = sp.parent if sp.is_file() else sp
                ext_buckets = {
                    ".map": "maps", ".gdt": "gdt", ".gsc": "scripts", ".csc": "scripts",
                    ".vision": "lighting", ".ssi": "lighting",
                    ".png": "textures", ".tga": "textures", ".dds": "textures", ".tif": "textures",
                    ".xmodel_export": "models", ".xmodel_bin": "models", ".glb": "models", ".obj": "models", ".fbx": "models",
                    ".navmesh": "collision_nav", ".col": "collision_nav",
                }
                for f in sorted(scan_root.rglob("*")):
                    if not f.is_file():
                        continue
                    ext = f.suffix.lower()
                    if ext == ".map" and "prefab" in str(f).lower():
                        collected["prefabs"].append(str(f))
                    elif ext in ext_buckets:
                        collected[ext_buckets[ext]].append(str(f))
                    if sum(len(v) for v in collected.values()) >= 500:
                        break
            pkg_manifest = {
                "schema": "blackwing_asset_package/1",
                "kind": "map",
                "name": item["name"],
                "from": item["from"],
                "to": "bo7",
                "source_path": src_path,
                "preserved_offline": collected,
                "runtime_ready": False,
                "verified_in_game": False,
                "runtime_blocker": (
                    "BO3 -> BO7 map copy/paste preserves editable Radiant .map, prefabs, models, GDT materials, "
                    "textures, scripts, lighting, and collision/nav data offline only. Playing the pasted world in "
                    "BO7 requires a verified runtime backend that accepts and registers custom geometry, models, "
                    "materials, and collision; the host-map route only launches a BO7 map and does not paste the BO3 world."
                ),
            }
            (base_out / "bo7_offline_map_package.json").write_text(json.dumps(pkg_manifest, indent=2), encoding="utf-8")
            result["details"] = pkg_manifest
            result["ok"] = bool(collected["maps"])
            result["conversion_status"] = "source_inventory_preserved_offline_only" if result["ok"] else "failed_no_editable_map_source"
            if not result["ok"]:
                result["error"] = "No editable Radiant .map file was found. The selected folder was not treated as a converted map."
        elif src_path and os.path.isfile(src_path):
            import studio_2d3d_core as S23
            r = S23.export_map(src_path, dst, log=log)
            result["details"] = {"exports": len(r) if isinstance(r, list) else 1}
            result["ok"] = True
            result["conversion_status"] = "legacy_map_export_created_runtime_unverified"
        else:
            manifest = {"kind": "map", "name": item["name"], "from": item["from"], "to": dst,
                        "note": "A valid editable map source is required; no map was exported.",
                        "verified_in_game": False}
            (base_out / "paste_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            result["details"] = manifest
            result["ok"] = False
            result["error"] = "No supported editable map source was selected. Choose a Radiant .map file or a project folder containing .map files."
            result["conversion_status"] = "failed_no_supported_map_source"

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
        if dst in ("waw", "bo1", "bo2", "iw4x", "iw5", "cod4", "cod2") or (dst == "bo3" and tid == "fx_lighting_maker"):
            r = GT.export(tid, dst, log=log, out=str(base_out))
            result["details"] = {kk: vv for kk, vv in (r or {}).items() if isinstance(vv, (str, int, float, bool))}
            result["out"] = str((r or {}).get("out") or base_out)
            result["ok"] = True
        else:
            r = CT.export_for_target(dst, dry_run=False, log=log)
            result["details"] = r
            result["ok"] = bool(r.get("ok"))

    if "conversion_status" not in result:
        result["conversion_status"] = (
            "target_adapter_exported_runtime_unverified" if result.get("ok")
            else "target_adapter_failed"
        )

    # Optional live install directly into the detected game's mod/scripts folder
    if install_live and result["ok"]:
        inst = CT.install_for_target(dst, staging_dir=result["out"], log=log)
        result["live_install"] = inst

    # Write truthful paste report
    (Path(result["out"]) / "clipboard_paste_report.json").write_text(
        json.dumps(result, indent=2, default=str), encoding="utf-8"
    )
    return result


def copy_and_paste_asset(
    kind: str,
    src_game: str,
    dst_game: str,
    name: str,
    path: str | None = None,
    meta: dict | None = None,
    licence: str = "auto",
    out_dir: str | None = None,
    progress=None,
    cancel=None,
    log=print,
) -> dict:
    """Run the existing clipboard copy and paste steps from one user action."""
    item = copy_asset(kind, src_game, name, path=path, meta=meta, licence=licence)
    result = paste_asset(dst_game, clip_id=item["id"], out_dir=out_dir, log=log,
                         progress=progress, cancel=cancel)
    result["quick_transfer"] = True
    result["clipboard_item"] = item
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Blackwing Unified Cross-Game Copy & Paste System")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pc = sub.add_parser("copy", help="Copy an asset/item into the cross-game clipboard")
    pc.add_argument("--kind", required=True, choices=SUPPORTED_KINDS)
    pc.add_argument("--from", dest="src", required=True)
    pc.add_argument("--name", required=True)
    pc.add_argument("--path", default=None)
    pc.add_argument("--meta", default="{}")
    pc.add_argument("--licence", default="auto")

    qa = sub.add_parser("transfer", help="Copy and paste one asset in a single offline staging operation")
    qa.add_argument("--kind", required=True, choices=SUPPORTED_KINDS)
    qa.add_argument("--from", dest="src", required=True)
    qa.add_argument("--to", required=True)
    qa.add_argument("--name", required=True)
    qa.add_argument("--path", default=None)
    qa.add_argument("--meta", default="{}")
    qa.add_argument("--licence", default="auto")
    qa.add_argument("--out", default=None)

    pp = sub.add_parser("paste", help="Paste from the cross-game clipboard into a target CoD")
    pp.add_argument("--to", required=True)
    pp.add_argument("--id", default=None)
    pp.add_argument("--out", default=None)
    pp.add_argument("--check-only", action="store_true")
    pp.add_argument("--install", action="store_true", help="Install pasted files directly into the detected game folder")

    sub.add_parser("list", help="List clipboard items")
    sub.add_parser("clear", help="Clear clipboard")

    args = ap.parse_args(argv)
    if args.cmd == "copy":
        meta = json.loads(args.meta) if args.meta else {}
        it = copy_asset(args.kind, args.src, args.name, path=args.path, meta=meta, licence=args.licence)
        print(json.dumps(it, indent=2))
        return 0
    if args.cmd == "transfer":
        meta = json.loads(args.meta) if args.meta else {}
        r = copy_and_paste_asset(args.kind, args.src, args.to, args.name, path=args.path,
                                 meta=meta, licence=args.licence, out_dir=args.out)
        print(json.dumps(r, indent=2, default=str))
        return 0 if r["ok"] else 1
    if args.cmd == "list":
        print(json.dumps(list_clipboard(), indent=2))
        return 0
    if args.cmd == "clear":
        clear_clipboard()
        print("Clipboard cleared.")
        return 0
    r = paste_asset(args.to, clip_id=args.id, out_dir=args.out, check_only=args.check_only, install_live=args.install)
    print(json.dumps(r, indent=2, default=str))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
