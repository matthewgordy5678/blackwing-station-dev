"""floor_list.py (Claude 2, Blackwing-1 chat thread dd843cc6, 2026-12-24): the list of floors inside a BO7 map's col_map. Files only, starts nothing.

A BO7 map says in THREE places which floor squares (8192 x 8192, 32 x 32 of them) it has:
  1. the bits: col_map +0xdc, 32 rows of u32, highest bit = column 0; 128 bytes for each layer (u8 at 0x21fc = number of layers, 33 places)
  2. the list: the Havok block of col_map is a HavokPhysicsShapeList (its own field names). Entry 0 is "-1, nothing", entry k belongs to the floor file whose running
     number (collisiontile +0x54) is k: shapeIndices = the square (+ 1024 for each layer), vertCounts, triCounts, minMaxes (world units / 32), shapeContents, convexCounts
  3. the floor files: +0x38 the square, +0x54 the running number. A file without anything solid has number 0 and no entry in the list, its bit is set all the same
And +0x115c is a second picture like 1.: squares whose floor is STREAMED from <map>_cg_<layer>_<square>_tr.ff. For our maps it stays empty.

  read(col)                      -> dict with the lists, the surface table and the bits
  write(col, entries)            -> the same col_map with another list, any length. BO7's own maps come back byte for byte (test_floor_list.py)
  set_floors(col, floors)        -> (new col_map, {square: running number}): exactly these floors, sorted, bits + list + boxes + counts. floors = {square: x} with x =
                                    the bytes of the finished floor file (made of boxes; its surface numbers have to be the ones of THIS level), or
                                    dict(boxes=n, lo=(x,y,z), hi=(x,y,z), contents=c) in world units. Then write the running numbers into the floor files: number(tile, k)
  number(tile bytes, k)          -> the floor file with the running number k
  floor_of(tile bytes, rows)     -> the dict above out of a floor file; rows = read(col)["surfaces"]
  check(col, files)              -> list of what does not fit between the three places; files = {square: running number}

   py -3.15 -B floor_list.py <level's main .ff> [floor pack .ff ...]      looks at a finished level and its floor packs: exit 0 = everything fits

Evidence, all read from BO7's own files: 16 maps come back byte for byte; bits = list = files in 13 maps with their floors in the main file (2 to 483 floors); in zm_sat_scarab
all 59 streamed files have the number of their own line. What the game does with a floor that has no line was never seen. OFFLINE only."""
import struct

PLAYER = 0x10000                                    # this bit alone makes BO7's own invisible walls for players (surface rows with contents 00010000 in locust, firefly, ruby)
HEAD, BITS, STREAM, LAYERS, SIZE, UNIT = 0x2208, 0xdc, 0x115c, 0x21fc, 0xd8, 32.0
ITEMS = ("", "HavokPhysicsShapeList", "T*", "int", "hkStringPtr", "int", "int", "hkVector4", "ShapeTagData", "int", "int", "hknpCompoundShape", "char", "hkFreeListArrayElement", "Node")
INTS = {3: "shapeIndices", 5: "vertCounts", 6: "triCounts", 9: "shapeContents", 10: "convexCounts"}
ONE = {1: 160, 2: 8, 3: 4, 4: 8, 5: 4, 6: 4, 7: 16, 8: 24, 9: 4, 10: 4, 11: 184, 12: 1, 13: 64, 14: 128}       # bytes of one element of each item
ORDER, ROUND = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 11, 13, 14), {11: 8, 12: 1}                              # the order in the file; everything else starts at a multiple of 16


class NotAsKnown(ValueError):
    """a col_map this file does not understand: nothing is changed then"""


def _boxes(b, at, end):
    out = {}
    while at + 8 <= end:
        n = struct.unpack_from(">I", b, at)[0] & 0x3FFFFFFF
        if n < 8 or at + n > end:
            raise NotAsKnown("a Havok section at %d is broken" % at)
        out[bytes(b[at + 4:at + 8]).decode("latin1")] = (at, at + 8, at + n)
        at += n
    return out


def _open(col):
    """where everything stands: (start, end) of the tag file, its sections, the items [(type word, offset, count)], begin of the data"""
    at = col.find(b"TAG0")
    if at < 4 or col.find(b"TAG0", at + 4) >= 0:
        raise NotAsKnown("one Havok block expected")
    s = at - 4; n = struct.unpack_from(">I", col, s)[0] & 0x3FFFFFFF
    if n != struct.unpack_from("<I", col, SIZE)[0] or s + n > len(col):
        raise NotAsKnown("the length of the Havok block is not the one in the head")
    top = _boxes(col, s + 8, s + n)
    if list(top) != ["SDKV", "DATA", "TYPE", "INDX"]:
        raise NotAsKnown("sections %s" % list(top))
    inner = _boxes(col, *top["INDX"][1:])
    items = [struct.unpack_from("<3I", col, o) for o in range(inner["ITEM"][1], inner["ITEM"][2], 12)]
    if len(items) != 15:
        raise NotAsKnown("%d items, 15 expected" % len(items))
    data = top["DATA"][1]
    N = items[3][2]
    if any(items[k][2] != N for k in (5, 6, 9, 10)) or items[7][2] != 2 * N or any(items[k][2] != 1 for k in (1, 2, 4, 11, 13)) or items[14][2] != 2:
        raise NotAsKnown("the lists do not have the same length: %s" % [i[2] for i in items])
    at = 0
    for k in ORDER:                                                                                          # the places follow from the lengths: this is what write() relies on
        r = ROUND.get(k, 16); at = (at + r - 1) // r * r
        if items[k][1] != at:
            raise NotAsKnown("item %d stands at %d, %d expected" % (k, items[k][1], at))
        at += ONE[k] * items[k][2] if k != 1 else 152
    if at != top["DATA"][2] - data:
        raise NotAsKnown("the data ends at %d, %d expected" % (top["DATA"][2] - data, at))
    return s, s + n, top, inner, items, data


def _bits(col, at):
    return {r * 32 + c for r in range(32) for c in range(32) if struct.unpack_from("<I", col, at + 4 * r)[0] >> (31 - c) & 1}


def read(col):
    s, e, top, inner, items, data = _open(col)
    N = items[3][2]
    out = {name: list(struct.unpack_from("<%di" % N, col, data + items[k][1])) for k, name in INTS.items()}
    v = [struct.unpack_from("<4f", col, data + items[7][1] + 16 * i) for i in range(2 * N)]
    layers = col[LAYERS]
    return dict(out, minMaxes=[(v[2 * i], v[2 * i + 1]) for i in range(N)], surfaces=[struct.unpack_from("<6I", col, data + items[8][1] + 24 * i) for i in range(items[8][2])],
                name=bytes(col[data + items[12][1]:data + items[12][1] + items[12][2]]).split(b"\0")[0].decode("latin1"), layers=layers,
                bits=[_bits(col, BITS + 128 * i) for i in range(layers)], streamed=[_bits(col, STREAM + 128 * i) for i in range(layers)], places={name: s and data + items[k][1] for k, name in INTS.items()} | {"minMaxes": data + items[7][1]})


def write(col, entries):
    """col_map with this list instead of its own. entries = the dict of read() (only the six lists are used)"""
    s, e, top, inner, items, data = _open(col)
    N = len(entries["shapeIndices"])
    if any(len(entries[n]) != N for n in (*INTS.values(), "minMaxes")):
        raise NotAsKnown("the six lists have to be of one length")
    if entries["shapeIndices"][0] != -1:
        raise NotAsKnown("entry 0 has to be -1")
    body = {k: bytes(col[data + o:data + o + ONE[k] * c]) if k != 1 else bytes(col[data + o:data + o + 152]) for k, (_t, o, c) in enumerate(items) if k}
    for k, n in INTS.items():
        body[k] = struct.pack("<%di" % N, *[x - (1 << 32) if x >= 1 << 31 else x for x in entries[n]])
    body[7] = b"".join(struct.pack("<8f", *a, *b) for a, b in entries["minMaxes"])
    out, place = bytearray(), {}
    for k in ORDER:
        r = ROUND.get(k, 16)
        out += bytes(-len(out) % r)
        place[k] = len(out)
        out += body[k]
    c = place[11]                                                                                            # the compound points at its instance and its tree by distance
    struct.pack_into("<q", out, c + 0x38, place[13] - c - 0x38)
    struct.pack_into("<q", out, c + 0x50, place[14] - c - 0x50)
    count = {k: items[k][2] for k in range(15)} | {3: N, 5: N, 6: N, 7: 2 * N, 9: N, 10: N}
    item = b"".join(struct.pack("<3I", items[k][0], place.get(k, 0), count[k]) for k in range(15))
    # the list of pointers: only the one inside shapeNames moves
    a, b = inner["PTCH"][1:]
    patch = list(struct.unpack_from("<%dI" % ((b - a) // 4), col, a))
    i, seen = 0, 0
    while i + 1 < len(patch) and patch[i]:
        for q in range(i + 2, i + 2 + patch[i + 1]):
            if patch[q] == items[4][1]:
                patch[q] = place[4]; seen += 1
            elif patch[q] >= 176:
                raise NotAsKnown("an unknown pointer at %d" % patch[q])
        i += 2 + patch[i + 1]
    if seen != 1:
        raise NotAsKnown("the pointer of the name was not found")
    patch = struct.pack("<%dI" % len(patch), *patch)

    def section(old, content):
        """same name and flag bits, new length"""
        w = struct.unpack_from(">I", col, old[0])[0]
        return struct.pack(">I", w & 0xC0000000 | len(content) + 8) + bytes(col[old[0] + 4:old[0] + 8]) + content
    rest = {k: bytes(col[v[0]:v[2]]) for k, v in top.items()}
    index = section(inner["ITEM"], item) + section(inner["PTCH"], patch)
    if list(inner) != ["ITEM", "PTCH"]:
        raise NotAsKnown("index sections %s" % list(inner))
    inside = rest["SDKV"] + section(top["DATA"], bytes(out)) + rest["TYPE"] + section(top["INDX"], index)
    w = struct.unpack_from(">I", col, s)[0]
    tag = struct.pack(">I", w & 0xC0000000 | len(inside) + 8) + b"TAG0" + inside
    new = bytearray(col[:s] + tag + col[e:])
    struct.pack_into("<I", new, SIZE, len(tag))
    _open(bytes(new))
    return bytes(new)


def set_floors(col, floors):
    """-> (col_map that has exactly these floors, {square: running number}). One layer, nothing streamed; the list is sorted by square as in every BO7 map"""
    r = read(col)
    if r["layers"] != 1 or r["streamed"][0]:
        raise NotAsKnown("a map with layers or streamed floors")
    if not floors or any(not 0 <= q < 1024 for q in floors):
        raise NotAsKnown("squares are 0 to 1023")
    order = sorted(floors)
    new = {n: [r[n][0]] for n in (*INTS.values(), "minMaxes")}
    for q in order:
        f = floors[q]
        if isinstance(f, (bytes, bytearray, memoryview)):
            if struct.unpack_from("<I", f, 0x38)[0] != q:
                raise NotAsKnown("the file for square %d is one for square %d" % (q, struct.unpack_from("<I", f, 0x38)[0]))
            f = floor_of(bytes(f), r["surfaces"])
        if not f["contents"] & PLAYER:
            raise NotAsKnown("nothing in the floor of square %d stops a player (contents %08x)" % (q, f["contents"]))
        new["shapeIndices"].append(q)
        new["vertCounts"].append(8 * f["boxes"]); new["triCounts"].append(0); new["convexCounts"].append(f["boxes"]); new["shapeContents"].append(f["contents"])
        new["minMaxes"].append(((*[x / UNIT for x in f["lo"]], 0.0), (*[x / UNIT for x in f["hi"]], 0.0)))
    out = bytearray(write(col, new))
    for i in range(32):
        struct.pack_into("<I", out, BITS + 4 * i, sum(1 << (31 - q % 32) for q in order if q // 32 == i))
    return bytes(out), {q: k + 1 for k, q in enumerate(order)}


def number(tile, k):
    """the floor file with another running number"""
    if not 0 < k < 65536:
        raise NotAsKnown("running number %s" % k)
    out = bytearray(tile); struct.pack_into("<I", out, 0x54, k)
    return bytes(out)


def floor_of(tile, rows):
    """what the list has to say about a floor file made of boxes: its true size in the world, number of boxes and what it stops"""
    t = tile.find(b"TAG0")
    if t < 4:
        raise NotAsKnown("no Havok block in the floor file")
    d = t - 4 + 0x20
    if struct.unpack_from("<H", tile, d + 0x18)[0] & 0xFFF != 0x209:
        raise NotAsKnown("not a floor made of boxes")
    n = struct.unpack_from("<I", tile, d + 0x40)[0]
    hx, hy, hz, lz, lx, ly = struct.unpack_from("<6f", tile, d + 0x78)
    first = d + 0x38 + struct.unpack_from("<q", tile, d + 0x38)[0]
    c = 0
    for k in range(n):
        s = struct.unpack_from("<H", tile, first + 0x40 * k + 0x2c)[0]
        if s >= len(rows):
            raise NotAsKnown("box %d has the surface number %d, the level's table has %d" % (k, s, len(rows)))
        c |= rows[s][0]
    return dict(boxes=n, lo=tuple(x * UNIT for x in (lx, ly, lz)), hi=tuple(x * UNIT for x in (hx, hy, hz)), contents=c)


def check(col, files):
    """what does not fit between bits, list and floor files (layer 0)"""
    r, bad = read(col), []
    if r["bits"][0] != set(files):
        bad.append("bits without a file %s, files without a bit %s" % (sorted(r["bits"][0] - set(files)), sorted(set(files) - r["bits"][0])))
    L = r["shapeIndices"]
    for q, k in files.items():
        if k and (k >= len(L) or L[k] != q):
            bad.append("square %d has the running number %d, the list says %s there" % (q, k, L[k] if k < len(L) else "nothing (it ends at %d)" % (len(L) - 1)))
        if not k and q in L:
            bad.append("square %d has number 0 but an entry in the list" % q)
    for k, q in enumerate(L[1:], 1):
        if 0 <= q < 1024 and files.get(q) != k:
            bad.append("entry %d of the list is square %d, its file %s" % (k, q, "has number %s" % files[q] if q in files else "is not there"))
    if L[1:] != sorted(L[1:]):
        bad.append("the list is not sorted")
    return bad


def zone(path):
    """the unpacked file (stock .fp applied) as the shared tools read it"""
    import _place
    import bo7_map_inspect as I, bo7_native_map as N
    return I.Zone(N.zone_parts(path, _place.COD + "/oo2core_8_win64.dll")[0])


def floors_in(z):
    """{square: (running number, bytes of the floor file)}; a square twice in one file is an error"""
    out = {}
    for t in z.of("collisiontile"):
        b = bytes(z.b[t["offset"]:t["offset"] + t["size"]]); q, k = struct.unpack_from("<I", b, 0x38)[0], struct.unpack_from("<I", b, 0x54)[0]
        if q in out:
            raise NotAsKnown("square %d twice in one file" % q)
        out[q] = (k, b)
    return out


def main(level, packs):
    z = zone(level); a = z.of("col_map")[0]; col = bytes(z.b[a["offset"]:a["offset"] + a["size"]]); r = read(col); rows = r["surfaces"]
    F = {q: (k, b, "level") for q, (k, b) in floors_in(z).items()}; bad = []
    for p in packs:
        for q, (k, b) in floors_in(zone(p)).items():
            if q in F:
                bad.append("square %d has a floor in the %s and in %s" % (q, F[q][2], p))
            F[q] = (k, b, p)
    bad += check(col, {q: v[0] for q, v in F.items()})
    print("bits %s | list %s | surfaces %d" % (sorted(r["bits"][0]), r["shapeIndices"], len(rows)))
    for q, (k, b, where) in sorted(F.items()):
        try:
            f = floor_of(b, rows); row = (q % 32 - 16) * 8192, (q // 32 - 16) * 8192
            print("  square %d number %d: %d boxes, x %.0f to %.0f, y %.0f to %.0f, z %.0f to %.0f, contents %08x (%s)" % (q, k, f["boxes"], f["lo"][0], f["hi"][0], f["lo"][1], f["hi"][1], f["lo"][2], f["hi"][2], f["contents"], where))
            if not f["contents"] & PLAYER:
                bad.append("square %d: nothing in it stops a player" % q)
            if f["hi"][0] < row[0] or f["lo"][0] > row[0] + 8192 or f["hi"][1] < row[1] or f["lo"][1] > row[1] + 8192:
                bad.append("square %d: its boxes lie somewhere else" % q)
        except NotAsKnown as e:
            print("  square %d number %d: %d bytes, %s (%s)" % (q, k, len(b), e, where))
    print(chr(10).join("DOES NOT FIT: " + x for x in bad) or "everything fits")
    return bool(bad)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2:]))
