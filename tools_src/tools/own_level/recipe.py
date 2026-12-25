"""recipe.py: one of our own-name levels -> the same build as a map that runs on its own name (studied 12-24). Offline, new files only.
   py -3.12 -B recipe.py <pack folder with map/ + mod.json> <new folder> <zm_bw_name> <level script .gscc>
 1. the studio's helper parts (sounds, sky, hardware settings, 3 pictures, small map, brush table) get the studio's names BACK: only the 22 map parts carry the map's name
 2. srv_ has ONE script, ours; the studio's five are out
 3. the map record is copied from Ashes (zm_sat_firefly), the map whose row is started; map table and game types named; no ens_ file
 5. srv_ carries only the game's own header words, as the released map does (loader 4.11 or newer; 4.10 wanted the server words as well)
 4. more memory asked for than the parts need, in every block that is used
Rooms, floors, light and walking data are not touched: every other part must be the same byte for byte (checked)."""
import collections, hashlib, json, os, shutil, struct, sys
import _place  # noqa: F401 - where the shared tools are
import build_empty as E, fix_names as F, fix_ns, bo7_manifest_fb as M, xxhash
N, I, W = E.N, E.I, E.W; M63 = (1 << 63) - 1; OLD = E.OLD; q8 = lambda v: struct.pack('<Q', v)
OWN = dict(mapinfo_template='zm_sat_firefly', map_table='060588eb4fc2b963', gametypes='zm_rb zm_guided zm_rb_survival zm_rb_r_mod zm_rb_r_mod_survival', blank_template_text=['firefly'])
sha = lambda b: hashlib.sha256(b).hexdigest()


def back(name):
    """{own name: studio name}"""
    T = {n & M63: (o & M63, w) for o, (n, w) in F.table(OLD, name).items() if w not in ('sight data', 'helper script') and not any(w.startswith(x) for x in ('zombie kind', 'bundle', 'text list'))}
    a, b = (N.xhash('compass_map_' + s) & M63 for s in (OLD, name)); T[b] = (a, 'small map'); return T


def opened(ff):
    b = open(ff, 'rb').read(); p = W.parse(b); r = W.raw_of(b, p, E.OODLE); return b, p, r, I.Zone(r)


def room(hdr, main):
    h = bytearray(hdr)
    for o in (0x50, 0x58, 0x60, 0xa0, 0xc0):
        v = struct.unpack_from('<Q', h, o)[0]
        if main and v: struct.pack_into('<Q', h, o, (v + 0xFFFFF & ~0xFFFFF) + (0x800000 if o != 0x50 else 0x100000))
    if not main: struct.pack_into('<Q', h, 0xc0, max(struct.unpack_from('<Q', h, 0xc0)[0], struct.unpack_from('<Q', h, 0x38)[0]) + 0x10000)
    return bytes(h)


def save(out, zone, b, p, z, raw2, T):
    z2 = I.Zone(raw2); recs, meta = M.decode(p['blob']); kind = {}; old = {}
    if len(recs) != len(z.assets) or [q[0] & M63 for q in recs] != [a['name'] & M63 for a in z.assets]: raise SystemExit('list of parts of ' + zone)
    for q, a in zip(recs, z.assets): kind[a['type']] = q[1]; old[T.get(a['name'] & M63, (a['name'] & M63,))[0], q[1]] = q
    blob = M.encode([(a['name'], kind[a['type']], a['size'], *(old.get((a['name'] & M63, kind[a['type']]), (0, 0, 0, None, None))[3:])) for a in z2.assets], meta)
    if zone.startswith('srv_'):
        w = [x for x in p['tafa'] if x[0] == N.TAFA_WORDS][-1]                  # the last line is the game's
        if w[1][4:20] != N.LINKER_WORDS: raise SystemExit('header words of ' + zone)
        p['tafa'] = [w] + [x for x in p['tafa'] if x[0] != N.TAFA_WORDS]
    ents = W.with_manifest_entry([(i, xxhash.xxh3_64_digest(raw2)[::-1] if i == 0xb1eb41e6 else d) for i, d in p['tafa']], blob)
    h = bytearray(b[:0xE0]); struct.pack_into('<Q', h, 0x38, len(raw2)); h = room(h, not zone.startswith(('srv_', 'eng_', 'ww_', 'techsets_'))); N._block_guard(raw2, zone)
    nb = W.write(raw2, zone, h, ents, p['signature'], blob, bytes(b[p['fs_at']:p['fs_at'] + W.CHUNK]))
    bad = [x for x in N.smz_admission(nb, zone) if not (zone.startswith('srv_') and 'server header words' in str(x))] + N.game_admission(nb) + [k for k, v in W.verify(nb)[0].items() if not v]
    if bad or W.raw_of(nb, W.parse(nb), E.OODLE) != raw2: raise SystemExit('REFUSED %s %s' % (zone, bad))
    open(out, 'xb').write(nb); return z2


def one_script(raw, z, name, gscc):
    A = z.assets; n = len(A); g = [i for i, a in enumerate(A) if a['type'] == 'gscobj']; at = A[0]['offset'] - 16 * n
    if struct.unpack_from('<I', raw, 0x10)[0] != n or struct.unpack_from('<II', raw, 0x20) != ((n + 31) // 32, n): raise SystemExit('head of srv_')
    key = N.xhash('scripts/mp/zm/maps/%s/%s.gsc' % (name, name)) & M63; k = [i for i in g if A[i]['name'] & M63 == key][0]
    c = bytearray(open(gscc, 'rb').read()); c[8:16] = q8(key); i = c.find(fix_ns.MAIN)
    if c[:8] != raw[A[k]['offset'] + 24:A[k]['offset'] + 32] or struct.unpack_from('<Q', c, i + 8)[0] != fix_ns.ns(name): raise SystemExit('level script: kind or inner name')
    part = bytearray(raw[A[k]['offset']:A[k]['offset'] + 24])
    if struct.unpack_from('<I', part, 8)[0] != A[k]['size'] - 24: raise SystemExit('size of a script part')
    struct.pack_into('<I', part, 8, len(c)); part += c; keep = [i for i in range(n) if i not in g or i == k]; h = bytearray(raw[:at]); m = len(keep)
    struct.pack_into('<I', h, 0x10, m); struct.pack_into('<II', h, 0x20, (m + 31) // 32, m)
    return bytes(h) + b''.join(raw[at + 16 * i:at + 16 * i + 16] for i in keep) + b''.join(bytes(part) if i == k else raw[A[i]['offset']:A[i]['offset'] + A[i]['size']] for i in keep)


def build(src, out, name, gscc):
    if os.path.exists(out): raise SystemExit('the folder is there already')
    os.makedirs(out + '/map'); T = back(name); rep = {}
    for pre in ('', 'srv_', 'techsets_', 'ww_', 'eng_'):
        zone = pre + name; b, p, r, z = opened('%s/map/%s.ff' % (src, zone)); c = collections.Counter(); r2 = bytearray(r)
        for o, (n, w) in T.items():
            for f in (0, 1 << 63):
                at = r.find(q8(o | f))
                while at >= 0: r2[at:at + 8] = q8(n | f); c[w] += 1; at = r.find(q8(o | f), at + 1)
        r2 = bytes(r2)
        if pre == 'srv_': r2 = one_script(r2, I.Zone(r2), name, gscc)
        z2 = save('%s/map/%s.ff' % (out, zone), zone, b, p, z, r2, T)
        old = {(a['type'], T.get(a['name'] & M63, (a['name'] & M63,))[0]): r[a['offset']:a['offset'] + a['size']] for a in z.assets}; new = {(a['type'], a['name'] & M63): r2[a['offset']:a['offset'] + a['size']] for a in z2.assets}
        changed = collections.Counter(t[0] for t in new if t not in old or old[t] != new[t]); gone = collections.Counter(t[0] for t in old if t not in new)
        # nothing else changed: with the names put back, every part is the old one
        for t, x in new.items():
            y = old.get(t)
            if t[0] == 'gscobj': continue
            if y is None or len(x) != len(y): raise SystemExit('other part %s' % (t,))
            y = bytearray(y)
            for o, (n, _w) in T.items():
                for f in (0, 1 << 63): y = y.replace(q8(o | f), q8(n | f))
            if bytes(y) != x: raise SystemExit('content of %s' % (t,))
        rep[zone] = dict(names_back=dict(c), parts=[len(z.assets), len(z2.assets)], parts_changed=dict(changed), out=dict(gone), sha256=sha(open('%s/map/%s.ff' % (out, zone), 'rb').read()))
    j = json.load(open(src + '/mod.json', encoding='utf-8')); w = j['own_map']; w['zones'] = [k + name for k in ('', 'srv_', 'techsets_', 'ww_', 'eng_')]; w.update(OWN); json.dump(j, open(out + '/mod.json', 'w', encoding='utf-8'), indent=1)
    for d in os.listdir(src):
        if d not in ('map', 'mod.json') and os.path.isdir(src + '/' + d): shutil.copytree(src + '/' + d, out + '/' + d)
    json.dump(dict(level='offline only', source=src, files=rep), open(out + '/../%s_recipe.json' % os.path.basename(out.rstrip('/')), 'w'), indent=1); return rep


if __name__ == '__main__':
    if len(sys.argv) != 5: sys.exit(__doc__)
    print(json.dumps(build(*sys.argv[1:5]), indent=1))
