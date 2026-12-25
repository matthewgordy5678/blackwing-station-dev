r"""bo7_havok_tag0.py - Havok 2024 TAG0 tagfile reader/writer driven ONLY by the type reflection the file carries.

Owner: Claude (Lead Native BO7 Compiler Engineer), 2026-12-14. STAGED, not independently reviewed.

    parse(blob) -> dict        build(dict) -> bytes        (build(parse(b)) == b is required, else HavokError)

Evidence rule: no Havok SDK, schema or GrayWolf code is used. Every name comes from the file's own TST1 (type names)
and FST1 (field names) string tables; every offset/size from its TBDY type bodies. Nothing is accepted on trust:
  * section container: u32 big-endian {2-bit flags, 30-bit size incl. 8-byte header} + 4-char tag; must nest exactly
  * TNA1 / TBDY / ITEM / PTCH must each be consumed to their last byte; every index must be in range
  * TBDY member offsets must lie inside the declared type size; the last member + its size must fit
  * every ITEM range must lie inside DATA; PTCH offsets must lie inside DATA and hold a valid item index
  * DATA is decoded per ITEM with the reflected member layout; the re-encoded DATA must equal the original byte for
    byte. Bytes no member covers stay `raw` (or `zero_pad` with a length when they are all zero).
  * scalar meaning comes from the type's format word only where the low 4 bits ("kind") and the declared size agree;
    a kind the reader does not model (or any mismatch) leaves that value as `raw` bytes under its member name.
Varint: first byte 0xxxxxxx = 7 bits; 10xxxxxx + 1 byte; 110xxxxx + 2 bytes; 11100xxx + 3 bytes (big-endian value
bits). Longer forms raise (none seen); the encoder writes the shortest form, and build() fails loudly if the file
used a longer one, so a wrong guess can never pass silently."""
import struct

FORMAT = 'blackwing_havok_tag0/1'


class HavokError(ValueError):
    pass


# ---------------------------------------------------------------- varints
def _vread(b, p):
    c = b[p]
    if c < 0x80:
        return c, p + 1
    if c < 0xC0:
        return ((c & 0x3F) << 8) | b[p + 1], p + 2
    if c < 0xE0:
        return ((c & 0x1F) << 16) | (b[p + 1] << 8) | b[p + 2], p + 3
    if c < 0xE8:
        return ((c & 0x07) << 24) | (b[p + 1] << 16) | (b[p + 2] << 8) | b[p + 3], p + 4
    raise HavokError('varint form 0x%02x at %d is not modelled' % (c, p))


def _vwrite(v):
    if v < 0:
        raise HavokError('negative varint')
    if v < 0x80:
        return bytes([v])
    if v < 0x4000:
        return bytes([0x80 | v >> 8, v & 0xFF])
    if v < 0x200000:
        return bytes([0xC0 | v >> 16, v >> 8 & 0xFF, v & 0xFF])
    if v < 0x8000000:
        return bytes([0xE0 | v >> 24, v >> 16 & 0xFF, v >> 8 & 0xFF, v & 0xFF])
    raise HavokError('varint too large')


class _R:
    def __init__(self, b):
        self.b, self.p = b, 0

    def v(self):
        if self.p >= len(self.b):
            raise HavokError('section ends inside a varint')
        x, self.p = _vread(self.b, self.p)
        return x

    def done(self):
        return self.p >= len(self.b)


# ---------------------------------------------------------------- section container
def _sections(b, pos, end):
    out = []
    while pos < end:
        if pos + 8 > end:
            raise HavokError('section header cut off')
        h = int.from_bytes(b[pos:pos + 4], 'big')
        flags, size = h >> 30, h & 0x3FFFFFFF
        tag = bytes(b[pos + 4:pos + 8])
        if size < 8 or pos + size > end or not all(0x20 < c < 0x7F for c in tag):
            raise HavokError('section at 0x%x does not nest' % pos)
        s = {'tag': tag.decode('ascii'), 'flags': flags}
        if flags == 0:
            s['sections'] = _sections(b, pos + 8, pos + size)
        else:
            s['body'] = bytes(b[pos + 8:pos + size])
        out.append(s)
        pos += size
    return out


def _sections_bytes(secs):
    out = bytearray()
    for s in secs:
        body = _sections_bytes(s['sections']) if 'sections' in s else s['body']
        out += ((s['flags'] << 30) | (8 + len(body))).to_bytes(4, 'big') + s['tag'].encode('ascii') + body
    return bytes(out)


def _find(secs, tag):
    for s in secs:
        if s['tag'] == tag:
            return s
        if 'sections' in s:
            r = _find(s['sections'], tag)
            if r:
                return r
    return None


# ---------------------------------------------------------------- type reflection
def _strings(body):
    """-> (strings, alignment tail): NUL-terminated strings, then < 4 bytes that pad the section to 4"""
    e = body.rfind(b'\0') + 1
    if len(body) - e > 3:
        raise HavokError('string table: %d bytes after the last NUL' % (len(body) - e))
    return ([x.decode('latin1') for x in body[:e - 1].split(b'\0')] if e else []), bytes(body[e:])


def _tail(r, what):
    t = bytes(r.b[r.p:])
    if len(t) > 3 or any(t):
        raise HavokError('%s: %d unexplained bytes at the end' % (what, len(t)))
    return t


def _names(body, tst):
    r = _R(body)
    n = r.v()
    types = [None]
    for i in range(1, n):
        nm = r.v()
        if nm >= len(tst):
            raise HavokError('TNA1 type %d name index %d out of range' % (i, nm))
        tp = []
        for _ in range(r.v()):
            k, val = r.v(), r.v()
            if k >= len(tst):
                raise HavokError('TNA1 template name out of range')
            tp.append([tst[k], val])
        types.append({'i': i, 'name': tst[nm], 'templates': tp})
    return types, _tail(r, 'TNA1')


def _bodies(body, types, fst):
    r = _R(body)
    order = []
    while not r.done():
        if not any(r.b[r.p:]) and len(r.b) - r.p <= 3:
            break                                   # alignment padding (type index 0 is never a body)
        ti = r.v()
        if not 0 < ti < len(types):
            raise HavokError('TBDY type index %d out of range' % ti)
        t = types[ti]
        order.append(ti)
        t['parent'] = r.v()
        t['flags'] = f = r.v()
        if t['parent'] >= len(types):
            raise HavokError('TBDY parent out of range')
        if f & ~0xFF:
            raise HavokError('TBDY flag bits 0x%x not modelled' % f)
        if f & 0x01:
            t['format'] = r.v()
        if f & 0x02:
            t['subtype'] = r.v()
            if t['subtype'] >= len(types):
                raise HavokError('TBDY subtype out of range')
        if f & 0x04:
            t['version'] = r.v()
        if f & 0x08:
            t['size'], t['align'] = r.v(), r.v()
        if f & 0x10:
            t['abstract'] = r.v()
        if f & 0x20:
            ms = []
            for _ in range(r.v()):
                nm, mf, off, mt = r.v(), r.v(), r.v(), r.v()
                if nm >= len(fst) or mt >= len(types):
                    raise HavokError('TBDY member index out of range')
                ms.append({'name': fst[nm], 'fi': nm, 'flags': mf, 'offset': off, 'type': mt})
            t['members'] = ms
        if f & 0x40:
            t['interfaces'] = [[r.v(), r.v()] for _ in range(r.v())]
        if f & 0x80:
            t['attribute'] = r.v()
    return order, _tail(r, 'TBDY')


def _bodies_bytes(types, order):
    out = bytearray()
    for ti in order:
        t = types[ti]
        f = t['flags']
        out += _vwrite(ti) + _vwrite(t['parent']) + _vwrite(f)
        if f & 0x01:
            out += _vwrite(t['format'])
        if f & 0x02:
            out += _vwrite(t['subtype'])
        if f & 0x04:
            out += _vwrite(t['version'])
        if f & 0x08:
            out += _vwrite(t['size']) + _vwrite(t['align'])
        if f & 0x10:
            out += _vwrite(t['abstract'])
        if f & 0x20:
            out += _vwrite(len(t['members']))
            for m in t['members']:
                out += _vwrite(m['fi']) + _vwrite(m['flags']) + _vwrite(m['offset']) + _vwrite(m['type'])
        if f & 0x40:
            out += _vwrite(len(t['interfaces']))
            for a, b in t['interfaces']:
                out += _vwrite(a) + _vwrite(b)
        if f & 0x80:
            out += _vwrite(t['attribute'])
    return bytes(out)


def _names_bytes(types, tst_index):
    out = bytearray(_vwrite(len(types)))
    for t in types[1:]:
        out += _vwrite(tst_index[t['name']]) + _vwrite(len(t['templates']))
        for k, v in t['templates']:
            out += _vwrite(tst_index[k]) + _vwrite(v)
    return bytes(out)


class Types:
    """effective layout of every type (size/format/members inherited along the parent chain)"""

    def __init__(self, types, ptch=(), nitems=0):
        self.t = types
        self.ptch = set(ptch)                       # DATA offsets that PTCH says hold an item reference
        self.f32low = None                          # exponent descriptor of the file's own IEEE float32
        for t in types[1:]:
            f = t.get('format')
            if f is not None and f & 0xF == 5 and self.size(t['i']) == 4 and (f >> 16) & 0xFF == 23:
                self.f32low = f & 0xFFFF
                break

    def chain(self, i):
        seen = []
        while i and i not in seen:
            seen.append(i)
            i = self.t[i].get('parent', 0)
        return seen

    def get(self, i, key):
        c = self.__dict__.setdefault('_gc', {})
        k = (i, key)
        if k not in c:
            c[k] = next((self.t[j][key] for j in self.chain(i) if key in self.t[j]), None)
        return c[k]

    def size(self, i):
        return self.get(i, 'size')

    def kind(self, i):
        f = self.get(i, 'format')
        return None if f is None else f & 0xF

    def members(self, i):
        c = self.__dict__.setdefault('_mc', {})
        if i not in c:
            out = []
            for j in reversed(self.chain(i)):
                out += self.t[j].get('members', [])
            c[i] = out
        return c[i]

    def label(self, i):
        t = self.t[i]
        if not t:
            return 'null'
        return t['name'] + ('<%s>' % ','.join('%s=%s' % (k, v) for k, v in t['templates']) if t['templates'] else '')


# ---------------------------------------------------------------- DATA by reflection
_FLT = {4: '<f', 8: '<d'}
_INT = {1: 'B', 2: 'H', 4: 'I', 8: 'Q'}


def _float_kind(T, ti, n):
    """'f32' / 'f64' / 'bf16' only when the format word says so: mantissa bits at fmt >> 16 (23 / 52 / 7) and, for
    the 2-byte form, the same exponent descriptor (low 16 bits) as the file's own 4-byte float"""
    f = T.get(ti, 'format') or 0
    mant = (f >> 16) & 0xFF
    if n == 4 and mant == 23:
        return 'f32'
    if n == 8 and mant == 52:
        return 'f64'
    if n == 2 and mant == 7 and T.f32low is not None and (f & 0xFFFF) == T.f32low:
        return 'bf16'
    return None


def _scalar(T, ti, b, o, n):
    """(json value, ok) for one non-record value; ok False -> caller stores raw"""
    k = T.kind(ti)
    f = T.get(ti, 'format') or 0
    if k == 4 and n in _INT and (f >> 10) == 8 * n:   # integer: width (fmt >> 10) must equal the declared size
        fmt = '<' + (_INT[n].lower() if f & 0x200 else _INT[n])
        return {'int': struct.unpack_from(fmt, b, o)[0]}, True
    if k == 5:
        fk = _float_kind(T, ti, n)
        if fk in ('f32', 'f64'):
            v = struct.unpack_from(_FLT[n], b, o)[0]
            if struct.pack(_FLT[n], v) == bytes(b[o:o + n]):
                return {fk: v}, True
        elif fk == 'bf16':
            v = struct.unpack('<f', b'\0\0' + bytes(b[o:o + 2]))[0]
            if struct.pack('<f', v)[2:] == bytes(b[o:o + 2]):
                return {'bf16': v}, True
    if k == 2 and n == 1 and b[o] in (0, 1):          # bool
        return {'bool': bool(b[o])}, True
    if k in (6, 3) and n == 8:                         # pointer / string pointer: an item index, but only where PTCH
        v = struct.unpack_from('<Q', b, o)[0]          # lists this offset (or the value is null)
        if v == 0 or o in T.ptch:
            return {'ptr_item' if k == 6 else 'str_item': v}, True
    return None, False


def _scalar_bytes(T, ti, v, n):
    f = T.get(ti, 'format') or 0
    if 'int' in v:
        return struct.pack('<' + (_INT[n].lower() if f & 0x200 else _INT[n]), v['int'])
    if 'f32' in v:
        return struct.pack('<f', v['f32'])
    if 'f64' in v:
        return struct.pack('<d', v['f64'])
    if 'bf16' in v:
        b = struct.pack('<f', v['bf16'])
        if b[:2] != b'\0\0':
            raise HavokError('bf16 value %r needs more than 16 bits' % v['bf16'])
        return b[2:]
    if 'bool' in v:
        return bytes([1 if v['bool'] else 0])
    if 'ptr_item' in v or 'str_item' in v:
        return struct.pack('<Q', v.get('ptr_item', v.get('str_item')))
    raise HavokError('unknown scalar')


def _gap(b):
    return {'zero_pad': len(b)} if not any(b) else {'raw': bytes(b).hex()}


def _gap_bytes(g):
    return bytes(g['zero_pad']) if 'zero_pad' in g else bytes.fromhex(g['raw'])


_SCALARS = ('int', 'f32', 'f64', 'bf16', 'bool')


def _pack(values):
    """a run of same-kind scalars -> {'<kind>s': [...]} (compact, and honest for the gate's byte-list rule)"""
    if values and all(isinstance(v, dict) and len(v) == 1 for v in values):
        k = next(iter(values[0]))
        if k in _SCALARS and all(k in v for v in values):
            return {k + 's': [v[k] for v in values]}
    return values


def _unpack(values):
    if isinstance(values, dict):
        (k, xs), = values.items()
        if k[:-1] not in _SCALARS:
            raise HavokError('unknown packed run %s' % k)
        return [{k[:-1]: x} for x in xs]
    return values


def _bulk(T, ti, b, o, count):
    """a run of `count` plain integers / IEEE floats of type ti in one struct call -> packed dict, or None.
    Only when the per-element rules would give the same answer: no members, an integer whose width matches, or an
    f32/f64 whose bytes re-pack identically (NaN payloads etc. fall back to the per-element path)."""
    if T.members(ti) or count == 0:
        return None
    n = T.size(ti)
    k = T.kind(ti)
    f = T.get(ti, 'format') or 0
    if k == 4 and n in _INT and (f >> 10) == 8 * n:
        vals = list(struct.unpack_from('<%d%s' % (count, _INT[n].lower() if f & 0x200 else _INT[n]), b, o))
        # 2026-12-18 subq_savant: a `char` run is text (entity source paths / GUIDs, 100% printable
        # ASCII+NUL on ruby/scarab). Keep it as a lossless latin-1 string instead of an int list.
        if n == 1 and T.label(ti) == 'char':
            return {'text': ''.join(chr(v & 0xff) for v in vals)}
        return {'ints': vals}
    if k == 5 and _float_kind(T, ti, n) in ('f32', 'f64'):
        c = 'f' if n == 4 else 'd'
        xs = struct.unpack_from('<%d%s' % (count, c), b, o)
        if struct.pack('<%d%s' % (count, c), *xs) == bytes(b[o:o + n * count]):
            return {('f32s' if n == 4 else 'f64s'): list(xs)}
    return None


def _bulk_bytes(T, ti, packed):
    """inverse of _bulk; None when the packed run is not a bulk-able kind for this type"""
    if T.members(ti) or not isinstance(packed, dict) or len(packed) != 1:
        return None
    (key, xs), = packed.items()
    n = T.size(ti)
    f = T.get(ti, 'format') or 0
    if key == 'ints' and T.kind(ti) == 4 and n in _INT:
        return struct.pack('<%d%s' % (len(xs), _INT[n].lower() if f & 0x200 else _INT[n]), *xs)
    if key == 'text' and n == 1 and T.label(ti) == 'char':
        vals = [ord(ch) & 0xff for ch in xs]
        if f & 0x200:
            vals = [v if v < 128 else v - 256 for v in vals]
        return struct.pack('<%d%s' % (len(vals), _INT[1].lower() if f & 0x200 else _INT[1]), *vals)
    if key in ('f32s', 'f64s') and T.kind(ti) == 5 and n == (4 if key == 'f32s' else 8):
        return struct.pack('<%d%s' % (len(xs), 'f' if n == 4 else 'd'), *xs)
    return None


def _flat_plan(T, ti, depth=0):
    """(Struct, [leaf paths]) for a record whose leaves are all plain integers / IEEE f32/f64 (memoised), else None.
    Gaps between leaves are 'x' pad bytes: a run is accepted only if re-packing reproduces it (pads zero)."""
    c = T.__dict__.setdefault('_fp', {})
    if ti in c:
        return c[ti]
    leaves = []

    def walk(t, base, path, d):
        ms = T.members(t)
        if not ms:
            n, k, f = T.size(t), T.kind(t), T.get(t, 'format') or 0
            if k == 4 and n in _INT and (f >> 10) == 8 * n:
                leaves.append((base, n, _INT[n].lower() if f & 0x200 else _INT[n], path))
                return True
            if k == 5 and _float_kind(T, t, n) in ('f32', 'f64'):
                leaves.append((base, n, 'f' if n == 4 else 'd', path))
                return True
            return False
        if d > 8 or T.kind(t) not in (7, None):
            return False
        return all(walk(m['type'], base + m['offset'], path + '.' + m['name'] if path else m['name'], d + 1) for m in ms)
    plan = None
    if T.members(ti) and T.kind(ti) in (7, None) and walk(ti, 0, '', 0):
        leaves.sort()
        fmt, cur = '<', 0
        for off, n, ch, _ in leaves:
            if off < cur:
                break
            fmt += ('%dx' % (off - cur) if off > cur else '') + ch
            cur = off + n
        else:
            size = T.size(ti)
            if size is not None and cur <= size:
                fmt += '%dx' % (size - cur) if size > cur else ''
                st = struct.Struct(fmt)
                if st.size == size:
                    plan = (st, [x[3] for x in leaves])
    c[ti] = plan
    return plan


def _values(T, ti, b, o, es, count):
    r = _bulk(T, ti, b, o, count)
    if r is not None:
        return r
    plan = _flat_plan(T, ti) if count > 1 else None
    if plan:
        st, paths = plan
        chunk = bytes(b[o:o + es * count])
        rows = list(st.iter_unpack(chunk))
        if b''.join(st.pack(*r) for r in rows) == chunk:      # pads zero, floats exact: else per element
            cols = list(zip(*rows)) if rows else [[] for _ in paths]
            return {'cols': {p: list(c) for p, c in zip(paths, cols)}}
    return _pack([_value(T, ti, b, o + es * k, es) for k in range(count)])


def _values_bytes(T, ti, values, es):
    if isinstance(values, dict) and 'cols' in values:
        plan = _flat_plan(T, ti)
        if not plan:
            raise HavokError('%s: column form but no flat plan' % T.label(ti))
        st, paths = plan
        cols = values['cols']
        if list(cols) != paths or len({len(v) for v in cols.values()}) > 1:
            raise HavokError('%s: column names/lengths do not match the reflection' % T.label(ti))
        try:
            return b''.join(st.pack(*r) for r in zip(*[cols[p] for p in paths]))
        except struct.error as e:
            raise HavokError('%s: %s' % (T.label(ti), e))
    r = _bulk_bytes(T, ti, values)
    if r is not None:
        return r
    return b''.join(_value_bytes(T, ti, v, es) for v in _unpack(values))


def _value(T, ti, b, o, n, depth=0):
    """decode n bytes at o as type ti"""
    if depth > 40:
        raise HavokError('type nesting too deep')
    ms = T.members(ti)
    k = T.kind(ti)
    if ms and k in (2, 3, 4, 5, 6):                 # scalar kind that also declares members (hkHalf16, hkRelPtr ...):
        v, ok = _scalar(T, ti, b, o, n)             # the scalar reading wins only when it is evidence-backed,
        if ok:                                      # otherwise the reflected members are used
            return v
    if ms:                                          # record (or a container record such as hkArray)
        rec, cur = [], 0
        for m in sorted(ms, key=lambda m: m['offset']):
            ms_ = T.size(m['type'])
            if ms_ is None or m['offset'] < cur or m['offset'] + ms_ > n:
                raise HavokError('%s.%s does not fit' % (T.label(ti), m['name']))
            if m['offset'] > cur:
                rec.append(_gap(b[o + cur:o + m['offset']]))
            rec.append({'m': m['name'], 'v': _value(T, m['type'], b, o + m['offset'], ms_, depth + 1)})
            cur = m['offset'] + ms_
        if cur < n:
            rec.append(_gap(b[o + cur:o + n]))
        return {'rec': rec}
    sub = T.get(ti, 'subtype')
    k = T.kind(ti)
    if k == 8 and sub and T.size(sub) and n % T.size(sub) == 0 and not ms:   # fixed array T[N]
        es = T.size(sub)
        return {'fixed': _values(T, sub, b, o, es, n // es)}
    v, ok = _scalar(T, ti, b, o, n)
    if ok:
        return v
    return {'raw': bytes(b[o:o + n]).hex()}


def _value_bytes(T, ti, v, n):
    if 'rec' in v:
        out = bytearray()
        ms = {m['name']: m for m in T.members(ti)}
        for e in v['rec']:
            if 'm' in e:
                m = ms[e['m']]
                if len(out) != m['offset']:
                    raise HavokError('member %s lands at %d, reflection says %d' % (e['m'], len(out), m['offset']))
                out += _value_bytes(T, m['type'], e['v'], T.size(m['type']))
            else:
                out += _gap_bytes(e)
        if len(out) != n:
            raise HavokError('%s: %d bytes written, type size %d' % (T.label(ti), len(out), n))
        return bytes(out)
    if 'fixed' in v:
        sub = T.get(ti, 'subtype')
        return _values_bytes(T, sub, v['fixed'], T.size(sub))
    if 'raw' in v:
        return bytes.fromhex(v['raw'])
    return _scalar_bytes(T, ti, v, n)


def _items(body, ntypes, ndata):
    if len(body) % 12:
        raise HavokError('ITEM is not a list of 12-byte entries')
    out = []
    for i in range(len(body) // 12):
        a, off, cnt = struct.unpack_from('<3I', body, 12 * i)
        ti, fl = a & 0xFFFFFF, a >> 24
        if ti >= ntypes or off > ndata:
            raise HavokError('ITEM %d out of range' % i)
        out.append({'type': ti, 'flags': fl, 'offset': off, 'count': cnt})
    return out


def _patches(body, ntypes, ndata, nitems, data):
    out, p = [], 0
    while p < len(body):
        if p + 8 > len(body):
            raise HavokError('PTCH group header cut off')
        ti, n = struct.unpack_from('<2I', body, p)
        p += 8
        if ti >= ntypes or p + 4 * n > len(body):
            raise HavokError('PTCH group out of range')
        offs = list(struct.unpack_from('<%dI' % n, body, p))
        p += 4 * n
        for o in offs:
            if o + 8 > ndata or struct.unpack_from('<Q', data, o)[0] >= nitems:
                raise HavokError('PTCH offset %d does not hold an item index' % o)
        out.append({'type': ti, 'offsets': offs})
    return out


# ---------------------------------------------------------------- top level
def parse(blob):
    blob = bytes(blob)
    secs = _sections(blob, 0, len(blob))
    if [s['tag'] for s in secs] != ['TAG0']:
        raise HavokError('not a single TAG0 container')
    need = {t: _find(secs, t) for t in ('SDKV', 'DATA', 'TST1', 'TNA1', 'FST1', 'TBDY', 'ITEM', 'PTCH')}
    if any(v is None or 'body' not in v for v in need.values()):
        raise HavokError('missing section: %s' % [k for k, v in need.items() if v is None])
    (tst, tst_tail), (fst, fst_tail) = _strings(need['TST1']['body']), _strings(need['FST1']['body'])
    types, tna_tail = _names(need['TNA1']['body'], tst)
    order, tbdy_tail = _bodies(need['TBDY']['body'], types, fst)
    T = Types(types)
    for t in types[1:]:
        sz = T.size(t['i'])
        for m in t.get('members', []):
            ms = T.size(m['type'])
            if sz is None or ms is None or m['offset'] + ms > sz:
                raise HavokError('%s.%s outside the type' % (t['name'], m['name']))
    data = need['DATA']['body']
    items = _items(need['ITEM']['body'], len(types), len(data))
    patches = _patches(need['PTCH']['body'], len(types), len(data), len(items), data)
    T = Types(types, ptch=[o for g in patches for o in g['offsets']])
    # DATA, item by item in offset order; gaps kept exactly
    objs, cur = [], 0
    for idx, it in sorted(enumerate(items), key=lambda x: (x[1]['offset'], x[0])):
        if idx == 0 or it['count'] == 0:
            continue
        es = T.size(it['type'])
        if es is None:
            raise HavokError('item %d type %s has no size' % (idx, T.label(it['type'])))
        end = it['offset'] + es * it['count']
        if it['offset'] < cur or end > len(data):
            raise HavokError('item %d overlaps or leaves DATA' % idx)
        if it['offset'] > cur:
            objs.append({'gap': _gap(data[cur:it['offset']])})
        objs.append({'item': idx, 'type': T.label(it['type']),
                     'values': _values(T, it['type'], data, it['offset'], es, it['count'])})
        cur = end
    if cur < len(data):
        objs.append({'gap': _gap(data[cur:])})
    d = {'format': FORMAT, 'sdk_version': need['SDKV']['body'].decode('ascii'),
         'layout': _strip(secs), 'type_names': tst, 'field_names': fst,
         'types': [None] + [{k: v for k, v in t.items() if k != 'i'} for t in types[1:]], 'tbdy_order': order,
         'items': items, 'patches': patches, 'objects': objs,
         'align_tails': {'TST1': tst_tail.hex(), 'FST1': fst_tail.hex(), 'TNA1': tna_tail.hex(), 'TBDY': tbdy_tail.hex()}}
    out = build(d)
    if out != blob:
        i = next((i for i, (x, y) in enumerate(zip(out, blob)) if x != y), min(len(out), len(blob)))
        raise HavokError('re-encode differs at 0x%x (%d vs %d bytes)' % (i, len(out), len(blob)))
    return d


_DERIVED = ('SDKV', 'DATA', 'TST1', 'TNA1', 'FST1', 'TBDY', 'ITEM', 'PTCH')


def _strip(secs):
    """section layout with the derived sections' bodies removed (rebuilt from the decoded fields)"""
    out = []
    for s in secs:
        e = {'tag': s['tag'], 'flags': s['flags']}
        if 'sections' in s:
            e['sections'] = _strip(s['sections'])
        elif s['tag'] not in _DERIVED:
            if any(s['body']):
                e['raw'] = s['body'].hex()
            else:
                e['zero_pad'] = len(s['body'])
        out.append(e)
    return out


def build(d):
    if d.get('format') != FORMAT:
        raise HavokError('not a %s dict' % FORMAT)
    types = [None] + [dict(t, i=i + 1) for i, t in enumerate(d['types'][1:])]
    T = Types(types)
    tst, fst = d['type_names'], d['field_names']
    tsti = {s: i for i, s in enumerate(tst)}
    data = bytearray()
    for o in d['objects']:
        if 'gap' in o:
            data += _gap_bytes(o['gap'])
            continue
        it = d['items'][o['item']]
        if len(data) != it['offset']:
            raise HavokError('item %d lands at %d, ITEM says %d' % (o['item'], len(data), it['offset']))
        es = T.size(it['type'])
        data += _values_bytes(T, it['type'], o['values'], es)
    items = b''.join(struct.pack('<3I', (it['flags'] << 24) | it['type'], it['offset'], it['count']) for it in d['items'])
    ptch = b''.join(struct.pack('<2I', g['type'], len(g['offsets'])) + struct.pack('<%dI' % len(g['offsets']), *g['offsets'])
                    for g in d['patches'])
    tl = {k: bytes.fromhex(v) for k, v in d['align_tails'].items()}
    if any(len(v) > 3 for v in tl.values()):
        raise HavokError('alignment tail longer than 3 bytes')
    bodies = {'SDKV': d['sdk_version'].encode('ascii'), 'DATA': bytes(data),
              'TST1': b''.join(s.encode('latin1') + b'\0' for s in tst) + tl['TST1'],
              'FST1': b''.join(s.encode('latin1') + b'\0' for s in fst) + tl['FST1'],
              'TNA1': _names_bytes(types, tsti) + tl['TNA1'], 'TBDY': _bodies_bytes(types, d['tbdy_order']) + tl['TBDY'],
              'ITEM': items, 'PTCH': ptch}

    def fill(secs):
        out = []
        for s in secs:
            e = {'tag': s['tag'], 'flags': s['flags']}
            if 'sections' in s:
                e['sections'] = fill(s['sections'])
            elif s['tag'] in bodies:
                e['body'] = bodies[s['tag']]
            elif 'zero_pad' in s:
                zp = s['zero_pad']
                if type(zp) is not int or zp < 0:
                    raise HavokError('section %s: bad zero_pad %r' % (s['tag'], zp))
                e['body'] = bytes(zp)
            elif 'raw' in s:
                e['body'] = bytes.fromhex(s['raw'])
            else:
                raise HavokError('section %s has no body, raw or zero_pad' % s['tag'])
            out.append(e)
        return out
    return _sections_bytes(fill(d['layout']))


# ---------------------------------------------------------------- tagfiles WITHOUT their own reflection (SDKV + DATA)
# BO7 collisiontile tagfiles carry no TYPE/INDX. They are decoded with a reflection "donor": the TYPE section of a
# stock tagfile of the SAME SDK build, plus two rules LEARNED from that donor's own ITEM table (never assumed):
#   rel_targets : relative-reference type -> the item type its target always has (and that the count is its `size`)
#   shape_class : (hknpShape.type, dispatchType) bytes -> the concrete class (from every donor shape object)
# Relative references are resolved as field address + offset (held on 2,092/2,092 donor references). Anything the
# walk does not reach stays raw; any conflict (overlap, target outside DATA, unknown rule) refuses.
EXT_FORMAT = 'blackwing_havok_tag0_external/1'
REFL_FORMAT = 'blackwing_havok_reflection/1'
_REL = ('hkRelArray', 'hkRelArrayView', 'hkRelPtr', 'hkFreeListRelArrayStorage')


def _rel_ref(T, ti, data, o):
    """(offset, count) of a relative reference stored at o, or None when the type is not relative"""
    t = T.t[ti]
    if not t or t['name'] not in _REL:
        return None
    ms = {m['name']: m for m in T.members(ti)}
    if 'offset' not in ms:
        return None
    w = T.size(ms['offset']['type'])
    off = struct.unpack_from('<q' if w == 8 else '<i', data, o + ms['offset']['offset'])[0]
    n = struct.unpack_from('<i', data, o + ms['size']['offset'])[0] if 'size' in ms else 1
    return off, n


def _has_refs(T, ti, depth=0):
    """can a value of type ti contain a relative reference? (memoised; types without one need no scan)"""
    c = T.__dict__.setdefault('_hr', {})
    if ti not in c:
        t = T.t[ti]
        if depth > 12:
            c[ti] = True                                # be conservative: scan
        elif t and t['name'] in _REL:
            c[ti] = True
        else:
            c[ti] = any(_has_refs(T, m['type'], depth + 1) for m in T.members(ti))
    return c[ti]


def _walk_refs(T, ti, data, o, depth, out):
    """every relative reference inside one value of type ti at o: [(field type, field address, offset, count)]"""
    if depth > 12:
        return
    r = _rel_ref(T, ti, data, o)
    if r is not None:
        out.append((ti, o) + r)
        return
    for m in T.members(ti):
        _walk_refs(T, m['type'], data, o + m['offset'], depth + 1, out)


def reflection_from(d, provenance):
    """learn a reflection donor from a parsed (self-describing) tagfile dict"""
    types = [None] + [dict(t, i=i + 1) for i, t in enumerate(d['types'][1:])]
    T = Types(types)
    data = build(d)
    secs = _sections(data, 0, len(data))
    data = _find(secs, 'DATA')['body']
    starts = {it['offset']: it for i, it in enumerate(d['items']) if i and it['count']}
    rel, shapes = {}, {}
    for i, it in enumerate(d['items']):
        if not i or not it['count']:
            continue
        es = T.size(it['type'])
        chain = [types[j]['name'] for j in T.chain(it['type'])]
        for k in range(it['count']):
            o = it['offset'] + es * k
            refs = []
            _walk_refs(T, it['type'], data, o, 0, refs)
            for fti, fo, off, n in refs:
                if not off or n <= 0:
                    continue
                tgt = starts.get(fo + off)
                if tgt is None or tgt['count'] != n:
                    raise HavokError('donor reference at %d does not land on an item of %d elements' % (fo, n))
                rel.setdefault(str(fti), set()).add((tgt['type'], tgt['offset']))
            if 'hknpShape' in chain:
                key = '%d,%d' % (data[o + 0x18], data[o + 0x19])
                prev = shapes.setdefault(key, it['type'])
                if prev != it['type']:
                    raise HavokError('donor shape enum %s names two classes' % key)
    rules = {}
    for fti, tg in rel.items():
        kinds = {t for t, _ in tg}
        if len(kinds) == 1:
            rules[fti] = kinds.pop()
            continue
        # polymorphic: allowed only if every target is an hknpShape whose own enum bytes name exactly its class
        for t, o in tg:
            if 'hknpShape' not in [types[j]['name'] for j in T.chain(t)] or                     shapes.get('%d,%d' % (data[o + 0x18], data[o + 0x19])) != t:
                raise HavokError('donor reference type %s points to several item types' % T.label(int(fti)))
        rules[fti] = 'shape_enum'
    return {'format': REFL_FORMAT, 'sdk_version': d['sdk_version'], 'provenance': provenance,
            'type_names': d['type_names'], 'field_names': d['field_names'], 'types': d['types'],
            'rel_targets': rules, 'shape_class': shapes}


def parse_external(blob, refl):
    blob = bytes(blob)
    if refl.get('format') != REFL_FORMAT:
        raise HavokError('not a reflection donor')
    secs = _sections(blob, 0, len(blob))
    if [s['tag'] for s in secs] != ['TAG0'] or [s['tag'] for s in secs[0]['sections']] != ['SDKV', 'DATA']:
        raise HavokError('not an SDKV + DATA tagfile')
    sdk = secs[0]['sections'][0]['body'].decode('ascii')
    if sdk != refl['sdk_version']:
        raise HavokError('SDK %s, donor is %s' % (sdk, refl['sdk_version']))
    data = secs[0]['sections'][1]['body']
    types = [None] + [dict(t, i=i + 1) for i, t in enumerate(refl['types'][1:])]
    T = Types(types)
    if len(data) < 0x20:
        raise HavokError('DATA too short for a shape')
    root = refl['shape_class'].get('%d,%d' % (data[0x18], data[0x19]))
    if root is None:
        raise HavokError('root shape enum %d,%d not seen in the donor' % (data[0x18], data[0x19]))
    regions, todo = {}, [(0, root, 1)]
    while todo:
        o, ti, n = todo.pop()
        es = T.size(ti)
        if es is None or o < 0 or o + es * n > len(data):
            raise HavokError('region %s x%d at %d leaves DATA' % (T.label(ti), n, o))
        if o in regions:
            if regions[o] != (ti, n):
                raise HavokError('two different regions start at %d' % o)
            continue
        regions[o] = (ti, n)
        for k in (range(n) if _has_refs(T, ti) else ()):
            refs = []
            _walk_refs(T, ti, data, o + es * k, 0, refs)
            for fti, fo, off, cnt in refs:
                if not off or cnt <= 0:
                    continue
                tgt = refl['rel_targets'].get(str(fti))
                if tgt is None:
                    raise HavokError('reference type %s never seen in the donor' % T.label(fti))
                if tgt == 'shape_enum':
                    q = fo + off
                    if not 0 <= q <= len(data) - 0x20:
                        raise HavokError('shape reference leaves DATA')
                    tgt = refl['shape_class'].get('%d,%d' % (data[q + 0x18], data[q + 0x19]))
                    if tgt is None:
                        raise HavokError('shape enum at %d not seen in the donor' % q)
                todo.append((fo + off, tgt, cnt))
    objs, cur = [], 0
    for o in sorted(regions):
        ti, n = regions[o]
        if o < cur:
            raise HavokError('regions overlap at %d' % o)
        if o > cur:
            objs.append({'gap': _gap(data[cur:o])})
        es = T.size(ti)
        objs.append({'at': o, 'type_index': ti, 'type': T.label(ti),
                     'values': _values(T, ti, data, o, es, n)})
        cur = o + es * n
    if cur < len(data):
        objs.append({'gap': _gap(data[cur:])})
    d = {'format': EXT_FORMAT, 'sdk_version': sdk, 'reflection': refl['provenance'], 'objects': objs}
    if build_external(d, refl) != blob:
        raise HavokError('external re-encode differs')
    return d


def build_external(d, refl):
    if d.get('format') != EXT_FORMAT:
        raise HavokError('not a %s dict' % EXT_FORMAT)
    if d['reflection'] != refl['provenance'] or d['sdk_version'] != refl['sdk_version']:
        raise HavokError('dict was decoded with a different reflection donor')
    types = [None] + [dict(t, i=i + 1) for i, t in enumerate(refl['types'][1:])]
    T = Types(types)
    data = bytearray()
    for o in d['objects']:
        if 'gap' in o:
            data += _gap_bytes(o['gap'])
            continue
        if len(data) != o['at']:
            raise HavokError('region %s lands at %d, dict says %d' % (o['type'], len(data), o['at']))
        es = T.size(o['type_index'])
        data += _values_bytes(T, o['type_index'], o['values'], es)
    return _sections_bytes([{'tag': 'TAG0', 'flags': 0, 'sections': [
        {'tag': 'SDKV', 'flags': 1, 'body': d['sdk_version'].encode('ascii')},
        {'tag': 'DATA', 'flags': 1, 'body': bytes(data)}]}])
