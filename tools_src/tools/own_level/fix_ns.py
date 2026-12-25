"""fix_ns.py: the five scripts of an own-name map get the inner name (GSC namespace) of the map. 12-24: Nacht stopped with DEV ERROR 0x962D5005 after all scripts
were linked and before any script ran; its scripts still were called mp_sat_green_screen inside. In BO7's files that name is the file name of the script (the rule is checked
in rule() against the stock Zombies maps). Same length, only these 8-byte numbers change."""
import struct
import build_empty as E
N, I = E.N, E.I
W, P = 1 << 64, 0x10000000233
Q = pow(P, -1, W)
START = {'m': 0x065b128dda4fe492, 'z': 0x48fe8a30efcc232a}          # depends on the first letter; m from main, z from six stock maps
PARTS = {'': '%s.gsc', '_art': 'gen/%s_art.gsc', '_fx': '%s_fx.gsc', '_lighting': '%s_lighting.gsc', '_precache': '%s_precache.gsc'}
MAIN = struct.pack('<Q', 0xa162a529a3f7947b)


def ns(name):
    h = START[name[0]]
    for c in name.encode(): h = (h ^ c) * P % W
    return h


def rule(scripts):
    """the inner name equals ns(file name) in the stock maps; scripts = {map: {hash: bytes}}"""
    n = 0
    for m, s in scripts.items():
        for tail in ('', '_precache'):
            b = s[N.xhash('scripts/mp/zm/maps/%s/%s%s.gsc' % (m, m, tail)) & ~N.BIT63]; i = b.find(MAIN)
            if struct.unpack_from('<Q', b, i + 8)[0] != ns(m + tail): raise SystemExit('the rule does not hold for ' + m + tail)
            n += 1
    return n


def change(raw, new, old=E.OLD):
    z = I.Zone(raw); G = [a for a in z.assets if a['type'] == 'gscobj']; count = {}; out = bytearray(raw)
    for tail in PARTS:
        a, b = struct.pack('<Q', ns(old + tail)), struct.pack('<Q', ns(new + tail)); at = raw.find(a); count[new + tail] = 0
        while at >= 0:
            if not any(g['offset'] <= at < g['offset'] + g['size'] for g in G): raise SystemExit('the number stands outside of the scripts')
            out[at:at + 8] = b; count[new + tail] += 1; at = raw.find(a, at + 1)
    z2 = I.Zone(bytes(out))
    for tail, f in PARTS.items():
        h = N.xhash('scripts/mp/zm/maps/%s/%s' % (new, f % new)) & ~N.BIT63; g = [x for x in z2.assets if x['type'] == 'gscobj' and x['name'] & ~N.BIT63 == h]
        if len(g) != 1: raise SystemExit('script missing: ' + new + tail)
        b = bytes(out[g[0]['offset']:g[0]['offset'] + g[0]['size']]); i = b.find(MAIN)
        if struct.unpack_from('<Q', b, i + 8)[0] != ns(new + tail) or not count[new + tail]: raise SystemExit('main of %s has another inner name' % (new + tail))
    return bytes(out), count
