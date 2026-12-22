"""CLASSPICK-395 (Claude 10, 2026-12-08): one code per class-page gun, shared by the class Lua and the BO3 guns GSC.

Each player's class Lua tells the host its pick with Engine.NotifyServer("bw_class_pick", 30000 + code*10 + slot).
zm_blackwing_bo3guns.gsc turns the code back into the gun. The guns are in a different order in the two files, so
the code comes from one append-only table, data/bw_class_pick_codes.json (never renumber or reuse a code; code 0 = no pick).

    py -3.12 tools/bw_class_pick_codes.py --check            the live Lua + GSC agree with the table (read-only; exit 1 if not)
    py -3.12 tools/bw_class_pick_codes.py --check --lua L --gsc G --codes C
    py -3.12 tools/bw_class_pick_codes.py --gsc-block        print the GSC function bw_rg_pcodes() made from the table
    py -3.12 tools/bw_class_pick_codes.py --add KEY [--codes C]   give a new gun the next code (the only write)

class_page_core.lua() fills the Lua table (mark --CODES) with lua_rows(). A changed table needs both mods rebuilt.
"""
import argparse, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data", "bw_class_pick_codes.json")
MODS = "C:/BO7 Kronos/cod25/kronos/mods"
LUA = MODS + "/bw_class_guns/lua/bw_class_guns_post.lua"
GSC = MODS + "/blackwing_bo3guns/scripts/zm_blackwing_bo3guns.gsc"
BEGIN, END = "// BW_PICK_CODES begin", "// BW_PICK_CODES end"
BASE, MAXCODE = 30000, 999            # value = BASE + code*10 + slot (slot 0-9) -> 30000..39999
KEY = re.compile(r"^[a-z0-9_]+$")


def load(path=None):
    with open(path or DATA, encoding="utf-8") as f:
        codes = json.load(f)["codes"]
    bad = [k for k, v in codes.items() if not KEY.match(k) or not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= MAXCODE]
    if bad:
        raise ValueError("bad entries (key a-z0-9_, code 1-%d): %s" % (MAXCODE, ", ".join(bad)))
    seen = {}
    for k, v in codes.items():
        if v in seen:
            raise ValueError("code %d used twice: %s and %s" % (v, seen[v], k))
        seen[v] = k
    return codes


def lua_rows(codes):
    return "\n".join("    %s = %d," % (k, v) for k, v in sorted(codes.items(), key=lambda kv: kv[1]))


def gsc_block(codes):
    rows = "\n".join('    level.bw_rg_pc[%d] = "%s";' % (v, k) for k, v in sorted(codes.items(), key=lambda kv: kv[1]))
    return (BEGIN + " (tools/bw_class_pick_codes.py from data/bw_class_pick_codes.json - do not edit by hand)\n"
            "bw_rg_pcodes()\n{\n    level.bw_rg_pc = [];\n" + rows + "\n}\n" + END)


def lua_codes(text):
    m = re.search(r"local CODES = \{(.*?)\n  \}", text, re.S)
    if not m:
        return None
    return {k: int(v) for k, v in re.findall(r"^\s*([a-z0-9_]+) = (\d+),", m.group(1), re.M)}


def gsc_codes(text):
    i, j = text.find(BEGIN), text.find(END)
    if i < 0 or j < i:
        return None
    return {k: int(v) for v, k in re.findall(r'level\.bw_rg_pc\[(\d+)\] = "([a-z0-9_]+)";', text[i:j])}


def lua_guns(text):
    m = re.search(r"local GUNS = \{(.*?)\n  \}", text, re.S)
    return re.findall(r'^\s*\{ "([a-z0-9_]+)",', m.group(1), re.M) if m else []


def gsc_guns(text):
    return re.findall(r'bw_rg_add\("([a-z0-9_]+)"', text)


def check(lua=LUA, gsc=GSC, codes_path=None):
    """-> list of problems (empty = the Lua, the GSC and the table agree)"""
    codes, out = load(codes_path), []
    with open(lua, encoding="utf-8") as f:
        lt = f.read()
    with open(gsc, encoding="utf-8") as f:
        gt = f.read()
    for name, got in (("Lua CODES", lua_codes(lt)), ("GSC bw_rg_pcodes", gsc_codes(gt))):
        if got is None:
            out.append("%s: not found" % name)
        elif got != codes:
            diff = sorted(set(got.items()) ^ set(codes.items()))
            out.append("%s differs from the table: %s" % (name, ", ".join("%s=%d" % kv for kv in diff[:12])))
    for name, keys in (("Lua GUNS", lua_guns(lt)), ("GSC bw_rg_add", gsc_guns(gt))):
        if not keys:
            out.append("%s: no guns found" % name)
        miss = [k for k in keys if k not in codes]
        if miss:
            out.append("%s has guns without a code (use --add): %s" % (name, ", ".join(miss)))
    return out


def add(key, codes_path=None):
    p = codes_path or DATA
    codes = load(p)
    if not KEY.match(key):
        raise ValueError("bad key: " + key)
    if key in codes:
        return codes[key]
    with open(p, encoding="utf-8") as f:
        j = json.load(f)
    j["codes"][key] = max(codes.values(), default=0) + 1
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(j, f, indent=1)
    return j["codes"][key]


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--check", action="store_true")
    a.add_argument("--gsc-block", action="store_true")
    a.add_argument("--add")
    a.add_argument("--lua", default=LUA)
    a.add_argument("--gsc", default=GSC)
    a.add_argument("--codes")
    o = a.parse_args(argv)
    if o.add:
        print("%s = %d" % (o.add, add(o.add, o.codes)))
        return 0
    if o.gsc_block:
        print(gsc_block(load(o.codes)))
        return 0
    probs = check(o.lua, o.gsc, o.codes)
    for p in probs:
        print("PROBLEM:", p)
    print("OK: the Lua, the GSC and %d codes agree" % len(load(o.codes)) if not probs else "FAIL: %d problem(s)" % len(probs))
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
