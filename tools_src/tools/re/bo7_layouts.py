"""bo7_layouts.py - names and places of the fields in BO7 records, and which of them hold for OUR BO7 version.

It reads two things that stay outside the project (nothing is copied into our tools):
  * the field lists of x64-zt (GPL-3, auroramod/x64-zt, src/games/sat), made for a NEWER BO7 build
  * the GrayWolf profile "bo7", whose sizes and pointer places come from the build we play

    py -3.12 bo7_layouts.py check                      parser proof + every asset type against our version
    py -3.12 bo7_layouts.py show WeaponDamageCommon     fields with their places
    py -3.12 bo7_layouts.py find reload                 fields whose name has this word
    py -3.12 bo7_layouts.py at WeaponCompleteDef 0x120  what stands at this place

MATCH = same size and every pointer our game follows is a pointer (or name) in the list. It is a file check, not a game test.
A name x64-zt calls unknownXX is unknown. Offline, read only.
"""
import argparse
import json
import os
import re
import sys

SRC = os.environ.get("BW_X64ZT", "I:/Blackwing_Work/x64zt_assets_1224/read/src/games/sat")
GW = os.environ.get("BW_GW_BO7", "F:/Blackwing_Tools_Stage_1220/graywolf_v0.23.0/app/zonekit/profiles/bo7")

BASE = {}
for names, s in ((("char", "unsigned char", "signed char", "bool", "std::uint8_t", "std::int8_t", "uint8_t", "int8_t", "std::byte", "byte",
                   "unsigned __int8", "__int8"), 1),
                 (("short", "unsigned short", "std::uint16_t", "std::int16_t", "uint16_t", "int16_t", "unsigned __int16", "__int16",
                   "wchar_t"), 2),
                 (("int", "unsigned int", "unsigned", "long", "unsigned long", "float", "std::uint32_t", "std::int32_t", "uint32_t",
                   "int32_t", "unsigned __int32", "__int32", "DWORD"), 4),
                 (("double", "long long", "unsigned long long", "std::uint64_t", "std::int64_t", "uint64_t", "int64_t", "size_t",
                   "std::size_t", "unsigned __int64", "__int64", "std::uintptr_t", "HANDLE"), 8)):
    for n in names:
        BASE[n] = (s, s)
TOKEN = re.compile(r"[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*|0[xX][0-9A-Fa-f]+|\d+\.?\d*f?|<<|>>|[^\s\w]")


class Layouts:
    """types: name -> {size, align, kind, fields:[{off,name,type,count,ptr,bits}]}; asserted sizes in .want"""

    def __init__(self, src=SRC):
        self.types, self.want, self.want_off, self.const, self.bad = {}, {}, [], {}, []
        text = open(os.path.join(src, "structs.hpp"), encoding="utf-8").read()
        text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
        text = re.sub(r"//[^\n]*", "", text)
        for m in re.finditer(r"assert_sizeof\((\w+),\s*(\w+)\)", text):
            self.want[m[1]] = int(m[2], 0)
        for m in re.finditer(r"assert_offsetof\((\w+),\s*([\w.\[\]]+),\s*(\w+)\)", text):
            self.want_off.append((m[1], m[2], int(m[3], 0)))
        text = re.sub(r"assert_(?:sizeof|offsetof)\([^)]*\);", "", text)
        text = re.sub(r"#pragma\s+pack\(push,\s*(\d+)\)", r" __pack \1 ", text)
        text = re.sub(r"#pragma\s+pack\(pop\)", " __pack 0 ", text)
        text = re.sub(r"^\s*#.*$", "", text, flags=re.M)
        self.t, self.i, self.pack = TOKEN.findall(text), 0, 0
        self.scope()

    # ---- tokens
    def peek(self, n=0):
        return self.t[self.i + n] if self.i + n < len(self.t) else ""

    def next(self):
        self.i += 1
        return self.t[self.i - 1]

    def skip_to(self, end):
        depth = 0
        while self.i < len(self.t):
            x = self.next()
            depth += x in ("{", "(")
            depth -= x in ("}", ")")
            if depth <= 0 and x == end:
                return

    def number(self, toks):
        e = []
        for x in toks:
            if x in self.const:
                e.append(str(self.const[x]))
            elif re.fullmatch(r"0[xX][0-9A-Fa-f]+|\d+", x) or x in ("+", "-", "*", "/", "(", ")", "<<", ">>", "|", "&", "~"):
                e.append(x)
            else:
                raise ValueError("cannot count %r" % " ".join(toks))
        return int(eval("".join(e), {"__builtins__": {}}))  # only digits and operators can be here

    # ---- file level
    def scope(self):
        while self.i < len(self.t):
            x = self.peek()
            if x == "__pack":
                self.next()
                self.pack = int(self.next())
            elif x == "namespace":
                while self.next() != "{":
                    pass
            elif x in ("}", ";"):
                self.next()
            elif x == "typedef":
                self.next()
                self.typedef()
            elif x == "enum":
                self.enum()
            elif x in ("struct", "union") and self.record_ahead():
                self.record()
            else:
                self.skip_to(";")

    def typedef(self):
        toks = []
        while self.peek() != ";":
            toks.append(self.next())
        self.next()
        s = " ".join(toks)
        m = re.fullmatch(r"(.+?) (\w+)((?: \[ \w+ \])*)", s)
        if not m or "(" in s:
            return
        n = 1
        for d in re.findall(r"\[ (\w+) \]", m[3]):
            n *= self.number([d])
        if m[1].endswith("*"):
            self.types[m[2]] = dict(size=8 * n, align=8, kind="alias", of=m[1], fields=[])
        else:
            k = self.lookup(m[1])
            if k:
                self.types[m[2]] = dict(size=k[0] * n, align=k[1], kind="alias", of=m[1], fields=[])

    def enum(self):
        self.next()
        if self.peek() in ("class", "struct"):
            self.next()
        name = self.next() if self.peek() not in (":", "{") else None
        under = "int"
        if self.peek() == ":":
            self.next()
            u = []
            while self.peek() not in ("{", ";"):
                u.append(self.next())
            under = " ".join(u)
        size = self.lookup(under) or (4, 4)
        if name:
            self.types[name] = dict(size=size[0], align=size[1], kind="enum", fields=[], values={})
        if self.next() != "{":
            return name
        value = -1
        while self.peek() != "}":
            key, expr = self.next(), []
            if self.peek() == "=":
                self.next()
                while self.peek() not in (",", "}"):
                    expr.append(self.next())
                try:
                    value = self.number(expr)
                except (ValueError, SyntaxError):
                    value += 1
            else:
                value += 1
            self.const[key] = value
            if name:
                self.types[name]["values"][key] = value
            if self.peek() == ",":
                self.next()
        self.next()
        return name

    def record_ahead(self):
        j = self.i
        while j < len(self.t) and self.t[j] not in ("{", ";"):
            j += 1
        return j < len(self.t) and self.t[j] == "{"

    def lookup(self, name):
        name = re.sub(r"\b(const|volatile|struct|union|enum) ", "", name).strip()
        if name in BASE:
            return BASE[name]
        k = self.types.get(name) or self.types.get(name.split("::")[-1])
        return (k["size"], k["align"]) if k and k["size"] is not None else None

    def record(self, outer=""):
        kind = self.next()
        want_align = 1
        if self.peek() == "alignas":
            self.next()
            self.next()
            x = []
            while self.peek() != ")":
                x.append(self.next())
            self.next()
            want_align = self.number(x)
        name = self.next() if self.peek() not in ("{", ":") else "%s::anon%d" % (outer, self.i)
        fields, off, size, align, unit = [], 0, 0, 1, None
        if self.peek() == ":":
            self.next()
            while self.peek() != "{":
                b = self.next()
                k = self.types.get(b)
                if k:
                    off, align = k["size"], max(align, k["align"])
                    fields += [dict(f) for f in k["fields"]]
        size = off
        self.next()
        known = True

        def place(s, a):
            nonlocal off, size, align
            if self.pack:
                a = min(a, self.pack)
            align = max(align, a)
            if kind == "union":
                size = max(size, s)
                return 0
            at = (off + a - 1) // a * a
            off = at + s
            size = off
            return at

        while self.peek() != "}":
            x = self.peek()
            if x == "__pack":
                self.next()
                self.pack = int(self.next())
                continue
            if x == ";":
                self.next()
                continue
            if x == "enum" and self.enum_ahead():
                nm = self.enum()
                if self.peek() == ";":
                    self.next()
                    continue
                base = nm or "int"
            elif x in ("struct", "union") and self.record_ahead_member():
                base = self.record(outer=name)
                if self.peek() == ";":
                    self.next()
                    if "::anon" in base:          # members of an unnamed inner record belong to this one
                        k = self.types[base]
                        unit = None
                        if k["size"] is None:
                            known = False
                            continue
                        at = place(k["size"], k["align"])
                        fields += [dict(f, off=f["off"] + at) for f in k["fields"]]
                    continue
            else:
                base = None
            toks = []
            depth = 0
            while depth or self.peek() != ";":
                y = self.next()
                depth += y in ("(", "{")
                depth -= y in (")", "}")
                toks.append(y)
            self.next()
            if "=" in toks:
                toks = toks[:toks.index("=")]
            fn = "(" in toks and "*" in toks[toks.index("("):]
            if ("(" in toks and not fn) or "static" in toks or "operator" in toks or "using" in toks:
                continue
            if fn:                                   # pointer to an array or a function
                j = toks.index("(")
                inner = toks[j + 1:toks.index(")", j)]
                nm = next((y for y in inner if re.match(r"[A-Za-z_]", y)), "?")
                dims = 1
                for d in re.findall(r"\[ (.+?) \]", " ".join(inner)):
                    dims *= self.number(d.split())
                at = place(8 * dims, 8)
                fields.append(dict(off=at, name=nm, type=" ".join(toks[:j]) + " (*)", count=dims, ptr=True, size=8 * dims))
                unit = None
                continue
            bits = None
            if ":" in toks:
                j = toks.index(":")
                bits = self.number(toks[j + 1:])
                toks = toks[:j]
            groups, cur, dep = [], [], 0             # int a, b;
            for y in toks:
                dep += y in ("[", "<")
                dep -= y in ("]", ">")
                if y == "," and not dep:
                    groups.append(cur)
                    cur = []
                else:
                    cur.append(y)
            groups.append(cur)
            for g_i, g in enumerate(groups):
                dims = 1
                while g and g[-1] == "]":
                    j = len(g) - 1 - g[::-1].index("[")
                    dims *= self.number(g[j + 1:-1])
                    g = g[:j]
                if bits is not None and (not g or (base is None and g_i == 0 and self.lookup(" ".join(g)))):
                    nm = ""
                else:
                    nm = g.pop()
                if g_i == 0:
                    first = base or " ".join(y for y in g if y != "*")
                stars = g.count("*")
                ty = first + "*" * stars
                k = (8, 8) if stars else self.lookup(first)
                if not k:
                    known = False
                    self.bad.append((name, ty))
                    continue
                if bits is not None:
                    if bits == 0:
                        unit = None
                        continue
                    if kind != "union" and unit and unit[0] == k[0] and unit[2] + bits <= 8 * k[0]:
                        at, start = unit[1], unit[2]
                        unit = (k[0], at, start + bits)
                    else:
                        at, start = place(*k), 0
                        unit = (k[0], at, bits)
                    fields.append(dict(off=at, name=nm, type=ty, count=1, ptr=False, size=k[0], bits=[start, bits]))
                    continue
                unit = None
                at = place(k[0] * dims, k[1])
                fields.append(dict(off=at, name=nm, type=ty, count=dims, ptr=bool(stars), size=k[0] * dims))
        self.next()
        align = max(align, want_align)
        size = max((size + align - 1) // align * align, 1)
        self.types[name] = dict(size=size if known else self.want.get(name), align=align, kind=kind, fields=fields)
        return name

    def record_ahead_member(self):
        j = self.i + 1
        while self.t[j] not in ("{", ";", "*", "["):
            j += 1
        return self.t[j] == "{"

    enum_ahead = record_ahead_member

    # ---- questions
    def flat(self, name, base=0, prefix="", deep=6):
        """all plain fields with their full names; arrays of records entry by entry (up to 64)"""
        k = self.types.get(name)
        if not k:
            return
        for f in k["fields"]:
            sub = self.types.get(f["type"].replace("const ", "").strip()) if not f["ptr"] else None
            if sub and sub["kind"] in ("struct", "union") and deep:
                n = max(f["count"], 1)
                for i in range(min(n, 64)):
                    p = prefix + f["name"] + ("[%d]" % i if n > 1 else "") + "."
                    yield from self.flat(f["type"].replace("const ", "").strip(), base + f["off"] + i * sub["size"], p, deep - 1)
            else:
                yield dict(f, off=base + f["off"], name=prefix + f["name"])

    def pointers(self, name):
        out = set()
        for f in self.flat(name):
            t = f["type"].replace("const ", "").strip()
            al = self.types.get(t, {})
            if f["ptr"] or t == "XHash" or (al.get("kind") == "alias" and al.get("of", "").endswith("*")):
                out.update(range(f["off"], f["off"] + max(f["size"], 8), 8))
        return out

    def proof(self):
        """(right, [(name, ours, asserted)]) for the sizes and places the list itself asserts"""
        wrong = [(n, self.types.get(n, {}).get("size"), s) for n, s in self.want.items() if self.types.get(n, {}).get("size") != s]
        for t, f, o in self.want_off:
            got = next((x["off"] for x in self.types.get(t, {"fields": []})["fields"] if x["name"] == f), None)
            if got != o:
                wrong.append(("%s.%s" % (t, f), got, o))
        return len(self.want) + len(self.want_off) - len(wrong), wrong


def asset_types(src=SRC):
    """BO7 asset name -> record name, from the list x64-zt uses"""
    st = open(os.path.join(src, "structs.hpp"), encoding="utf-8").read()
    num = {m[1]: int(m[2], 0) for m in re.finditer(r"(ASSET_TYPE_\w+)\s*=\s*(\w+)", st)}
    names = re.search(r"asset_type_names\[\]\s*\{(.*?)\};", open(os.path.join(src, "dump.cpp"), encoding="utf-8").read(), re.S)[1]
    names = re.findall(r'"([^"]+)"', names)
    return {names[num[m[1]]]: m[2] for m in re.finditer(r"x\((ASSET_TYPE_\w+),\s*\w+,\s*(\w+)\)",
                                                       open(os.path.join(src, "sat.hpp"), encoding="utf-8").read()) if m[1] in num}


def our_version(gw=GW):
    """asset name -> (size, places the game's own reader follows as pointers) of the build we play"""
    out = {}
    for fn in ("tables.generated.txt", "tables.hand.txt"):
        name = None
        for line in open(os.path.join(gw, fn), encoding="utf-8"):
            if line.startswith("### "):
                name = line[4:].strip()
                out[name] = [None, set()]
            elif name and line.startswith("SELF|") and re.fullmatch(r"SELF\|(0x[0-9a-f]+|\d+)\s*", line):
                out[name][0] = int(line[5:], 0)
            elif name:
                m = re.match(r"(?:IF\|\(u64@(0x[0-9a-f]+|\d+) >> 63\)|STR\+?\|(0x[0-9a-f]+|\d+)\s*$)", line)
                if m:
                    out[name][1].add(int(m[1] or m[2], 0))
    return out


def compare(lay=None, src=SRC, gw=GW):
    lay = lay or Layouts(src)
    ours, rows = our_version(gw), []
    for asset, rec in sorted(asset_types(src).items()):
        o = ours.get(asset)
        size = lay.types.get(rec, {}).get("size")
        if not o or not o[0]:
            rows.append((asset, rec, size, None, "NOT KNOWN", []))
            continue
        miss = sorted(o[1] - lay.pointers(rec))
        state = "OTHER SIZE" if o[0] != size else "MATCH" if not miss else "CHECK"
        rows.append((asset, rec, size, o[0], state, miss))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("check", "show", "find", "at", "json"))
    ap.add_argument("args", nargs="*")
    a = ap.parse_args(argv)
    if not os.path.isfile(os.path.join(SRC, "structs.hpp")):
        print("x64-zt's field list is not on this PC (%s). Set BW_X64ZT to src/games/sat of a download." % SRC)
        return 2
    lay = Layouts()
    if a.what == "check":
        ok, wrong = lay.proof()
        print("reader proof: %d sizes and places right, %d wrong" % (ok, len(wrong)))
        for w in wrong[:30]:
            print("   %s: %s, list says %s" % w)
        rows = compare(lay)
        for st in ("MATCH", "CHECK", "OTHER SIZE", "NOT KNOWN"):
            r = [x for x in rows if x[4] == st]
            print("\n%s: %d" % (st, len(r)))
            print("   " + ", ".join(x[0] + ("" if st in ("MATCH", "NOT KNOWN") else " (%s, ours %s%s)" % (
                hex(x[2] or 0), hex(x[3]), "".join(" +" + hex(m) for m in x[5][:4]))) for x in r))
        return 1 if wrong else 0
    if a.what == "show":
        for f in lay.flat(a.args[0], deep=int(a.args[1]) if len(a.args) > 1 else 0):
            print("%6s  %-28s %s%s%s" % (hex(f["off"]), f["type"], f["name"], "[%d]" % f["count"] if f["count"] != 1 else "",
                                         " bits %d..%d" % (f["bits"][0], sum(f["bits"]) - 1) if f.get("bits") else ""))
        print("size", hex(lay.types[a.args[0]]["size"]))
    elif a.what == "find":
        for n, k in lay.types.items():
            for f in k["fields"]:
                if a.args[0].lower() in f["name"].lower():
                    print("%s +%s %s %s" % (n, hex(f["off"]), f["type"], f["name"]))
    elif a.what == "at":
        o = int(a.args[1], 0)
        for f in lay.flat(a.args[0]):
            if f["off"] <= o < f["off"] + f["size"]:
                print("%s %s %s" % (hex(f["off"]), f["type"], f["name"]))
    else:
        json.dump(dict(types=lay.types, compare=compare(lay)), open(a.args[0], "w"), indent=1)
        print("written", a.args[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
