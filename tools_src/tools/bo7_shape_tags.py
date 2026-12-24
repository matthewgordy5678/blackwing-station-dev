"""bo7_shape_tags.py <map.ff> [number ...]: what the surface numbers of a BO7 map's collision mean (12-24).

A box in a collision tile carries a surface NUMBER. The number is a place in a table of the map the tile is loaded with (asset col_map, Havok block
HavokPhysicsShapeList::ShapeTagData), and every map has its own table. 344 is solid ground on Ashes (zm_sat_firefly). On Astra Malorum it is something a
body goes through, and the tables of Totenreich, zm_sat_mantis and zm_sat_hornet end before 344. Our floors for those maps carried 344: bullets and rays
met them, players fell through (live 12-24, The Giant and Kino). bo7_native_map.pack_tiles asks this file for every floor it packs.

A record is 24 bytes: contents, material, 0xffff, 0, surface flags, 0. SOLID is the contents word of the ground players stand on. Reads only."""
import os
import struct
import sys

SOLID, GROUND, LIKE = 0x2E73B6C0, 0x2A005262, (0x980000, 0x1580000, 0x680000)      # contents, material and flags of the ground that held a player on Ashes; the flags that come next
MASK, RECORD, KIND = 0x3FFFFFFF, 24, 13                                            # KIND: type number of ShapeTagData in the block's list of items
STUDIO = 0x2853B6C0                                                                # contents of the only floor of the empty stock studio mp_sat_green_screen
_seen = {}


def parts(b, at, end):
    """the boxes of a Havok tag file: (name, start of the content, end)"""
    while at + 8 <= end:
        n = struct.unpack_from('>I', b, at)[0] & MASK
        if n < 8 or at + n > end:
            raise ValueError('not a Havok block at %d' % at)
        yield bytes(b[at + 4:at + 8]), at + 8, at + n
        at += n


def read(b):
    """the table inside the bytes of a col_map asset -> [(contents, material, 0xffff, 0, flags, 0)], place in the list = surface number"""
    found = []
    at = b.find(b'TAG0')
    while at >= 0:
        s = at - 4
        top = {n: (o, e) for n, o, e in parts(b, at + 4, s + (struct.unpack_from('>I', b, s)[0] & MASK))}
        if b'DATA' in top and b'INDX' in top and b.find(b'ShapeTagData', at, top[b'INDX'][0]) >= 0:
            item = {n: (o, e) for n, o, e in parts(b, *top[b'INDX'])}[b'ITEM']
            for o in range(item[0], item[1] - 11, 12):
                kind, off, count = struct.unpack_from('<3I', b, o)
                if kind & 0xFFFFFF == KIND:
                    p = top[b'DATA'][0] + off
                    if p + count * RECORD > top[b'DATA'][1]:
                        raise ValueError('the table of surfaces is longer than its block')
                    found.append([struct.unpack_from('<6I', b, p + RECORD * i) for i in range(count)])
        at = b.find(b'TAG0', at + 4)
    if len(found) != 1 or any(r[2] != 0xFFFF for r in found[0]):
        raise ValueError('%d tables of surfaces found, 1 expected' % len(found))
    return found[0]


def table(ff, oodle=None):
    """the table of a map's zone file"""
    key = os.path.normcase(os.path.abspath(ff)), os.path.getmtime(ff)
    if key not in _seen:
        here = os.path.dirname(os.path.abspath(__file__))
        sys.path[:0] = [p for p in (here, os.path.join(here, 're')) if p not in sys.path]
        import bo7_map_inspect as I
        import bo7_native_map as N
        z = I.Zone(N.zone_parts(ff, oodle or os.path.join(os.path.dirname(ff), 'oo2core_8_win64.dll'))[0])
        maps = list(z.of('col_map'))
        if len(maps) != 1:
            raise ValueError('%s holds %d col_map assets, 1 expected' % (os.path.basename(ff), len(maps)))
        _seen[key] = read(bytes(z.b[maps[0]['offset']:maps[0]['offset'] + maps[0]['size']]))
    return _seen[key]


def solid(rows, number):
    """does a player stand on this number?"""
    return 0 <= number < len(rows) and rows[number][0] in (SOLID, STUDIO)


def ground(rows):
    """the number to use for our floors on this map"""
    for f in LIKE:
        for i, r in enumerate(rows):
            if r[0] == SOLID and r[1] == GROUND and r[4] == f and r[5] == 0:
                return i
    for i, r in enumerate(rows):
        if r[0] == STUDIO and r[1] == GROUND:
            return i
    raise ValueError('this map has no solid ground of the known kind')


def for_host(bodies, rows):
    """the same boxes with a number that is solid on this map -> (new list, how many were changed)"""
    g, out = ground(rows), []
    for b in bodies:
        out.append(b if solid(rows, b['surface']) else {**b, 'surface': g})
    return out, sum(a is not b for a, b in zip(bodies, out))


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    t = table(sys.argv[1])
    print('%d numbers, solid: %d, for our floors: %d' % (len(t), sum(r[0] == SOLID for r in t), ground(t)))
    for q in map(int, sys.argv[2:]):
        print(q, ['%x' % v for v in t[q]] if q < len(t) else 'outside of the table', 'SOLID' if solid(t, q) else 'NOT solid')
