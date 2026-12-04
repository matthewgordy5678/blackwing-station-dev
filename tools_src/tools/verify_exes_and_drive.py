"""Verify every registered Blackwing EXE on disk and compare exact SHA-256 hashes against Google Drive."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import build_all_exes as BAE  # noqa: E402


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def audit(local_dir: Path, drive_dir: Path) -> dict:
    entries = BAE.load_registry()
    rows = []
    built_n = 0
    synced_n = 0
    missing_local = []
    stale_or_missing_drive = []

    for e in entries:
        exe_name = e["exe_name"] + ".exe"
        lp = local_dir / exe_name
        dp = drive_dir / exe_name
        local_ok = lp.is_file()
        drive_ok = dp.is_file()
        l_hash = _sha256(lp) if local_ok else ""
        d_hash = _sha256(dp) if drive_ok else ""
        exact_match = local_ok and drive_ok and (l_hash == d_hash)
        if local_ok:
            built_n += 1
        else:
            missing_local.append(exe_name)
        if exact_match:
            synced_n += 1
        else:
            stale_or_missing_drive.append(exe_name)
        rows.append({
            "id": e["id"],
            "exe": exe_name,
            "local_exists": local_ok,
            "local_bytes": lp.stat().st_size if local_ok else 0,
            "drive_exists": drive_ok,
            "drive_exact_sha256_match": exact_match,
        })

    return {
        "audited_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "local_dir": str(local_dir),
        "drive_dir": str(drive_dir),
        "registered_exes": len(entries),
        "built_local": built_n,
        "synced_exact_sha256_on_drive": synced_n,
        "missing_local": missing_local,
        "stale_or_missing_drive": stale_or_missing_drive,
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit built Blackwing EXEs and Google Drive SHA-256 sync status")
    ap.add_argument("--local", default=r"D:\zm_bo7_publish\tools_v2\exe")
    ap.add_argument("--drive", default=r"G:\My Drive\Blackwing\tools\exe (new, 12-01)")
    ap.add_argument("--out", default=r"D:\zm_bo7_publish\tools_v2\exe\sync_audit.json")
    args = ap.parse_args(argv)
    rep = audit(Path(args.local), Path(args.drive))
    if args.out:
        Path(args.out).write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in rep.items() if k != "rows"}, indent=2))
    return 0 if rep["built_local"] == rep["registered_exes"] and rep["synced_exact_sha256_on_drive"] == rep["registered_exes"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
