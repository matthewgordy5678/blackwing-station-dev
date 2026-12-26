"""level_light.py: ALL light of a level of our own that is made from BO7's empty studio, in one step. Proven on Nacht (b21, played 12-25 00:24 to 00:56, rounds 1 to 21: no more white flashes).
   py -3.12 -B level_light.py show <main .ff>
   py -3.12 -B level_light.py set <main .ff> <new .ff> night|plain
Four things of the studio stand in the main file, all are daylight or worse:
  sun         lightstate, com_map, col_map (sun.py)
  points      gfx_map_trzone, 40 light points of 32 bytes: they light walls, guns and zombies. The first 4 bytes are strength and colour, the rest (from where) stays
  reflection  image 76cbc902fad87c3f, a daylight sky: becomes one even colour, the same as the points
  sky         material 2900ccfc518e6133, the GREEN SCREEN itself, seen for about 4 s until our sky model stands: brightness 0
The strengths belong to pbg_exposure.txt beside this file (14.245..14.745, evcmp 1). They are 1024 times what a room needs by itself, because BO7 leaves out the walls' own
glow (0.01) for single frames: next to this light the glow does not count. SO: whatever should shine by itself (sky model, lava, lamps) needs its glow times 1024 as well.
Files only, never overwrites."""
import os, struct, sys
sys.dont_write_bytecode = True
H = os.path.dirname(os.path.abspath(__file__))
if not os.path.isfile(os.path.join(H, 'sun.py')): sys.path.insert(0, os.path.join(H, '..', '..', 'tools', 'own_level'))
import sun as S
R = S.R; M = (1 << 63) - 1
LOOK = {'night': (.72, (.6, .76, 1), (2.66, 3.07, 3.69)), 'plain': (.72, (1, .96, .9), (3.07, 3.07, 3.07))}      # sun, its colour, points and reflection
PROBE, PSIZE, SKY, SKYB = 0x76cbc902fad87c3f & M, 87360, 0x2900ccfc518e6133, 5.938094


def small(v, m):
    """a number as the small float BO7 packs three of into 4 bytes (5 bits exponent, m bits rest)"""
    e = 0
    while v >= 2 ** (e - 14) and e < 30: e += 1
    q = round((v / 2. ** (e - 15) - 1) * (1 << m)) if e else round(v / 2. ** -14 * (1 << m))
    return (e << m) + q


def big(x, m): e, f = x >> m, x & (1 << m) - 1; return f / (1 << m) * 2. ** -14 if e == 0 else (1 + f / (1 << m)) * 2. ** (e - 15)
def pack(c): return small(c[0], 6) | small(c[1], 6) << 11 | small(c[2], 5) << 22
def unpack(v): return [big(v & 2047, 6), big(v >> 11 & 2047, 6), big(v >> 22, 5)]


def bc(x): h = (0 if x == 0 else 0xffff if x == 1023 else ((x << 16) + 0x8000) >> 10) * 31 >> 6; return big(h, 10)
def block(c):
    q = [min(range(1023), key=lambda x: abs(bc(x) - v)) for v in c]; v = 3
    for i in range(6): v |= q[i % 3] << 5 + 10 * i
    return v.to_bytes(16, 'little')


def one(l, what):
    if len(l) != 1: raise SystemExit('%s: found %d times, not once' % (what, len(l)))
    return l[0]


def places(raw, z):
    P = z.parts(one([a for a in z.assets if a['type'] == 'gfx_map_trzone'], 'light of the level'))
    pts = one([p[1] for q, p in zip(P, P[1:]) if p[2] == 1280 and q[2] == 16 and struct.unpack_from('<4I', raw, q[1]) == (2050, 0, 32, 40)], 'light points')
    if any(raw[pts + 32 * i + 28:pts + 32 * i + 32] != bytes(4) for i in range(40)): raise SystemExit('the light points look different')
    pr = one([p[1] for a in z.assets if a['type'] == 'image' and a['name'] & M == PROBE for p in z.parts(a) if p[2] == PSIZE], 'reflection picture')
    P = z.parts(one([a for a in z.assets if a['type'] == 'material' and a['name'] & M == SKY], 'sky of the studio'))
    if [p[2] for p in P] != [2, 8, 2, 16, 32] or struct.unpack_from('<3I', raw, P[3][1] + 4) != (4, 0, 0): raise SystemExit('the sky of the studio looks different')
    return dict(points=pts, reflection=pr, sky=P[3][1])


def show(raw, z):
    a = places(raw, z); p = sorted(unpack(struct.unpack_from('<I', raw, a['points'] + 32 * i)[0]) for i in range(40)); d = raw[a['reflection']:a['reflection'] + PSIZE]; v = int.from_bytes(d[:16], 'little')
    return dict(sun=S.read(raw, z), points=p[20], reflection=[bc(v >> 5 + 10 * i & 1023) for i in range(3)] if d == d[:16] * (PSIZE // 16) else 'a picture', sky=struct.unpack_from('<f', raw, a['sky'])[0])


def change(src, out, look):
    if os.path.exists(out): raise SystemExit('the file is there already')
    strength, colour, c = LOOK[look]; b, p, raw, z = R.opened(src); raw = bytes(raw); a = places(raw, z); q = S.places(z); S.read(raw, z); r = bytearray(raw); n = S.linear(colour); ok = set()
    def put(at, d): r[at:at + len(d)] = d; ok.update(range(at, at + len(d)))
    put(q['lightstate'] + S.LIGHT, struct.pack('<4f', *colour, strength))
    for x in S.COM: put(q['com_map'] + x, struct.pack('<f', strength / S.math.pi)); put(q['com_map'] + x + 8, struct.pack('<3f', *n))
    put(q['col_map'] + S.COL + 12, struct.pack('<4f', *n, strength / S.math.pi))
    for i in range(40): put(a['points'] + 32 * i, struct.pack('<I', pack(c)))
    put(a['reflection'], block(c) * (PSIZE // 16)); put(a['sky'], bytes(4))
    if any(x != y and i not in ok for i, (x, y) in enumerate(zip(raw, r))): raise SystemExit('more than the light changed')
    z2 = R.save(out, os.path.basename(src)[:-3], b, p, z, bytes(r), {}); raw2 = bytes(R.opened(out)[2]); s = show(raw2, z2)
    if raw2 != bytes(r) or s['sky'] != 0 or not S.near([s['sun']['strength']], [strength]) or any(abs(x / y - 1) > .03 for k in ('points', 'reflection') for x, y in zip(s[k], c)): raise SystemExit('read back wrong: %s' % s)
    return s


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['show'] and len(a) == 2: q = R.opened(a[1]); print(show(bytes(q[2]), q[3]))
    elif a[:1] == ['set'] and len(a) == 4 and a[3] in LOOK: print(change(*a[1:]))
    else: sys.exit(__doc__)
