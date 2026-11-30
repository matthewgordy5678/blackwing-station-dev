"""pe_survey.py - static, read-only survey of a Windows PE file (no third-party modules).

Analysis only: opens the file read-only, never writes to it, never loads or runs it.

What it prints (or writes as JSON with --json):
  * sections (name, RVA, size, flags) and whether the code looks packed (high entropy)
  * imports per DLL (incl. delay-load), exports, TLS callbacks
  * "capability" string hits grouped by topic (asset injection, plugins/LoadLibrary,
    Lua/GSC natives, hooks, asset types, zones/fastfiles, anti-cheat/online)
  * optional free-text grep (--grep REGEX) over ASCII + UTF-16LE strings with file offsets

Usage:
  py -3.12 -I pe_survey.py "C:\\BO7 Kronos\\cod25\\XINPUT9_1_0.dll"
  py -3.12 -I pe_survey.py <file> --json out.json
  py -3.12 -I pe_survey.py <file> --grep "xmodel|material" --max 200
"""
import argparse
import json
import math
import re
import struct
import sys
from collections import defaultdict

TOPICS = {
    "asset_paths": r"kronos\\|Assets\\|Assets/|\.png|\.ogg|\.dds|\.json|mods\\|custom_scripts",
    "asset_pool": r"asset pool|pool table|xasset|XAsset|DB_|db_|AddAsset|FindXAsset|asset type|assettype|pool size|pool %",
    "images": r"images?:|GfxImage|texture|streamed image|image %|ximage",
    "audio": r"audio:|sound|SndAlias|snd_",
    "models": r"xmodel|XModel|XSurface|xsurface|model surfs|ModelSurfs|mesh|vertex|vertices|index buffer",
    "materials": r"material|Material|techset|technique|shader",
    "world": r"clipmap|ClipMap|comworld|gfxworld|GfxWorld|mapents|MapEnts|navmesh|NavMesh|nav_|physworld|collision|brush",
    "zones": r"\.ff\b|fastfile|FastFile|zone|xpak|xsub|transient|load hook|DB_LoadXAssets",
    "plugins": r"LoadLibrary|plugin|Plugin|\.dll|GetProcAddress|extension|ffi|FFI|native",
    "lua": r"lua_|luaL_|LUI|CLUA|KRONOS\.|lua:",
    "gsc": r"gsc|GSC|builtin|Scr_|scr_|nengine_|gscc|acts",
    "hooks": r"hook|Hook|detour|MinHook|trampoline|patch|VirtualProtect",
    "online_ac": r"anticheat|anti-cheat|Arxan|ricochet|Ricochet|battle\.?net|demonware|DemonWare|telemetry|online",
}

STD_TOPICS_ORDER = list(TOPICS.keys())


class PE:
    def __init__(self, data):
        self.d = data
        if data[:2] != b"MZ":
            raise ValueError("not a PE (no MZ)")
        self.e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
        if data[self.e_lfanew:self.e_lfanew + 4] != b"PE\0\0":
            raise ValueError("no PE signature")
        coff = self.e_lfanew + 4
        (self.machine, self.nsec, self.timestamp, _, _, self.opt_size, self.chars) = struct.unpack_from("<HHIIIHH", data, coff)
        opt = coff + 20
        self.magic = struct.unpack_from("<H", data, opt)[0]
        self.is64 = self.magic == 0x20B
        if self.is64:
            self.entry = struct.unpack_from("<I", data, opt + 16)[0]
            self.image_base = struct.unpack_from("<Q", data, opt + 24)[0]
            ndd_off = opt + 108
        else:
            self.entry = struct.unpack_from("<I", data, opt + 16)[0]
            self.image_base = struct.unpack_from("<I", data, opt + 28)[0]
            ndd_off = opt + 92
        ndd = struct.unpack_from("<I", data, ndd_off)[0]
        self.dirs = [struct.unpack_from("<II", data, ndd_off + 4 + 8 * i) for i in range(min(ndd, 16))]
        sec = opt + self.opt_size
        self.sections = []
        for i in range(self.nsec):
            o = sec + 40 * i
            name = data[o:o + 8].rstrip(b"\0").decode("latin1")
            vsize, va, rsize, raw = struct.unpack_from("<IIII", data, o + 8)
            flags = struct.unpack_from("<I", data, o + 36)[0]
            self.sections.append(dict(name=name, va=va, vsize=vsize, raw=raw, rsize=rsize, flags=flags))

    def rva2off(self, rva):
        for s in self.sections:
            if s["va"] <= rva < s["va"] + max(s["vsize"], s["rsize"]):
                off = rva - s["va"] + s["raw"]
                if off < len(self.d):
                    return off
        return None

    def off2rva(self, off):
        for s in self.sections:
            if s["raw"] <= off < s["raw"] + s["rsize"]:
                return off - s["raw"] + s["va"]
        return None

    def cstr(self, rva, maxlen=512):
        off = self.rva2off(rva)
        if off is None:
            return None
        end = self.d.find(b"\0", off, off + maxlen)
        if end < 0:
            end = off + maxlen
        return self.d[off:end].decode("latin1")

    def _thunks(self, rva):
        out = []
        off = self.rva2off(rva)
        if off is None:
            return out
        step = 8 if self.is64 else 4
        flag = (1 << 63) if self.is64 else (1 << 31)
        while off + step <= len(self.d):
            v = struct.unpack_from("<Q" if self.is64 else "<I", self.d, off)[0]
            if v == 0:
                break
            if v & flag:
                out.append("#%d" % (v & 0xFFFF))
            else:
                n = self.cstr((v & 0x7FFFFFFF) + 2)
                out.append(n or "?")
            off += step
            if len(out) > 5000:
                break
        return out

    def imports(self):
        res = {}
        rva, size = self.dirs[1] if len(self.dirs) > 1 else (0, 0)
        if rva:
            off = self.rva2off(rva)
            while off is not None and off + 20 <= len(self.d):
                oft, _, _, name_rva, ft = struct.unpack_from("<IIIII", self.d, off)
                if not (oft or name_rva or ft):
                    break
                name = self.cstr(name_rva) or "?"
                res[name] = self._thunks(oft or ft)
                off += 20
        # delay imports
        rva, size = self.dirs[13] if len(self.dirs) > 13 else (0, 0)
        if rva:
            off = self.rva2off(rva)
            while off is not None and off + 32 <= len(self.d):
                attrs, name_rva, _, iat, int_rva, _, _, _ = struct.unpack_from("<IIIIIIII", self.d, off)
                if not name_rva:
                    break
                name = self.cstr(name_rva) or "?"
                res["[delay] " + name] = self._thunks(int_rva)
                off += 32
        return res

    def exports(self):
        rva, size = self.dirs[0] if self.dirs else (0, 0)
        if not rva:
            return []
        off = self.rva2off(rva)
        if off is None:
            return []
        (_, _, _, _, name_rva, base, nfunc, nnames, afunc, anames, aords) = struct.unpack_from("<IIHHIIIIIII", self.d, off)
        out = []
        for i in range(min(nnames, 10000)):
            nr = struct.unpack_from("<I", self.d, self.rva2off(anames) + 4 * i)[0]
            ordi = struct.unpack_from("<H", self.d, self.rva2off(aords) + 2 * i)[0]
            fr = struct.unpack_from("<I", self.d, self.rva2off(afunc) + 4 * ordi)[0]
            fwd = None
            if rva <= fr < rva + size:
                fwd = self.cstr(fr)
            out.append(dict(name=self.cstr(nr), ordinal=base + ordi, rva=fr, forward=fwd))
        return out

    def tls_callbacks(self):
        rva, size = self.dirs[9] if len(self.dirs) > 9 else (0, 0)
        if not rva:
            return []
        off = self.rva2off(rva)
        if off is None:
            return []
        if self.is64:
            cb_va = struct.unpack_from("<Q", self.d, off + 24)[0]
        else:
            cb_va = struct.unpack_from("<I", self.d, off + 12)[0]
        out = []
        if cb_va:
            o = self.rva2off(cb_va - self.image_base)
            step = 8 if self.is64 else 4
            while o is not None and len(out) < 64:
                v = struct.unpack_from("<Q" if self.is64 else "<I", self.d, o)[0]
                if not v:
                    break
                out.append(hex(v - self.image_base))
                o += step
        return out


def entropy(b):
    if not b:
        return 0.0
    c = [0] * 256
    for x in b:
        c[x] += 1
    n = len(b)
    return -sum((v / n) * math.log2(v / n) for v in c if v)


def strings(data, minlen=5):
    for m in re.finditer(rb"[\x20-\x7e\t]{%d,}" % minlen, data):
        yield m.start(), "a", m.group().decode("latin1")
    for m in re.finditer(rb"(?:[\x20-\x7e]\x00){%d,}" % minlen, data):
        yield m.start(), "u", m.group().decode("utf-16le")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--json")
    ap.add_argument("--grep")
    ap.add_argument("--max", type=int, default=60, help="max hits per topic / grep")
    ap.add_argument("--minlen", type=int, default=5)
    a = ap.parse_args()
    with open(a.file, "rb") as f:
        data = f.read()
    pe = PE(data)
    rep = dict(file=a.file, size=len(data), is64=pe.is64, timestamp=pe.timestamp,
               image_base=hex(pe.image_base), entry=hex(pe.entry))
    rep["sections"] = []
    for s in pe.sections:
        blob = data[s["raw"]:s["raw"] + s["rsize"]]
        rep["sections"].append(dict(name=s["name"], va=hex(s["va"]), vsize=s["vsize"], rsize=s["rsize"],
                                    flags=hex(s["flags"]), entropy=round(entropy(blob[:4_000_000]), 3)))
    rep["imports"] = pe.imports()
    rep["exports"] = pe.exports()
    rep["tls_callbacks"] = pe.tls_callbacks()
    hits = defaultdict(list)
    grep_hits = []
    gre = re.compile(a.grep, re.I) if a.grep else None
    tre = {k: re.compile(v) for k, v in TOPICS.items()}
    for off, kind, s in strings(data, a.minlen):
        for k, r in tre.items():
            if len(hits[k]) < a.max and r.search(s):
                hits[k].append((hex(off), kind, s[:200]))
        if gre and len(grep_hits) < a.max and gre.search(s):
            grep_hits.append((hex(off), kind, s[:240]))
    rep["topics"] = hits
    if gre:
        rep["grep"] = grep_hits
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(rep, f, indent=1)
        print("wrote", a.json)
        return
    print("%s  %d bytes  %s  entry %s  base %s" % (a.file, len(data), "PE32+" if pe.is64 else "PE32", rep["entry"], rep["image_base"]))
    print("\n== sections")
    for s in rep["sections"]:
        print("  %-8s va %-9s vsize %-9d raw %-9d flags %s  entropy %.2f" % (s["name"], s["va"], s["vsize"], s["rsize"], s["flags"], s["entropy"]))
    print("\n== imports")
    for dll, fns in rep["imports"].items():
        print("  %s (%d): %s" % (dll, len(fns), ", ".join(fns[:400])))
    print("\n== exports (%d)" % len(rep["exports"]))
    for e in rep["exports"][:200]:
        print("  %s #%d rva %s%s" % (e["name"], e["ordinal"], hex(e["rva"]), (" -> " + e["forward"]) if e["forward"] else ""))
    print("\n== TLS callbacks:", rep["tls_callbacks"])
    if gre:
        print("\n== grep %r (%d)" % (a.grep, len(grep_hits)))
        for h in grep_hits:
            print("  %s %s %s" % h)
    else:
        for k in STD_TOPICS_ORDER:
            print("\n== topic %s (%d)" % (k, len(hits[k])))
            for h in hits[k]:
                print("  %s %s %s" % h)


if __name__ == "__main__":
    main()
