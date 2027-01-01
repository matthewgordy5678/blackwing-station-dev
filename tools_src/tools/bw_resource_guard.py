"""Read-only Windows resource monitor. Importing this module never probes or exits."""
import argparse
import datetime
import json
import shutil
import subprocess

MIN_C_GB = 15
MIN_F_GB = 30
MAX_RAM_PCT = 92
MAX_PAGEFILE_MB = 32000


def gb_free(path):
    try:
        return shutil.disk_usage(path).free / 1024**3
    except OSError:
        return None


def ps(cmd):
    try:
        result = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True,
                                text=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def snapshot(min_c_gb=MIN_C_GB, min_f_gb=MIN_F_GB, max_ram_pct=MAX_RAM_PCT, max_pagefile_mb=MAX_PAGEFILE_MB):
    """CLI diagnostics. Use raw readings for decisions, including just below a threshold."""
    out = ps("Get-CimInstance Win32_PageFileUsage | Select-Object -ExpandProperty AllocatedBaseSize")
    rows = (out or "").split()
    pagefile = sum(map(int, rows)) if rows and all(v.isdigit() for v in rows) else None
    ram_pct = ram_free = None
    out = ps("$o=Get-CimInstance Win32_OperatingSystem; '{0} {1}' -f $o.TotalVisibleMemorySize,$o.FreePhysicalMemory")
    if out:
        try:
            total, free = map(int, out.split())
            if total > 0 and 0 <= free <= total:
                ram_pct = (1 - free / total) * 100
                ram_free = free / 1024**2
        except ValueError:
            pass
    critical, warn = [], []
    status = {
        "schema": "blackwing.resource-guard/1",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "ram_pct": round(ram_pct, 2) if ram_pct is not None else None,
        "ram_available_gb": round(ram_free, 2) if ram_free is not None else None,
        "pagefile_allocated_mb": pagefile,
        "thresholds": dict(min_c_gb=min_c_gb, min_f_gb=min_f_gb, max_ram_pct=max_ram_pct,
                           max_pagefile_mb=max_pagefile_mb),
        "critical": critical, "warn": warn,
    }
    for drive, floor in (("C", min_c_gb), ("F", min_f_gb)):
        available = gb_free(drive + ":\\")
        status[drive.lower() + "_free_gb"] = round(available, 2) if available is not None else None
        if available is None:
            warn.append(f"{drive} free space unavailable")
        elif available < floor:
            critical.append(f"{drive} free {available:.4f}GB < {floor:g}GB")
    if ram_pct is None:
        warn.append("RAM usage unavailable")
    elif ram_pct > max_ram_pct:
        critical.append(f"RAM {ram_pct:.4f}% > {max_ram_pct:g}%")
    if pagefile is not None and pagefile > max_pagefile_mb:
        warn.append(f"Pagefile {pagefile}MB > {max_pagefile_mb:g}MB (owner action needed)")
    status["ok"] = not critical
    return status


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--min-c-gb", type=float, default=MIN_C_GB)
    ap.add_argument("--min-f-gb", type=float, default=MIN_F_GB)
    ap.add_argument("--max-ram-pct", type=float, default=MAX_RAM_PCT)
    ap.add_argument("--max-pagefile-mb", type=float, default=MAX_PAGEFILE_MB)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    status = snapshot(a.min_c_gb, a.min_f_gb, a.max_ram_pct, a.max_pagefile_mb)
    if a.json:
        print(json.dumps(status, indent=2))
    else:
        issues = status["critical"] + status["warn"]
        print(" | ".join(["OK" if status["ok"] else "CRITICAL", *issues]))
        keys = ("c_free_gb", "f_free_gb", "ram_pct", "ram_available_gb", "pagefile_allocated_mb")
        print(json.dumps({k: status[k] for k in keys}, indent=2))
    return 0 if status["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
