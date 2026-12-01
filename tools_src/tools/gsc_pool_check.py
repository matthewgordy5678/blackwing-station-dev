r"""gsc_pool_check.py - predict which custom GSC scripts Kronos will PLACE or REFUSE before a match (12-01).

WHY (measured from 593 link passes in D:\zm_bo7_logs\poi_*.log, data\gsc_pool_report.md):
  Kronos v1.42 copies every custom script's compiled bytes into ONE fixed custom region per match:
      "gsc: script memory <base> size 3c00000, custom region <base + 0x3800000>"  -> region = 0x400000 = 4,194,304 bytes
  It is a bump allocator: scripts are taken in load order, each one goes at the cursor (8-byte aligned) when
  cursor + size <= 4,194,304 ("gsc: X -> <hash> placed (N bytes @ addr)"), else it is SKIPPED ("gsc: X does not fit")
  and the cursor stays - so a later, smaller script can still be placed. All 593 passes match this model exactly.
  On top of that the 64-entry table (gsc_bundle.SLOT_CAP): only 64 scripts are placed per match.
  The placed size is EXACTLY the size of the compiled .gscc Kronos uses (scripts\X.gscc, or the cache
  scripts\compiled\X.gscc of a scripts\X.gsc; a .gsc with no cache is compiled at load = "gsc: compiling X.gsc").

LOAD ORDER (proven, same logs): kronos\custom_scripts first, then every mod folder of kronos\mods whose mods.json
"enabled" is not false (a mod missing from mods.json loads), then inside each scripts\ folder the *.gsc / *.gscc files.
Both lists are in Windows (NTFS) name order = ordinal order of the UPPER-cased names ('_' sorts AFTER letters:
zm_blackwing_heroes_arms before zm_blackwing_hero_store), not Python's lower-case order.

SIZES, first hit wins: X.gscc itself; scripts\compiled\X.gscc not older than X.gsc; data\gsc_pool_sizes.json
(sha1 of the source -> compiled size, filled by --compile and by `learn`); acts.exe compile when --compile;
else an ESTIMATE (source bytes * 0.90, marked "~") - the report says how many are estimates.

    py -3.12 gsc_pool_check.py                       predict for the installed mods (read only), exit 1 if any refused
    py -3.12 gsc_pool_check.py --candidate <pack dir> [--candidate ...]
                                                     as if those mod folders were installed (an import pack candidate
                                                     REPLACES every installed blackwing_import_* mod, as installing does)
    py -3.12 gsc_pool_check.py --park forge_tool     as if that mod were disabled
    py -3.12 gsc_pool_check.py --compile             compile size-unknown .gsc files with acts.exe (offline, cached)
    py -3.12 gsc_pool_check.py --json | --quiet
    py -3.12 gsc_pool_check.py log <poi_reg.log>     what each match in a real log placed / refused
    py -3.12 gsc_pool_check.py learn <logs...>       nothing to learn from logs by hash; prints placed sizes per file

API: predict(kronos=None, candidates=(), park=(), compile_missing=False) -> dict
     warnings(kronos=None, candidates=(), headroom_warn=HEADROOM_WARN) -> [str]   (release_check / test runner preflight)
     compiled_size(path, compile_missing=False) -> (bytes, how)                  how: gscc | cache | db | acts | estimate
Never writes under kronos\mods. --compile writes only to a temp folder + data\gsc_pool_sizes.json.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import bw_paths
    KRONOS = bw_paths.kronos()
    ACTS = bw_paths.acts() or os.path.join(KRONOS, "tools", "acts.exe")
except Exception:  # noqa: BLE001
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "cod25", "kronos")
    ACTS = os.path.join(KRONOS, "tools", "acts.exe")
KRONOS = os.environ.get("BW_GSCPOOL_KRONOS") or KRONOS        # tests: a copy of the kronos folder
WORKBENCH = os.path.dirname(HERE)
SIZE_DB = os.environ.get("BW_GSCPOOL_DB") or os.path.join(WORKBENCH, "data", "gsc_pool_sizes.json")

POOL = 0x400000          # custom region bytes per match (script memory 0x3c00000, custom region at +0x3800000)
ALIGN = 8                # every placed address is 8-byte aligned
SLOT_CAP = 64            # Kronos script table (gsc_bundle.SLOT_CAP)
HEADROOM_WARN = 262144   # warn when less than 256 KB of the pool is left
EST_RATIO = 0.90         # compiled / source bytes for an unknown .gsc (measured 0.55 .. 0.85; 0.90 = safe side)


def ntfs_key(name):
    """Windows directory order (what Kronos sees): ordinal compare of the upper-cased name"""
    return name.upper()


def _mods_enabled(kronos):
    try:
        d = json.load(open(os.path.join(kronos, "mods.json"), encoding="utf-8-sig"))
        en = d.get("enabled") if isinstance(d, dict) else None
        return en if isinstance(en, dict) else {}
    except (OSError, ValueError):
        return {}


def dir_scripts(d):
    """files Kronos takes from one scripts folder, in its order: X.gscc, and X.gsc without a same-name X.gscc"""
    if not os.path.isdir(d):
        return []
    names = sorted((f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))), key=ntfs_key)
    cc = {os.path.splitext(f)[0].lower() for f in names if f.lower().endswith(".gscc")}
    return [f for f in names if f.lower().endswith(".gscc") or
            (f.lower().endswith(".gsc") and os.path.splitext(f)[0].lower() not in cc)]


def load_order(kronos=None, candidates=(), park=()):
    """[(source, file, path)] in Kronos order. candidates: mod folders added as if installed (an import pack candidate
    replaces the installed blackwing_import_* mods); park: mod names treated as disabled."""
    k = kronos or KRONOS
    en = _mods_enabled(k)
    park = set(park)
    rows = [("custom_scripts", f, os.path.join(k, "custom_scripts", f)) for f in dir_scripts(os.path.join(k, "custom_scripts"))]
    md = os.path.join(k, "mods")
    mods = {}
    if os.path.isdir(md):
        for m in os.listdir(md):
            if os.path.isdir(os.path.join(md, m)):
                mods[m] = os.path.join(md, m)
    cand = [os.path.abspath(c) for c in candidates or ()]
    if any(os.path.basename(c).startswith("blackwing_import_") for c in cand):
        mods = {m: p for m, p in mods.items() if not m.startswith("blackwing_import_")}
    for c in cand:
        mods[os.path.basename(c)] = c
    for m in sorted(mods, key=ntfs_key):
        if m in park or (en.get(m, True) is False and mods[m] not in cand):
            continue
        d = os.path.join(mods[m], "scripts")
        rows += [(m, f, os.path.join(d, f)) for f in dir_scripts(d)]
    return rows


def _sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _db():
    try:
        return json.load(open(SIZE_DB, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _db_put(sha, size, name):
    db = _db()
    db[sha] = {"bytes": int(size), "file": name}
    os.makedirs(os.path.dirname(SIZE_DB), exist_ok=True)
    tmp = SIZE_DB + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(db, f, indent=1, sort_keys=True)
    os.replace(tmp, SIZE_DB)


def acts_compile(path, timeout=1800, keep=None):
    """compile one .gsc the way Kronos does (acts gscc -g bo7 -p bo7 --name custom_scripts/<file>) into a temp folder;
    returns the .gscc size or None (12-01: this size == Kronos's 'placed (N bytes)', checked on a 2,023,941-byte part).
    keep: also copy the .gscc there (e.g. <mod>\\scripts\\compiled\\X.gscc). Nothing under kronos\\mods is touched
    unless keep points there."""
    if not os.path.isfile(ACTS):
        return None
    work = tempfile.mkdtemp(prefix="bw_gscpool_")
    try:
        out = os.path.join(work, "k")
        try:
            subprocess.run([ACTS, "gscc", os.path.abspath(path), "-o", out, "-g", "bo7", "-p", "bo7", "--name",
                            "custom_scripts/%s" % os.path.basename(path)], capture_output=True, timeout=timeout,
                           cwd=os.path.dirname(ACTS), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            return None
        for cand in (out + ".gscc", out + ".gscc.gscc", out):
            if os.path.isfile(cand):
                if keep:
                    shutil.copy2(cand, keep)
                return os.path.getsize(cand)
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def compiled_size(path, compile_missing=False):
    """(bytes, how) of what Kronos places for this file"""
    if path.lower().endswith(".gscc"):
        return os.path.getsize(path), "gscc"
    d, fn = os.path.split(path)
    cache = os.path.join(d, "compiled", os.path.splitext(fn)[0] + ".gscc")
    if os.path.isfile(cache) and os.path.getmtime(cache) >= os.path.getmtime(path):
        return os.path.getsize(cache), "cache"
    sha = _sha1(path)
    hit = _db().get(sha)
    if hit:
        return int(hit["bytes"]), "db"
    # a sidecar from map_import one-map install: <mod>\pack.json {"compiled_bytes": N, "source_sha1": sha}
    side = os.path.join(os.path.dirname(d), "pack.json")
    try:
        pj = json.load(open(side, encoding="utf-8"))
        if pj.get("source_sha1") == sha and pj.get("compiled_bytes"):
            return int(pj["compiled_bytes"]), "pack.json"
    except (OSError, ValueError):
        pass
    if compile_missing:
        n = acts_compile(path)
        if n:
            _db_put(sha, n, fn)
            return n, "acts"
    return int(os.path.getsize(path) * EST_RATIO), "estimate"


def simulate(rows, sizes, pool=POOL, slots=SLOT_CAP):
    """rows [(source, file, path)], sizes [(bytes, how)] -> list of dicts with result placed / REFUSED / DROPPED"""
    cur, n, out = 0, 0, []
    for (src, f, p), (b, how) in zip(rows, sizes):
        r = {"source": src, "file": f, "path": p, "bytes": b, "how": how, "at": cur}
        if n >= slots:
            r["result"] = "DROPPED (64 slots)"
        elif cur + b <= pool:
            r["result"] = "placed"
            n += 1
            cur = (cur + b + ALIGN - 1) & ~(ALIGN - 1)
        else:
            r["result"] = "REFUSED (does not fit)"
        out.append(r)
    return out, cur


def predict(kronos=None, candidates=(), park=(), compile_missing=False):
    rows = load_order(kronos, candidates, park)
    sizes = [compiled_size(p, compile_missing) for _s, _f, p in rows]
    res, used = simulate(rows, sizes)
    demand = sum(b for b, _h in sizes)
    per = {}
    for r in res:
        e = per.setdefault(r["source"], {"bytes": 0, "scripts": 0, "refused": 0})
        e["bytes"] += r["bytes"]
        e["scripts"] += 1
        e["refused"] += r["result"] != "placed"
    bad = [r for r in res if r["result"] != "placed"]
    return {"pool": POOL, "used": used, "free": POOL - used, "demand": demand, "over_by": max(0, demand - POOL),
            "scripts": len(res), "placed": len(res) - len(bad), "refused": bad, "rows": res, "per_source": per,
            "estimates": sum(1 for r in res if r["how"] == "estimate"),
            "status": "REFUSED" if bad else ("LOW" if POOL - used < HEADROOM_WARN else "OK")}


def warnings(kronos=None, candidates=(), park=(), headroom_warn=HEADROOM_WARN):
    """short warning lines (empty list = fits with headroom). Never raises."""
    try:
        r = predict(kronos, candidates, park)
    except Exception as e:  # noqa: BLE001
        return ["WARNING: GSC byte pool not checked (tools\\gsc_pool_check.py: %s)" % e]
    out = []
    est = (" (%d sizes estimated; py -3.12 tools\\gsc_pool_check.py --compile)" % r["estimates"]) if r["estimates"] else ""
    if r["refused"]:
        heavy = sorted(r["per_source"].items(), key=lambda kv: -kv[1]["bytes"])[:3]
        out.append("WARNING: GSC byte pool: %d of %d scripts would NOT load (Kronos 4 MB custom region; demand %s of %s "
                   "bytes, over by %s): %s. Biggest: %s%s  (fix: one map pack at a time - tools\\map_pick.py install <key>; "
                   "park test mods)" % (
                       len(r["refused"]), r["scripts"], "{:,}".format(r["demand"]), "{:,}".format(POOL),
                       "{:,}".format(r["over_by"]), ", ".join("%s\\%s" % (x["source"], x["file"]) for x in r["refused"]),
                       ", ".join("%s %s" % (k, "{:,}".format(v["bytes"])) for k, v in heavy), est))
    elif r["free"] < headroom_warn:
        out.append("WARNING: GSC byte pool nearly full: %s of %s bytes free (warn below %s)%s" % (
            "{:,}".format(r["free"]), "{:,}".format(POOL), "{:,}".format(headroom_warn), est))
    return out


# --------------------------------------------------------------------------------------------- real logs
RE_MEM = re.compile(r"gsc: script memory ([0-9a-fA-F]+) size ([0-9a-fA-F]+), custom region ([0-9a-fA-F]+)")
RE_SRC = re.compile(r"gsc: custom scripts from (.*)$")
RE_PLACED = re.compile(r"gsc: (\S+) -> [0-9a-fA-F]+ placed \((\d+) bytes @ ([0-9a-fA-F]+)\)")
RE_NOFIT = re.compile(r"gsc: (\S+) does not fit")


def read_log(path):
    """link passes of a poi_reg.log: [{"region", "items": [(source, file, bytes or None, 'placed'|'REFUSED')]}]"""
    passes, cur, region, src = [], None, None, ""
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = RE_MEM.search(line)
            if m:
                region = int(m.group(3), 16)
                continue
            m = RE_SRC.search(line)
            if m:
                s = m.group(1).strip().rstrip("\\/")
                if s.lower().endswith("custom_scripts"):
                    cur = {"region": region, "items": []}
                    passes.append(cur)
                    src = "custom_scripts"
                else:
                    src = os.path.basename(os.path.dirname(s))
                continue
            if cur is None:
                continue
            m = RE_PLACED.search(line)
            if m:
                cur["items"].append((src, m.group(1), int(m.group(2)), "placed"))
                continue
            m = RE_NOFIT.search(line)
            if m:
                cur["items"].append((src, m.group(1), None, "REFUSED"))
    return [p for p in passes if p["items"]]


def format_log(path):
    out = ["GSC POOL in %s (pool %s bytes)" % (path, "{:,}".format(POOL))]
    for i, p in enumerate(read_log(path), 1):
        used = sum(b for _s, _f, b, r in p["items"] if r == "placed")
        ref = [(s, f) for s, f, _b, r in p["items"] if r != "placed"]
        out.append("  link %d: %d placed (%s bytes), %d REFUSED%s" % (
            i, len(p["items"]) - len(ref), "{:,}".format(used), len(ref),
            (": " + ", ".join("%s\\%s" % x for x in ref)) if ref else ""))
    return "\n".join(out)


def format_report(r, verbose=True):
    out = ["GSC POOL PREDICTION: %s  (%d scripts, %d placed, %d not loaded; demand %s of %s bytes, used %s, free %s%s)" % (
        r["status"], r["scripts"], r["placed"], len(r["refused"]), "{:,}".format(r["demand"]), "{:,}".format(POOL),
        "{:,}".format(r["used"]), "{:,}".format(r["free"]),
        (", %d sizes ESTIMATED" % r["estimates"]) if r["estimates"] else "")]
    if verbose:
        for x in r["rows"]:
            out.append("  %-22s %-44s %10s%s  %s" % (x["source"][:22], x["file"][:44], "{:,}".format(x["bytes"]),
                                                      "~" if x["how"] == "estimate" else " ", x["result"]))
    out.append("Per mod (bytes, scripts, not loaded):")
    for k, v in sorted(r["per_source"].items(), key=lambda kv: -kv[1]["bytes"]):
        out.append("  %-50s %10s  %3d  %s" % (k, "{:,}".format(v["bytes"]), v["scripts"], v["refused"] or ""))
    return "\n".join(out)


def main(argv=None):
    import argparse
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["log"]:
        for p in argv[1:]:
            print(format_log(p))
        return 0
    if argv[:1] == ["learn"]:
        seen = {}
        for p in argv[1:]:
            for ps in read_log(p):
                for _s, f, b, r in ps["items"]:
                    if b:
                        seen.setdefault(f, set()).add(b)
        for f in sorted(seen):
            print("%-60s %s" % (f, ", ".join("{:,}".format(b) for b in sorted(seen[f]))))
        return 0
    ap = argparse.ArgumentParser(description="predict Kronos GSC placement (4 MB custom region + 64 slots)")
    ap.add_argument("--kronos", default=None)
    ap.add_argument("--candidate", action="append", default=[], help="mod folder to count as installed")
    ap.add_argument("--park", action="append", default=[], help="mod name to count as disabled")
    ap.add_argument("--compile", action="store_true", help="compile size-unknown .gsc with acts.exe (cached)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="summary + per mod only")
    a = ap.parse_args(argv)
    r = predict(a.kronos, a.candidate, a.park, a.compile)
    if a.json:
        print(json.dumps(r, indent=1))
    else:
        print(format_report(r, not a.quiet))
        for w in warnings(a.kronos, a.candidate, a.park):
            print(w)
    return 1 if r["refused"] else 0


if __name__ == "__main__":
    sys.exit(main())
