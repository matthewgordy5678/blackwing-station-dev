"""no_tome.py (Blackwing-1 chat thread, 2026-12-24): takes the studio's baked visibility out of a level of our own. Offline, bytes in, bytes out; never tried live.

mp_sat_green_screen, the BO7 map all our own levels are made from, is one of the very few BO7 maps with baked visibility ("tome", part gfxumbratome): it knows only
the studio's room (x -4864..8880, y -5120..6664, z -1152..2264). Our maps stand outside of it, and nobody knows what BO7 draws then: everything or nothing.
Every BO7 map our maps were really played on has none (ruby, locust, hornet, mantis; Ashes has 264 empty ones), mp_sat_sm_liminal has no visibility part of any kind.
So the level gets what they have: in gfx_map no list of tomes (pointer 0, count 0), and no gfxumbratome part.

    new_raw, names_of_the_parts_taken_out = without_tome(raw, zone)      zone = bo7_map_inspect.Zone(raw)

It stops with NotAsKnown when anything looks different from what was read in BO7's files. The list of parts in the manifest has to be written new afterwards
(own_level.py finish() does that)."""
import struct
HERE = 0x7000000000000000
MAIN, AT = 0xb370, 0x6478                 # gfx_map's own struct, and in it: boxes, list of tomes, a third pointer, number of tomes, number of boxes
LIST = "f385a360"                         # the table of "pointer to a gfxumbratome"
B63 = 1 << 63


class NotAsKnown(ValueError):
    pass


def place(zone):
    """(gfx_map part, place of the small struct in the zone, its five values)"""
    g = zone.of("gfx_map")
    if len(g) != 1:
        raise NotAsKnown("%d gfx_map parts" % len(g))
    m = [p for p in zone.parts(g[0]) if p[2] == MAIN]
    if len(m) != 1:
        raise NotAsKnown("gfx_map has no struct of 0x%x bytes" % MAIN)
    at = m[0][1] + AT
    return g[0], at, struct.unpack_from("<3Q2I", zone.b, at)


def without_tome(raw, zone):
    A, n = zone.assets, len(zone.assets)
    tomes = [a for a in A if a["type"] == "gfxumbratome"]
    g, at, (boxes, here, third, count, count2) = place(zone)
    if not tomes and not count and not here:
        return raw, []                                                         # already like the other maps
    if (boxes, here, third, count2) != (0, HERE, 0, 0) or count != len(tomes):
        raise NotAsKnown("the list of tomes looks different: %x %x %x %d %d, parts %d" % (boxes, here, third, count, count2, len(tomes)))
    rows = [p for p in zone.parts(g) if p[0] == "array" and LIST in str(p[3])]
    if len(rows) != 1 or rows[0][2] != 8 * count:
        raise NotAsKnown("the names of the tomes are not in one row")
    q = rows[0][1]
    if [v & ~B63 for v in struct.unpack_from("<%dQ" % count, raw, q)] != [t["name"] & ~B63 for t in tomes]:
        raise NotAsKnown("gfx_map names other tomes than the file has")
    for t in tomes:                                                            # nobody else may name them
        k = struct.pack("<Q", t["name"] & ~B63), struct.pack("<Q", t["name"] | B63)
        if raw.count(k[0]) + raw.count(k[1]) != 2:
            raise NotAsKnown("a tome is named %d times, 2 expected" % (raw.count(k[0]) + raw.count(k[1])))
    head = A[0]["offset"] - 16 * n
    if struct.unpack_from("<I", raw, 0x10)[0] != n or struct.unpack_from("<II", raw, 0x20) != ((n + 31) // 32, n):
        raise NotAsKnown("the head of the zone looks different")
    out = {t["i"] for t in tomes}
    keep = [a for a in A if a["i"] not in out]
    h = bytearray(raw[:head]); k = len(keep)
    struct.pack_into("<I", h, 0x10, k)
    struct.pack_into("<II", h, 0x20, (k + 31) // 32, k)
    small = bytearray(raw[g["offset"]:g["offset"] + g["size"]])
    struct.pack_into("<3Q2I", small, at - g["offset"], 0, 0, 0, 0, 0)
    del small[q - g["offset"]:q - g["offset"] + 8 * count]
    new = bytes(h) + b"".join(raw[head + 16 * a["i"]:head + 16 * a["i"] + 16] for a in keep)
    new += b"".join(bytes(small) if a["i"] == g["i"] else raw[a["offset"]:a["offset"] + a["size"]] for a in keep)
    return new, [t["name"] for t in tomes]
