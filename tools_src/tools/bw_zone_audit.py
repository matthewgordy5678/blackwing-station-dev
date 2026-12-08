"""ZONE-NAME-AUDIT-300 (Claude 10, 2026-12-07), read-only. In tools/ since ZONE-NAME-GATE-301 (Claude 4) as the
pre-window check:  py -3.12 tools\bw_zone_audit.py [--out DIR]
Exit 0 = every ENABLED live mod.ff passes; 1 = at least one enabled live mod.ff fails (fix it before a window);
staged failures are listed but do not fail the run. Output: DIR/zone_audit.json (default E:/Blackwing_Temp/zone_audit).

Runs the 5 zone checks from tools/custom_ff_core.Zone (the same ones used in 298) on:
  - every cod25/kronos/mods/<folder>/mod.ff, expected name kmod_<folder>. Enabled per mods.json; a folder with no key counts as ON.
  - staged / built packages that carry a mod.ff or .ff, each against the folder it is meant for.
It cross-checks each live folder with the last stock_mod_zones.log. Only the head of each file is read (the checks
need under 16 KB from the start). Nothing is written except the output JSON/MD in this folder.
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import custom_ff_core as C  # noqa: E402

KR = r"C:\BO7 Kronos\cod25\kronos"
P = r"C:\BO7 Kronos\blackwing_bo7_prototype"
OUT = r"E:\Blackwing_Temp\zone_audit"
HEAD = 4 << 20


def check(path, folder):
    zone = "kmod_" + folder
    try:
        with open(path, "rb") as f:
            z = C.Zone(f.read(HEAD))
        c = z.checks(zone)
        return {"internal": z.name(), "pass": all(c.values()),
                "failed": [k for k, v in c.items() if not v]}
    except Exception as e:  # noqa: BLE001 - a bad file is a finding
        return {"internal": None, "pass": False, "failed": ["unreadable: %s" % e]}


def smz_log():
    p = os.path.join(KR, "Logs", "stock_mod_zones.log")
    st = {}
    if not os.path.isfile(p):
        return st, None
    for line in open(p, encoding="utf-8", errors="replace"):
        m = re.match(r"\S+ (\S+): (.*)", line.rstrip())
        if not m:
            continue
        name, msg = m.groups()
        if "served" in msg:
            if "not served" in msg:
                st[name] = "NOT served: " + msg[:150]
            elif " served " in msg or msg.endswith(" served"):
                st[name] = "served"
    return st, os.path.getmtime(p)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="read-only zone-name audit")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    en = json.load(open(os.path.join(KR, "mods.json"), encoding="utf-8-sig")).get("enabled", {})
    log, log_mt = smz_log()
    rows = []
    for ff in sorted(glob.glob(os.path.join(KR, "mods", "*", "mod.ff"))):
        folder = os.path.basename(os.path.dirname(ff))
        r = check(ff, folder)
        r.update(kind="live", path=ff, folder=folder, enabled=bool(en.get(folder, True)),
                 log=log.get(folder, "no line"))
        rows.append(r)
    staged = []
    for ff in sorted(glob.glob(os.path.join(P, "staged", "**", "mod.ff"), recursive=True)):
        parent = os.path.basename(os.path.dirname(ff))
        folder = "bw_own_theater_coll2d" if parent in ("files", "live_copy") or "kino_coll_rename_298" in ff else parent
        staged.append((ff, folder))
    for ff in sorted(glob.glob(r"E:\Blackwing_Temp\kino201\coll_new12*.ff")):
        staged.append((ff, "bw_own_theater_coll2d"))
    for ff in sorted(glob.glob(r"E:\Blackwing_Temp\claude3_light245\out_*\*\mod.ff")):
        staged.append((ff, os.path.basename(os.path.dirname(ff))))
    for ff in sorted(glob.glob(r"E:\zm_bo7_custom_ff\bw_own_*\mod.ff")):
        staged.append((ff, os.path.basename(os.path.dirname(ff))))
    for ff, folder in staged:
        r = check(ff, folder)
        r.update(kind="staged", path=ff, folder=folder)
        rows.append(r)
    out = {"smz_log_mtime": log_mt, "rows": rows}
    with open(os.path.join(a.out, "zone_audit.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    for r in rows:
        print("%-6s %-5s %-42s %-36s %s %s" % (r["kind"], "PASS" if r["pass"] else "FAIL", r["folder"], r["internal"],
                                            ("en=%s log=%s" % (r["enabled"], r["log"][:60])) if r["kind"] == "live" else "",
                                            r["path"] if r["kind"] == "staged" else ""))
    bad = [r["folder"] for r in rows if r["kind"] == "live" and r["enabled"] and not r["pass"]]
    print("RESULT: %s" % ("FAIL, enabled live zones that BO7 will not serve: " + ", ".join(bad) if bad else "PASS"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
