"""bo7_block_keys.py (Claude 2, 2026-12-10, NATIVE-426c): in-zone block keys of an unpacked BO7 zone. Read-only.

A zone stream defines shared blocks once (pointer value with bit 63 or bit 60 + a 60-bit key, the block's bytes follow at the
walk's cursor) and later refers to them by the key alone. A reference whose key no block of the SAME zone defines is the class
of DEV ERROR 0x44F14881: the 12-06 collision tiles (string "base" referenced, never defined) and 426-L live run 1 (main zone:
228 such references, fatal in the second it was accepted). Stock zones have 0 (zm_sat_ruby main: 39,221 block links, every
definition before its references).

  undefined(raw)            -> {key: first referring asset type}; {} = clean (over the assets the walk reads)
  guard(raw, label)         -> raises ValueError when undefined(raw) is not empty (bo7_native_map, before every write);
                               returns '' or the walk error when the walk stopped early
  block_walk(raw)           -> dict(bdep, refs_at, blocks, first, zone): per asset the assets that first define a key it
                               refers to, every reference with its cursor, every key's first definition with its extent
                               (needs bo7_map_inspect with the pend() hook, rev 426c)
Same walk as tools/re/bw_undef_ref_scan.py and the validator's 450c undef_refs check.
"""
import collections
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (os.path.dirname(HERE),):
    if os.path.isfile(os.path.join(_d, "bo7_map_inspect.py")) and _d not in sys.path:
        sys.path.insert(0, _d)
import bo7_map_inspect as I  # noqa: E402

M60 = (1 << 60) - 1
FLAGS = 0x9000000000000000


def block_walk(raw, profile=None, strict=True):
    defs = collections.defaultdict(set)
    refs_at = collections.defaultdict(list)
    blocks, st = {}, []
    has_pend = hasattr(I.Walker, "pend")

    def ptr(self, v):
        i = len(self._z_assets)
        if v & FLAGS:
            k = v & M60
            defs[i].add(k)
            if v >> 63:
                self.defs.append(k)
            for _k, rec in st:
                rec[4] = True                       # the enclosing blocks hold a nested pointer
            rec = [i, v >> 60, self.c, None, False]
            st.append((k, rec))
            if k and k not in blocks:
                blocks[k] = rec
            return True
        if v:
            self.refs.append(v & M60)
            refs_at[i].append((v & M60, self.c))
        return False

    def pend(self):
        _k, rec = st.pop()
        rec[3] = self.c

    o_ptr, o_load = I.Walker.ptr, I.Zone._load

    def load(self, t, o):
        self.W._z_assets = self.assets
        return o_load(self, t, o)
    I.Walker.ptr, I.Zone._load = ptr, load
    if has_pend:
        o_pend = I.Walker.pend
        I.Walker.pend = pend
    try:
        z = I.Zone(raw, profile, strict=strict)
    finally:
        I.Walker.ptr, I.Zone._load = o_ptr, o_load
        if has_pend:
            I.Walker.pend = o_pend
    if has_pend and st:
        raise ValueError("unbalanced block walk (%d open blocks)" % len(st))
    first = {}
    for i in sorted(defs):
        for k in defs[i]:
            first.setdefault(k, i)
    bdep = collections.defaultdict(set)
    for a in z.assets:
        for k in set(a["refs"]):
            d = first.get(k)
            if d is not None and d != a["i"]:
                bdep[a["i"]].add(d)
    return dict(bdep=bdep, refs_at=refs_at, blocks=blocks if has_pend else None, first=first, zone=z)


def undefined(raw, profile=None, with_error=False):
    """{key: first referring asset type} over the assets the walk reads. A walk that stops early still judges the part it
    read correctly (a definition always comes before its references); with_error=True -> (dict, walk error or '')."""
    w = block_walk(raw, profile, strict=False)
    z = w["zone"]
    out = {}
    for a in z.assets:
        for k in a["refs"]:
            if k not in w["first"]:
                out.setdefault(k, a["type"])
    return (out, z.error) if with_error else out


def guard(raw, label, profile=None):
    """refuse a zone with block references no block of the zone defines (DEV ERROR 0x44F14881 class).
    -> '' or the walk error when the walk stopped early (only the assets before it were judged; the caller logs it)"""
    u, err = undefined(raw, profile, with_error=True)
    if u:
        byt = collections.Counter(u.values()).most_common()
        raise ValueError("%s: %d block references this zone never defines (%s): would be DEV ERROR 0x44F14881 class; not written"
                         % (label, len(u), ", ".join("%s %d" % kv for kv in byt)))
    return err
