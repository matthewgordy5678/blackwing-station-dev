"""kronos_capability_watch.py - after every Kronos update, check (read-only) whether XINPUT9_1_0.dll gained a
mod path for geometry: models, materials, collision, navmesh, zones or native plugins.

It never runs or loads the DLL. It reads its strings and imports and compares them with a saved baseline.

  py -3.12 -I kronos_capability_watch.py --baseline-write      # save the current DLL as the baseline (done for v1.42)
  py -3.12 -I kronos_capability_watch.py                       # compare the current DLL with the baseline
  py -3.12 -I kronos_capability_watch.py --dll <other XINPUT9_1_0.dll> [--json out.json]

What it reports:
  * version / size / sha256, the game build it is locked to (if the string is found)
  * mod-facing asset folders (kronos\\Assets\\<X>, mods\\*\\<x>) and log prefixes ("images:", "audio:", ...)
  * mod.json keys it knows
  * native-extension signs: LoadLibrary targets, "plugin", ".dll" names, Lua FFI / package.loadlib
  * geometry words in KRONOS-AUTHORED strings (xmodel, xsurface, mesh, vertex, clipmap, navmesh, zone, .ff)
  * cross-check of the asset pool ids Kronos itself verifies ("want 57:0x568 ...") against GrayWolf's BO7
    zonekit type table, so we know the BO7 type ids are right
Exit code 0 = nothing new, 2 = something new worth a look (a NEW line is printed for each).
"""
import argparse
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DLL = r"C:\BO7 Kronos\cod25\XINPUT9_1_0.dll"
BASELINE = os.path.join(HERE, "baselines", "kronos_capabilities_baseline.json")
ZONEKIT_TYPES = r"C:\Tools\GrayWolf\app\zonekit\profiles\bo7\types.json"

GEOM_WORDS = re.compile(r"(?i)xmodel|xsurface|modelsurf|mesh|vert(ex|ices)|index buffer|clipmap|col_map|navmesh|"
                        r"brush|collision|gfxworld|gfx_map|mapents|map_ents|\.ff\b|fastfile|zone|xpak|xsub|"
                        r"material|techset|physics")
PLUGIN_WORDS = re.compile(r"(?i)plugin|extension dll|\.dll\b|loadlib|package\.loadlib|ffi\b|native call")


def kronos_strings(data):
    """Strings that look written by the Kronos authors: log lines 'xxx: ...', paths with kronos, format strings.
    The DLL also embeds the game's dvar/scr name tables; those are dropped (no ': ' log prefix, no %)."""
    out = []
    for m in re.finditer(rb"[\x20-\x7e]{6,}", data):
        s = m.group().decode("latin1")
        if ("kronos" in s.lower() or re.match(r"^[a-z][a-z0-9 _]{1,24}: ", s) or "%" in s or "{}" in s):
            if "\t" in s:  # dvar table rows are "name\tdescription"
                continue
            out.append(s)
    for m in re.finditer(rb"(?:[\x20-\x7e]\x00){6,}", data):
        s = m.group().decode("utf-16le")
        if "kronos" in s.lower() or "%" in s:
            out.append("[u16] " + s)
    return sorted(set(out))


def analyse(path):
    data = open(path, "rb").read()
    ks = kronos_strings(data)
    rep = {
        "file": path,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "build_lock": [s for s in ks if "unsupported game build" in s],
        "asset_folders": sorted({m for s in ks for m in re.findall(r"(?i)(?:kronos\\Assets\\|Assets[\\/])([A-Za-z0-9_]+)", s)}),
        "log_prefixes": sorted({s.split(":")[0] for s in ks if re.match(r"^[a-z][a-z0-9 _]{1,24}: ", s)}),
        "mod_json_keys": [],
        "geometry_strings": [s for s in ks if GEOM_WORDS.search(s)],
        "plugin_strings": [s for s in ks if PLUGIN_WORDS.search(s)],
        "pool_check": [s for s in ks if "want " in s and "asset pool" in s],
    }
    # mod.json keys: short lowercase words stored next to "mod.json" in .rdata
    i = data.find(b"mod.json\x00")
    if i > 0:
        win = data[max(0, i - 0x400): i + 0x400]
        rep["mod_json_keys"] = sorted({w.decode() for w in re.findall(rb"\x00([a-z]{3,12})\x00", win)})
    return rep


def crosscheck_pools(rep):
    """Kronos checks pool element sizes 'want 57:0x568 64:0x18 ...'. Compare with GrayWolf's BO7 type table."""
    res = []
    if not os.path.exists(ZONEKIT_TYPES):
        return ["zonekit types.json not found - skipped"]
    names = json.load(open(ZONEKIT_TYPES, encoding="utf-8")).get("names", {})
    tables = os.path.join(os.path.dirname(ZONEKIT_TYPES), "tables.generated.txt")
    sizes = {}
    if os.path.exists(tables):
        cur = None
        for ln in open(tables, encoding="utf-8", errors="replace"):
            if ln.startswith("### "):
                cur = ln[4:].strip()
            elif cur and ln.startswith("SELF|") and cur not in sizes:
                sizes[cur] = int(ln.split("|")[1], 16)
    for s in rep["pool_check"]:
        for tid, sz in re.findall(r"(\d+):(0x[0-9a-f]+)", s):
            n = names.get(tid, "?")
            zk = sizes.get(n)
            ok = (zk == int(sz, 16))
            res.append("type %s = %s: Kronos wants 0x%x, zonekit header 0x%s -> %s" %
                       (tid, n, int(sz, 16), format(zk, "x") if zk is not None else "?", "MATCH" if ok else "differs"))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dll", default=DEFAULT_DLL)
    ap.add_argument("--baseline", default=BASELINE)
    ap.add_argument("--baseline-write", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    rep = analyse(a.dll)
    rep["pool_crosscheck"] = crosscheck_pools(rep)
    if a.baseline_write:
        os.makedirs(os.path.dirname(a.baseline), exist_ok=True)
        json.dump(rep, open(a.baseline, "w", encoding="utf-8"), indent=1)
        print("baseline written:", a.baseline)
    if a.json:
        json.dump(rep, open(a.json, "w", encoding="utf-8"), indent=1)
    print("DLL", rep["file"], rep["size"], "bytes sha256", rep["sha256"][:16])
    print("build lock:", rep["build_lock"])
    print("asset folders:", rep["asset_folders"])
    print("log prefixes:", rep["log_prefixes"])
    print("mod.json keys:", rep["mod_json_keys"])
    print("pool cross-check:")
    for ln in rep["pool_crosscheck"]:
        print("  ", ln)
    print("geometry words in Kronos strings (%d):" % len(rep["geometry_strings"]))
    for s in rep["geometry_strings"]:
        print("   ", s[:150])
    print("plugin words in Kronos strings (%d):" % len(rep["plugin_strings"]))
    for s in rep["plugin_strings"]:
        print("   ", s[:150])
    new = 0
    if os.path.exists(a.baseline) and not a.baseline_write:
        base = json.load(open(a.baseline, encoding="utf-8"))
        for key in ("asset_folders", "log_prefixes", "mod_json_keys", "geometry_strings", "plugin_strings"):
            for item in sorted(set(rep[key]) - set(base.get(key, []))):
                print("NEW %s: %s" % (key, item[:160]))
                new += 1
        if rep["sha256"] == base.get("sha256"):
            print("same DLL as the baseline")
    sys.exit(2 if new else 0)


if __name__ == "__main__":
    main()
