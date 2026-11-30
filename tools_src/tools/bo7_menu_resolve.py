"""Resolve BO7 Lua hashes (#x0..., 0x...) in a poi_reg.log copy into menu/widget names.

usage: python bo7_menu_resolve.py <log file> [--all]
  Prints every 'menu spy' / 'built menu ref' line with hashes replaced by names, then a list of hashes
  that are still unknown. Names come from ../data/bo7_menu_names.json, and also from acts' hash index
  (kronos/tools/package_index/hashes-global-bo7/bo6.cdb) when it is there.
  --all: rewrite every log line, not only menu lines.
Hash: FNV-1a 64 over the lowercased name (= CLUA.PushXHash / xhash).
"""
import json, os, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
JSON = os.path.join(HERE, "..", "data", "bo7_menu_names.json")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))) if os.path.dirname(os.path.abspath(__file__)) not in sys.path else None
import bw_paths  # noqa: E402  PORTABLE TOOLS 11-30: folders come from the shared config
PKG = os.path.join(bw_paths.kronos(), "tools", "package_index")
M = 0xffffffffffffffff


def fnv(s):
    h = 0xcbf29ce484222325
    for c in s.lower().encode("utf-8", "ignore"):
        h = ((h ^ c) * 0x100000001b3) & M
    return h


def lz4_block(src, size):
    out, i, n = bytearray(), 0, len(src)
    while i < n:
        t = src[i]; i += 1
        ln = t >> 4
        if ln == 15:
            while True:
                b = src[i]; i += 1; ln += b
                if b != 255: break
        out += src[i:i + ln]; i += ln
        if i >= n: break
        off = src[i] | (src[i + 1] << 8); i += 2
        ml = t & 15
        if ml == 15:
            while True:
                b = src[i]; i += 1; ml += b
                if b != 255: break
        ml += 4
        st = len(out) - off
        for k in range(ml): out.append(out[st + k])
    return bytes(out)


def cdb_strings(path):
    d = open(path, "rb").read()
    magic, _, csize, usize = struct.unpack("<4sIII", d[:16])
    if magic != b"PNDB": return []
    raw = lz4_block(d[16:16 + csize], usize)
    return [s.decode("utf-8", "ignore") for s in raw.split(b"\0") if 0 < len(s) < 120 and b"::" not in s]


def load_names(want):
    names = {}
    try:
        for h, v in json.load(open(JSON))["menus"].items():
            if v.get("name"): names[int(h[3:], 16)] = v["name"]
    except Exception as e:
        print("warning: no", JSON, e)
    missing = set(want) - set(names)
    if missing:
        for f in ("hashes-global-bo7.cdb", "hashes-global-bo6.cdb", "hashes-lua-bo6.cdb"):
            p = os.path.join(PKG, f)
            if not os.path.exists(p) or not missing: continue
            print("scanning", f, "for", len(missing), "hashes ...", file=sys.stderr)
            for s in cdb_strings(p):
                h = fnv(s)
                if h in missing:
                    names[h] = s.lower(); missing.discard(h)
    return names


def main():
    if len(sys.argv) < 2:
        print(__doc__); return
    lines = open(sys.argv[1], encoding="utf-8", errors="ignore").read().splitlines()
    every = "--all" in sys.argv
    pat = re.compile(r"#x0?([0-9a-f]{1,16})\b|0x([0-9a-f]{16})\b", re.I)
    sel = [l for l in lines if every or "menu spy" in l or "built menu ref" in l]
    want = set()
    for l in sel:
        for m in pat.finditer(l): want.add(int(m.group(1) or m.group(2), 16))
    names = load_names(want)
    unknown = set()

    def rep(m):
        h = int(m.group(1) or m.group(2), 16)
        if h in names: return names[h]
        unknown.add(h); return m.group(0)
    for l in sel:
        print(pat.sub(rep, l))
    print("\nunknown hashes (%d): %s" % (len(unknown), " ".join("#x0%x" % h for h in sorted(unknown))))


if __name__ == "__main__":
    main()
