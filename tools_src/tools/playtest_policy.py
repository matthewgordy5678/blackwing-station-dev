"""Install policy for the Blackwing Playtest Center. Pure text/file inspection: nothing here runs a script.

Permanent rule (owner, 2026-12): never bypass publisher signatures, anti-cheat or protected engine interfaces.
Stock Mod Zones admits zones "except the publisher signature", so any package that needs it, ships a loader
DLL, or ships custom zone files is refused. There is NO override and NO "already installed" exemption: an
unsupported loader being present on the PC does not make a package supported.

A package is installable only when every rule below passes. Each refusal carries a code, so the window can
explain it and tests can assert it. Project-owned standalone (Godot) projects never touch the game folder
and are handled by playtest_library, not by this install policy.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path, PurePosixPath

SCRIPT_SUFFIXES = {".ps1", ".psm1", ".cmd", ".bat", ".vbs", ".js", ".wsf", ".py", ".sh"}
EXECUTABLE_SUFFIXES = {".dll", ".exe", ".sys", ".asi", ".msi", ".scr", ".com", ".so", ".dylib"}
# keys that only exist for the unsigned zone-admission route (Stock Mod Zones README, "For mod authors")
UNSIGNED_ROUTE_KEYS = {"zone_load", "zone_maps", "zone_with", "zone_parent_swap", "own_map", "collision_tiles_off",
                       "zombies_host_maps", "smz_module", "native", "native_replaces"}
BLOCKED_REQUIREMENTS = {"stock_mod_zones"}
FOLDER_RE = re.compile(r"^(bw_[a-z0-9_]+|blackwing_[a-z0-9_]+)$")
PROTECTED_FOLDERS = {"stock_mod_zones", "blackwing_menu", "blackwing_hud", "blackwing_minimap"}
LOADER_NAMES = ("d3dcompiler_47.dll", "pdh.dll", "hid.dll", "tbs.dll", "ztron_share.dll", "mscms.dll", "wer.dll",
                "winmm.dll", "ncrypt.dll", "mfplat.dll", "iphlpapi.dll")

# installer-script behaviours that are never acceptable for a button-press install
_BLOCKING_PATTERNS = {
    "network_access": r"(?i)\b(invoke-webrequest|invoke-restmethod|start-bitstransfer|downloadstring|downloadfile|webclient|"
                      r"net\.sockets|iwr|curl|wget)\b",
    "dynamic_code": r"(?i)\b(invoke-expression|iex|add-type|frombase64string|\[scriptblock\]::create|-encodedcommand)\b",
    "starts_processes": r"(?i)\b(start-process|invoke-item|start-job|\[diagnostics\.process\]|saps)\b",
    "registry_access": r"(?i)(\bhk(lm|cu|cr)\s*:|new-itemproperty|set-itemproperty|reg\s+add|reg\.exe)",
    "scheduled_tasks": r"(?i)\b(schtasks|register-scheduledtask|new-scheduledtask)\b",
    "execution_policy_change": r"(?i)\bset-executionpolicy\b",
    "defender_or_firewall": r"(?i)\b(add-mppreference|set-mppreference|netsh|new-netfirewallrule)\b",
}
_WARNING_PATTERNS = {
    "switches_other_mods_off": r"(?i)set-othersoff|others_off",
    "prompts_for_input": r"(?i)\bread-host\b",
    "removes_recursively": r"(?i)remove-item[^\n]*-recurse",
}


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def audit_installer_text(text: str) -> dict:
    """Static audit of a script's TEXT. Comment-only lines are ignored so a note cannot trigger or hide a finding."""
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    blocked = sorted(k for k, rx in _BLOCKING_PATTERNS.items() if re.search(rx, code))
    warnings = sorted(k for k, rx in _WARNING_PATTERNS.items() if re.search(rx, code))
    low = code.lower()
    touched = sorted(n for n in LOADER_NAMES if n in low)
    if touched:
        blocked.append("touches_loader_files")
    return {"blocked": sorted(set(blocked)), "warnings": warnings, "loader_files_named": touched}


def _read_manifest(root: Path):
    p = root / "files" / "files.json"
    if not p.is_file():
        return None, "files/files.json is missing"
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not isinstance(data.get("files"), list):
            return None, "files/files.json has no file list"
        return data, None
    except (OSError, ValueError) as exc:
        return None, f"files/files.json is unreadable: {exc}"


def _manifest_coverage(root, manifest, refuse):
    """Every file the installer can copy must be named and hashed; the installer script is covered by audit."""
    listed = {str(r.get("path", "")).replace("\\", "/"): str(r.get("sha256", "")).upper() for r in manifest["files"]}
    files_dir = root / "files"
    on_disk = sorted(p.relative_to(files_dir).as_posix() for p in files_dir.rglob("*") if p.is_file())
    unlisted = [p for p in on_disk if p != "files.json" and p not in listed]
    for p in unlisted:
        suffix = PurePosixPath(p).suffix.lower()
        if suffix in SCRIPT_SUFFIXES or suffix in EXECUTABLE_SUFFIXES:
            refuse("script_or_binary_not_in_manifest", f"{p} is not covered by files.json, so its contents are unverified")
        else:
            refuse("file_not_in_manifest", f"{p} is not covered by files.json")
    for p, digest in listed.items():
        fp = files_dir / p
        if not fp.is_file():
            refuse("listed_file_missing", p)
        elif not re.fullmatch(r"[0-9A-F]{64}", digest) or sha256_file(fp) != digest:
            refuse("hash_mismatch", p)
    return listed, on_disk, unlisted


def _signature_rule(files_dir, on_disk, refuse):
    """No loader, no executable payloads, no unsigned-zone route, no custom zone files. No exemptions."""
    for p in on_disk:
        if PurePosixPath(p).suffix.lower() in EXECUTABLE_SUFFIXES:
            refuse("executable_payload", f"{p}: packages may not ship DLL/EXE files")
    zone_files = [p for p in on_disk if PurePosixPath(p).suffix.lower() == ".ff"]
    if zone_files:
        refuse("custom_zone_files", f"{len(zone_files)} custom .ff zone file(s) need the unsigned-zone route (first: {zone_files[0]})")
    if any(p.startswith("stock_mod_zones_by_its_maker/") for p in on_disk):
        refuse("ships_stock_mod_zones", "the package carries its own Stock Mod Zones loader")
    routed = set()
    mods_dir = files_dir / "mods"
    for mj in (sorted(mods_dir.glob("*/mod.json")) if mods_dir.is_dir() else []):
        rel = mj.relative_to(files_dir).as_posix()
        try:
            j = json.loads(mj.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            j = None
        if not isinstance(j, dict):
            refuse("mod_json_unreadable", rel)
            continue
        hit = {str(x) for x in (j.get("requires") or [])} & BLOCKED_REQUIREMENTS
        if hit:
            routed.add(mj.parent.name)
            refuse("requires_blocked_loader", f"{mj.parent.name} requires {sorted(hit)[0]}")
        keys = UNSIGNED_ROUTE_KEYS & set(j)
        if keys:
            routed.add(mj.parent.name)
            refuse("unsigned_zone_route_keys", f"{mj.parent.name} uses {sorted(keys)[0]}")
    return len(zone_files), sorted(routed)



def _ownership_rule(files_dir, manifest, refuse):
    """It may only add project-owned folders, declare every folder it adds, and never overwrite a protected one."""
    declared = {str(f) for f in manifest.get("folders", [])}
    for name in sorted(declared):
        if name in PROTECTED_FOLDERS:
            refuse("protected_folder", f"{name} belongs to another tool and is never overwritten")
        elif not FOLDER_RE.match(name):
            refuse("folder_not_project_owned", f"{name} is not a bw_* / blackwing_* folder")
    mods_dir = files_dir / "mods"
    for sub in (sorted(mods_dir.iterdir()) if mods_dir.is_dir() else []):
        if not sub.is_dir():
            continue
        if not FOLDER_RE.match(sub.name):
            refuse("folder_not_project_owned", f"mods/{sub.name} is not a bw_* / blackwing_* folder")
        elif sub.name not in declared:
            refuse("folder_not_declared", f"mods/{sub.name} is in the package but not declared in files.json 'folders'")


def evaluate_staged(stage_root) -> dict:
    """Decide whether an extracted package may be installed. Never executes anything in it."""
    root = Path(stage_root)
    refusals, warnings = [], []

    def refuse(code, detail):
        refusals.append({"code": code, "detail": detail})

    manifest, err = _read_manifest(root)
    if err:
        refuse("manifest_missing_or_unreadable", err)
        return {"allowed": False, "refusals": refusals, "warnings": warnings, "facts": {}}
    files_dir = root / "files"
    listed, on_disk, unlisted = _manifest_coverage(root, manifest, refuse)
    audit = {"blocked": [], "warnings": [], "loader_files_named": []}
    installer = files_dir / "install.ps1"
    if not installer.is_file():
        refuse("installer_missing", "files/install.ps1 is missing")
    else:
        audit = audit_installer_text(installer.read_text(encoding="utf-8-sig", errors="replace"))
        for code in audit["blocked"]:
            refuse("installer_" + code, "install.ps1 contains behaviour that is not allowed for a one-button install")
        warnings += ["installer: " + w for w in audit["warnings"]]
    zones, routed = _signature_rule(files_dir, on_disk, refuse)
    _ownership_rule(files_dir, manifest, refuse)
    facts = {"files_on_disk": len(on_disk), "files_listed": len(listed), "unlisted": unlisted, "zone_files": zones,
             "routed_mods": routed, "installer_audit": audit}
    return {"allowed": not refusals, "refusals": refusals, "warnings": warnings, "facts": facts}


_PLAIN = {
    "custom_zone_files": "it needs custom zone files that only load through the unsigned-zone route",
    "ships_stock_mod_zones": "it brings its own Stock Mod Zones loader",
    "requires_blocked_loader": "a mod in it requires Stock Mod Zones",
    "unsigned_zone_route_keys": "a mod in it uses settings that only exist for the unsigned-zone route",
    "script_or_binary_not_in_manifest": "a script is not covered by the file list, so it cannot be verified",
    "file_not_in_manifest": "a file is not covered by the file list",
    "executable_payload": "it contains a DLL/EXE",
    "hash_mismatch": "a file does not match its recorded hash",
    "listed_file_missing": "a listed file is missing",
    "folder_not_project_owned": "it would add a folder that is not a Blackwing folder",
    "folder_not_declared": "it adds a folder the package does not declare",
    "protected_folder": "it would overwrite a protected folder",
    "installer_missing": "it has no installer script",
}


def explain(decision: dict) -> str:
    """Plain-language summary for the window."""
    if decision["allowed"]:
        return "This package passes the install policy."
    codes = []
    for r in decision["refusals"]:
        if r["code"] not in codes:
            codes.append(r["code"])
    lines = ["This package cannot be installed:"]
    lines += ["  - " + _PLAIN.get(c, c.replace("_", " ")) for c in codes]
    lines.append("Nothing was changed.")
    return "\n".join(lines)

