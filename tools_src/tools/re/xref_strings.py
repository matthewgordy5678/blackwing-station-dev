"""xref_strings.py - find which functions use given strings in a disassembled PE (read-only analysis).

Input: the PE file and a dumpbin listing made with
    dumpbin /nologo /disasm:nobytes /section:.text <file> > out.asm
(dumpbin ships with Visual Studio; in Git Bash set MSYS_NO_PATHCONV=1 first).

For every string matching --pat it finds the RIP-relative references ("[0000000180xxxxxx]") in the
listing, maps each one to its function (via the .pdata unwind table) and prints:
  string -> function start -> the calls / string refs made in that function (a "call summary").
With --dump it prints the whole function body.

Usage:
  py -3.12 -I xref_strings.py <pe> <asm> --pat "images: .*load hook" [--dump] [--maxfn 6]
"""
import argparse
import bisect
import re
import struct
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pe_survey import PE  # noqa: E402

LINE = re.compile(r"^\s+([0-9A-F]{16}):\s+(\S+)\s*(.*)$")
REF = re.compile(r"([0-9A-F]{16})")


def load_asm(path):
    addrs, lines = [], []
    with open(path, "r", encoding="latin1") as f:
        for ln in f:
            m = LINE.match(ln)
            if m:
                addrs.append(int(m.group(1), 16))
                lines.append((m.group(2), m.group(3).strip()))
    return addrs, lines


def pdata_funcs(pe):
    rva, size = pe.dirs[3]
    off = pe.rva2off(rva)
    out = []
    for i in range(size // 12):
        b, e, u = struct.unpack_from("<III", pe.d, off + 12 * i)
        if b:
            out.append((b, e))
    out.sort()
    return out


def find_strings(pe, pat):
    r = re.compile(pat)
    res = []
    for m in re.finditer(rb"[\x20-\x7e\t]{4,}", pe.d):
        s = m.group().decode("latin1")
        if r.search(s):
            rva = pe.off2rva(m.start())
            if rva is not None:
                res.append((rva, s))
    for m in re.finditer(rb"(?:[\x20-\x7e]\x00){4,}", pe.d):
        s = m.group().decode("utf-16le")
        if r.search(s):
            rva = pe.off2rva(m.start())
            if rva is not None:
                res.append((rva, "[u16] " + s))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pe")
    ap.add_argument("asm")
    ap.add_argument("--pat", required=True)
    ap.add_argument("--dump", action="store_true")
    ap.add_argument("--maxfn", type=int, default=8)
    a = ap.parse_args()
    pe = PE(open(a.pe, "rb").read())
    base = pe.image_base
    addrs, lines = load_asm(a.asm)
    funcs = pdata_funcs(pe)
    fstarts = [f[0] for f in funcs]
    # index of references
    refidx = {}
    for i, (mn, ops) in enumerate(lines):
        for m in REF.finditer(ops):
            refidx.setdefault(int(m.group(1), 16), []).append(i)
    # string table for the call summary
    allstr = {}
    for m in re.finditer(rb"[\x20-\x7e\t]{5,}", pe.d):
        rva = pe.off2rva(m.start())
        if rva:
            allstr[base + rva] = m.group().decode("latin1")[:90]
    shown = set()
    for rva, s in find_strings(pe, a.pat):
        va = base + rva
        refs = refidx.get(va, [])
        print("\nSTRING %s %r  refs=%d" % (hex(va), s[:120], len(refs)))
        for i in refs[: a.maxfn]:
            ia = addrs[i] - base
            k = bisect.bisect_right(fstarts, ia) - 1
            fb, fe = funcs[k] if k >= 0 else (ia, ia + 1)
            print("  ref at %s in func %s..%s" % (hex(addrs[i]), hex(base + fb), hex(base + fe)))
            if (fb, fe) in shown:
                continue
            shown.add((fb, fe))
            lo = bisect.bisect_left(addrs, base + fb)
            hi = bisect.bisect_left(addrs, base + fe)
            for j in range(lo, hi):
                mn, ops = lines[j]
                if a.dump:
                    print("    %s %s %s" % (hex(addrs[j]), mn, ops))
                    continue
                note = ""
                for m in REF.finditer(ops):
                    t = int(m.group(1), 16)
                    if t in allstr:
                        note = '  "%s"' % allstr[t]
                if mn == "call" or note or mn.startswith("jmp") and "qword ptr" in ops:
                    print("    %s %s %s%s" % (hex(addrs[j]), mn, ops, note))


if __name__ == "__main__":
    main()
