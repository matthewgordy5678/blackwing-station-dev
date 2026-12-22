r"""bo7_map_inspect.py - look inside a BO7 (Kronos) map zone, offline and read-only.

  py -3.12 tools\bo7_map_inspect.py list     "C:\BO7 Kronos\cod25\zm_sat_ruby.ff"            asset types, counts, sizes (world parts first)
  py -3.12 tools\bo7_map_inspect.py tiles    "C:\BO7 Kronos\cod25\zm_sat_ruby.ff"            streamed world tiles: files, boxes, emptiest spot
  py -3.12 tools\bo7_map_inspect.py entities "C:\BO7 Kronos\cod25\zm_sat_ruby.ff" --json e.json   the map's entities as plain text
  py -3.12 tools\bo7_map_inspect.py navmesh  "C:\BO7 Kronos\cod25\srv_zm_sat_ruby.ff"        walkable areas and their checksums
  py -3.12 tools\bo7_map_inspect.py needs    "C:\BO7 Kronos\cod25\zm_sat_ruby.ff" --types map_ents,col_map   what an asset pulls in

Input: a .ff (unpacked with a private copy of Atian tools into a temp folder that is deleted again; a .fp beside it is applied) or an
already unpacked .dec file. Nothing is written beside the game. How it works: GrayWolf's loader tables for BO7 (read from its own install,
not copied here) say how many bytes each asset reads; following them over the whole zone must end on the last byte, which is checked.
Works for the game build those tables and this PC's files belong to. It shows data. It proves nothing about what the game will load.
Formats: docs\BO7_NEW_MAP_RESEARCH.md"""
import argparse
import collections
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

PROFILE = os.environ.get('BO7_ZONE_TABLES', r'C:\Tools\GrayWolf\app\zonekit\profiles\bo7')
ACTS = os.environ.get('BO7_ACTS', r'E:\zm_bo7_custom_ff\_mapres\acts\acts.exe')
M63, M60 = (1 << 63) - 1, (1 << 60) - 1
HERE, NAMEREF = M63, 0x3FFFFFFFFFFFFFFF
WORLD = ('gfx_map gfx_map_trzone col_map collisiontile com_map map_ents map_ents_trzone map_game_objects map_fx_objects fx_map fx_map_trzone '
         'glass_map world_event_data navmesh aipaths tacgraph aimarkup aimarkup_generated ttlos dynentitylist scriptbrushmodel stterrain vhmdata vtmdata '
         'streaminginfo streamtreeasset gfxumbratome standaloneumbratome socullingocclusion edgelist lightstate lightdef virtualcutoutmap '
         'indoorexclusiontile sndacoustics watersystem keyvaluepairs netconststrings').split()
# entity key hashes of BO7 that the stock maps use (names from Atian's lookup; other keys stay hex)
KEYS = {int(k, 16): v for k, v in (x.split('=') for x in (
    '85d9eda284f364cd=classname ebb566dd27af0bfe=angles a734762f6d2aa064=animscript f9307182391cc78=objectid 78ed774afe1cc998=origin '
    '9a6c71ddc479ec9f=target b5608a3a940478dc=targetname 6a2d04eff921c798=animation b081dba923eb822f=model 6ee3fc51e2f581a4=groupid '
    '6b09472177ca8529=name 7048dfcc1763176d=script_location 94650194e2160349=script_noteworthy b950f2b583690e36=script_parameters '
    'e502d431f3ba8706=script_start d93453ad922960e7=script_soundalias 187a2562ea601f11=script_timeout f6206727df3ff24=script_animation '
    'b29e10a642bfba60=script_floor_number 8a1bbd1390cd5db6=script_zone_name 3cbf6c5143aaacef=content_key b6a23cbbca5942d8=script_modelname '
    'e68d3e406ad885f7=script_power dc6c7b2795de1a08=variantname 3040a8ef70dc161c=unittype 425493a02a4c27a0=script_gameobjectname '
    'f214405b79ea149f=content_script_name 440beabe42347c5e=size_max 442edcbe425aa54c=size_min 9c0096ebe88f9c18=radius 166b17b718238077=target2 '
    'e2ea5c9302351a97=script_cost d6bdb4fe3492b50c=script_label 7a79ab9ba818f9d7=script_string fe6d648dc993577d=script_currency '
    'b1ae94fcf9d09473=script_flag_set 7f182169d5c3c6f6=script_tag e7d92cf657370890=script_flag_wait a33d8e5d7bb8bd8c=script_goalyaw '
    'd66ab6b86d540d23=script_linkto da6587eb29bbe89c=script_start_state 6434f4d7be44b03d=scriptable e8925fc5967129dd=script_linkname '
    '40be705ab2eacdb0=skinvariation 2acd7102b8f0ff65=script_scenescriptbundle 2fb571bd6be63775=height 11339e3c85328d8a=dmg bd6e059da28698ef=modelscale'
).split())}


class ZoneError(Exception):
    pass


def fnv32(s):
    h = 0x811C9DC5
    for c in s.encode():
        h = ((h ^ c) * 0x1000193) & 0xFFFFFFFF
    return h


def load_profile(folder=None):
    """(tables, {type hash: type name}) from GrayWolf's BO7 folder"""
    folder = folder or PROFILE
    if not os.path.isfile(os.path.join(folder, 'types.json')):
        raise ZoneError('GrayWolf BO7 tables not found: ' + folder)
    tables, alias = {}, {}
    for f in ('tables.generated.txt', 'tables.hand.txt'):
        p, cur = os.path.join(folder, f), None
        if not os.path.isfile(p):
            continue
        with open(p, encoding='utf-8', errors='replace') as fh:
            for ln in fh:
                ln = ln.rstrip('\r\n')
                if ln.startswith('### '):
                    cur = ln[4:].strip()
                    tables[cur] = []
                elif cur and ln.startswith('# = '):
                    alias[ln[4:].strip()] = cur
                elif cur and ln and ln[0] != '#':
                    tables[cur].append(ln)
    for a, t in alias.items():
        tables.setdefault(a, tables[t])
    with open(os.path.join(folder, 'types.json'), encoding='utf-8') as fh:
        names = json.load(fh)['names'].values()
    return tables, {fnv32(n): n for n in names}


_FMT = {'u8': 'B', 'i8': 'b', 'u16': 'H', 'i16': 'h', 'u32': 'I', 'i32': 'i', 'u64': 'Q', 'i64': 'q'}
_SAFE = re.compile(r"^(?:[ui]\d+(?:@%*-?(?:0x)?[0-9a-f]+|\[)|0x[0-9a-f]+|\d+|\$\w+|[-+*&|^#()\]\s]|>>|<<|==|!=|>=|<=|<|>)*$")


def _expr(e):
    if not _SAFE.match(e):
        raise ZoneError('unreadable table expression: ' + e[:80])

    def at(m):
        up = len(m.group(2)) - len(m.group(2).lstrip('%'))
        return 'R_%s(P[%d]+%s)' % (m.group(1), -1 - up, m.group(2).lstrip('%'))
    e = re.sub(r'\b([ui]\d+)@(%*-?(?:0x)?[0-9a-f]+)', at, e)
    while True:
        m = re.search(r'\b([ui]\d+)\[([^\[\]]*)\]', e)
        if not m:
            break
        e = e[:m.start()] + 'R_%s(%s)' % m.groups() + e[m.end():]
    return re.sub(r'\$(\w+)', r"W.mark['\1']", e).replace('#', 'ix')


class Walker:
    """Follows the tables over an unpacked zone. parts=[(kind, offset, bytes, table, count, parent offset)] when asked."""

    def __init__(self, data, tables, types):
        self.b, self.T, self.c, self.mark, self.fn, self.parts = data, tables, 0, {}, {}, None
        self.assets, self.defs, self.refs = [], [], []
        self.g = {'W': self, 'ZoneError': ZoneError}
        for k, f in _FMT.items():
            self.g['R_' + k] = (lambda un, b: lambda o: un(b, o)[0])(struct.Struct('<' + f).unpack_from, data)
        bodies = {tuple(tables[n]): n for n in types.values() if n in tables}
        self.slot = {}                                  # tables of "pointer to another asset" -> that asset's type
        for t, lines in tables.items():
            if len(lines) < 14 and any('0x3fffffffffffffff' in x for x in lines):
                a = next((x for x in lines if x.startswith('ARRAY|1|')), None)
                if a:
                    self.slot[t] = bodies.get(tuple(tables.get(a.split('|')[3], ())), a.split('|')[3])

    def size(self, t):
        for ln in self.T.get(t, ()):
            if ln.startswith('SELF|'):
                return int(ln[5:], 0)
        raise ZoneError('no size for ' + t)

    def ptr(self, v):
        if v & 0x9000000000000000:                      # bit 63: shared block with a key, bit 60: plain; both follow here
            if v >> 63:
                self.defs.append(v & M60)
            return True
        if v:
            self.refs.append(v & M60)                   # a block that was read before (key only)
        return False

    def get(self, name):
        if name in self.fn:
            return self.fn[name]
        if name not in self.T:
            raise ZoneError('no table ' + name)
        lines, out, d, i = self.T[name], ['def F(P,ix):', ' B=P[-1]'], 1, 0
        ifs = []                                        # 426c: [is ptr-IF, had ELSE] per open IF
        for i, ln in enumerate(lines):
            op, _, a = ln.partition('|')
            x = None
            if op == 'IF':
                m = re.match(r'u64@(%*-?(?:0x)?[0-9a-f]+) != 0$', a)
                if m and i + 1 < len(lines) and lines[i + 1] == 'IF|(u64@%s >> 63) != 0' % m.group(1):
                    out.append(' ' * d + 'if W.ptr(%s):' % _expr('u64@' + m.group(1)))
                    ifs.append([True, False])
                else:
                    out.append(' ' * d + 'if %s:' % _expr(a))
                    ifs.append([False, False])
                d += 1
                x = 'pass'
            elif op == 'ELSE':
                if ifs and ifs[-1][0] and not ifs[-1][1]:
                    out.append(' ' * d + 'W.pend()')
                    ifs[-1][1] = True
                out.append(' ' * (d - 1) + 'else:')
                x = 'pass'
            elif op == 'ENDIF':
                if ifs:
                    f_ = ifs.pop()
                    if f_[0] and not f_[1]:
                        out.append(' ' * d + 'W.pend()')
                d -= 1
            elif op == 'READ':
                x = 'W.read(%s)' % _expr(a)
            elif op in ('STR+', 'STR', 'READSTR'):
                x = 'W.text()'
            elif op == 'MARK':
                x = 'W.mark[%r]=W.c' % a
            elif op == 'ARRAY':
                n, z, t = a.rsplit('|', 2)
                x = 'W.array(%s,%d,%r,P)' % (_expr(n), int(z, 0), t)
            elif op == 'AT':
                o, t = a.split('|')
                x = 'W.inline(B+%d,%r,P,ix)' % (int(o, 0), t)
            elif op != 'SELF':
                x = 'raise ZoneError(%r)' % ('table %s: %s' % (name, ln[:80]))
            if x:
                out.append(' ' * d + x)
        ns = {}
        exec('\n'.join(out), self.g, ns)                # only our own generated lines; expressions passed _SAFE
        self.fn[name] = f = ns['F'] if len(out) > 2 else None
        return f

    def pend(self):                                     # 426c: end of a followed pointer's block (no-op by default)
        pass

    def _take(self, n):
        if n < 0 or self.c + n > len(self.b):
            raise ZoneError('a read of %d bytes at 0x%x leaves the zone' % (n, self.c))
        self.c += n

    def read(self, n):
        if self.parts is not None and n:
            self.parts.append(('read', self.c, n, '', 0, 0))
        self._take(n)

    def text(self):
        e = self.b.find(b'\0', self.c)
        if e < 0:
            raise ZoneError('a text at 0x%x has no end' % self.c)
        if self.parts is not None:
            self.parts.append(('text', self.c, e + 1 - self.c, '', 0, 0))
        self.c = e + 1

    def _slot(self, t, o):
        if t in self.slot:
            self.assets.append((self.slot[t], struct.unpack_from('<Q', self.b, o)[0]))

    def array(self, n, z, t, P):
        o = self.c
        if self.parts is not None:
            self.parts.append(('array', o, n * z, t, n, P[-1]))
        self._take(n * z)
        f = self.get(t)
        for i in range(n):
            self._slot(t, o + i * z)
            if f:
                f(P + [o + i * z], i)

    def inline(self, o, t, P, ix):
        self._slot(t, o)
        f = self.get(t)
        if f:
            f(P + [o], ix)


class Zone:
    """An unpacked zone: .assets = [dict(i, type, offset, size, name, uses, defs, refs)]"""

    def __init__(self, data, profile=None, strict=True):
        tables, types = profile or load_profile()
        self.b = data
        if len(data) < 0x30:
            raise ZoneError('too short for a zone')
        ns, na = struct.unpack_from('<I', data, 0)[0], struct.unpack_from('<I', data, 0x24)[0]
        if 0x30 + 8 * ns > len(data):
            raise ZoneError('the string list leaves the file: not an unpacked zone')
        q = 0x30 + 8 * ns
        for p in struct.unpack_from('<%dQ' % ns, data, 0x30):
            if p >> 61 & 1:
                q = data.find(b'\0', q) + 1
                if not q:
                    raise ZoneError('string list is cut off')
        self.strings = ns
        if q + 16 * na > len(data):
            raise ZoneError('the asset list leaves the file: not an unpacked zone')
        self.W = W = Walker(data, tables, types)
        W.c, self.assets, self.error = q + 16 * na, [], ''
        for i in range(na):
            h, p = struct.unpack_from('<I4xQ', data, q + 16 * i)
            t, o = types.get(h, 'hash_%08x' % h), W.c
            W.assets, W.defs, W.refs = [], [], []
            try:
                if p & M63 == NAMEREF:
                    W.text()
                elif p & M63 == HERE or p == 0x7000000000000000:
                    self._load(t, o)
                elif p:
                    raise ZoneError('unknown list value %x' % p)
            except (ZoneError, struct.error, KeyError, RecursionError) as e:
                self.error = 'asset %d of %d (%s) at 0x%x: %s' % (i, na, t, o, e)
                break
            z = W.c - o
            self.assets.append(dict(i=i, type=t, offset=o, size=z, name=struct.unpack_from('<Q', data, o)[0] & M63 if z >= 8 else 0,
                                    uses=W.assets, defs=W.defs, refs=W.refs))
        if not self.error and W.c != len(data):
            self.error = 'the walk ended at 0x%x, the zone has 0x%x bytes' % (W.c, len(data))
        if strict and self.error:
            raise ZoneError(self.error)

    def _load(self, t, o):
        self.W.c = o
        self.W._take(self.W.size(t))
        f = self.W.get(t)
        if f:
            f([o, o, o, o], 0)

    def of(self, t):
        return [a for a in self.assets if a['type'] == t]

    def parts(self, asset):
        """every block the loader reads for one asset, with its offset"""
        self.W.parts = []
        try:
            self._load(asset['type'], asset['offset'])
            return self.W.parts
        finally:
            self.W.parts = None

    def summary(self):
        c = collections.defaultdict(lambda: [0, 0])
        for a in self.assets:
            c[a['type']][0] += 1
            c[a['type']][1] += a['size']
        return {t: tuple(v) for t, v in c.items()}

    def needs(self, types):
        """(assets pulled in by these types inside this zone, {type: links that point to other zones})"""
        key = {(a['type'], a['name']): a['i'] for a in self.assets}
        defs = {}
        for a in self.assets:
            for k in a['defs']:
                defs.setdefault(k, a['i'])
        todo, other = [a['i'] for a in self.assets if a['type'] in types], collections.Counter()
        seen = set(todo)
        while todo:
            a = self.assets[todo.pop()]
            nxt = [defs[k] for k in a['refs'] if k in defs]
            for t, v in a['uses']:
                v &= M63
                if v in (0, HERE):
                    continue
                if (t, v) in key:
                    nxt.append(key[t, v])
                else:
                    other[t] += 1
            for j in nxt:
                if j not in seen:
                    seen.add(j)
                    todo.append(j)
        return [self.assets[i] for i in sorted(seen)], dict(other)


# ---- what the world parts say

def entities(zone):
    """map_game_objects: every entity as {key: text or [x, y, z]}"""
    out = []
    for a in zone.of('map_game_objects'):
        head = next((p for p in zone.parts(a) if p[0] == 'array' and p[2] == 0x60), None)
        if head:
            out += decode_entities(zone.b, head[1])
    return out


def decode_entities(b, h):
    """0x60-byte header at h: u32 tokens, keys, vec4s, vec3s, text bytes; then the five blocks in that order.
    Token: top 3 bits 5 = next entity, 0 = text, 2 = vec3; 8 bits key number; low 21 bits = place in that block."""
    nt, nk, n4, n3, ns = struct.unpack_from('<5I', b, h)
    c = h + 0x60
    end = c + 4 * nt + 8 * nk + 16 * n4 + 12 * n3 + ns
    if end > len(b):
        raise ZoneError('entity block leaves the zone')
    tok = struct.unpack_from('<%dI' % nt, b, c)
    c += 4 * nt
    keys = struct.unpack_from('<%dQ' % nk, b, c)
    c += 8 * nk + 16 * n4
    vec, text = c, b[c + 12 * n3:end]
    out = []
    for t in tok:
        kind, k, v = t >> 29, t >> 21 & 0xFF, t & 0x1FFFFF
        if kind == 5:
            out.append({})
            continue
        if not out or k >= nk:
            raise ZoneError('entity token out of order')
        if kind == 0 and v < ns:
            val = text[v:text.index(b'\0', v)].decode('utf-8', 'replace')
        elif kind == 2 and v < n3:
            val = [round(x, 4) for x in struct.unpack_from('<3f', b, vec + 12 * v)]
        else:
            val = 'token_%08x' % t
        out[-1][KEYS.get(keys[k], '%016x' % keys[k])] = val
    return out


def encode_entities(entities):
    """Encode the observed map_game_objects entity token block (not the enclosing asset).

    Supported values are UTF-8 strings and three-component positions. This is the inverse of
    ``decode_entities`` for fields represented by its local BO7 key table. Unknown field names
    must be supplied as their 16-digit key hash. No pointer/fixup or map_ents wrapper is emitted.
    """
    if not isinstance(entities, (list, tuple)):
        raise ZoneError('entities must be a list')
    reverse_keys = {name: key for key, name in KEYS.items()}
    keys, key_index = [], {}
    tokens, vec3, strings = [], [], bytearray()

    def key_id(name):
        if not isinstance(name, str) or not name:
            raise ZoneError('entity keys must be non-empty strings')
        if name in reverse_keys:
            return reverse_keys[name]
        if re.fullmatch(r'[0-9a-fA-F]{16}', name):
            return int(name, 16)
        raise ZoneError('unknown entity key; provide its 16-digit hash: ' + name)

    for ei, entity in enumerate(entities):
        if not isinstance(entity, dict):
            raise ZoneError('entity[%d] must be an object' % ei)
        tokens.append(5 << 29)
        for name, value in entity.items():
            kid = key_id(name)
            if kid not in key_index:
                if len(keys) >= 256:
                    raise ZoneError('entity key table exceeds token key index capacity (256)')
                key_index[kid] = len(keys)
                keys.append(kid)
            ki = key_index[kid]
            if isinstance(value, str):
                vb = value.encode('utf-8')
                if b'\0' in vb:
                    raise ZoneError('entity strings may not contain NUL')
                vi = len(strings)
                if vi > 0x1FFFFF:
                    raise ZoneError('entity text offset exceeds observed token capacity')
                strings.extend(vb + b'\0')
                kind = 0
            elif isinstance(value, (list, tuple)) and len(value) == 3:
                try:
                    coords = tuple(float(v) for v in value)
                except (TypeError, ValueError, OverflowError):
                    raise ZoneError('entity vec3 values must be finite numbers')
                if not all(math.isfinite(v) for v in coords):
                    raise ZoneError('entity vec3 values must be finite numbers')
                vi = len(vec3)
                vec3.append(coords)
                kind = 2
            else:
                raise ZoneError('entity values must be strings or three-component vectors')
            if ki > 0xFF or vi > 0x1FFFFF:
                raise ZoneError('entity token field index exceeds observed token capacity')
            tokens.append((kind << 29) | (ki << 21) | vi)

    if any(v > 0xFFFFFFFF for v in (len(tokens), len(keys), len(vec3), len(strings))):
        raise ZoneError('entity block count exceeds u32 capacity')
    head = struct.pack('<5I', len(tokens), len(keys), 0, len(vec3), len(strings)).ljust(0x60, b'\0')
    packed = struct.pack('<%dI' % len(tokens), *tokens) if tokens else b''
    packed += struct.pack('<%dQ' % len(keys), *keys) if keys else b''
    packed += struct.pack('<%df' % (3 * len(vec3)), *(v for xyz in vec3 for v in xyz)) if vec3 else b''
    return head + packed + strings


def tile_groups(zone):
    """streaminginfo: the table of streamed world parts. box = mins + maxs in map units, zones = its tile numbers (detail variants 0..2), parent = group it belongs to or -1"""
    out = []
    for a in zone.of('streaminginfo'):
        for kind, o, n, t, cnt, _ in zone.parts(a):
            if kind == 'array' and cnt and n == cnt * 0x50:
                for i in range(cnt):
                    r = o + 0x50 * i
                    out.append(dict(box=[round(x, 1) for x in struct.unpack_from('<6f', zone.b, r + 0x28)], corners=zone.b[r + 0x4D],
                                    parent=struct.unpack_from('<h', zone.b, r + 0x40)[0],
                                    zones=list(struct.unpack_from('<3H', zone.b, r + 0x42)[:zone.b[r + 0x4C]])))
    return out


def tile_names(zone):
    """tile number -> file name without .ff"""
    out = {}
    for a in zone.of('streaminginfo'):
        parts = zone.parts(a)
        for j, (kind, o, n, t, cnt, _) in enumerate(parts):
            if kind == 'array' and cnt and n == cnt * 0x28:
                txt = []
                for p in parts[j + 1:j + 1 + cnt]:
                    if p[0] != 'text':
                        break
                    txt.append(zone.b[p[1]:p[1] + p[2] - 1].decode('latin1'))
                for i, s in enumerate(txt, cnt - len(txt)):     # tile 0 is the base file itself and has no file name
                    out[i] = s
    return out


def world_box(zone):
    """col_map's outer box (mins + maxs). That it limits play is a guess"""
    a = zone.of('col_map')
    return list(struct.unpack_from('<6f', zone.b, a[0]['offset'] + 0x78)) if a else None


def flat_distance(box, x, y):
    return (max(box[0] - x, 0, x - box[3]) ** 2 + max(box[1] - y, 0, y - box[4]) ** 2) ** .5


def emptiest(box, groups, huge=60000, steps=40):
    """(distance to the nearest tile box, x, y) inside the world box. Boxes wider than `huge` (far scenery round the map) do not count"""
    g = [x['box'] for x in groups if max(x['box'][3] - x['box'][0], x['box'][4] - x['box'][1]) <= huge]
    if not g:
        return None
    pts = ((box[0] + (box[3] - box[0]) * i / steps, box[1] + (box[4] - box[1]) * j / steps) for i in range(1, steps) for j in range(1, steps))
    return max((min(flat_distance(q, x, y) for q in g), x, y) for x, y in pts)


def navmesh(zone):
    """NavPower-style graphs: agent sizes, box, checksum (sum of all 32-bit words after the 24-byte header)"""
    out = []
    for a in zone.of('navmesh'):
        for kind, o, n, t, cnt, _ in zone.parts(a):
            b = zone.b[o:o + n]
            if kind == 'read' and n >= 0x90 and struct.unpack_from('<II', b, 4) in ((2, n - 24), (3, n - 24)):
                x = dict(offset=o, size=n, version=b[4], checksum_ok=nav_checksum(b) == struct.unpack_from('<I', b, 12)[0])
                if b[4] == 3:                           # version 2 (zm_sat_ztron4) puts these elsewhere
                    w = struct.unpack_from('<11f', b, 0x60)
                    x.update(agent=[round(v, 2) for v in w[:5]], box=[round(v, 1) for v in w[5:]])
                out.append(x)
    return out


def nav_checksum(blob):
    d = blob[24:24 + (len(blob) - 24) // 4 * 4]
    return sum(struct.unpack('<%dI' % (len(d) // 4), d)) & 0xFFFFFFFF


# ---- files

def unpack(path, acts=None):
    """bytes of the unpacked zone. A .ff is unpacked into a temp folder that is removed again"""
    if not path.lower().endswith('.ff'):
        with open(path, 'rb') as fh:
            return fh.read()
    acts = acts or ACTS
    if not os.path.isfile(acts):
        raise ZoneError('Atian tools not found (%s): set BO7_ACTS or give an unpacked .dec file' % acts)
    tmp = tempfile.mkdtemp(prefix='bo7map_', dir=os.path.dirname(os.path.dirname(os.path.abspath(acts))))
    try:
        r = subprocess.run([acts, 'fastfile', '-r', 'assets', '-p', '-i', '--gameId', 'bo7', '-d', '-l', '-o', tmp, os.path.abspath(path)],
                           capture_output=True, text=True, errors='replace', timeout=900)
        out = os.path.join(tmp, os.path.basename(path) + '.dec')
        if not os.path.isfile(out):
            raise ZoneError('could not unpack %s: %s' % (path, (r.stdout + r.stderr)[-300:]))
        with open(out, 'rb') as fh:
            return fh.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('list', 'tiles', 'entities', 'navmesh', 'needs'))
    ap.add_argument('zone')
    ap.add_argument('--json', help='write the result there')
    ap.add_argument('--types', default='map_ents,col_map')
    a = ap.parse_args(argv)
    try:
        z = Zone(unpack(a.zone))
    except (ZoneError, OSError) as e:
        print('ERROR:', e, file=sys.stderr)
        return 2
    if a.cmd == 'list':
        s = z.summary()
        res = dict(bytes=len(z.b), assets=len(z.assets), types={t: dict(count=v[0], bytes=v[1]) for t, v in s.items()})
        print('%d bytes, %d assets, walked to the last byte' % (len(z.b), len(z.assets)))
        for t in [t for t in WORLD if t in s] + ['--'] + sorted((t for t in s if t not in WORLD), key=lambda t: -s[t][1]):
            print('  %-24s %7d %12d' % (t, *s[t]) if t in s else '  -- other --')
    elif a.cmd == 'tiles':
        g, n, box = tile_groups(z), tile_names(z), world_box(z)
        res = dict(groups=g, files=n, world_box=box, emptiest=box and emptiest(box, g))
        for x in g:
            print('parent %d' % x['parent'], x['box'], [n.get(i, '') or i for i in x['zones']])
        print('world box', box, '\nemptiest spot (distance, x, y):', res['emptiest'])
    elif a.cmd == 'entities':
        res = entities(z)
        print(len(res), 'entities')
        for k, c in collections.Counter(e.get('classname', '?') for e in res).most_common():
            print('  %-40s %d' % (k, c))
    elif a.cmd == 'navmesh':
        res = navmesh(z)
        for x in res:
            print(x)
    else:
        got, other = z.needs(set(a.types.split(',')))
        c = collections.Counter(x['type'] for x in got)
        res = dict(assets=len(got), bytes=sum(x['size'] for x in got), types=dict(c), from_other_zones=other)
        print(json.dumps(res, indent=1))
    if a.json:
        with open(a.json, 'w', encoding='utf-8') as fh:
            json.dump(res, fh, indent=1)
        print('wrote', a.json)
    return 0


if __name__ == '__main__':
    sys.exit(main())
