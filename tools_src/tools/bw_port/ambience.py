"""ambience.py: what an original Ghosts map plays and shows around the player - every placed effect, looping sound, now-and-then sound and thing that answers to a hit,
with its place, plus the map's own fog, sun and picture settings. Read from the unpacked map file (staged/claude2_iw6_full_zone_20261220 unpacks one); nothing is guessed.

  py -3.12 tools/bw_port/ambience.py <map.zone> [<patch.zone>] <map name> <out.json>

{'effects': [{'effect', 'file', 'at', 'turn', 'delay', 'sound'}], 'loops': [{'sound', 'at'}], 'now_and_then': [{'sound', 'at', 'every': [least, most]}],
 'answers': [{'sound', 'at', 'radius'}], 'fog': {name: {...}}, 'sun': {...}, 'vision': {...}, 'placed': how many}"""
import collections
import json
import mmap
import re
import struct
import sys
import zlib

PACKED = re.compile(rb'\x78[\x01\x5e\x9c\xda]')
MOST = 4_000_000


def text_file(zone, name, near=600):
    """a named text file of the zone, unpacked; None when it is not there. Its name stands right before its packed bytes, the packed and the full size before the name"""
    want = name.encode() + b'\0'
    at = zone.find(want)
    while at >= 0:
        m = PACKED.match(zone, at + len(want))
        if m:
            d = zlib.decompressobj()
            try:
                x = d.decompress(zone[m.start():m.start() + MOST], MOST)
            except zlib.error:
                x = b''
            if d.eof:
                return x.rstrip(b'\0').decode('latin-1')
        at = zone.find(want, at + 1)
    return None


def vec(s):
    v = [float(q) for q in s.split(',')]
    if len(v) != 3:
        raise ValueError('not a place: %r' % s)
    return v


def value(s):
    s = s.strip()
    if s.startswith('"'):
        return s.strip('"')
    if s.startswith('('):
        return vec(s.strip('()'))
    try:
        return float(s)
    except ValueError:
        return s


def sort_out(things, files=None):
    """[(name of the creating function, place, turn, values)] -> the lists; a kind nobody knows is an error, never left out silently"""
    out = {'effects': [], 'loops': [], 'now_and_then': [], 'answers': []}
    for kind, at, turn, v in things:
        if kind in ('createOneshotEffect', 'createLoopEffect'):
            out['effects'].append({'effect': v['fxid'], 'file': (files or {}).get(v['fxid']), 'at': at, 'turn': turn, 'delay': v.get('delay'), 'sound': v.get('soundalias'), 'loop': kind == 'createLoopEffect'})
        elif kind == 'createLoopSound':
            out['loops'].append({'sound': v['soundalias'], 'at': at})
        elif kind == 'createIntervalSound':
            out['now_and_then'].append({'sound': v['soundalias'], 'at': at, 'every': [v['delay_min'], v['delay_max']]})
        elif kind == 'createReactiveEnt':
            out['answers'].append({'sound': v.get('soundalias'), 'at': at, 'radius': v.get('reactive_radius'), 'effect': v.get('fxid')})
        elif kind == 'createExploder':
            out.setdefault('exploders', []).append({'effect': v.get('fxid'), 'file': (files or {}).get(v.get('fxid')), 'at': at, 'turn': turn, 'values': v})
        else:
            raise ValueError('unknown kind of placed thing: %s' % kind)
    return out


def from_text(text):
    """the generated list of a map (maps/createfx/<map>_fx.gsc) -> [(kind, place, turn, values)]"""
    out = []
    for b in re.split(r'\n\s*ent = ', text)[1:]:
        q = re.search(r'set_origin_and_angles\(\s*\(([^)]*)\)\s*,\s*\(([^)]*)\)', b)
        if not q:
            raise ValueError('without a place: ' + b[:80])
        out.append((re.match(r'\s*([\w\\:]+)\(', b)[1].split('::')[-1], vec(q[1]), vec(q[2]), {k: value(x) for k, x in re.findall(r'ent\.v\[\s*"(\w+)"\s*\]\s*=\s*(.+?);', b)}))
    n = text.count('set_origin_and_angles')
    if n != len(out):
        raise ValueError('%d things are placed, read %d' % (n, len(out)))
    return out


def said(text):
    """the number the list's own comment gives; it can be out of date (Exodus says 186, its text and its compiled form both have 182)"""
    m = re.search(r'fx entities placed:\s*(\d+)', text or '')
    return int(m[1]) if m else None


# ---- the compiled form (four of the five maps ship no text). Learned from mp_alien_town, which has both: compiled() must give the text's 420 rows (test_ambience.py)
KINDS = {0x2105: 'createLoopSound', 0x210e: 'createOneshotEffect', 0x2100: 'createIntervalSound', 0x2117: 'createReactiveEnt', 0x20df: 'createExploder'}
TAIL = 7                                          # code after each value: write it into ent.v[ key ]
VALUES = {0x53: ('word', '<I'), 0x9f: ('number', '<B'), 0x98: ('minus', '<B'), 0x78: ('zero', ''), 0x2b: ('number', '<f'), 0x3f: ('number', '<H')}


def script_at(z, i):
    """(packed text part, code) of the compiled script whose packed part starts at i; the three sizes and the script's number stand before it"""
    d = zlib.decompressobj()
    try:
        x = d.decompress(z[i:i + MOST], MOST)
    except zlib.error:
        return None
    if not d.eof:
        return None
    n = len(z[i:i + MOST]) - len(d.unused_data)
    j = z.rfind(struct.pack('<II', n, len(x)), max(0, i - 80), i)
    if j < 0:
        return None
    size = struct.unpack('<I', z[j + 8:j + 12])[0]
    return x, z[i + n:i + n + size]


def rows(x):
    """the text part of one compiled list -> [(token of the creating function, [words])]"""
    hits = list(re.finditer(rb'(..)(..)(..)<o', x, re.S))
    if not hits:
        return []
    own = collections.Counter(m[3] for m in hits).most_common(1)[0][0]
    hits = [m for m in hits if m[3] == own]
    out = [[struct.unpack('<H', a[2])[0], [w.decode('latin-1') for w in x[a.end():b.start() if b else len(x)].split(b'\0') if w]] for a, b in zip(hits, hits[1:] + [None])]
    for a, b in zip(out, out[1:]):                                            # an effect's name is also said to the creating function, before it
        if 'fxid' in b[1] and a[1] and a[1][-1] == b[1][b[1].index('fxid') - 1]:
            a[1].pop()
    return out


def number(code, i):
    """one pushed value at i -> (value, or None for a word; next place)"""
    op = code[i]
    if op not in VALUES:
        raise ValueError('unknown code %#04x at %d' % (op, i))
    name, fmt = VALUES[op]
    n = struct.calcsize(fmt) if fmt else 0
    v = struct.unpack(fmt, code[i + 1:i + 1 + n])[0] if fmt else 0.0
    return (None if name == 'word' else -float(v) if name == 'minus' else float(v)), i + 1 + n


def compiled(x, code):
    """[(token, place, turn, {key: value})] of one compiled list"""
    out, i = [], 0
    for tok, words in rows(x):
        while True:                                                          # turn and place: two pushed places right behind each other
            i = code.index(b'\x56', i)
            if code[i + 13:i + 14] == b'\x56' and code[i + 26:i + 28] == b'\x6e\x9d':
                break
            i += 1
        turn, at = struct.unpack('<3f', code[i + 1:i + 13]), struct.unpack('<3f', code[i + 14:i + 26])
        i, v, w = i + 32, {}, list(words)
        while w:
            val, i = number(code, i)
            if val is None:
                val = w.pop(0)
            k = w.pop(0)
            if code[i] != 0x53:
                raise ValueError('no key where %r should be' % k)
            i += 5 + TAIL
            v[k] = val
        out.append((tok, list(at), list(turn), v))
    return out


def effect_files(text):
    return dict(re.findall(r'level\._effect\[\s*"([^"]+)"\s*\]\s*=\s*loadfx\(\s*"([^"]+)"', text or ''))


def fogs(text):
    out = {}
    for b in re.split(r'create_vision_set_fog\(', text or '')[1:]:
        n = re.match(r'\s*"([^"]+)"', b)
        if n:
            out[n[1]] = {k: value(v) for k, v in re.findall(r'^\s*ent\.(\w+)\s*=\s*([^;\[]+);', b, re.M)}
    return out


def settings(text):
    return dict(re.findall(r'^\s*(\w+)\s+"([^"]*)"', text or '', re.M))


def scripts(z):
    """every compiled script of the zone that looks like a list of placed things, and the pairs (effect name -> its file) of the script that loads them"""
    lists, files = [], {}
    for m in PACKED.finditer(z):
        i = m.start()
        try:
            head = zlib.decompressobj().decompress(z[i:i + 256], 400)
        except zlib.error:
            continue
        if not head or not (b'<o' in head or b'fx/' in head):
            continue
        s = script_at(z, i)
        if not s:
            continue
        if b'<o' in head and len(rows(s[0])) > 1:
            lists.append(s)
        elif b'fx/' in head:
            files.update({n.decode('latin-1'): f.decode('latin-1') for f, n in re.findall(rb'(v?fx/[\x21-\x7e]+)\0([\x21-\x7e]+)\0', s[0])})
    return lists, files


def read(paths, name):
    """paths = the unpacked map file and, for the later maps, its unpacked patch file (their lists stand there); the first file that has a thing gives it"""
    zs = []
    for p in ([paths] if isinstance(paths, str) else paths):
        with open(p, 'rb') as f:
            zs.append(mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ))
    try:
        find = lambda n: next((t for t in (text_file(z, n) for z in zs) if t is not None), None)  # noqa: E731
        t, load = find('maps/createfx/%s_fx.gsc' % name), find('maps/mp/%s_fx.gsc' % name)
        files = effect_files(load)
        if t is not None and 'set_origin_and_angles' in t:
            things, form = from_text(t), 'text'
        else:
            things, form = [], 'compiled'
            for z in reversed(zs):                                            # the patch is the newer one
                lists, more = scripts(z)
                files = {**more, **files}
                for x, code in lists if not things else ():
                    things += [(KINDS.get(k, 'number %#06x' % k), *q) for k, *q in compiled(x, code)]
            if not things:
                raise ValueError('no list of placed effects for %s in %s' % (name, paths))
        out = {'format': 'blackwing_ambience/1', 'map': name, 'read_from': form, 'placed': len(things), 'its_comment_says': said(t)}
        out.update(sort_out(things, files))
        fog = find('maps/createart/%s_fog.gsc' % name)
        out['fog'] = fogs(fog) if fog else None                               # None = the map ships it only compiled: not read, not zero
        out['sun'], out['vision'] = settings(find('sun/%s.sun' % name)), settings(find('vision/%s.vision' % name))
        return out
    finally:
        for z in zs:
            z.close()


if __name__ == '__main__':
    r = read(sys.argv[1:-2], sys.argv[-2])
    with open(sys.argv[-1], 'w', encoding='utf-8') as f:
        json.dump(r, f, indent=1)
    print(r['map'], r['read_from'], r['placed'], {k: len(v) for k, v in r.items() if isinstance(v, (list, dict))}, '| effects without a file', sorted({e['effect'] for e in r['effects'] if not e['file']}))
