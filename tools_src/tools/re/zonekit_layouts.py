"""zonekit_layouts.py - summarise BO7 asset struct layouts from GrayWolf's zonekit reader tables (read-only).

GrayWolf (Kenshin9977, GPL-3.0) ships per-game "zonekit" profiles generated from each game's own zone
loaders. For BO7 they are at  C:\\Tools\\GrayWolf\\app\\zonekit\\profiles\\bo7\\
    types.json             asset type id -> name, and each type's loader RVA in cod25-cod.exe
    tables.generated.txt   one table per loader: SELF|<struct size>, then the pointer fields it follows
    tables.hand.txt        hand-written overrides
This script only READS those text files and prints, per asset type, a tree of
  offset  ->  what is loaded there (string, raw bytes, array of N x elem_size of sub-struct, inline sub-struct)
so we know header sizes and where the vertex / index / material pointers live without running anything.

Usage:
  py -3.12 -I zonekit_layouts.py                       # the geometry-relevant types (default list)
  py -3.12 -I zonekit_layouts.py --types xmodel,xmodelsurfs --depth 3
  py -3.12 -I zonekit_layouts.py --json out.json       # machine-readable
  py -3.12 -I zonekit_layouts.py --list                # every type id + name + loader + header size
"""
import argparse
import json
import os
import re

PROFILE = r"C:\Tools\GrayWolf\app\zonekit\profiles\bo7"
DEFAULT_TYPES = ["xmodel", "xmodelsurfs", "material", "techset", "image", "col_map", "com_map", "navmesh",
                 "aipaths", "map_ents", "gfx_map", "gfx_map_trzone", "collisiontile", "xmodeldetailcollision",
                 "physicsasset", "scriptbrushmodel", "streaminginfo"]


def parse_tables(paths):
    tables, order = {}, []
    for p in paths:
        if not os.path.exists(p):
            continue
        cur = None
        with open(p, encoding="utf-8", errors="replace") as f:
            for ln in f:
                ln = ln.rstrip("\n")
                if ln.startswith("### "):
                    cur = ln[4:].strip()
                    tables[cur] = {"alias": None, "lines": []}  # hand tables override generated ones
                    order.append(cur)
                elif cur and ln.startswith("# = "):
                    tables[cur]["alias"] = ln[4:].strip()
                elif cur and ln and not ln.startswith("#"):
                    tables[cur]["lines"].append(ln)
    alias = {}
    for name, t in tables.items():
        if t["alias"]:
            alias[t["alias"]] = name
    return tables, alias


def summarise(tables, alias, name, depth, seen=None):
    """Return {'size':int,'fields':[{'off','kind','detail','sub'}]} for table `name`."""
    seen = seen or set()
    tname = alias.get(name, name)
    t = tables.get(tname)
    if t is None:
        return {"name": name, "missing": True}
    out = {"name": tname, "size": None, "fields": []}
    stack = []  # offsets of open IF u64@off pointer tests
    for ln in t["lines"]:
        parts = ln.split("|")
        op = parts[0]
        if op == "SELF":
            out["size"] = int(parts[1], 16)
        elif op == "IF":
            m = re.match(r"u64@(0x[0-9a-f]+) != 0$", parts[1])
            stack.append(int(m.group(1), 16) if m else None)
        elif op == "ENDIF":
            if stack:
                stack.pop()
        else:
            ptr = next((s for s in reversed(stack) if s is not None), None)
            f = {"ptr_at": hex(ptr) if ptr is not None else None, "op": op}
            if op == "READ":
                if parts[1] == "8" and ptr is not None:
                    continue  # the 8-byte stream descriptor every pointer reads first
                f["detail"] = "raw bytes: " + parts[1]
            elif op in ("STR+", "STR"):
                f["detail"] = "string at " + parts[1]
            elif op == "ARRAY":
                f["detail"] = "array count=%s elem=0x%x -> %s" % (parts[1], int(parts[2], 16), parts[3])
                if depth > 0 and parts[3] not in seen:
                    f["sub"] = summarise(tables, alias, parts[3], depth - 1, seen | {parts[3]})
            elif op == "AT":
                f["detail"] = "inline struct at %s -> %s" % (parts[1], parts[2])
                f["ptr_at"] = parts[1]
                if depth > 0 and parts[2] not in seen:
                    f["sub"] = summarise(tables, alias, parts[2], depth - 1, seen | {parts[2]})
            else:
                f["detail"] = "|".join(parts[1:])
            out["fields"].append(f)
    return out


def show(s, indent=0, label=""):
    pad = "  " * indent
    if s.get("missing"):
        print("%s%s(no table %s)" % (pad, label, s["name"]))
        return
    print("%s%s%s  size=%s" % (pad, label, s["name"], hex(s["size"]) if s["size"] is not None else "?"))
    for f in s["fields"]:
        print("%s  @%-6s %s" % (pad, f["ptr_at"] or "-", f["detail"]))
        if "sub" in f:
            show(f["sub"], indent + 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=PROFILE)
    ap.add_argument("--types", default=",".join(DEFAULT_TYPES))
    ap.add_argument("--depth", type=int, default=1)
    ap.add_argument("--json")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    types = json.load(open(os.path.join(a.profile, "types.json"), encoding="utf-8"))
    names = types.get("names", {})
    loaders = types.get("loaders", {})
    tables, alias = parse_tables([os.path.join(a.profile, "tables.generated.txt"),
                                  os.path.join(a.profile, "tables.hand.txt")])
    byname = {v: k for k, v in names.items()}
    if a.list:
        for k in sorted(names, key=int):
            t = tables.get(names[k])
            size = None
            if t:
                for ln in t["lines"]:
                    if ln.startswith("SELF|"):
                        size = ln.split("|")[1]
                        break
            print("%4s %-34s loader %-10s header %s" % (k, names[k], loaders.get(k, "?"), size))
        return
    res = {}
    for tn in [x.strip() for x in a.types.split(",") if x.strip()]:
        s = summarise(tables, alias, tn, a.depth)
        s["type_id"] = byname.get(tn)
        s["loader_rva"] = loaders.get(byname.get(tn, ""), None)
        res[tn] = s
        if not a.json:
            print("\n== type %s (id %s, loader %s)" % (tn, s["type_id"], s["loader_rva"]))
            show(s)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)
        print("wrote", a.json)


if __name__ == "__main__":
    main()
