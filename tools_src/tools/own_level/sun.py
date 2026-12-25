"""sun.py: the sun of a level of our own. The empty studio has a floodlight of strength 30 (picture too bright and blue-white, Nacht 12-24 18:52); a released own map has 0.24.
   py -3.12 -B sun.py show <main .ff>
   py -3.12 -B sun.py set  <main .ff> <new .ff> <strength> <red> <green> <blue>      colour 0..1 as on the screen
The same sun stands in three parts: lightstate (colour, strength), com_map twice and col_map (strength / pi, colour in linear light with brightness 1, way to the sun).
Only those numbers change; the way to the sun stays. The three must agree before anything is written. Files only, never overwrites."""
import math, os, struct, sys
sys.dont_write_bytecode = True
import _place  # noqa: F401 - where the shared tools are
import recipe as R
COM, COL, LIGHT = (0x358, 0x658), 0x2220, 0x18
near = lambda a, b: all(abs(x - y) <= 2e-3 * max(1, abs(y)) for x, y in zip(a, b))


def linear(c):
    v = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c]
    y = .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
    return [x / y for x in v]


def places(z):
    d = {t: [a['offset'] for a in z.assets if a['type'] == t] for t in ('com_map', 'col_map', 'lightstate')}
    if any(len(v) != 1 for v in d.values()):
        raise SystemExit('this file has not exactly one sun: %s' % {k: len(v) for k, v in d.items()})
    return {k: v[0] for k, v in d.items()}


def read(raw, z):
    p = places(z); f = lambda n, at: list(struct.unpack_from('<%df' % n, raw, at))
    l = f(7, p['lightstate'] + LIGHT); a = [f(8, p['com_map'] + x) for x in COM]; c = f(7, p['col_map'] + COL)
    want = [l[3] / math.pi, 0] + linear(l[:3])
    if a[0] != a[1] or not near(a[0][:5], want) or not near(c, a[0][5:] + a[0][2:5] + a[0][:1]):
        raise SystemExit('the places of the sun do not agree with each other: %s' % [l, a, c])
    return dict(colour=l[:3], strength=l[3], way=a[0][5:])


def change(src, out, strength, colour):
    colour = [float(x) for x in colour]; strength = float(strength)
    if os.path.exists(out): raise SystemExit('the file is there already')
    if not 0 < strength <= 100 or len(colour) != 3 or not all(0 <= x <= 1 for x in colour) or max(colour) < .05: raise SystemExit('strength 0 to 100, colour 0 to 1')
    b, p, raw, z = R.opened(src); old = read(raw, z); at = places(z); r = bytearray(raw); n = linear(colour)
    struct.pack_into('<4f', r, at['lightstate'] + LIGHT, *colour, strength)
    for x in COM:
        struct.pack_into('<f', r, at['com_map'] + x, strength / math.pi); struct.pack_into('<3f', r, at['com_map'] + x + 8, *n)
    struct.pack_into('<4f', r, at['col_map'] + COL + 12, *n, strength / math.pi)
    zone = os.path.basename(src)[:-3]
    z2 = R.save(out, zone, b, p, z, bytes(r), {}); raw2 = R.opened(out)[2]; new = read(raw2, z2)
    if len(raw2) != len(raw) or sum(x != y for x, y in zip(raw, raw2)) > 16 + 2 * 16 + 16: raise SystemExit('more than the sun changed')
    if not near(new['colour'] + [new['strength']] + new['way'], colour + [strength] + old['way']): raise SystemExit('read back wrong')
    return old, new


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['show'] and len(a) == 2: q = R.opened(a[1]); print(read(q[2], q[3]))
    elif a[:1] == ['set'] and len(a) == 7: print(*change(a[1], a[2], a[3], a[4:]), sep='\n')
    else: sys.exit(__doc__)
