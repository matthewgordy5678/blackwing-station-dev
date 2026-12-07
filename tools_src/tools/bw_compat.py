"""Shared, evidence-based BO3/BO7 compatibility helpers for Blackwing tools.

This extends bw_target rather than inventing a second target contract. It is
stdlib-only and never claims offline conversion is native BO7 loading.
"""
from __future__ import annotations
import json, re
from pathlib import Path
import bw_target

SDK_VERSION = "1.0.0"
STATUS = ("working", "partial", "blocked", "unverified", "not_applicable")

def detect_asset(path: str | Path) -> dict:
    p=Path(path); ext=p.suffix.casefold()
    groups={
      "map_source": {".map"}, "model": {".xmodel_export", ".semodel", ".obj", ".fbx", ".glb", ".gltf"},
      "texture": {".png", ".tga", ".dds", ".iwi", ".tif", ".tiff", ".jpg", ".jpeg"},
      "material": {".gdt", ".material"}, "animation": {".xanim_export", ".seanim", ".anim"},
      "script": {".gsc", ".csc", ".lua"}, "sound": {".wav", ".mp3", ".flac", ".ogg", ".sound", ".aliases"},
      "collision": {".colmap", ".aabb", ".collision"}, "navigation": {".nav", ".navmesh"},
      "compiled_archive": {".ff", ".xpak", ".zone", ".szc"}}
    for kind, exts in groups.items():
        if ext in exts: return {"path":str(p),"format":ext.lstrip("."),"kind":kind,"recognized":True}
    return {"path":str(p),"format":ext.lstrip("."),"kind":"unknown","recognized":False}

def discover_project(root: str | Path) -> dict:
    root=Path(root).resolve(strict=True); assets=[]
    if root == Path(root.anchor):
        raise ValueError("Refusing to index a filesystem root. Select a specific game project folder instead.")
    for p in root.rglob("*"):
        if not p.is_file() or any(x.casefold() in {".git","node_modules","cache","build","compiled"} for x in p.parts): continue
        row=detect_asset(p)
        if row["recognized"]: assets.append(row)
    counts={}
    for a in assets: counts[a["kind"]]=counts.get(a["kind"],0)+1
    return {"root":str(root),"assets":assets,"counts":counts,"maps":[a["path"] for a in assets if a["kind"]=="map_source"]}

def auto_asset_roots(source_root: str | Path) -> list[str]:
    """Find configured BO3 project/Mod Tools roots without prompting for each import."""
    candidates=[]
    for key in ("BW_BO3_ASSET_ROOT", "BW_BO3_PROJECT", "BW_BO3_TOOLS_ROOT"):
        value=__import__("os").environ.get(key)
        if value: candidates.extend(value.split(";"))
    try:
        import bw_paths
        project=bw_paths.get("bo3_project")
        if project: candidates.append(project)
        # Game and Mod Tools roots can contain hundreds of thousands of files.
        # Index only known asset-bearing subfolders instead of walking the whole
        # installation (which previously could include a drive root by accident).
        for key, folders in (
            # art_assets holds Treyarch's shipped texture library and GDTs (t6_legacy, material_library):
            # that is where stock materials such as core_* live, so it must be searched, but only its
            # asset-bearing subfolders (never a drive or install root).
            ("bo3_tools_root", ("map_source", "raw", "zone_source", "usermaps", "source_data", "texture_assets", "model_export", "sound_assets",
                                "art_assets/t6_legacy/texture_assets", "art_assets/material_library")),
            ("bo3_root", ("sound_assets", "raw", "texture_assets", "model_export")),
        ):
            value=bw_paths.get(key)
            if value:
                base=Path(value).expanduser()
                matches=[base/name for name in folders if (base/name).is_dir()]
                candidates.extend(str(p) for p in matches)
                # A configured path may itself be a narrow asset directory.
                if not matches and base.is_dir() and base.name.casefold() in {x.casefold() for x in folders}:
                    candidates.append(str(base))
    except Exception:
        pass
    root=Path(source_root).resolve()
    # Add the asset-bearing folders themselves, never their broad ancestor.
    for parent in [root,*root.parents]:
        for name in ("source_data","texture_assets","model_export","art_src","scripts","zone_source","map_source"):
            asset_dir=parent/name
            if asset_dir.is_dir(): candidates.append(str(asset_dir))
    out=[]; seen=set()
    for item in candidates:
        try: p=Path(item).expanduser().resolve(strict=True)
        except (OSError,TypeError): continue
        if not p.is_dir() or str(p).casefold()==str(root).casefold(): continue
        # Never treat a volume root (C:\, D:\, or /) as an asset search root.
        if p == Path(p.anchor): continue
        key=str(p).casefold()
        if key not in seen:
            seen.add(key); out.append(str(p))
    return out

def selector_registration(source_root: str | Path, map_names=None) -> dict:
    """Create honest Zombies selector metadata for one imported source project.

    This is a catalog record only. It never claims that an in-game menu hook or
    native loading backend exists, and it never converts a room batch into 197
    separate selectable maps.
    """
    root=Path(source_root).resolve()
    names=list(map_names or [])
    # A folder containing exactly one source map should use that map's title.
    # Multi-room projects keep the project-folder title as one entry.
    raw=(Path(str(names[0])).stem if len(names)==1 and Path(str(names[0])).suffix else root.name).strip() or "imported_map"
    known={"blackwing_station":"Blackwing Station", "mustafar":"Mustafar"}
    key=raw.casefold().replace(" ","_")
    name=next((v for k,v in known.items() if k in key), " ".join(x.capitalize() for x in re.split(r"[_\-. ]+",raw) if x) or "Imported BO3 Map")
    ident=re.sub(r"[^a-z0-9_.-]+","_",name.casefold()).strip("_.-") or "imported_map"
    galaxy=any(token in (raw+" "+name).casefold() for token in ("mustafar","blackwing","star wars","battlefront","naboo","tantive","exegol"))
    style="Blackwing Galaxy" if galaxy else "BO2 World"
    return {"schema":"blackwing.selector_registration/1", "id":ident, "name":name,
      "source_root":str(root), "original_map_names":names or [name],
      "world":"Galaxy" if galaxy else "Earth", "selector":"galaxy" if galaxy else "earth",
      "menu_styles":["BO1 Classic",style], "selectable":True,
      "session_options":{"solo":True,"private_coop":True},
      "preserves_official_maps":True, "artwork_path":None,
      "host_map_mode":{"status":"not_configured","launch_api_verified":False},
      "original_map_mode":{"status":"blocked_no_verified_native_loader","launch_api_verified":False},
      "playable":False,"native_loading_verified":False,
      "in_game_menu_visible":False,"restart_required":False,
      "status":"catalog metadata prepared; in-game registration and launch are unverified"}

def translate_script_report(path: str | Path, target="bo7") -> dict:
    spec=bw_target.validate_target(target); p=Path(path)
    # Preserve source bytes. No semantics-preserving GSC/CSC-to-Lua translator
    # is verified; recognized calls are reported for a human/tool adapter.
    text=p.read_text(encoding="utf-8",errors="replace")
    calls=sorted(set(re.findall(r"(?im)^\s*(?:level|self|player)\s+\.\s*([A-Za-z_]\w*)\s*\(",text)))
    return {"source":str(p),"source_format":p.suffix.lower().lstrip("."),"target":spec.name,
      "status":"partial" if spec.name=="bo7" else "unverified",
      "translated":False,"preserved_source":True,"detected_calls":calls,
      "limitations":["No verified semantics-preserving GSC/CSC-to-BO7 Lua/GSC translator is available; source preserved unchanged."]}

def scan_gsc_functions(path: str | Path, catalog_path: str | Path | None = None) -> dict:
    """Identify callable symbols and only label an equivalent when cataloged with evidence."""
    p=Path(path); text=p.read_text(encoding="utf-8",errors="replace")
    catalog=Path(catalog_path) if catalog_path else Path(__file__).resolve().parents[1]/"data"/"gsc_translation_catalog.json"
    try: entries=json.loads(catalog.read_text(encoding="utf-8-sig")).get("mappings",{})
    except (OSError,ValueError): entries={}
    # Collect member calls and bare calls; remove likely declarations and language constructs.
    ignore={"if","while","for","switch","function","thread","wait","return","isdefined","sizeof"}
    calls=set()
    for match in re.finditer(r"(?<![\w])(?:(?:level|self|player|util|array|maps|zm)\s*\.\s*)?([A-Za-z_]\w*)\s*\(",text,re.I):
        name=match.group(1)
        if name.casefold() not in ignore: calls.add(name)
    rows=[]
    for name in sorted(calls,key=str.casefold):
        item=entries.get(name) or entries.get(name.casefold())
        verified=bool(isinstance(item,dict) and item.get("target_symbol") and item.get("evidence"))
        rows.append({"source_symbol":name,"status":"verified_equivalent" if verified else "unsupported_or_unverified",
          "target_symbol":item.get("target_symbol") if verified else None,"evidence":item.get("evidence") if verified else None})
    return {"source":str(p),"functions":rows,"translated":False,"source_preserved":True,
      "translation_catalog":str(catalog),"unsupported_count":sum(x["status"]!="verified_equivalent" for x in rows),
      "note":"No source rewriting is performed until an evidence-backed mapping exists and has a dedicated test."}

def audit_registry(registry_dir: str | Path, tools_dir: str | Path) -> dict:
    reg=Path(registry_dir); tools=Path(tools_dir); rows=[]
    for f in sorted(reg.glob("*.json")):
        try: d=json.loads(f.read_text(encoding="utf-8-sig"))
        except Exception as e:
            rows.append({"id":f.stem,"registry":f.name,"error":str(e),"bo3":"unverified","bo7":"unverified"}); continue
        src=tools.parent / str(d.get("script","")); text=""
        if src.is_file():
            try: text=src.read_text(encoding="utf-8",errors="ignore")
            except OSError: pass
        has_target=bool(re.search(r"bw_target|--target|add_target_arg",text))
        # Existing Studio-wide game_targets is the primary multi-game UI and
        # backend contract. Keep its broader game list intact.
        has_game_targets=bool(re.search(r"game_targets|\bGT\.(?:keys_for|labels_for|support|export)",text))
        target_selectable = has_target or has_game_targets
        support={}
        try:
            import game_targets as GT
            for game in ("bo3","bo7"):
                value=GT.support(str(d.get("id",f.stem)),game)
                support[game]=value or "not_catalogued"
        except Exception:
            support={"bo3":"unverified","bo7":"unverified"}
        rows.append({"id":d.get("id",f.stem),"name":d.get("name",f.stem),"script":str(d.get("script","")),
          "script_exists":src.is_file(),"target_selectable":target_selectable,
          "target_api":"bw_target" if has_target else ("game_targets" if has_game_targets else "none"),
          "bo3":support["bo3"],"bo7":support["bo7"],
          "note":"Target selection is present; feature support follows the existing game_targets capability catalog." if target_selectable else "No shared target adapter detected; per-feature compatibility remains unaudited."})
    return {"sdk_version":SDK_VERSION,"registry_count":len(rows),"audited_count":len(rows),
      "target_selectable_count":sum(bool(r.get("target_selectable")) for r in rows),"tools":rows,
      "target_contracts":{n:{"formats":list(bw_target.validate_target(n).output_formats),"notes":list(bw_target.validate_target(n).notes)} for n in bw_target.target_names()},
      "native_bo7_loading":"unverified; no supported custom model/material/world geometry registration demonstrated"}

