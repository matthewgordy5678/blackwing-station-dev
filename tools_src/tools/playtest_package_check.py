"""Read-only preflight for a staged Blackwing play-test ZIP. Never extracts, installs, or runs anything.

    py -3.12 tools/playtest_package_check.py PLAYTEST_NACHT.zip [--json] [--no-crc]

Checks (each reported separately; nothing is inferred):
  * archive integrity: opens, unique names, no absolute / '..' paths, full CRC scan (unless --no-crc)
  * files/files.json: every listed file exists in the archive and its SHA-256 matches; extras are listed
  * installer facts read from install.ps1 TEXT: whether it auto-targets a real game folder by default,
    whether it refuses to run while BO7 runs, whether it accepts an explicit -Game folder
  * what the package itself says about its status (two_players_tested, memory_gb)
A pass means "the files are intact and as listed". It is NOT evidence that the package loads or plays in BO7.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
import zlib
from pathlib import PurePosixPath

SCHEMA = "blackwing.playtest_package_check/1"
_CHUNK = 1024 * 1024


def _unsafe(name: str) -> str | None:
    p = PurePosixPath(name.replace("\\", "/"))
    if p.is_absolute() or re.match(r"^[A-Za-z]:", name):
        return "absolute path"
    if ".." in p.parts:
        return "path traversal"
    return None


def _sha256(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> str:
    h = hashlib.sha256()
    with archive.open(info) as stream:
        for chunk in iter(lambda: stream.read(_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def installer_facts(text: str) -> dict:
    """Facts read from install.ps1 source text. The script is never executed."""
    low = text.lower()
    scans_drives = "get-psdrive" in low
    return {
        "auto_detects_game_folder": scans_drives,
        "targets_real_game_by_default": scans_drives and bool(re.search(r"\[string\]\$game\s*=\s*[\"']{2}", text, re.I)),
        "accepts_explicit_game_folder": bool(re.search(r"param\s*\([^)]*\$game", text, re.I | re.S)),
        "refuses_while_bo7_runs": "cod25-cod" in low and "get-process" in low,
        "has_remove_switch": "$remove" in low,
        "changes_other_mods_state": "set-othersoff" in low or "others_off" in low,
        "prompts_for_input": "read-host" in low,
        "bypasses_execution_policy_in_launcher": False,  # filled in by check() from INSTALL.cmd
    }


def _check_manifest(archive, by_name, names, prefix, hash_files, report):
    info = by_name.get(prefix + "files/files.json")
    if not info:
        report["problems"].append("files/files.json is missing, so file hashes cannot be checked")
        return
    try:
        manifest = json.loads(archive.read(info).decode("utf-8-sig"))
        listed = manifest.get("files", [])
        if not isinstance(listed, list):
            raise ValueError("'files' is not a list")
    except (ValueError, UnicodeError, AttributeError) as exc:
        report["problems"].append(f"files/files.json is unreadable: {exc}")
        return
    report["package_claims"] = {k: manifest.get(k) for k in ("title", "version", "two_players_tested", "memory_gb", "way")
                                if k in manifest}
    if manifest.get("two_players_tested") is not True:
        report["warnings"].append("package states two-player play is NOT tested")
    missing, mismatched, corrupt, ok, listed_paths = [], [], [], 0, set()
    for row in listed:
        rel = str(row.get("path", "")).replace("\\", "/")
        listed_paths.add(prefix + "files/" + rel)
        entry = by_name.get(prefix + "files/" + rel)
        if not entry:
            missing.append(rel)
        elif hash_files:
            try:
                digest = _sha256(archive, entry)
            except (zipfile.BadZipFile, OSError, zlib.error, EOFError):
                # Corrupt member data is a finding, not a reason to abort the whole report.
                corrupt.append(rel)
                continue
            if digest != str(row.get("sha256", "")).upper():
                mismatched.append(rel)
            else:
                ok += 1
    extras = [n for n in names if n.startswith(prefix + "files/") and not n.endswith("/")
              and n not in listed_paths and n != prefix + "files/files.json"]
    report["manifest"] = {"listed": len(listed), "hash_verified": ok, "hashes_checked": hash_files,
                          "missing": missing[:50], "missing_count": len(missing),
                          "mismatched": mismatched[:50], "mismatched_count": len(mismatched),
                          "unreadable": corrupt[:50], "unreadable_count": len(corrupt),
                          "unlisted_files_count": len(extras), "unlisted_files_sample": extras[:20]}
    if missing:
        report["problems"].append(f"{len(missing)} listed file(s) are missing from the archive")
    if mismatched:
        report["problems"].append(f"{len(mismatched)} file(s) do not match their listed SHA-256")
    if corrupt:
        report["problems"].append(f"{len(corrupt)} file(s) are corrupt inside the archive (bad CRC or data)")
    if extras:
        report["warnings"].append(f"{len(extras)} file(s) are in the archive but not in files.json (unverified)")


def check(zip_path: str, crc: bool = True, hash_files: bool = True) -> dict:
    report = {"schema": SCHEMA, "zip": str(zip_path), "problems": [], "warnings": [],
              "integrity": "unchecked", "manifest": {}, "installer": {}, "package_claims": {},
              "live_verified": False, "playable_claim": "none"}
    try:
        archive = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as exc:
        report["integrity"] = "failed"
        report["problems"].append(f"cannot open archive: {exc}")
        return report
    with archive:
        infos = archive.infolist()
        names = [i.filename for i in infos]
        report["entries"] = len(infos)
        if len(names) != len(set(names)):
            report["problems"].append("duplicate entry names in archive")
        for n in names:
            why = _unsafe(n)
            if why:
                report["problems"].append(f"unsafe entry '{n}': {why}")
        report["crc_scanned"] = bool(crc)
        if crc:
            bad = archive.testzip()
            if bad:
                report["problems"].append(f"CRC failure at '{bad}'")
        else:
            report["warnings"].append("CRC scan skipped; internal integrity not verified")
        tops = {n.split("/")[0] for n in names if n}
        prefix = (next(iter(tops)) + "/") if len(tops) == 1 else ""
        by_name = {i.filename: i for i in infos}
        _check_manifest(archive, by_name, names, prefix, hash_files, report)
        installer = by_name.get(prefix + "files/install.ps1")
        launcher = by_name.get(prefix + "INSTALL.cmd")
        if installer:
            facts = installer_facts(archive.read(installer).decode("utf-8-sig", errors="replace"))
            if launcher:
                text = archive.read(launcher).decode("utf-8-sig", errors="replace").lower()
                facts["bypasses_execution_policy_in_launcher"] = "executionpolicy bypass" in text
            report["installer"] = facts
            if facts["targets_real_game_by_default"]:
                report["warnings"].append("INSTALL auto-detects and changes the real game folder; only exercise it on a "
                                          "disposable fake game root via files/install.ps1 -Game <folder>")
            if not facts["refuses_while_bo7_runs"]:
                report["problems"].append("installer does not check that BO7 is closed")
            if facts["changes_other_mods_state"]:
                report["warnings"].append("installer switches other Kronos mods off (REMOVE restores them)")
        else:
            report["warnings"].append("no files/install.ps1 found; installer behaviour not assessed")
    report["integrity"] = "failed" if report["problems"] else "ok"
    report["note"] = ("Intact and as listed. This is offline package integrity only; it does not show the map "
                      "loads or plays in BO7." if report["integrity"] == "ok"
                      else "Do not hand this package out until the problems are fixed.")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("zip")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-crc", action="store_true")
    a = ap.parse_args(argv)
    rep = check(a.zip, crc=not a.no_crc)
    if a.json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"{rep['integrity'].upper()}  {a.zip}")
        m = rep.get("manifest", {})
        if m:
            print(f"  files: {m['hash_verified']}/{m['listed']} hash-verified, {m['missing_count']} missing, "
                  f"{m['mismatched_count']} mismatched, {m['unlisted_files_count']} unlisted")
        for p in rep["problems"]:
            print("  PROBLEM:", p)
        for w in rep["warnings"]:
            print("  warning:", w)
        print("  " + rep.get("note", ""))
    return 0 if rep["integrity"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())

