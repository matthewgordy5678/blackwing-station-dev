"""bo7_manifest_fb (from NATIVE-ID-REWRITE-426, Claude 2; shared by bw_native_pkg_validate, 437): BO7 zone manifest (TAFA FlatBuffers) encoder, emulating the C++ FlatBufferBuilder.
Schema as read from stock blobs: root table {0: [Record], 1: u32, 2: (never present), 3: sub-table {0: u32}, 4: u32};
Record {0: u64 id, 1: u32 type hash, 2: u32 payload size, 3: u8 flag, 5: alloc table {0: u32 size, 5: u32 alignment}}
(3 and 5 only on xmodeldetailcollision / physicsasset / dynamicbones / proceduralbones). Root f1 = number of records
with an alloc table; root sub-table u32 = sum of their sizes when the zone has no xmodeldetailcollision (f4 absent). Field add order (from stock layouts): record id, type, size;
root f4, f3, f1, f0; build order records, vector, sub-table, root. f1, f4 and the sub-table's u32 are copied from the
source manifest (meaning unknown). Self-test: decode(blob) -> encode(...) == blob for stock manifests."""
import struct


class Builder:
    """back-to-front buffer like the C++ vector_downward: data lives in buf[head:]"""
    def __init__(self, cap=1024):
        self.buf = bytearray(cap)
        self.head = cap
        self.minalign = 1
        self.vtables = []               # offsets (from end) of written vtables
        self.cur = None
        self.obj_start = 0

    def size(self):
        return len(self.buf) - self.head

    def _room(self, n):
        if self.head < n:
            old = len(self.buf)
            new = max(old * 2, old + n)
            nb = bytearray(new)
            nb[new - (old - self.head):] = self.buf[self.head:]
            self.head = new - (old - self.head)
            self.buf = nb
        self.head -= n

    def pad(self, n):
        self._room(n)
        self.buf[self.head:self.head + n] = b"\0" * n

    def prep(self, sz, additional):
        if sz > self.minalign:
            self.minalign = sz
        n = (-(self.size() + additional)) & (sz - 1)
        if n:
            self.pad(n)

    def put(self, fmt, v):
        n = struct.calcsize(fmt)
        self._room(n)
        struct.pack_into(fmt, self.buf, self.head, v)

    def put_bytes(self, bs):
        self._room(len(bs))
        self.buf[self.head:self.head + len(bs)] = bs

    def at(self, off):
        """buffer index of an offset-from-end"""
        return len(self.buf) - off

    def push(self, fmt, v):
        self.prep(struct.calcsize(fmt), 0)
        self.put(fmt, v)
        return self.size()

    def start_table(self):
        self.cur = {}
        self.obj_start = self.size()

    def add(self, field, fmt, v, default=0):
        if v == default:
            return
        self.cur[field] = self.push(fmt, v)

    def add_offset(self, field, off):
        self.prep(4, 0)
        self.put("<I", self.size() - off + 4)
        self.cur[field] = self.size()

    def end_table(self):
        loc = self.push("<i", 0)
        nfield = (max(self.cur) + 1) if self.cur else 0
        vt = [0] * nfield
        for f, at in self.cur.items():
            vt[f] = loc - at
        vbytes = struct.pack("<HH", 4 + 2 * nfield, loc - self.obj_start) + b"".join(struct.pack("<H", x) for x in vt)
        use = None
        for v in self.vtables:
            p = self.at(v)
            if self.buf[p:p + len(vbytes)] == vbytes:
                use = v
                break
        if use is None:
            self.put_bytes(vbytes)
            use = self.size()
            self.vtables.append(use)
        struct.pack_into("<i", self.buf, self.at(loc), use - loc)
        self.cur = None
        return loc

    def vector_offsets(self, offs):
        self.prep(4, 4 * len(offs))
        for o in reversed(offs):
            self.prep(4, 0)
            self.put("<I", self.size() - o + 4)
        self.put("<I", len(offs))
        return self.size()

    def finish(self, root):
        self.prep(self.minalign, 4)
        self.prep(4, 0)
        self.put("<I", self.size() - root + 4)
        return bytes(self.buf[self.head:])


def _table(blob, t):
    vt = t - struct.unpack_from("<i", blob, t)[0]
    vs = struct.unpack_from("<H", blob, vt)[0]
    return [struct.unpack_from("<H", blob, vt + 4 + 2 * k)[0] for k in range((vs - 4) // 2)]


def decode(blob):
    """-> (records [(id, type, size)], root {"f1": u32|None, "f4": u32|None, "sub": u32|None (field 3 table's field 0)})"""
    u32 = lambda o: struct.unpack_from("<I", blob, o)[0]
    root = u32(0)
    fo = _table(blob, root) + [0] * 5
    f0 = root + fo[0]
    vec = f0 + u32(f0)
    recs = []
    for i in range(u32(vec)):
        e = vec + 4 + 4 * i
        t = e + u32(e)
        tf = _table(blob, t) + [0] * 6
        if any(tf[6:]) or tf[4]:
            raise ValueError("record %d has a field this decoder does not know" % i)
        rid = struct.unpack_from("<Q", blob, t + tf[0])[0] if tf[0] else 0
        rty = u32(t + tf[1]) if tf[1] else 0
        rsz = u32(t + tf[2]) if tf[2] else 0
        flag = blob[t + tf[3]] if tf[3] else None
        alloc = None
        if tf[5]:
            st = t + tf[5] + u32(t + tf[5])
            sf = _table(blob, st) + [0] * 6
            if any(sf[1:5]) or any(sf[6:]):
                raise ValueError("record %d alloc table has an unknown field" % i)
            alloc = (u32(st + sf[0]) if sf[0] else 0, u32(st + sf[5]) if sf[5] else 0)
        recs.append((rid, rty, rsz, flag, alloc))
    meta = {"f1": u32(root + fo[1]) if fo[1] else None, "f4": u32(root + fo[4]) if fo[4] else None, "sub": None, "has_f3": bool(fo[3])}
    if fo[3]:
        st = root + fo[3] + u32(root + fo[3])
        sf = _table(blob, st) + [0]
        meta["sub"] = u32(st + sf[0]) if sf[0] else None
    return recs, meta


def encode(recs, meta):
    b = Builder()
    offs = []
    for rec in recs:
        rid, rty, rsz = rec[:3]
        flag = rec[3] if len(rec) > 3 else None
        alloc = rec[4] if len(rec) > 4 else None
        at = None
        if alloc is not None:
            b.start_table()
            b.add(0, "<I", alloc[0])
            b.add(5, "<I", alloc[1])
            at = b.end_table()
        b.start_table()
        b.add(0, "<Q", rid)
        b.add(1, "<I", rty)
        b.add(2, "<I", rsz)
        if flag is not None:
            b.add(3, "<B", flag)
        if at is not None:
            b.add_offset(5, at)
        offs.append(b.end_table())
    vec = b.vector_offsets(offs)
    sub = None
    if meta.get("has_f3", True):
        b.start_table()
        if meta.get("sub") is not None:
            b.add(0, "<I", meta["sub"])
        sub = b.end_table()
    b.start_table()
    if meta.get("f4") is not None:
        b.add(4, "<I", meta["f4"])
    if sub is not None:
        b.add_offset(3, sub)
    if meta.get("f1") is not None:
        b.add(1, "<I", meta["f1"])
    b.add_offset(0, vec)
    root = b.end_table()
    return b.finish(root)
