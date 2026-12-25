"""fix_names.py (Claude 2, 2026-12-23): everything BO7 finds by the map's name gets the new name. OFFLINE, new files only.

   py -3.15 -B fix_names.py <pack folder> <new folder> <old name> <new name>

b5 still had parts whose name is MADE FROM the old map name (map_names.py / mp_names.py: true for 6 of 6 Zombies maps and 5 of 5 Multiplayer maps):
  <text>MAP.csv (brush table), MAP_acoustics, sound banks MAP.all / .english / .english_safe, three world pictures, sky_MAP, the hardware settings part (Zombies maps
  have another text in front of the name than Multiplayer maps), the four helper scripts, the name as plain FNV-1a (sound table, trigger zones), the text at the start
  of the four side files. The check sum line of every file is set to the real one (stock files: always right)."""
import hashlib, json, os, shutil, struct, sys
from collections import Counter
import xxhash
import build_empty as E
import bo7_manifest_fb as M
N, I, W = E.N, E.I, E.W
M63 = (1 << 63) - 1
X = 0x47F5817A5EF961BA


def fwd(h, s):
    for c in s.encode(): h = ((h ^ c) * 0x100000001B3) & (2 ** 64 - 1)
    return h & (2 ** 63 - 1)


def fnv(s, h=0xcbf29ce484222325):
    for c in s.encode(): h = ((h ^ c) * 0x100000001B3) & (2 ** 64 - 1)
    return h


BANK, HWM, HWZ = 0x4245f33452ce3857, 0x5b4a80876b880ca4, 0x165c1706a3c35df6
# start number, text behind the map name, what it is. The start number stands for the unknown text in front.
PARTS = [(0x139ca3e4c3429615, '.csv', 'brush table'), (X, '_acoustics', 'room sound'), (BANK, '.all', 'sound bank'), (BANK, '.english', 'sound bank'), (BANK, '.english_safe', 'sound bank'),
         (0x0eb84836101b86f5, '', 'picture 1'), (0x519f5813c4633dfd, '', 'picture 2'), (0x65a43c6e3867356f, '', 'picture 3'), (fwd(X, 'sky_'), '', 'sky'),
         (fwd(X, 'maps/mp/'), '.tacttlosdata', 'sight data')]      # srv_ file of Multiplayer maps; PROVEN by BO7's own error text 12-23 02:47 (DEV ERROR 0xE49A6DEE)
ZOMBIES = [(0x0c476f00f385c436, '', 'zombie kind'), (0x11ff441c89aebac8, '', 'bundle 1'), (0x3f8b95dd1eede35e, '', 'bundle 2'), (0x63a30ae3b3313649, '', 'bundle 3'),
           (0x2a6dd57951d5cc99, '', 'text list 1'), (0x7c5672d54c75a7fd, '', 'text list 2')]
HELP = ['gen/%s_art.gsc', '%s_fx.gsc', '%s_lighting.gsc', '%s_precache.gsc']


def table(old, new):
    T = {fwd(p, old + s): (fwd(p, new + s), w) for p, s, w in PARTS + ZOMBIES}
    T[fwd(HWZ if old.startswith('zm') else HWM, old)] = (fwd(HWZ, new), 'hardware settings')
    a = 'scripts/mp/zm/maps/' if old.startswith('zm') else 'scripts/mp/maps/'
    for h in HELP:
        T[fwd(X, a + old + '/' + h % old)] = (fwd(X, 'scripts/mp/zm/maps/' + new + '/' + h % new), 'helper script')
    for s in ('', '_default'):
        T[fnv(old + s)] = (fnv(new + s), 'plain name' + s)
    return T


def one(path, out, zone, oldz, T, count):
    b = open(path, 'rb').read(); p = W.parse(b); raw = W.raw_of(b, p, E.OODLE); z = I.Zone(raw)
    blob, recs = p['blob'], None
    if blob:
        recs, meta = M.decode(blob)
        if M.encode(recs, meta) != blob or len(recs) != len(z.assets): raise SystemExit('small list of ' + zone)
    r = bytearray(raw)
    for h, (n, what) in T.items():
        for f in (0, 1 << 63):
            if f and (h >> 63 or n >> 63): continue
            k, v, at = struct.pack('<Q', h | f), struct.pack('<Q', n | f), 0
            while (at := raw.find(k, at)) >= 0:
                r[at:at + 8] = v; at += 1; count[what] = count.get(what, 0) + 1
    if recs:
        recs = [((T[x[0] & M63][0] | (x[0] & ~M63)) if (x[0] & M63) in T and not T[x[0] & M63][0] >> 63 else x[0],) + tuple(x[1:]) for x in recs]
    new = bytes(r); a = z.of('keyvaluepairs')[0]; n = struct.unpack_from('<I', new, a['offset'] + 16)[0]
    at = a['offset'] + 24 + 16 * n; o, w = oldz.encode() + bytes(1), zone.encode() + bytes(1)
    if n and new[at:at + len(w)] != w:
        if new[at:at + len(o)] != o: raise SystemExit('text at the start of ' + zone)
        new = new[:at] + w + new[at + len(o):]; count['text at the start'] = count.get('text at the start', 0) + 1
        if recs: recs = [(x[:2] + (x[2] + len(w) - len(o),) + tuple(x[3:])) if (x[0] & M63) == a['name'] and z.assets[i]['type'] == 'keyvaluepairs' else x for i, x in enumerate(recs)]
    if blob: blob = M.encode(recs, meta)
    ents = [(i, xxhash.xxh3_64_digest(new)[::-1] if i == 0xb1eb41e6 else d) for i, d in p['tafa']]
    if xxhash.xxh3_64_digest(raw)[::-1] != dict(p['tafa'])[0xb1eb41e6]: count['check sum was old'] = count.get('check sum was old', 0) + 1
    if blob: ents = W.with_manifest_entry(ents, blob)
    hdr = bytearray(b[:0xE0]); struct.pack_into('<Q', hdr, 0x38, len(new))
    N._block_guard(new, zone)
    nb = W.write(new, zone, bytes(hdr), ents, p['signature'], blob, bytes(b[p['fs_at']:p['fs_at'] + W.CHUNK]))
    bad = N.smz_admission(nb, zone) + N.game_admission(nb) + [k for k, v in W.verify(nb)[0].items() if not v]
    r2 = W.raw_of(nb, W.parse(nb), E.OODLE); z2 = I.Zone(r2)
    left = ['%016x' % h for h in T for f in (0, 1 << 63) if struct.pack('<Q', h | f) in r2 + blob]
    names = [x['name'] for x in z2.assets]
    if recs and ([x[0] & M63 for x in recs] != names or [x[2] for x in recs] != [x['size'] for x in z2.assets]): bad.append('small list')
    twice = lambda q: sum(v - 1 for v in Counter((x['type'], x['name']) for x in q.assets).values())
    if twice(z2) != twice(z): bad.append('a name twice')           # zm_sat_ruby itself has two parts twice (curve, calloutmarkerping)
    if bad or left or r2 != new or [x['type'] for x in z2.assets] != [x['type'] for x in z.assets]: raise SystemExit('REFUSED %s %s %s' % (zone, bad, left))
    open(out, 'xb').write(nb)
    return dict(zone=zone, bytes=len(nb), raw=len(new), sha256=hashlib.sha256(nb).hexdigest())


def main(src, out, old, new):
    if os.path.exists(out): raise SystemExit('the folder is there already')
    f = E.COD + '/techsets_' + old + '.ff'; b = open(f, 'rb').read(); p = W.parse(b)
    if not os.path.exists(f[:-3] + '.fp') and xxhash.xxh3_64_digest(W.raw_of(b, p, E.OODLE))[::-1] != dict(p['tafa'])[0xb1eb41e6]: raise SystemExit('check sum rule not as in the stock file')
    T = table(old, new); os.makedirs(out + '/map'); rows = []
    for pre in N.PREFIXES:
        c = {}; rows.append(one('%s/map/%s%s.ff' % (src, pre, new), '%s/map/%s%s.ff' % (out, pre, new), pre + new, pre + old, T, c)); rows[-1]['changed'] = c; print(json.dumps(rows[-1]))
    shutil.copy2(src + '/mod.json', out)
    json.dump(dict(level='offline only, never loaded in BO7', source=src, zones=rows), open(out + '/names_report.json', 'w'), indent=1)


if __name__ == '__main__':
    main(*sys.argv[1:5])
