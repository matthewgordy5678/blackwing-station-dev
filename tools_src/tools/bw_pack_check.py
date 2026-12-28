"""bw_pack_check.py - looks inside finished packs (mod.ff) the way BO7 reads them and says in words what does not fit.

    py -3.12 bw_pack_check.py <mod.ff or mod folder> ...
    py -3.12 bw_pack_check.py --game                       every pack in Kronos' mod folder
    py -3.12 bw_pack_check.py --game --json out.json

  BROKEN    the pack can not be read to its end with BO7's own reading order, or a record is cut
  LOST LINK a record points to a part (by its key) that no part of the pack gives; BO7 stops with an error at such a link
  MISSING   a model, move, picture or material that is neither in this pack, nor in another pack checked with it, nor in the game's files
            (moves and models are often found by the script at run time; those are not seen here)
With x64-zt's field list on this PC (see re/bo7_layouts.py) the message names the field; without it only the place.
Reads only. OK is a file check, not a game test. Ends with 1 when a pack is BROKEN or has a LOST LINK.
"""
import argparse
import collections
import glob
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = HERE if os.path.isfile(os.path.join(HERE, "bo7_map_inspect.py")) else os.path.join(HERE, "..", "..", "tools")
for p in (os.path.join(TOOLS, "re"), TOOLS, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)
import bo7_ff_writer as W  # noqa: E402
import bo7_map_inspect as I  # noqa: E402

M63, M60 = (1 << 63) - 1, (1 << 60) - 1
GAME = "C:/BO7 Kronos/cod25"
# parts BO7 has without a file: every pack of the game's own linker names them, the released Nuketown Zombies map too
BUILT_IN = {0x4A882744BC523875, 0x3C29EEFF15212C37, 0x52BF4F2DF5814A92, 0x712E9ED567832D79, 0x179498B6BF9AD627, 0x4FC314EEB1A40EF7,
            0x5C2D1C3E952CB190, 0x3FFFFFFFFFFFFFFF}
KINDS = {"xmodel": "model", "xanim": "anim", "image": "image", "material": "material"}


def name_hash(s):
    h = 0x47F5817A5EF961BA
    for c in s.lower().replace("\\", "/").encode("latin-1", "replace"):
        h = ((h ^ c) * 0x100000001B3) & ((1 << 64) - 1)
    return h & M63


class Fields:
    """names of places; empty when the list is not on this PC"""

    def __init__(self):
        self.lay = self.T = None
        self.tab = {}
        try:
            import bo7_layouts as L
            self.T, self.lay = L.asset_types(), L.Layouts()
            self.same = {r[0] for r in L.compare(self.lay) if r[4] == "MATCH"}
        except Exception:  # noqa: BLE001  no list, no names
            self.lay = None

    def at(self, kind, off):
        if not self.lay or kind not in self.same:
            return "+0x%x" % off
        if kind not in self.tab:
            rec = self.T[kind]
            self.tab[kind] = (self.lay.types[rec]["size"], list(self.lay.flat(rec)))
        size, fl = self.tab[kind]
        if off >= size:
            return "its data +0x%x" % off
        f = next((f for f in fl if f["off"] <= off < f["off"] + f["size"]), None)
        return "%s (%s) +0x%x" % (f["name"], f["type"], off) if f else "+0x%x" % off


def read(path, profile=None):
    import bw_finish_pack
    with open(path, "rb") as f:
        b = f.read()
    return walk(bw_finish_pack.unpack(b, GAME + "/oo2core_8_win64.dll"), profile)       # also files built for another loader (IWffc100)


def walk(raw, profile=None):
    """-> (raw, zone, links); links = [(owner index, place in the owner, type or '' for a key, name or key)]"""
    uses, refs, defs = [], [], set()
    o_ptr, o_slot, o_load = I.Walker.ptr, I.Walker._slot, I.Zone._load
    cur = [0, 0]

    def ptr(self, v):
        if v & 0x9000000000000000:
            defs.add(v & M60)
        elif v and v & M60 not in defs:
            refs.append((cur[0], self.c, "", v & M60))
        return o_ptr(self, v)

    def slot(self, t, o):
        if t in self.slot:
            uses.append((cur[0], o, self.slot[t], struct.unpack_from("<Q", self.b, o)[0]))
        return o_slot(self, t, o)

    def load(self, t, o):
        cur[0], cur[1] = len(self.assets), o
        return o_load(self, t, o)
    I.Walker.ptr, I.Walker._slot, I.Zone._load = ptr, slot, load
    try:
        z = I.Zone(raw, profile, strict=False)
    finally:
        I.Walker.ptr, I.Walker._slot, I.Zone._load = o_ptr, o_slot, o_load
    return raw, z, uses, refs


def words(path):
    """for other tools: '' = fine or not to be judged here, else one sentence for the owner"""
    try:
        _raw, z, _uses, refs = read(path)
    except Exception:  # noqa: BLE001  another kind of file, or the reading order is not on this PC
        return ""
    if z.error:
        return "Its model file stops in the middle when it is read the way BO7 does."
    if refs:
        return "%d links in its model file point to parts that are not in it. BO7 can close with an error at such a link." % len({r[3] for r in refs})
    return ""


def game_names():
    """hashes of the game's models, moves, pictures and materials; None when the index is not there"""
    try:
        import bo7_zone_db as DB
        out = collections.defaultdict(set)
        for kind, name in DB.ZoneDB().names:
            kind = DB.TYPES.get(kind, kind)
            m = re.fullmatch(r"(?:hash_|0x|x?\$?)([0-9a-fA-F]{16})", name)
            out[kind].add(int(m[1], 16) & M63 if m else name_hash(name))
        return out
    except Exception as e:  # noqa: BLE001
        print("the game's name list can not be read (%s): MISSING is not judged" % e)
        return None


def files_of(args):
    out = []
    for a in args:
        out += [a] if os.path.isfile(a) else sorted(glob.glob(os.path.join(glob.escape(a), "**", "*.ff"), recursive=True))
    return out


def label(p):
    p = p.replace("\\", "/")
    d = os.path.basename(os.path.dirname(p))
    return d if p.endswith("/mod.ff") else d + "/" + os.path.basename(p)


def check(paths, names=None, fields=None, log=print):
    fields, prof = fields or Fields(), I.load_profile()
    res, have, seen = {}, collections.defaultdict(set), {}
    for p in paths:
        key = os.stat(p)
        key = (key.st_dev, key.st_ino) if key.st_ino else p
        if key in seen:
            continue                                      # the same file under a second name
        seen[key] = p
        r = res[p] = dict(broken="", lost=[], uses=[], kinds={}, assets=0)
        try:
            raw, z, uses, refs = read(p, prof)
        except Exception as e:  # noqa: BLE001
            r["broken"] = "%s: %s" % (type(e).__name__, str(e)[:200])
            continue
        A = z.assets
        r.update(broken=z.error, assets=len(A), kinds=dict(collections.Counter(a["type"] for a in A)))
        for a in A:
            have[a["type"]].add(a["name"])
        for i, at, _t, k in refs:
            if i < len(A):
                a = A[i]
                spot = next((o for o in range(a["offset"], min(a["offset"] + a["size"], len(raw)) - 7, 8)
                             if struct.unpack_from("<Q", raw, o)[0] & M60 == k), at)
                r["lost"].append("%s %016x: %s -> key %015x" % (a["type"], a["name"], fields.at(a["type"], spot - a["offset"]), k))
        for i, at, t, v in uses:
            if v and i < len(A) and t in KINDS:
                r["uses"].append((i, A[i]["type"], A[i]["name"], at - A[i]["offset"], t, v))
    return res, have, fields


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("packs", nargs="*")
    ap.add_argument("--game", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    paths = files_of(a.packs + ([GAME + "/kronos/mods"] if a.game else []))
    if not paths:
        ap.error("no pack given")
    res, have, fields = check(paths)
    names, bad = game_names(), 0
    for r in res.values():
        r["missing"] = sorted({"%s %016x: %s %016x at %s" % (k, n, t, v & M63, fields.at(k, at)) for _i, k, n, at, t, v in r["uses"]
                               if names and v & M63 not in BUILT_IN and v & M63 not in have[t] and v & M63 not in names[KINDS[t]]})
    for p, r in res.items():
        state = "BROKEN" if r["broken"] else "LOST LINK" if r["lost"] else "OK"
        bad += state != "OK"
        print("%-9s %-52s %5d parts%s" % (state, label(p)[:52], r["assets"], "  " + r["broken"] if r["broken"] else ""))
        for x in r["lost"][:8]:
            print("            " + x)
        if r["missing"]:
            print("            MISSING %d: %s" % (len(r["missing"]), "; ".join(r["missing"][:3])))
    print("\n%d packs, %d not right. A file check, not a game test." % (len(res), bad))
    if a.json:
        json.dump({p: {k: v for k, v in r.items() if k != "uses"} for p, r in res.items()}, open(a.json, "w"), indent=1)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
