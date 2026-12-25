"""map_parts.py: the 20 small parts BO7's own Zombies maps carry under exactly their own name, copied for names of our maps, into the parts pack.
13 setup bundles, 3 bundles, the zombie kind, 2 text lists (d902dbdf's name_parts.py) and the music list (e0bd3fb1's add_music.py), for many names in one run.
Copies of zm_sat_ruby's (the map entry of our levels is made from ruby's too). The text lists are empty: ruby's name texts of ruby, and BO7 closes when a listed text is missing.
OFFLINE. That BO7 wants these parts is a strong lead for DEV ERROR 0x962D5005, not proven (12-24). The files hold BO7 parts: they stay on this PC."""
import hashlib, os, shutil, struct
import _place                                            # first: where the shared tools are
import build_empty as E, fix_names as F, bo7_block_keys as BK, part_tree as Q
N, W = F.N, F.W
M63, FROM, OODLE = F.M63, 'zm_sat_ruby', E.OODLE
SHARED = [0x096202ef63bf4fd8, 0x0d69c34f5cbba9f5, 0x14d20108a9609f86, 0x2261bc67e80c31e3, 0x274f83ea77d2cb54, 0x354bd6fa1ad9e10e, 0x4c4b18a28aa8104b, 0x51611f13e5c025d9,
          0x54b5bbf8c8cdcabd, 0x57649bae52f89064, 0x647241a40b7e3d6b, 0x6fa5be14998a150f, 0x756405e591877d37]
OWN = [0x11ff441c89aebac8, 0x3f8b95dd1eede35e, 0x63a30ae3b3313649]
KIND, PLAIN, MUSIC = 0x0c476f00f385c436, 0x1b2fbc94e585b2e0, 0x47f5817a5ef961ba
LISTS = {0x2a6dd57951d5cc99: 15, 0x7c5672d54c75a7fd: 7}
FILES = [FROM, 'global', 'global_shared_mp', 'global_stream_mp', 'ingame_zm']
SHAPE = lambda a: (a['type'], a['name'] & M63)


def wanted(name, less=()):
    """[(type, number)] of the 20 parts of a map name; less: text lists BO7 has itself for that name"""
    k = [('scriptbundle', g) for g in SHARED + OWN] + [('aitype', KIND), ('sndmusicset', MUSIC)] + [('netconststrings', g) for g in LISTS if g not in less]
    return [(t, F.fwd(g, name) & M63) for t, g in k]


def read_stock():
    """the parts of ruby: [(file, zone data, node, first, asset, its line in the list, number without the map name)] in the order of the files"""
    want = {('scriptbundle', F.fwd(g, FROM) & M63): g for g in SHARED + OWN}; want['aitype', PLAIN] = KIND; want['sndmusicset', F.fwd(MUSIC, FROM) & M63] = MUSIC; out = []
    for f in FILES:
        r = N.zone_parts('%s/%s.ff' % (E.COD, f), OODLE)[0]; z, tops, first = Q.walk(r); Z = z.assets; head = Z[0]['offset'] - 16 * len(Z)
        for i, a in enumerate(Z):
            if SHAPE(a) not in want: continue
            node = tops.get(i) or Q.Node(0, 0, a['offset']); node.end = a['offset'] + a['size']; out.append((f, r, node, first, a, r[head + 16 * i:head + 16 * i + 16], want.pop(SHAPE(a))))
        if not want: break
    if want: raise SystemExit('BO7 has no longer these parts of %s: %s' % (FROM, ['%s %x' % (k[0], k[1]) for k in want]))
    return out


def one(raw, name, stock, lists):
    """the pack's data with the parts in `stock` and the text lists for one map name -> data, {part: content it has to have}"""
    w = BK.block_walk(raw); A = w['zone'].assets; have = set(w['first']); there = {SHAPE(a) for a in A}; add, check, rows = [], {}, {}
    for f, r, node, first, a, row, g in stock:
        me = F.fwd(g, name) & M63; check[a['type'], me] = Q.plain(r, node, first)
        if (a['type'], me) in there: continue            # the pack has it already: only its content is compared, by make()
        d = Q.render(r, node, first, have); me = F.fwd(g, name); add.append((a['type'], me & M63, struct.pack('<Q', me | (a['name'] & ~M63)) + d[8:])); rows.setdefault(a['type'], row)
    empty = [raw[a['offset']:a['offset'] + a['size']] for a in A if a['type'] == 'netconststrings' and a['size'] == 40]
    m = bytearray(empty[0]) if empty else bytearray(40)
    if not empty: m[0x20:0x28] = struct.pack('<Q', 0x7000000000000000)
    for g, cat in lists.items():
        if ('netconststrings', F.fwd(g, name) & M63) in there: continue
        d = bytearray(m); struct.pack_into('<Q', d, 0, F.fwd(g, name)); struct.pack_into('<6I', d, 8, cat, 2, 1, 0, 0, 0); add.insert(0, ('netconststrings', F.fwd(g, name) & M63, bytes(d)))
    if not add: return raw, check
    at = A[0]['offset'] - 16 * len(A); n = len(A); mm = n + len(add); hd = bytearray(raw[:at]); row = [raw[at + 16 * i:at + 16 * i + 16] for i in range(n)]
    if struct.unpack_from('<I', hd, 0x10)[0] != n or struct.unpack_from('<II', hd, 0x20) != ((n + 31) // 32, n): raise SystemExit('the head of the pack looks different')
    struct.pack_into('<I', hd, 0x10, mm); struct.pack_into('<II', hd, 0x20, (mm + 31) // 32, mm)
    for i, a in enumerate(A):
        if rows.setdefault(a['type'], row[i]) != row[i]: raise SystemExit('the list line of a %s differs between files' % a['type'])
    cut = max([i + 1 for i, a in enumerate(A) if a['type'] == 'netconststrings'] or [0]); data = [raw[a['offset']:a['offset'] + a['size']] for a in A]
    if not cut and any(x[0] == 'netconststrings' for x in add): raise SystemExit('the pack has no text list to put ours beside')
    top = [x for x in add if x[0] == 'netconststrings']; rest = [x for x in add if x[0] != 'netconststrings']
    new = bytes(hd) + b''.join(row[:cut] + [rows[x[0]] for x in top] + row[cut:] + [rows[x[0]] for x in rest]) + b''.join(data[:cut] + [x[2] for x in top] + data[cut:] + [x[2] for x in rest])
    return new, check


def make(names, base, out, less=None):
    """names: map names; base: folder of the pack (mod.ff, mod.json), only read; out: new folder. less = {name: [text list numbers BO7 has itself]}
    -> dict(sha256, parts=[before, after], names, parts_of_each); SystemExit with a reason when something does not fit"""
    less = less or {}; names = list(dict.fromkeys(names))
    if not names or [n for n in names if not n.startswith(('zm_', 'mp_'))]: raise SystemExit('no map name, or one that does not start with zm_ or mp_')
    if os.path.exists(out): raise SystemExit('the folder is there already: ' + out)
    if [x for x in ('mod.ff', 'mod.json') if not os.path.isfile(os.path.join(base, x))]: raise SystemExit('no parts pack (mod.ff and mod.json) in ' + base)
    with open(base + '/mod.ff', 'rb') as f: b = f.read()
    p = W.parse(b); zone = W.name_of(b, p); raw0 = raw = W.raw_of(b, p, OODLE); stock = read_stock(); check = {}; h = bytes(b[:0xE0])
    for music in (False, True):                       # the order the checked packs were made in, so the same names give the same file
        for n in names:
            was = len(raw); raw, c = one(raw, n, [x for x in stock if (x[6] == MUSIC) == music], {} if music else {g: k for g, k in LISTS.items() if g not in less.get(n, ())}); check.update(c); h = N.grow_blocks(h, len(raw) - was)
    z, tops, first = Q.walk(raw); Z = z.assets; z0 = Q.walk(raw0)[0]                       # reads to the last byte or stops
    if BK.undefined(raw): raise SystemExit('undefined texts')
    got = {SHAPE(a): (i, raw[a['offset']:a['offset'] + a['size']]) for i, a in enumerate(Z)}
    if len(got) != len(Z) and len(Z) - len(got) != len(z0.assets) - len({SHAPE(a) for a in z0.assets}): raise SystemExit('a part stands twice')
    if [1 for a in z0.assets if got[SHAPE(a)][1] != raw0[a['offset']:a['offset'] + a['size']]]: raise SystemExit('a part of the first pack changed')
    each = {n: sum(k in got for k in wanted(n, less.get(n, ()))) for n in names}
    if [n for n in names if each[n] != len(wanted(n, less.get(n, ())))]: raise SystemExit('parts missing: %s' % each)
    for k, c in check.items():                        # the same content as in BO7's own file, whatever its pointers look like
        i, _ = got[k]; a = Z[i]; node = tops.get(i) or Q.Node(0, 0, a['offset']); node.end = a['offset'] + a['size']; x = Q.plain(raw, node, first)
        if x[0][8:] != c[0][8:] or x[1] != c[1]: raise SystemExit('the content of %s %x changed' % k)
    N._block_guard(raw, zone); h = bytearray(h); struct.pack_into('<Q', h, 0x38, len(raw))
    nb = W.write(raw, zone, bytes(h), p['tafa'], p['signature'], p['blob'], bytes(b[p['fs_at']:p['fs_at'] + W.CHUNK]))
    bad = N.smz_admission(nb, zone) + [k for k, ok in W.verify(nb)[0].items() if not ok]
    if bad or W.raw_of(nb, W.parse(nb), OODLE) != raw: raise SystemExit('the written pack was refused: %s' % bad)
    os.makedirs(out)
    with open(out + '/mod.ff', 'xb') as f: f.write(nb)
    shutil.copy2(base + '/mod.json', out)
    return dict(names=names, parts_of_each=each, parts=[len(z0.assets), len(Z)], sha256=hashlib.sha256(nb).hexdigest(), made_from=hashlib.sha256(b).hexdigest(), level='offline only, never loaded in BO7')
