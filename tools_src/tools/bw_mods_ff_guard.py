# owner: Claude 10 (ALLEN-SALVAGE-141 idea 1, 2026-12-07)
r"""Mods fastfile guard. OFFLINE, READ-ONLY: reads the first 0xE0 bytes of each .ff and writes nothing.

    py -3.12 tools\bw_mods_ff_guard.py                    every .ff in every ENABLED kronos\mods\<mod>\ (all subfolders)
    py -3.12 tools\bw_mods_ff_guard.py --all              disabled mods too
    py -3.12 tools\bw_mods_ff_guard.py <folder> [...]     also these package folders (e.g. a staged package before arm)
    options: --mods-dir / --mods-json (default: bw_probe_session's live paths), --json

Why: a .ff that is not a BO7 fastfile stops BO7 at load. Allen's BO7_ModTools wrote its own "KRN7" container (gscc + text,
no fastfile header, no assets, no Oodle) as <mod>.ff, and BO7 stopped with 0x1338 (ALLEN-SALVAGE-141). This guard catches
that before BO7 starts.

A .ff is OK when its 0xE0-byte DB_FFHeader parses with tools\re\bo7_ff_reader.parse_header: magic "IWff?100" (byte 4 = the
platform letter, ours are 'a') and header version 0x19 (BO6 / BO7). All 24 installed mod .ff files were OK on 2026-12-07.
Per file:
  OK         IWff?100, header version 0x19
  FAIL       empty, shorter than the 0xE0-byte header, wrong magic (shows the first 4 bytes, e.g. "KRN7"), another header
             version, or unreadable
Enabled = the mods.json "enabled" value; a mod folder without a key counts as ON (as in Kronos, see bw_gscc_guard.py).
Exit 0 = no FAIL, 1 = any FAIL, 2 = usage error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, Iterable, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "re"))
import bo7_ff_reader as F  # noqa: E402  (the header test; stdlib only)

HEADER = 0xE0
Row = Tuple[str, str, str]   # (check, PASS|FAIL, detail), the pre-live gate's row shape


def default_paths() -> Tuple[str, str]:
    try:
        import bw_probe_session as P
        return P.MODS_DIR, P.MODS_JSON
    except Exception:  # noqa: BLE001 - a plain default when the session tool is not there
        k = os.path.join(r"C:\BO7 Kronos", "cod25", "kronos")
        return os.path.join(k, "mods"), os.path.join(k, "mods.json")


def check_file(path: str) -> Tuple[str, str]:
    """('OK' | 'FAIL', detail) for one .ff"""
    try:
        with open(path, "rb") as f:
            b = f.read(HEADER)
    except OSError as e:
        return "FAIL", "unreadable: %s" % e
    if not b:
        return "FAIL", "empty file (0 bytes): not a BO7 fastfile"
    if b[:4] != b"IWff":
        shown = b[:4].decode("ascii", "replace") if all(32 <= c < 127 for c in b[:4]) else b[:4].hex()
        return "FAIL", "not a BO7 fastfile: starts with %r, not 'IWff' (a homemade container such as Allen's 'KRN7' stops BO7 at load)" % shown
    try:
        h = F.parse_header(b)
    except ValueError as e:
        return "FAIL", "IWff header rejected: %s" % e
    return "OK", "IWff%s100, header version 0x%x, %s" % (chr(b[4]), h["header_version"], _size(path))


def _size(path: str) -> str:
    try:
        return "%.1f MB" % (os.path.getsize(path) / 1048576.0)
    except OSError:
        return "size ?"


def ff_files(folder: str) -> List[str]:
    out = []
    for root, _dirs, files in os.walk(folder):
        out += [os.path.join(root, n) for n in files if n.lower().endswith(".ff")]
    return sorted(out)


def mod_folders(mods_dir: str, mods_json: Optional[str], include_disabled: bool = False) -> Tuple[List[str], List[str]]:
    """(checked mod names, skipped disabled names)"""
    enabled: Dict[str, bool] = {}
    if mods_json:
        try:
            with open(mods_json, encoding="utf-8-sig") as f:
                enabled = (json.load(f) or {}).get("enabled", {}) or {}
        except (OSError, ValueError):
            enabled = {}
    names = sorted(n for n in os.listdir(mods_dir) if os.path.isdir(os.path.join(mods_dir, n))) if os.path.isdir(mods_dir) else []
    on = [n for n in names if include_disabled or enabled.get(n, True)]
    return on, [n for n in names if n not in on]


def scan(mods_dir: str, mods_json: Optional[str], extra: Iterable[str] = (), include_disabled: bool = False,
         only: Optional[Iterable[str]] = None) -> Dict[str, object]:
    """every .ff of the enabled mods (or of `only`, a list of mod names) plus the `extra` package folders"""
    if only is not None:
        names, skipped = sorted(set(only)), []
    else:
        names, skipped = mod_folders(mods_dir, mods_json, include_disabled)
    rows = []
    for n in names:
        for p in ff_files(os.path.join(mods_dir, n)):
            st, why = check_file(p)
            rows.append({"mod": n, "file": os.path.relpath(p, mods_dir), "result": st, "detail": why})
    for folder in extra:
        folder = os.path.normpath(folder)
        for p in ff_files(folder):
            st, why = check_file(p)
            rows.append({"mod": os.path.basename(folder) + " (package)", "file": p, "result": st, "detail": why})
    fails = [r for r in rows if r["result"] == "FAIL"]
    return {"mods_checked": len(names), "skipped_disabled": skipped, "files": len(rows), "fail": len(fails), "rows": rows,
            "result": "FAIL" if fails else "PASS"}


def summary(res: Dict[str, object]) -> str:
    fails = [r for r in res["rows"] if r["result"] == "FAIL"]
    if fails:
        return "%d of %d .ff file(s) are not BO7 fastfiles: %s" % (
            len(fails), res["files"], "; ".join("%s: %s" % (r["file"], r["detail"]) for r in fails[:4]) + (" ..." if len(fails) > 4 else ""))
    return "%d .ff file(s) in %d mod folder(s): all IWff?100 / header 0x19" % (res["files"], res["mods_checked"])


def gate_row(planned_mods: dict, mods_dir: str, pkg: Optional[str] = None) -> Row:
    """row 'f mods .ff' for tools\\kino_prelive_check.py: every .ff of the INSTALLED mods enabled in the PLANNED mods.json (a
    missing key counts as ON). The candidate package itself is not read here: row 'd undefined refs' already parses its mod.ff
    with the real fastfile reader, so a non-fastfile fails there (closed). `pkg` keeps the call shape."""
    e = (planned_mods or {}).get("enabled", {}) or {}
    names = sorted(n for n in os.listdir(mods_dir) if os.path.isdir(os.path.join(mods_dir, n)) and e.get(n, True)) \
        if os.path.isdir(mods_dir) else []
    res = scan(mods_dir, None, only=names)
    return ("f mods .ff", res["result"], summary(res) + " (installed mods in the plan)")


def main(argv: Optional[List[str]] = None) -> int:
    md, mj = default_paths()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="*", help="package folders to check as well")
    ap.add_argument("--mods-dir", default=md)
    ap.add_argument("--mods-json", default=mj)
    ap.add_argument("--all", action="store_true", help="disabled mods too")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    for f in a.folders:
        if not os.path.isdir(f):
            print("not a folder: %s" % f)
            return 2
    res = scan(a.mods_dir, a.mods_json, a.folders, a.all)
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        print("MODS .FF GUARD  %s" % res["result"])
        print(summary(res))
        for r in res["rows"]:
            if r["result"] != "OK":
                print("  %-4s %-40s %s" % (r["result"], r["file"], r["detail"]))
        print("  %d file(s) OK; disabled mods skipped: %d%s" % (
            res["files"] - res["fail"], len(res["skipped_disabled"]), "" if a.all else " (--all checks them too)"))
        print("read-only: nothing was changed")
    return 1 if res["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
