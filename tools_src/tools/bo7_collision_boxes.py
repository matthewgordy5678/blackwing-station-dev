r"""bo7_collision_boxes.py (CLAUDE, 12-04): real BO7 collision made of boxes. Reads and writes BO7's `collisiontile` assets whose root is a Havok compound of boxes, every field with its name.

BO7 cuts the world into 32 x 32 tiles of 8192 units. Each tile holds one Havok 2024.2 tag file (no type part). Two kinds of root exist in the stock maps:
  0x209  a compound: n bodies with rotation, place, scale, material and a shape, and a tree of boxes over them (this file; inner shape 0x105 = box)
  0x207  one compressed mesh (NOT understood, decode() says so)
Floors, walls, ramps (a turned box), stairs (one box a step) and catwalks (a thin box) are all boxes, so a small map of our own does not need the mesh kind.
Lengths inside the Havok part are units / 32.

decode(bytes) -> dict and encode(dict) -> bytes give stock tiles back byte for byte (tests/test_bo7_collision_boxes.py).
tile(column, row, boxes, name_hash, ...) makes a new tile. Proven OFFLINE only: nothing made here has been loaded by BO7 yet.

  py -3.12 tools\bo7_collision_boxes.py shapes          the five test pieces (floor, wall, stairs, ramp, catwalk) one by one, written and read back"""
import math, struct, sys
UNIT, TILE, WIDE = 32.0, 8192, 32
HK, TAIL = 0x80, 0xC0
BIG = struct.unpack('<f', struct.pack('<I', 0x7F7FFFEE))[0]
NONE = 0xFFFFFFFF
BOX = 0x105
RING = (2, 6, 4, 0, 1, 5, 7, 3, 1, 0, 4, 5, 7, 6, 2, 3, 3, 2, 0, 1, 7, 5, 4, 6)         # the corners of the six sides +x -x +y -y +z -z
AT = (4, 2, 2, 0, 4, 1, 4, 0, 5, 2, 5, 1, 0, 1, 5, 0)                                  # (side, edge) that starts at each corner
CORNERS = tuple((x, y, z) for z in (1, -1) for y in (1, -1) for x in (1, -1))


class NotBoxes(ValueError):
    """a tile this file does not understand"""


def half16(x, up=True):
    """the upper half of a float, rounded up or to the nearest: how Havok keeps short numbers"""
    u = struct.unpack('<I', struct.pack('<f', x))[0]
    return (u + (0xFFFF if up else 0x8000)) >> 16


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


class R:
    def __init__(self, b):
        self.b = bytes(b)

    def u(self, o):
        return struct.unpack_from('<I', self.b, o)[0]

    def q(self, o):
        return struct.unpack_from('<Q', self.b, o)[0]

    def f(self, o, n):
        return list(struct.unpack_from('<%df' % n, self.b, o))

    def to(self, o):
        return o + struct.unpack_from('<q', self.b, o)[0]


def decode(b):
    r = R(b)
    if len(b) < HK + 0x20 or r.b[HK + 4:HK + 8] != b'TAG0':
        raise NotBoxes('no Havok file right after the header: %s' % ('an empty tile' if len(b) == 264 else 'a tile with other data first'))
    d = HK + 0x20
    if r.u(d + 0x18) != 0x209:
        raise NotBoxes('the root is 0x%x (0x207 = compressed mesh), not a compound' % (r.u(d + 0x18) & 0xFFF))
    if r.b[HK + 0x10:HK + 0x18] != b'20240200':
        raise NotBoxes('Havok version ' + repr(r.b[HK + 0x10:HK + 0x18]))
    n, bodies = r.u(d + 0x40), []
    for k in range(n):
        o = r.to(d + 0x38) + 0x40 * k
        s = r.to(o + 0x30)
        if r.u(s + 0x18) & 0xFFFF != BOX:
            raise NotBoxes('body %d is a shape of type 0x%x, not a box' % (k, r.u(s + 0x18) & 0xFFFF))
        bodies.append({'rotation': r.f(o, 4), 'place': r.f(o + 0x10, 3), 'tree_node': r.u(o + 0x1C) >> 8, 'body_flags': r.u(o + 0x1C) & 0xFF, 'scale': r.f(o + 0x20, 3),
                       'surface': r.u(o + 0x2C) & 0xFFFF, 'filter': r.u(o + 0x2C) >> 16, 'half_size': [r.f(s + 0x8C + 0x10 * i, 1)[0] for i in range(3)],
                       'shape_flags': r.u(s + 0x18) >> 16})
    nodes = []
    for k in range(r.u(d + 0x58)):
        o = r.to(d + 0x50) + 0x80 * k
        x = [r.f(o + 0x10 * i, 4) for i in range(6)]
        w = struct.unpack_from('<8I', r.b, o + 0x60)
        nodes.append({'min_x': x[0], 'max_x': x[1], 'min_y': x[2], 'max_y': x[3], 'min_z': x[4], 'max_z': x[5], 'children': list(w[:4]), 'is_leaf': w[5] & 0xFF, 'height': w[5] >> 8, 'parent': w[6],
                      'bodies_below': w[7]})
    out = {'name_hash': r.q(0), 'content_hash_a': r.q(0x10), 'content_hash_b': r.q(0x18), 'build_hash': r.q(0x20), 'mark_30': r.u(0x30), 'mark_34': r.u(0x34), 'tile': r.u(0x38),
           'centre': r.f(0x40, 2), 'order_in_map': r.u(0x54), 'bodies': bodies, 'tree': nodes}
    return out


def shape(h, flags=0x08C3):
    """one box shape (576 bytes) out of its three half sizes"""
    o = bytearray(0x240)

    def w(at, f, *v):
        struct.pack_into('<' + f, o, at, *v)
    w(0x18, 'I', flags << 16 | BOX)
    for i, (at, n) in enumerate(((0x88, 8), (0xE0, 6), (0x138, 6), (0x150, 24), (0x168, 24), (0x1C0, 8))):      # corners, planes, sides, corners of the sides, edges over there, edges of corners
        w(0x38 + 8 * i, 'II', at, n)
    w(0x6C, 'HH', 0x3FDE, half16(min(h) * .33))                                     # how deep something may go in: a third of the thinnest half
    for i in range(3):
        w(0x80 + 0x10 * i, '4f', *[1.0 * (i == j) for j in range(3)], h[i])
    w(0xBC, 'I', 0x3F000018)
    for i, c in enumerate(CORNERS):
        w(0xC0 + 12 * i, '3f', *[s * x for s, x in zip(c, h)])
    for i in range(6):
        w(0x120 + 16 * i, '4f', *[(1.0 - 2 * (i % 2)) if i // 2 == j else 0.0 for j in range(3)], -h[i // 2])
        w(0x180 + 4 * i, 'HBB', 4 * i, 4, 0x80)
    w(0x1A0, '24B', *RING)
    edge = {(RING[4 * f + e], RING[4 * f + (e + 1) % 4]): (f, e) for f in range(6) for e in range(4)}
    w(0x1C0, '48H', *[x for f in range(6) for e in range(4) for x in edge[RING[4 * f + (e + 1) % 4], RING[4 * f + e]]])
    w(0x220, '16H', *AT)
    return bytes(o)


def around(nodes):
    """(min, max) of everything below the root of the tree"""
    n = nodes[1]
    use = [i for i in range(4) if n['min_x'][i] < BIG / 2]
    return [min(n['min_' + a][i] for i in use) for a in 'xyz'], [max(n['max_' + a][i] for i in use) for a in 'xyz']


def encode(v):
    bodies, nodes = v['bodies'], v['tree']
    n = len(bodies)
    q = HK + 0x20
    pb, pn = q + TAIL, q + TAIL + 0x40 * n
    ps = pn + 0x80 * len(nodes)
    o = bytearray(ps + 0x240 * n)

    def w(at, f, *x):
        struct.pack_into('<' + f, o, at, *x)
    size = len(o) - HK
    w(0, 'Q8xQQQ8xIIII2f', v['name_hash'], v['content_hash_a'], v['content_hash_b'], v['build_hash'], v['mark_30'], v['mark_34'], v['tile'], v['tile'], *v['centre'])
    w(0x50, 'II', size, v['order_in_map'])
    w(0x78, 'I', v['tile'] // WIDE << 8 | v['tile'] % WIDE)
    o[HK:HK + 0x20] = struct.pack('>I4sI4s8sI4s', size, b'TAG0', 0x40000010, b'SDKV', b'20240200', 0x40000000 | size - 0x18, b'DATA')
    lo, hi = around(nodes)
    w(q + 0x18, 'II', 0x209, n.bit_length())
    w(q + 0x38, 'QI4xiIQI4xI', 0x88, n, -1, n, pn - (q + 0x50), len(nodes), 1)
    w(q + 0x6C, 'IIHH', 1, n, 0x100, half16(math.dist(lo, hi) / 2, False))
    w(q + 0x78, '6f', *hi, lo[2], lo[0], lo[1])
    w(q + 0xB0, 'i', -1)
    for k, b in enumerate(bodies):
        a, s = pb + 0x40 * k, ps + 0x240 * k
        w(a, '7fI3fHHQ', *b['rotation'], *b['place'], b['tree_node'] << 8 | b['body_flags'], *b['scale'], b['surface'], b['filter'], s - a - 0x30)
        o[s:s + 0x240] = shape(b['half_size'], b['shape_flags'])
    for k, m in enumerate(nodes):
        a = pn + 0x80 * k
        w(a, '24f', *[x for c in 'xyz' for s in ('min_', 'max_') for x in m[s + c]])
        w(a + 0x60, '4I4xBBHII', *m['children'], m['is_leaf'], m['height'], 0, m['parent'], m['bodies_below'])
    return bytes(o)


# ---- tiles of our own -------------------------------------------------------------------------------------------------------------------------
def spin(yaw=0.0, pitch=0.0, roll=0.0):
    """degrees -> quaternion x y z w, turned about z, then the new y, then the new x"""
    a, b, c = (math.radians(x) / 2 for x in (yaw, pitch, roll))
    (sa, ca), (sb, cb), (sc, cc) = ((math.sin(x), math.cos(x)) for x in (a, b, c))
    return [sc * cb * ca - cc * sb * sa, cc * sb * ca + sc * cb * sa, cc * cb * sa - sc * sb * ca, cc * cb * ca + sc * sb * sa]


def matrix(q):
    x, y, z, w = q
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


def room(b):
    """(min, max) of one body, a hair bigger so that rounding never cuts it"""
    m = matrix(b['rotation'])
    r = [sum(abs(m[i][j]) * b['half_size'][j] for j in range(3)) + 1 / 512 for i in range(3)]
    return [p - x for p, x in zip(b['place'], r)], [p + x for p, x in zip(b['place'], r)]


def tree(boxes):
    """[(min, max)] -> (the nodes as BO7 keeps them, which node each body hangs on). Four children a node, node 0 is never used, node 1 is the root."""
    nothing = lambda: {**{s + c: [BIG if s == 'min_' else -BIG] * 4 for c in 'xyz' for s in ('min_', 'max_')}, 'children': [0] * 4, 'is_leaf': 0, 'height': 0, 'parent': 0, 'bodies_below': 0}
    nodes, home = [nothing()], [0] * len(boxes)

    def add(ids, parent):
        me = len(nodes)
        nodes.append(nothing())
        n = nodes[me]
        n['parent'], n['bodies_below'] = parent, len(ids)
        if len(ids) <= 4:
            n['is_leaf'], n['height'] = 1, 1
            parts = [[i] for i in ids]
            for lane, i in enumerate(ids):
                n['children'][lane], home[i] = i, me
        else:
            parts = [ids]
            while len(parts) < 4:                                                  # halve the fullest part along its longest side
                p = max(parts, key=len)
                if len(p) < 2:
                    break
                mid = [[(boxes[i][0][a] + boxes[i][1][a]) / 2 for i in p] for a in range(3)]
                a = max(range(3), key=lambda a: max(mid[a]) - min(mid[a]))
                p = sorted(p, key=lambda i: boxes[i][0][a] + boxes[i][1][a])
                parts = [x for x in parts if sorted(x) != sorted(p)] + [p[:len(p) // 2], p[len(p) // 2:]]
            for lane, p in enumerate(parts):
                n['children'][lane] = add(p, me)
            n['height'] = 1 + max(nodes[c]['height'] for c in n['children'][:len(parts)])
        for lane, p in enumerate(parts):
            for i, c in enumerate('xyz'):
                n['min_' + c][lane] = f32(min(boxes[k][0][i] for k in p))
                n['max_' + c][lane] = f32(max(boxes[k][1][i] for k in p))
        return me
    add(list(range(len(boxes))), 0)
    return nodes, home


def tile_at(x, y):
    """the tile a place of the map (in units) lies in"""
    c, r = int(x // TILE) + WIDE // 2, int(y // TILE) + WIDE // 2
    if not (0 <= c < WIDE and 0 <= r < WIDE):
        raise ValueError('outside of the world: %g %g' % (x, y))
    return r * WIDE + c


def tile(boxes, like, order=0, surface=None):
    """boxes = [{'middle': (x, y, z), 'size': (x, y, z), 'turn': (yaw, pitch, roll)}] in units, all in one tile; like = decode() of a stock tile: its hashes, marks and surface"""
    if not boxes:
        raise ValueError('no boxes')
    where = {tile_at(*b['middle'][:2]) for b in boxes}
    if len(where) != 1:
        raise ValueError('these boxes lie in %d tiles, make one for each' % len(where))
    at, f, bodies = where.pop(), like['bodies'][0], []
    for b in boxes:
        if min(b['size']) <= 0:
            raise ValueError('a box without thickness: %r' % (b,))
        bodies.append({'rotation': [f32(x) for x in spin(*b.get('turn', (0, 0, 0)))], 'place': [f32(x / UNIT) for x in b['middle']], 'tree_node': 1, 'body_flags': 0x46, 'scale': [1.0] * 3,
                       'surface': f['surface'] if surface is None else surface, 'filter': 0xFFFF, 'half_size': [f32(x / 2 / UNIT) for x in b['size']], 'shape_flags': 0x08C3})
    nodes, home = tree([room(b) for b in bodies])
    for b, h in zip(bodies, home):
        b['tree_node'] = h
    return {**{k: like[k] for k in ('name_hash', 'content_hash_a', 'content_hash_b', 'build_hash', 'mark_30', 'mark_34')}, 'tile': at,
            'centre': [((at % WIDE) - WIDE // 2 + .5) * TILE, (at // WIDE - WIDE // 2 + .5) * TILE], 'order_in_map': order, 'bodies': bodies, 'tree': nodes}


def hit(v, a, b):
    """where the line a -> b (units) first meets the tile's boxes, walked through the tree like the game does -> (part of the way, body) or None"""
    a, b = [x / UNIT for x in a], [x / UNIT for x in b]
    d = [y - x for x, y in zip(a, b)]
    best = None

    def slab(p, e, lo, hi):
        t0, t1 = 0.0, 1.0
        for i in range(3):
            if abs(e[i]) < 1e-12:
                if not lo[i] <= p[i] <= hi[i]:
                    return None
                continue
            x, y = sorted(((lo[i] - p[i]) / e[i], (hi[i] - p[i]) / e[i]))
            t0, t1 = max(t0, x), min(t1, y)
        return t0 if t0 <= t1 else None

    def go(k):
        nonlocal best
        n = v['tree'][k]
        for i in range(4):
            lo, hi = [n['min_' + c][i] for c in 'xyz'], [n['max_' + c][i] for c in 'xyz']
            if lo[0] > hi[0] or slab(a, d, lo, hi) is None:
                continue
            c = n['children'][i]
            if not n['is_leaf']:
                go(c)
                continue
            q = v['bodies'][c]
            m, r = matrix(q['rotation']), [x - y for x, y in zip(a, q['place'])]
            t = slab([sum(m[j][i] * r[j] for j in range(3)) for i in range(3)], [sum(m[j][i] * d[j] for j in range(3)) for i in range(3)], [-x for x in q['half_size']], q['half_size'])
            if t is not None and (best is None or t < best[0]):
                best = (t, c)
    go(1)
    return best


PIECES = {                                                                              # the five test pieces of the mission, around (4096, 4096, 0)
    'floor': [{'middle': (4096, 4096, -8), 'size': (1024, 1024, 16)}],
    'wall': [{'middle': (4096, 4600, 64), 'size': (1024, 16, 128)}],
    'stairs': [{'middle': (3700 + 16 * i, 4096, 4 + 4 * i), 'size': (16, 96, 8 + 8 * i)} for i in range(12)],
    'ramp': [{'middle': (4400, 4096, 60), 'size': (320, 96, 8), 'turn': (0, -25, 0)}],
    'catwalk': [{'middle': (4096, 3800, 124), 'size': (512, 40, 8)}]}


if __name__ == '__main__':
    if sys.argv[1:] != ['shapes']:
        sys.exit(__doc__)
    with open(r'E:\zm_bo7_custom_ff\_newmap\tiles\zm_sat_ruby_12.bin', 'rb') as f:
        stock = decode(f.read())
    for k, x in list(PIECES.items()) + [('all together', [b for v in PIECES.values() for b in v])]:
        z = encode(tile(x, stock))
        assert encode(decode(z)) == z
        print('%-13s %2d boxes, %6d bytes, read back the same' % (k, len(x), len(z)))
