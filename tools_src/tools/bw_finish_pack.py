"""bw_finish_pack.py (12-28): a BO7 file somebody else built (unsigned, "IWffc100", for another loader) -> a pack our loader (Stock Mod Zones) takes.
Owner 12-28: guns_ready.zip, "take what you can and upgrade my tools". Its maker had two things open: the packing and the list of gun names. Both are done here.

    py -3.12 -B bw_finish_pack.py look <file.ff> ...                                        what is in it, is it whole
    py -3.12 -B bw_finish_pack.py make <file.ff> <new folder> [--maps zm_x ...]             the pack: mod.ff, mod.json, report.json
    py -3.12 -B bw_finish_pack.py guns [word ...]                                           the real guns BO7 itself carries (its own, MWII, MWIII, BO6), by file

The content is not changed: only one list is added, the names of the guns inside, because a script can hand out a gun only when its name is on such a list.
Every byte behind it is compared with the file that came in. Files only, nothing goes into the game. NOT PROVEN in BO7. The result holds BO7 records: this PC only."""
import argparse, hashlib, json, os, re, struct, sys
_h = os.path.dirname(os.path.abspath(__file__)); ROOT = _h if os.path.isfile(os.path.join(_h, 'bw_linker.py')) else 'C:/BO7 Kronos/blackwing_bo7_prototype/tools'
for _p in (os.path.join(ROOT, 're'), ROOT):
    if _p not in sys.path: sys.path.insert(0, _p)
M60, M63, SET = (1 << 60) - 1, (1 << 63) - 1, 7 << 60
LISTS = 0x30                                              # texts of a file: their number is the first word, their pointers start here; parts: number at 0x10, 0x20 and 0x24
GUNS = 14                                                 # kind of a list of gun names
CARRIED = ('global_stream_mp.ff', 'global_stream_cfwd_mp.ff')
class Bad(ValueError): pass


def _dll():
    import bw_pack_check as P
    return P.GAME + '/oo2core_8_win64.dll'


def unpack(b, dll=None):
    "a BO7 file of any builder, signed or not -> the plain content"
    import bo7_ff_writer as W
    if b[:4] != b'IWff' or len(b) < 0xE8: raise Bad('This is no Call of Duty fast file.')
    try: size = W.R.parse_header(b)['size']
    except ValueError as e: raise Bad('This is no BO7 file: %s' % e)
    if b[0xE0:0xE4] == b'TAFA': return W.raw_of(b, W.parse(b), dll or _dll())
    at = b.find(b'IWC' + struct.pack('<I', size & 0xFFFFFFFF), 0xE0)
    if at < 0: raise Bad('The start of the content was not found. The file is damaged or of a kind this tool does not know.')
    dec = W.R.decoder(b[at + 10], dll or _dll()); k, out = at + 11, []
    while k + 12 <= len(b):
        cs, us, _c = struct.unpack_from('<III', b, k)
        if not cs: break
        if k + 12 + cs > len(b): raise Bad('The file ends in the middle.')
        out.append(dec(b[k + 12:k + 12 + cs], us)); k += 12 + ((cs + 3) & ~3)
    raw = b''.join(out)
    if len(raw) != size: raise Bad('The file is not whole: %d of %d bytes came out.' % (len(raw), size))
    return raw


def walk(raw):
    import bw_pack_check as P
    _r, z, uses, refs = P.walk(raw)
    if z.error: raise Bad('BO7 could not read this file to its end: %s' % str(z.error)[:160])
    if not z.assets or z.assets[-1]['offset'] + z.assets[-1]['size'] != len(raw): raise Bad('BO7 could not read this file to its last byte.')
    if refs: raise Bad('%d links in this file point to parts that are not in it.' % len({r[3] for r in refs}))
    return z, uses


def gun_names(raw, z):
    "the names of the guns inside; the text must fit the record's own number"
    from bw_pack_check import name_hash
    out = []
    for a in z.assets:
        if a['type'] != 'weapon': continue
        body = raw[a['offset']:a['offset'] + a['size']]; want = a['name'] & M63
        n = next((m.group(1).decode() for m in re.finditer(rb'([a-z][a-z0-9_]{2,63})\0', body) if name_hash(m.group(1).decode()) & M63 == want), None)
        if n is None: raise Bad('A gun in this file has no readable name.')
        out.append(n)
    return out


def listed(raw, z):
    out = set()
    for a in z.assets:
        if a['type'] != 'netconststrings': continue
        d = raw[a['offset']:a['offset'] + a['size']]
        if struct.unpack_from('<I', d, 8)[0] == GUNS: out |= {x.decode('latin1') for x in d[0x28 + 8 * struct.unpack_from('<I', d, 0x14)[0]:].split(b'\0') if x}
    return out


def add_names(raw, z, zone, words):
    "the same file with one more part in front: the list of gun names"
    from bw_linker import TYPE, U64
    from bw_pack_check import name_hash
    n = len(z.assets); head = z.assets[0]['offset'] - 16 * n
    groups, = struct.unpack_from('<I', raw, 0x20)                                         # BO7 counts its parts in groups of 32; packs of the linkers say 0 there and load
    if struct.unpack_from('<I', raw, 0x10)[0] != n or struct.unpack_from('<I', raw, 0x24)[0] != n or groups not in (0, (n + 31) // 32): raise Bad('The head of this file counts its parts in a way this tool does not know.')
    h = bytearray(raw[:head]); struct.pack_into('<I', h, 0x10, n + 1); struct.pack_into('<II', h, 0x20, groups and (n + 32) // 32, n + 1); words = sorted(words)
    rec = struct.pack('<Q6IQ', name_hash('ncs_wep_' + zone), GUNS, 1, 0, len(words), 0xFFFFFFFF, 0, SET) + struct.pack('<Q', SET) * len(words) + b''.join(w.encode() + b'\0' for w in words)
    return bytes(h) + struct.pack('<IIQ', TYPE['netconststrings'], 0, U64) + raw[head:head + 16 * n] + rec + raw[head + 16 * n:]


def look(path):
    with open(path, 'rb') as f: b = f.read()
    raw = unpack(b); z, uses = walk(raw); kinds = {}
    for a in z.assets: kinds[a['type']] = kinds.get(a['type'], 0) + 1
    return b, raw, z, dict(file=os.path.basename(path), sha256=hashlib.sha256(b).hexdigest(), unpacked=len(raw), parts=len(z.assets), kinds=kinds, guns=gun_names(raw, z), listed=sorted(listed(raw, z)), packing='another loader' if b[0xE0:0xE4] != b'TAFA' else 'BO7')


def make(path, out, maps=(), log=print):
    import bw_linker as L, bo7_ff_writer as W, bo7_native_map as N
    out = os.path.abspath(out); name = os.path.basename(out)
    if not re.fullmatch('[a-z][a-z0-9_]{2,40}', name): raise Bad('The folder name becomes the name of the mod: small letters, digits and _.')
    if os.path.exists(out): raise Bad('This folder is there already: %s' % out)
    if len(maps) > 4: raise Bad('One pack can name four maps at the most.')
    b, raw, z, r = look(path); zone = 'kmod_' + name; todo = sorted(set(r['guns']) - set(r['listed'])); new = add_names(raw, z, zone, todo) if todo else raw; z2, _u = walk(new); extra = len(new) - len(raw); k = len(z2.assets) - len(z.assets)
    if [(a['type'], a['name'], a['size']) for a in z2.assets[k:]] != [(a['type'], a['name'], a['size']) for a in z.assets] or new[z2.assets[k]['offset']:] != raw[z.assets[0]['offset']:] or not set(r['guns']) <= listed(new, z2): raise Bad('The content changed on the way. Nothing was written.')
    room = W.R.parse_header(b)['block_sizes']; big = [i for i, x in enumerate(room[1:], 1) if x and x > L.ROOM[i]]
    if big: raise Bad('This file needs more memory than a pack of ours may ask for (%s).' % ', '.join(map(str, big)))
    ff = L.container(new, zone); bad = N.smz_admission(ff, zone) + [q for q, ok in W.verify(ff)[0].items() if not ok]
    if bad or unpack(ff) != new: raise Bad('The finished pack does not pass its own check: %s' % bad)
    os.makedirs(out)
    with open(out + '/mod.ff', 'xb') as f: f.write(ff)
    r.update(pack=name, zone=zone, added=todo, extra_bytes=extra, maps=list(maps), bytes=len(ff), pack_sha256=hashlib.sha256(ff).hexdigest(), proven_in_bo7=False)
    with open(out + '/mod.json', 'w', encoding='utf-8', newline='\n') as f: json.dump(dict(name='%s (real guns)' % name if r['guns'] else name, author='Blackwing', version='1', type='script', requires=['stock_mod_zones'], zone_load='per_map', **({'zone_maps': list(maps)} if maps else {}), description='BO7 records from the owner\'s own game: %s. Private and offline only. Never played.' % (', '.join(r['guns']) or r['file'])), f, indent=1)
    with open(out + '/report.json', 'w', encoding='utf-8', newline='\n') as f: json.dump(r, f, indent=1)
    log('%s: %d parts, guns: %s, name list %s, %.1f MB' % (name, r['parts'] + bool(todo), ', '.join(r['guns']) or 'none', 'added' if todo else 'was there', len(ff) / 1e6)); return out


def guns(files=CARRIED):
    "{file: [gun]} out of BO7's own files; the names of the records themselves, finishing moves left out"
    import bw_pack_check as P
    out = {}
    for f in files:
        p = os.path.join(P.GAME, f)
        if not os.path.isfile(p): continue
        with open(p, 'rb') as h: b = h.read()
        fp = p[:-3] + '.fp'                                                                 # BO7's own update of the file lies beside it
        if os.path.isfile(fp):
            import bo7_ff_writer as W
            with open(fp, 'rb') as h: raw = W.patched(b, W.parse(b), h.read(), _dll())[0]
        else: raw = unpack(b)
        z, _u = P.walk(raw)[1:3]; have = {a['name'] & M63 for a in z.assets if a['type'] == 'weapon'}
        # the byte in front of a text is mostly the end of a pointer, 0x70 = the letter p: both readings are tried, the record's own number decides
        got = {t[k:] for t in (m.group(1).decode() for m in re.finditer(rb'([a-z0-9_]{5,64}_mp)(?=\0)', raw)) for k in (0, 1)}
        out[f] = sorted(w for w in got if P.name_hash(w) & M63 in have and 'execution' not in w)
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='what', required=True)
    q = s.add_parser('look'); q.add_argument('files', nargs='+'); q = s.add_parser('make'); q.add_argument('file'); q.add_argument('out'); q.add_argument('--maps', nargs='*', default=[]); q = s.add_parser('guns'); q.add_argument('words', nargs='*'); a = p.parse_args(argv)
    try:
        if a.what == 'look':
            for f in a.files: r = look(f)[3]; print('%s: whole, %d parts, packed for %s, guns: %s, %s' % (r['file'], r['parts'], r['packing'], ', '.join(r['guns']) or 'none', 'names listed' if set(r['guns']) <= set(r['listed']) else 'names NOT listed: make adds them'))
        elif a.what == 'make': print('DONE', make(a.file, a.out, a.maps))
        else:
            for f, g in guns().items(): g = [x for x in g if all(w.lower() in x for w in a.words)]; print('%s: %d\n  %s' % (f, len(g), ' '.join(g)))
    except (Bad, OSError) as e: print('STOP: %s' % e); return 1
    return 0


if __name__ == '__main__': sys.exit(main())
