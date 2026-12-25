r"""bo7_table_codec.py - generic BO7 asset codec driven by the game's loader tables (offline, read-only on game files).

Owner: Claude (Lead Native BO7 Compiler Engineer), 2026-12-14. Integrated into canonical tools/ by Muse, 2026-12-15:
merge of staged/native_mapents_codec_1214 (55bd621a..., fx_map integer layout + aipaths zero pads + rec44 + bitset)
and staged/map_fx_objects_typed_1214 MAPFXOBJ-TYPED-1214 block (map_fx_objects heads rev1+rev2); merged sha256
da8098b8... . Neither staged copy was a superset of the other. fx_map integer diff peer-reviewed 2026-12-14
(staged/claude_peer_review_1214/REVIEW_fx_map_typed_integer_20261214.md) and gate-rerun by Muse 2026-12-15.

decode(asset_type, data) -> dict      encode(dict) -> bytes

Evidence base: the loader tables GrayWolf ships for BO7 (tables.generated.txt is generated from the loaders' machine
code; read as text only, nothing of GrayWolf is executed). The same tables drive tools/bo7_map_inspect.py's Walker,
whose expression compiler (_expr) is reused here, so both readers share one interpretation of the tables.

What it names, and why that is not a guess:
  * pointer fields   = the u64 the loader tests with `IF|u64@X != 0` + `IF|(u64@X >> 63) != 0` (kept as the exact value)
  * count fields     = every local field a READ/ARRAY length expression reads (u8/u16/u32/i16...)
  * selector fields  = every local field an IF condition reads
  * inline structs   = `AT|off|table` (decoded recursively), arrays = `ARRAY|n|size|table` (one node per element)
  * shared keys      = the 8-byte prefix the loader reads when bit 63 of a pointer is set
  * Havok 2024 tagfiles inside READ blocks: only the section container (u32 big-endian flags/size + 4-char tag) is
    decoded, and only when it nests exactly and re-encodes to the same bytes; payloads stay raw.
  * invariant-typed layouts (_TYPED): a raw run whose structural invariant held on every stock instance and holds
    here (e.g. an orthonormal 3x3); per element, else raw. Names give type/offset/property, never a role.
Everything else stays as raw hex under a key named `raw`: preserved exactly, never interpreted.

encode() does not trust the dict's layout: it replays the loader tables over the bytes it writes, consumes the
dict's out-of-line items in exactly the order the loader reads them, and raises CodecError on any mismatch
(wrong item kind, wrong array table, items left over, unsupported table op). When an array or READ block changed
length, the count field is re-derived only if the length expression reads exactly one local field and is linear
through zero (n = k * field); otherwise it refuses. The result is re-walked by the decoder before it is returned."""
import os
import re
import struct
import sys

TOOLS = os.environ.get('BW_TOOLS', r'C:\BO7 Kronos\blackwing_bo7_prototype\tools')
if TOOLS not in sys.path:
    sys.path.append(TOOLS)
import bo7_map_inspect as M  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo7_havok_tag0 as HK  # noqa: E402

FORMAT = 'blackwing_bo7_table_codec/1'
_FMT = {'u8': 'B', 'i8': 'b', 'u16': 'H', 'i16': 'h', 'u32': 'I', 'i32': 'i', 'u64': 'Q', 'i64': 'q'}
_LOCAL = re.compile(r'(?<![%\w])([ui](?:8|16|32|64))@((?:0x)?[0-9a-f]+)\b')
_ANYREF = re.compile(r'\b[ui](?:8|16|32|64)@(%*)-?(?:0x)?[0-9a-f]+')
_PTRIF = re.compile(r'^u64@((?:0x)?[0-9a-f]+) != 0$')
P63 = 0x9000000000000000


class CodecError(ValueError):
    pass


# ---------------------------------------------------------------- tables
_PROFILE = None
_PROGS = {}


def _tables():
    global _PROFILE
    if _PROFILE is None:
        _PROFILE = M.load_profile()
    return _PROFILE[0]


def type_table(asset_type):
    """loader table name of an asset type (the type name itself is a table in the profile)"""
    if asset_type not in _tables():
        raise CodecError('no loader table for asset type %r' % asset_type)
    return asset_type


class Prog:
    """one loader table, parsed into a nested op list plus its named-field map"""

    def __init__(self, name):
        lines = _tables().get(name)
        if lines is None:
            raise CodecError('no loader table %s' % name)
        self.name, self.size = name, None
        self.ptrs, self.counts, self.sels, self.ats = {}, {}, {}, {}
        stack, cur = [], []
        root = cur
        i = 0
        while i < len(lines):
            op, _, a = lines[i].partition('|')
            if op == 'SELF':
                self.size = int(a, 0)
            elif op == 'IF':
                m = _PTRIF.match(a)
                if m and i + 1 < len(lines) and lines[i + 1] == 'IF|(u64@%s >> 63) != 0' % m.group(1):
                    node = ['ptrif', _code('u64@' + m.group(1)), [], [], int(m.group(1), 0)]
                    self.ptrs[int(m.group(1), 0)] = 'u64'
                else:
                    node = ['if', _code(a), [], [], a]
                    self._fields(a, self.sels)
                cur.append(node)
                stack.append((cur, node))
                cur = node[2]
            elif op == 'ELSE':
                cur = stack[-1][1][3]
            elif op == 'ENDIF':
                cur = stack.pop()[0]
            elif op == 'READ':
                parent = stack[-1][1] if stack else None
                key = bool(a == '8' and parent and parent[0] == 'if' and re.match(r'^\(u64@(?:0x)?[0-9a-f]+ >> 63\) != 0$', parent[4]))
                cur.append(['key'] if key else ['read', _code(a), a])
                if not key:
                    self._fields(a, self.counts)
            elif op in ('STR+', 'STR', 'READSTR'):
                cur.append(['text'])
            elif op == 'MARK':
                cur.append(['mark', a])
            elif op == 'ARRAY':
                n, z, t = a.rsplit('|', 2)
                cur.append(['array', _code(n), int(z, 0), t, n])
                self._fields(n, self.counts)
            elif op == 'AT':
                o, t = a.split('|')
                cur.append(['at', int(o, 0), t])
                if int(o, 0) not in self.ats or self.ats[int(o, 0)][1]:
                    self.ats[int(o, 0)] = (t, bool(stack))   # inside an IF = conditional: decoded as a view
            else:
                cur.append(['unsupported', lines[i]])
            i += 1
        if stack:
            raise CodecError('table %s: unbalanced IF' % name)
        self.ops = root

    @staticmethod
    def _fields(expr, into):
        for w, o in _LOCAL.findall(expr):
            into.setdefault(int(o, 0), w)


def prog(name):
    p = _PROGS.get(name)
    if p is None:
        p = _PROGS[name] = Prog(name)
    return p


_CODES = {}


def _code(e):
    c = _CODES.get(e)
    if c is None:
        c = _CODES[e] = (compile(M._expr(e), '<table %s>' % e, 'eval'), e)
    return c


class _Mark:
    def __init__(self):
        self.mark = {}


class _Env:
    """expression environment over a growing buffer"""

    def __init__(self, buf):
        self.buf = buf
        self.W = _Mark()
        self.g = {'W': self.W, 'ZoneError': M.ZoneError}
        for k, f in _FMT.items():
            s = struct.Struct('<' + f)
            self.g['R_' + k] = (lambda s: lambda o: s.unpack_from(self.buf, o)[0])(s)

    def ev(self, code, P, ix):
        try:
            return eval(code[0], self.g, {'P': P, 'ix': ix})
        except struct.error as e:
            raise CodecError('expression %s reads outside the data: %s' % (code[1], e))


# ---------------------------------------------------------------- self bytes <-> named fields
# ---------------------------------------------------------------- invariant-typed layouts
# A raw run is typed only where a structural invariant held on EVERY instance in the stock zones (ruby, hornet, scarab)
# and holds again on this instance; otherwise it stays raw (fail closed per element). Names state type + offset +
# the proven property, not a role: what the game uses the values for is not claimed. Bytes without an invariant keep
# an `unk_` key (still counted as unknown). Encode re-checks the invariant and refuses authored values that break it.
_DOT_TOL = 1e-4


def _finite(v):
    return all(x == x and abs(x) != float('inf') for x in v)


def _orthonormal3(m):
    r = (m[0:3], m[3:6], m[6:9])
    if any(abs(sum(a * b for a, b in zip(r[i], r[j])) - (i == j)) > _DOT_TOL for i in range(3) for j in range(3)):
        return False
    det = (r[0][0] * (r[1][1] * r[2][2] - r[1][2] * r[2][1]) - r[0][1] * (r[1][0] * r[2][2] - r[1][2] * r[2][0])
           + r[0][2] * (r[1][0] * r[2][1] - r[1][1] * r[2][0]))
    return abs(abs(det) - 1) <= _DOT_TOL


def _int_fmt(fmt):
    """True for an all-integer struct format (no f/d): such layouts keep exact ints, never floats."""
    return all(c in 'BbHhIiQq' for c in fmt.lstrip('<>=@!') if c.isalpha())


def _zero(v):
    return not any(v)


def _mult8(v):
    return all(x % 8 == 0 for x in v)


def _finite_bits(v):
    for x in v:
        f = struct.unpack('<f', struct.pack('<I', x))[0]
        if f != f or abs(f) == float('inf'):
            return False
    return True


def _bounded180_bits(v):
    for x in v:
        f = struct.unpack('<f', struct.pack('<I', x))[0]
        if f != f or abs(f) > 180.0:
            return False
    return True


# key: (table, offset, length) -> (layout id, struct format, [(name, count, check)], unknown tail name, evidence)
_TYPED = {
    ('f386a980_e8', 0x0, 64): (
        'f386a980_e8@0x0/1', '<15f',
        [('vec3_0x00', 3, _finite), ('orthonormal_3x3_0x0c', 9, lambda v: _finite(v) and _orthonormal3(v)),
         ('positive_vec3_0x30', 3, lambda v: _finite(v) and all(x > 0 for x in v))],
        'unk_0x3c',
        'stock map_ents ruby+hornet+scarab: 1,881/1,881 elements: 0x0c..0x2f orthonormal rows |dot-I|<=1e-4, |det|=1 '
        '(1,869 det -1, 12 det +1); 0x30..0x3b all > 0; all 15 f32 finite. 0x3c u32 has no invariant (0xff00, 0x10300, ...).'),
    # aipaths zero pads: an 80-byte block at +96 of two element tables, zero in every stock instance of ruby+hornet+scarab
    # (f387ded0_e2: 31,097/31,097; f387ded0_e1: 4,568/4,568). Role not claimed; a nonzero word is refused on encode, stays raw on decode.
    ('f387ded0_e2', 0x60, 80): (
        'f387ded0_e2@0x60/1', '<20I', [('zero_0x60', 20, _zero)], 'unk_tail',
        'stock aipaths ruby+hornet+scarab: 31,097/31,097 instances, all 20 u32 words zero.'),
    ('f387ded0_e1', 0x60, 80): (
        'f387ded0_e1@0x60/1', '<20I', [('zero_0x60', 20, _zero)], 'unk_tail',
        'stock aipaths ruby+hornet+scarab: 4,568/4,568 instances, all 20 u32 words zero.'),
    # integer layout (fx_map root block, 280 B = 70 u32). Proven on the one instance in each of zm_sat_ruby, zm_sat_hornet,
    # zm_sat_scarab (3/3): u32 words 1..3 and 6..68 are zero. Words 0, 4, 5 and 69 differ per zone and are NOT given a
    # role. Weak evidence by design (n=3, one per zone): a zone that breaks it is refused on encode, never coerced.
    ('fx_map', 0x3fe0, 280): (
        'fx_map@0x3fe0/1', '<I3I2I63II',
        [('val_0x00', 1, lambda v: True), ('zero_0x04', 3, _zero), ('val_0x10', 2, lambda v: True),
         ('zero_0x18', 63, _zero), ('val_0x114', 1, lambda v: True)],
        'unk_tail',
        'stock fx_map ruby+hornet+scarab: 3/3 instances: u32 words 1..3 and 6..68 == 0; words 0, 4, 5, 69 vary '
        '(ruby 2130175967/329/19/nonzero, hornet 4248073476/0/59/0, scarab 3038386350/0/64/0).'),
    # MAPFXOBJ-TYPED-1214 (claude_2, STAGED proposal for the compiler lead): map_fx_objects element heads. Words 0..2
    # finite f32; words 3..5 finite f32 bounded |x| <= 360 (observed -180..360); for _e1 words 6..7 are zero. The
    # bound is the non-trivial part: random or packed bytes read as f32 break it. No role is claimed.
    ('f38425e0_e1', 0x0, 32): (
        'f38425e0_e1@0x0/1', '<8f',
        [('vec3_0x00', 3, _finite), ('bounded360_vec3_0x0c', 3, lambda v: _finite(v) and all(abs(x) <= 360 for x in v)),
         ('zero_0x18', 2, _zero)],
        'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 5,504/5,504 elements (1,375/2,050/2,079): words 0..2 finite; '
        'words 3..5 finite, ranges -90..360 / -180..357 / -180..180; words 6..7 == 0 (1 distinct value).'),
    ('f38425e0_e3', 0x0, 32): (
        'f38425e0_e3@0x0/1', '<6f',
        [('vec3_0x00', 3, _finite), ('bounded360_vec3_0x0c', 3, lambda v: _finite(v) and all(abs(x) <= 360 for x in v))],
        'unk_0x18',
        'stock map_fx_objects ruby+hornet+scarab: 458/458 elements (49/105/304): words 0..2 finite; words 3..5 finite, '
        'ranges -90..90 / -180..353 / -104..43.5. Words 6..7 have no invariant (47 distinct, not all finite): unk.'),
    ('f38425e0_e4', 0x0, 32): (
        'f38425e0_e4@0x0/1', '<6f',
        [('vec3_0x00', 3, _finite), ('bounded360_vec3_0x0c', 3, lambda v: _finite(v) and all(abs(x) <= 360 for x in v))],
        'unk_0x18',
        'stock map_fx_objects ruby+hornet+scarab: 989/989 elements (11/392/586): words 0..2 finite; words 3..5 finite, '
        'ranges -90..90 / -180..360 / -180..175. Words 6..7 have no invariant (70 distinct): unk.'),
    ('f38425e0_e7', 0x0, 32): (
        'f38425e0_e7@0x0/1', '<6f',
        [('vec3_0x00', 3, _finite), ('bounded360_vec3_0x0c', 3, lambda v: _finite(v) and all(abs(x) <= 360 for x in v))],
        'unk_0x18',
        'stock map_fx_objects hornet+scarab (ruby has no _e7): 484/484 elements (0/47/437): words 0..2 finite; '
        'words 3..5 finite, ranges -80.4..90 / -170..179 / -180..154. Words 6..7 have no invariant (20 distinct): unk.'),
    # rev 2: two more _e1 fields with an invariant on all 5,504 stock elements (ruby 1,375 / hornet 2,050 / scarab 2,079)
    ('f38425e0_e1', 0x38, 16): (
        'f38425e0_e1@0x38/1', '<4I',
        [('zero_0x38', 1, _zero), ('u32_byte1_zero_0x3c', 1, lambda v: (v[0] >> 8) & 0xff == 0),
         ('u32_0_or_1_0x40', 1, lambda v: v[0] in (0, 1)), ('zero_0x44', 1, _zero)],
        'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 5,504/5,504 _e1 elements: u32 0x38 == 0 and 0x44 == 0 (1 distinct each); '
        '0x40 in {0, 1} (3,063 / 2,441); byte 1 of 0x3c == 0 (11 distinct values, bytes 0/2/3 vary).'),
    ('f38425e0_e1', 0x28, 8): (
        'f38425e0_e1@0x28/1', '<fi',
        [('nonneg_f32_0x28', 1, lambda v: _finite(v) and v[0] >= 0),
         ('mult100_i32_0x2c', 1, lambda v: all(x % 100 == 0 for x in v), 'i')],
        'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 5,504/5,504 _e1 elements: f32 at 0x28 finite and >= 0 (0..300000, 53 '
        'distinct); i32 at 0x2c always a multiple of 100 (exact int, mixed layout).'),
    # col_map root inline run @220 (8480 B = 2120 u32), Muse 2026-12-15. The loader tables name no field inside
    # 220..8700; layout is structural only, no role claimed: words 0..2111 are always multiples of 8 (8 zones,
    # 111/111 nonzero words; 104/111 are single contiguous bit runs, popcount <= 13); word 2112/2113 vary per zone
    # (2113 equals fx_map root word0 on ruby/hornet/scarab); words 2114..2119 read as f32 are the identical tuple
    # (12, 10000, 30, 30, 60, -60) in every zone probed, typed here only as finite bit patterns. Second half
    # (words 1056..2111) is all zero in 7 zones and an exact copy of the first half in scarab.
    ('col_map', 220, 8480): (
        'col_map@0xdc/1', '<2120I',
        [('mult8_0xdc', 2112, _mult8), ('val_0x21dc', 1, lambda v: True),
         ('val_0x21e0', 1, lambda v: True), ('finite_f32_bits_0x21e4', 6, _finite_bits)],
        'unk_tail',
        'stock col_map 7 zm_sat zones: 111/111 nonzero cell words %8==0 (distinct values incl. 4096, 98304, '
        '0x81800, 0x3ffc00); footer floats bit-identical (12, 10000, 30, 30, 60, -60) in 8/8 assets probed.'),
    # f3866b30 SELF head: u32@0 is the array count, u64@8 the pointer; the u32 between them is unnamed by the tables.
    ('f3866b30', 4, 4): (
        'f3866b30@0x4/1', '<I', [('zero_0x04', 1, _zero)], 'unk_tail',
        'stock col_map: 2,048/2,048 probed f3866b30 elements have word +4 == 0.'),
    ('f389d640_e1', 4, 4): (
        'f389d640_e1@0x4/1', '<I', [('zero_0x04', 1, _zero)], 'unk_tail',
        'stock col_map 7 zm_sat zones: 59/59 f389d640_e1 elements have word +4 == 0 (u32@0 is the plane count).'),
    # f389d640 SELF head 62 B before the u16 count @62: 15 f32 (all finite in every probed element; the
    # sentinel-looking heads are finite too) + 2 bytes that stay unk (always 0 in stock, not given a role).
    ('f389d640', 0, 62): (
        'f389d640@0x0/1', '<15f', [('f32x15_0x00', 15, _finite)], 'unk_0x3c',
        'stock col_map 7 zm_sat zones: 69/69 element heads: first 60 B finite f32; bytes 60..61 always 0 (kept unk).'),
    # f389d640 @64..80 (between count@62 and AT@80): word2 reads as a finite f32 in every probed element.
    ('f389d640', 64, 16): (
        'f389d640@0x40/1', '<4I',
        [('val_0x40', 1, lambda v: True), ('val_0x44', 1, lambda v: True),
         ('finite_f32_bits_0x48', 1, _finite_bits), ('val_0x4c', 1, lambda v: True)],
        'unk_tail',
        'stock col_map 7 zm_sat zones: 69/69 elements: word +8 as f32 bits is finite; other words vary (no role claimed).'),
    ('f389d640', 104, 8): (
        'f389d640@0x68/1', '<2I',
        [('finite_f32_bits_0x68', 1, _finite_bits), ('zero_0x6c', 1, _zero)], 'unk_tail',
        'stock col_map 7 zm_sat zones: 69/69 elements: word +0 finite f32 (8 distinct values), word +4 == 0.'),
    # map_ents f388e430_e1 placement span @8 (80 B = 20 words), Muse 2026-12-15. Words 0..2 read as f32 are
    # finite coordinates and words 3..5 finite angles bounded by 180 in every probed element; word 14 and
    # word 16 (table +0x38/+0x40) are always zero. Words 6..13, 15, 17..19 carry no proven invariant (packed
    # ints/hashes; some read as NaN/huge f32) and stay unclaimed values. Integer layout: exact ints only.
    ('f388e430_e1', 8, 80): (
        'f388e430_e1@0x8/1', '<20I',
        [('vec3finite_bits_0x08', 3, _finite_bits), ('bounded180_bits_0x14', 3, _bounded180_bits),
         ('val_0x20', 8, lambda v: True), ('zero_0x38', 1, _zero),
         ('val_0x3c', 1, lambda v: True), ('zero_0x40', 1, _zero),
         ('val_0x44', 3, lambda v: True)],
        'unk_tail',
        'stock map_ents ruby+hornet+scarab: 2,398 elements: words 0..5 finite f32 with words 3..5 in '
        '[-180, 180]; words 14 and 16 == 0 in all 1,478 ruby+scarab elements measured per-position.'),
    # f386a980_e8 tail span @80 (24 B = 6 f32) after the typed @0 matrix block and the two inline children.
    ('f386a980_e8', 80, 24): (
        'f386a980_e8@0x50/1', '<6f',
        [('vec3_0x50', 3, _finite), ('vec3_0x5c', 3, _finite)], 'unk_tail',
        'stock map_ents ruby+hornet+scarab: 1,881/1,881 elements: all 6 f32 finite. No role claimed '
        '(not a min/max box: per-axis min<=max holds in only 478/1,622 ruby+scarab elements).'),
    ('f386a980_e7', 12, 4): (
        'f386a980_e7@0x0c/1', '<I', [('zero_0x0c', 1, _zero)], 'unk_tail',
        'stock map_ents ruby+hornet+scarab: 499/499 elements have word +12 == 0.'),
    # f386a980_e6 span @16 (80 B = 20 words): finite f32 words 2..8, zero words 9..11 and 19, word 12 always
    # the bit pattern of f32 1.0; words 0..1, 13..18 carry no proven invariant (hash-like / small ints).
    ('f386a980_e6', 16, 80): (
        'f386a980_e6@0x10/1', '<20I',
        [('val_0x10', 2, lambda v: True), ('finitebits_0x18', 7, _finite_bits),
         ('zero_0x34', 3, _zero), ('const1fbits_0x40', 1, lambda v: v == [0x3F800000]),
         ('val_0x44', 2, lambda v: True), ('val_0x4c', 4, lambda v: True),
         ('zero_0x5c', 1, _zero)],
        'unk_tail',
        'stock map_ents ruby+hornet+scarab: 60/60 elements: words 2..8 finite f32 bits, words 9..11 and 19 '
        'zero, word 12 == 0x3f800000.'),
    ('f389b080_e2', 0, 16): (
        'f389b080_e2@0x0/1', '<4I',
        [('val_0x00', 2, lambda v: True), ('val_0x08', 1, lambda v: True), ('zero_0x0c', 1, _zero)],
        'unk_tail',
        'stock map_ents ruby+hornet+scarab: 114/114 elements: word +12 == 0; words 0..2 vary (61 distinct '
        'element values, no role claimed).'),
    ('f389adf0_e1', 8, 8): (
        'f389adf0_e1@0x08/1', '<Q', [('const8_0x08', 1, lambda v: v == [8])], 'unk_tail',
        'stock map_ents ruby+hornet+scarab: 99/99 elements: u64 at +8 == 8.'),
    ('f389adf0_e1', 24, 8): (
        'f389adf0_e1@0x18/1', '<Q', [('zero_0x18', 1, _zero)], 'unk_tail',
        'stock map_ents ruby+hornet+scarab: 99/99 elements: u64 at +24 == 0.'),
    # map_fx_objects tails of the already-typed head element tables (Muse 2026-12-15): zero words proven,
    # remaining words categorical small ints / flag patterns carried as unclaimed values.
    ('f38425e0_e3', 40, 16): (
        'f38425e0_e3@0x28/1', '<4I',
        [('zero_0x28', 1, _zero), ('val_0x2c', 1, lambda v: True),
         ('val_0x30', 1, lambda v: True), ('val_0x34', 1, lambda v: True)],
        'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 458/458 elements: word +40 == 0; words +44/+48/+52 '
        'categorical (4/17/18 distinct values, no role claimed).'),
    ('f38425e0_e4', 40, 8): (
        'f38425e0_e4@0x28/1', '<2I',
        [('zero_0x28', 1, _zero), ('val_0x2c', 1, lambda v: True)], 'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 989/989 elements: word +40 == 0; word +44 categorical '
        '(9 distinct values).'),
    ('f38425e0_e7', 48, 16): (
        'f38425e0_e7@0x30/1', '<4I',
        [('val_0x30', 1, lambda v: True), ('zero_0x34', 1, _zero),
         ('val_0x38', 1, lambda v: True), ('zero_0x3c', 1, _zero)],
        'unk_tail',
        'stock map_fx_objects hornet+scarab (ruby has no _e7): 484/484 elements: words +52/+60 == 0; '
        'word +48 takes 2 distinct values, word +56 takes 2 (no role claimed).'),
    # f3847110_e1 whole 12-byte element: words 0..1 equal in every sampled record (579 distinct hash-like
    # pairs), word 2 categorical; the equality is re-checked per element (violations stay raw / refused).
    ('f3847110_e1', 0, 12): (
        'f3847110_e1@0x0/1', '<3I',
        [('pair_eq_0x00', 2, lambda v: v[0] == v[1]), ('val_0x08', 1, lambda v: True)], 'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 1,102 elements: words 0..1 equal in sampled records '
        '(579 distinct pairs); word 2 has 52 distinct values. Pair meaning not claimed.'),
    # f38425e0_e6 tail span @40 (424 B = 106 words): word 0 and words 29..105 always zero (20 elements,
    # 3 zones); words 1..28 carry hash/float-like values with no proven invariant (unclaimed values).
    ('f38425e0_e6', 40, 424): (
        'f38425e0_e6@0x28/1', '<106I',
        [('zero_0x28', 1, _zero), ('val_0x2c', 1, lambda v: True),
         ('val_0x30', 9, lambda v: True), ('val_0x54', 9, lambda v: True),
         ('val_0x78', 9, lambda v: True), ('zero_0x9c', 72, _zero),
         ('val_0x194', 1, lambda v: True), ('zero_0x198', 3, _zero),
         ('val_0x1a4', 1, lambda v: True)],
        'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab (2026-12-18 re-measure, 20 elements): word +40 == 0 and words '
        '+156..+0x190 (29..100) == 0; word 101 and 105 vary (20/7 distinct); words 102..104 == 0; middle words unclaimed.'),
    # 2026-12-18 subq_savant: new spans measured across all stock instances before typing.
    ('f38425e0_e6', 0, 32): (
        'f38425e0_e6@0x0/1', '<8f', [('f32x8_0x00', 8, _finite)], 'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 20/20 elements: all 8 words read as finite f32. No role claimed.'),
    ('f38425e0_e5', 0, 32): (
        'f38425e0_e5@0x0/1', '<8f', [('f32x8_0x00', 8, _finite)], 'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 15/15 elements: all 8 words read as finite f32. No role claimed.'),
    ('f38425e0_e5', 0x28, 24): (
        'f38425e0_e5@0x28/1', '<6f', [('f32x6_0x28', 6, _finite)], 'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 15/15 elements: all 6 words read as finite f32. No role claimed.'),
    ('f38425e0_e8', 0, 36): (
        'f38425e0_e8@0x0/1', '<9f', [('f32x9_0x00', 9, _finite)], 'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 12/12 elements: all 9 words read as finite f32. No role claimed.'),
    ('map_fx_objects', 8, 8): (
        'map_fx_objects@0x8/1', '<2I', [('zero_0x08', 2, _zero)], 'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 3/3 zones: both words zero.'),
    ('map_fx_objects', 0x150, 8): (
        'map_fx_objects@0x150/1', '<2I', [('val_0x150', 1, lambda v: True), ('zero_0x154', 1, _zero)], 'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 3/3 zones: word +0x154 == 0; word +0x150 has no invariant.'),
    ('f38425e0', 0xe8, 8): (
        'f38425e0@0xe8/1', '<2f', [('f32x2_0xe8', 2, _finite)], 'unk_tail',
        'stock map_fx_objects ruby+hornet+scarab: 3/3 elements: both words read as finite f32 (weak n=3 evidence; '
        'a zone that breaks it stays raw).'),
}


def _typed_field(t, o, raw):
    spec = _TYPED.get((t, o, len(raw)))
    if spec is None:
        return None
    lid, fmt, parts, tail, _ = spec
    n = struct.calcsize(fmt)
    vals = struct.unpack_from(fmt, raw)
    if struct.pack(fmt, *vals) != raw[:n]:
        return None                                     # NaN payloads etc.: not bit-exact, stays raw
    f, k = {'o': o, 'typed': lid}, 0
    for part in parts:
        name, cnt, check = part[:3]
        v = list(vals[k:k + cnt])
        if not check(v):
            return None
        f[name] = v
        k += cnt
    if len(raw) > n:
        f[tail] = raw[n:].hex()
    return f


def _typed_bytes(t, f):
    spec = next((v for (tt, o, _), v in _TYPED.items() if tt == t and o == f['o'] and v[0] == f['typed']), None)
    if spec is None:
        raise CodecError('table %s field 0x%x: unknown typed layout %r' % (t, f['o'], f['typed']))
    lid, fmt, parts, tail, _ = spec
    keys = {'o', 'typed', tail} | {p[0] for p in parts}
    if set(f) - keys:
        raise CodecError('table %s field 0x%x: unexpected keys %s' % (t, f['o'], sorted(set(f) - keys)))
    vals = []
    for part in parts:
        name, cnt, check = part[:3]
        v = f.get(name)
        if len(part) > 3 and part[3] == 'i':              # exact integer part inside a mixed layout
            if not isinstance(v, list) or len(v) != cnt or not all(type(x) is int for x in v):
                raise CodecError('table %s field 0x%x: %s must be %d integers' % (t, f['o'], name, cnt))
            if not check(list(v)):
                raise CodecError('table %s field 0x%x: %s breaks its proven invariant: refused' % (t, f['o'], name))
            vals += v
            continue
        if _int_fmt(fmt):                               # integer layout: exact ints only, no float coercion
            if not isinstance(v, list) or len(v) != cnt or not all(type(x) is int for x in v):
                raise CodecError('table %s field 0x%x: %s must be %d integers' % (t, f['o'], name, cnt))
            if not check(list(v)):
                raise CodecError('table %s field 0x%x: %s breaks its proven invariant: refused' % (t, f['o'], name))
            vals += v
            continue
        if not isinstance(v, list) or len(v) != cnt or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
            raise CodecError('table %s field 0x%x: %s must be %d numbers' % (t, f['o'], name, cnt))
        v = [float(x) for x in v]
        if not check(list(struct.unpack('<%df' % cnt, struct.pack('<%df' % cnt, *v)))):
            raise CodecError('table %s field 0x%x: %s breaks its proven invariant: refused' % (t, f['o'], name))
        vals += v
    try:
        out = struct.pack(fmt, *vals) + bytes.fromhex(f.get(tail, ''))
    except (struct.error, ValueError) as e:
        raise CodecError('table %s field 0x%x: %s' % (t, f['o'], e))
    return out


_FLT_MAX = struct.unpack('<f', bytes([255, 255, 127, 127]))[0]


def _tree8_ok(split, lo2, hi):
    n = len(split)
    for i in range(n):
        if lo2[i] == 3:
            if split[i] != 0.0 or not 0 <= hi[i] < n:
                return False
        elif lo2[i] in (0, 1):
            if not _finite([split[i]]) or not i < hi[i] < n:
                return False
        else:
            return False
    return True


def _box24_ok(boxes):
    for b in boxes:
        if len(b) != 6 or not _finite(b):
            return False
        for k in range(3):
            if not (b[k] <= b[k + 3] or (b[k] == _FLT_MAX and b[k + 3] == -_FLT_MAX)):
                return False
    return True


def _tree8_decode(raw):
    if len(raw) % 8:
        return None
    pr = list(struct.iter_unpack('<fI', raw))
    f = {'typed': 'f3899d80.tree8/1', 'split_f32': [x[0] for x in pr], 'lo2_axis_or_leaf3': [x[1] & 3 for x in pr],
         'hi30_index': [x[1] >> 2 for x in pr]}
    return f if _tree8_ok(f['split_f32'], f['lo2_axis_or_leaf3'], f['hi30_index']) else None


def _tree8_encode(f):
    s, a, h = f.get('split_f32'), f.get('lo2_axis_or_leaf3'), f.get('hi30_index')
    if not all(isinstance(x, list) for x in (s, a, h)) or not len(s) == len(a) == len(h):
        raise CodecError('f3899d80 tree8: three equal-length lists required')
    if not all(type(x) is int for x in a + h) or any(x < 0 or x >= 1 << 30 for x in h):
        raise CodecError('f3899d80 tree8: lo2/hi30 must be ints in range')
    try:
        s = [struct.unpack('<f', struct.pack('<f', float(x)))[0] for x in s]
    except (struct.error, TypeError, ValueError, OverflowError) as e:
        raise CodecError('f3899d80 tree8: %s' % e)
    if not _tree8_ok(s, a, h):
        raise CodecError('f3899d80 tree8: breaks its proven invariant (axis 0/1 with i < child < n, or leaf 3 with split 0): refused')
    return b''.join(struct.pack('<fI', x, (y << 2) | z) for x, z, y in zip(s, a, h))


def _box24_decode(raw):
    if len(raw) % 24:
        return None
    boxes = [list(x) for x in struct.iter_unpack('<6f', raw)]
    return {'typed': 'f3899d80.box24/1', 'min3_max3': boxes} if _box24_ok(boxes) else None


def _box24_encode(f):
    bx = f.get('min3_max3')
    if not isinstance(bx, list) or not all(isinstance(b, list) and len(b) == 6 for b in bx):
        raise CodecError('f3899d80 box24: list of 6-number lists required')
    try:
        bx = [list(struct.unpack('<6f', struct.pack('<6f', *[float(x) for x in b]))) for b in bx]
    except (struct.error, TypeError, ValueError, OverflowError) as e:
        raise CodecError('f3899d80 box24: %s' % e)
    if not _box24_ok(bx):
        raise CodecError('f3899d80 box24: min > max on an axis that is not the +/-FLT_MAX empty sentinel: refused')
    return b''.join(struct.pack('<6f', *b) for b in bx)



def _rec44_decode(raw):
    """tacgraph f38a2a30 (u32@0x8 * 44): 44-byte records = f32 x3, u32 x2, four zero words, u32 x2"""
    if not raw or len(raw) % 44:
        return None
    recs = []
    for x, y, z, w3, w4, z0, z1, z2, z3, w9, w10 in struct.iter_unpack('<3f8I', raw):
        if z0 or z1 or z2 or z3 or not _finite((x, y, z)):
            return None
        recs.append([x, y, z, w3, w4, w9, w10])
    return {'typed': 'f38a2a30.rec44/1', 'xyz_u3_u4_u9_u10': recs}


def _rec44_encode(f):
    recs = f.get('xyz_u3_u4_u9_u10')
    if not isinstance(recs, list):
        raise CodecError('f38a2a30 rec44: list of 7-number records required')
    out = bytearray()
    for r in recs:
        if not isinstance(r, list) or len(r) != 7:
            raise CodecError('f38a2a30 rec44: every record needs 7 numbers')
        xyz, ints = r[:3], r[3:]
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in xyz):
            raise CodecError('f38a2a30 rec44: position must be 3 finite numbers: refused')
        try:
            xyz = [struct.unpack('<f', struct.pack('<f', float(v)))[0] for v in xyz]
        except (struct.error, OverflowError, ValueError) as e:
            raise CodecError('f38a2a30 rec44: %s' % e)
        if not _finite(xyz):
            raise CodecError('f38a2a30 rec44: position must be 3 finite numbers: refused')
        if not all(type(v) is int and 0 <= v <= 0xffffffff for v in ints):
            raise CodecError('f38a2a30 rec44: the four id words must be u32 integers: refused')
        out += struct.pack('<3f8I', *xyz, ints[0], ints[1], 0, 0, 0, 0, ints[2], ints[3])
    return bytes(out)


def _plane16_decode(raw):
    """f389d640_e1 planes (u32@0x0 * 16): 16-byte records = f32 normal (unit) + f32 distance."""
    if not raw or len(raw) % 16:
        return None
    recs = []
    for nx, ny, nz, d in struct.iter_unpack('<4f', raw):
        if not _finite((nx, ny, nz, d)):
            return None
        if abs((nx * nx + ny * ny + nz * nz) ** 0.5 - 1.0) > 1e-4:
            return None
        recs.append([nx, ny, nz, d])
    return {'typed': 'f389d640_e1.plane16/1', 'planes_nxyz_d': recs}


def _plane16_encode(f):
    recs = f.get('planes_nxyz_d')
    if not isinstance(recs, list):
        raise CodecError('plane16: list of [nx, ny, nz, d] records required')
    out = bytearray()
    for r in recs:
        if not isinstance(r, list) or len(r) != 4:
            raise CodecError('plane16: every record needs 4 numbers')
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in r):
            raise CodecError('plane16: record values must be numbers: refused')
        try:
            vals = [struct.unpack('<f', struct.pack('<f', float(v)))[0] for v in r]
        except (struct.error, OverflowError, ValueError) as e:
            raise CodecError('plane16: %s' % e)
        nx, ny, nz, d = vals
        if not _finite(vals) or abs((nx * nx + ny * ny + nz * nz) ** 0.5 - 1.0) > 1e-4:
            raise CodecError('plane16: normal must be unit length (tol 1e-4) and all values finite: refused')
        out += struct.pack('<4f', *vals)
    return bytes(out)


def _word4_decode(raw):
    """one loader READ of 4 bytes as a single exact u32 word (no value invariant claimed)."""
    if len(raw) != 4:
        return None
    return {'typed': 'word4/1', 'v': struct.unpack('<I', raw)[0]}


def _word4_encode(f):
    v = f.get('v')
    if type(v) is not int or not 0 <= v <= 0xFFFFFFFF:
        raise CodecError('word4: v must be one exact u32 integer: refused')
    return struct.pack('<I', v)


def _floatlist_decode(raw):
    """a READ of f32 words, all finite (bit-exact via re-pack check in _typed_read)."""
    if len(raw) % 4:
        return None
    vals = list(struct.unpack('<%df' % (len(raw) // 4), raw)) if raw else []
    if not _finite(vals):
        return None
    return {'typed': 'floatlist/1', 'v': vals}


def _floatlist_encode(f):
    vals = f.get('v')
    if not isinstance(vals, list) or any(not isinstance(x, (int, float)) or isinstance(x, bool) for x in vals):
        raise CodecError('floatlist: v must be a list of numbers: refused')
    try:
        packed = [struct.unpack('<f', struct.pack('<f', float(x)))[0] for x in vals]
    except (struct.error, OverflowError, ValueError) as e:
        raise CodecError('floatlist: %s' % e)
    if not _finite(packed):
        raise CodecError('floatlist: non-finite values refused')
    return struct.pack('<%df' % len(packed), *packed) if packed else b''


def _u16list_decode(raw):
    """a READ of exact u16 words (index/small-int streams): no value invariant beyond width."""
    if len(raw) % 2:
        return None
    return {'typed': 'u16list/1', 'v': list(struct.unpack('<%dH' % (len(raw) // 2), raw)) if raw else []}


def _u16list_encode(f):
    vals = f.get('v')
    if not isinstance(vals, list) or any(type(x) is not int or not 0 <= x <= 0xFFFF for x in vals):
        raise CodecError('u16list: v must be a list of exact u16 integers: refused')
    return struct.pack('<%dH' % len(vals), *vals) if vals else b''



_RUN1 = __import__('re').compile('1+')


def _bitset_decode(raw):
    """a bitset blob (size = (hi - lo) / 8 + 1 bytes by its READ expression): lossless as runs of set bits, bit i of byte k = bit 8k+i.
    No role is claimed for the bits; only that the bytes are a bitset of `nbytes * 8` bits."""
    if not raw:
        return None
    bits = format(int.from_bytes(raw, 'little'), '0%db' % (8 * len(raw)))[::-1]
    return {'typed': 'bitset_runs/1', 'nbytes': len(raw), 'set_runs': [[m.start(), m.end() - m.start()] for m in _RUN1.finditer(bits)]}


def _bitset_encode(f):
    n, runs = f.get('nbytes'), f.get('set_runs')
    if type(n) is not int or n < 1 or not isinstance(runs, list):
        raise CodecError('bitset: nbytes (>=1) and a set_runs list are required')
    v, end = 0, -1
    for r in runs:
        if not isinstance(r, list) or len(r) != 2 or not all(type(x) is int for x in r):
            raise CodecError('bitset: each run is [start, length] integers')
        a, ln = r
        if ln < 1 or a < 0 or a + ln > 8 * n:
            raise CodecError('bitset: run %r leaves the %d-bit range: refused' % (r, 8 * n))
        if a <= end:
            raise CodecError('bitset: runs must be sorted, non-overlapping and non-adjacent: refused')
        v |= ((1 << ln) - 1) << a
        end = a + ln
    return v.to_bytes(n, 'little')


# (table, READ expression) -> (layout id, decode(raw) -> dict|None, encode(dict) -> bytes, keys, evidence)
_TYPED_READS = {
    ('f38a23e0_e1', '((((u32@0x4 - u32@0x0) >> 3) & 0xffffffff) + 1)'): (
        'bitset_runs/1', _bitset_decode, _bitset_encode, ('nbytes', 'set_runs'),
        'stock tacgraph hornet+scarab+ruby: 157,674 blobs whose length is the READ expression of u32@0 (lo) and u32@4 (hi), i.e. one '
        'bit per index from lo to hi (rounded up to whole bytes); ~48% of bits set, dominated by 0x00/0xff bytes. Lossless run '
        'encoding of the bytes; what each bit means is NOT claimed.'),
    ('f38a2a30', '(u32@0x8 * 44)'): (
        'f38a2a30.rec44/1', _rec44_decode, _rec44_encode, ('xyz_u3_u4_u9_u10',),
        'stock tacgraph ruby+hornet+scarab, 57,492 records (14,729 / 22,695 / 20,068): first 3 f32 finite in 57,492/57,492; '
        'words 5..8 (+0x14..+0x23) == 0 in 57,492/57,492; words 3, 4, 9, 10 vary and are NOT given a role (word 4 takes 8 distinct values).'),
    ('f3899d80', '(u32@0x10 * 8)'): (
        'f3899d80.tree8/1', _tree8_decode, _tree8_encode, ('split_f32', 'lo2_axis_or_leaf3', 'hi30_index'),
        'stock map_ents ruby+hornet+scarab, 9 instances, 5,011 entries: low 2 bits in {0,1,3}; 2,501 with 0/1: i < hi30 < n '
        'and the f32 lies inside the box24 of entry i on that axis (2,495/2,495 checkable); 2,510 with 3: f32 == 0 and hi30 < n; '
        '3-entries = 0/1-entries + 1 in every instance (binary tree). Meaning of hi30 on 3-entries not claimed.'),
    ('f3899d80', '((u32@0x10 + (u32@0x10 * 2)) * 8)'): (
        'f3899d80.box24/1', _box24_decode, _box24_encode, ('min3_max3',),
        'same 9 instances, 5,011 boxes: every f32 finite; per axis min <= max (4,948 boxes all three) or exactly '
        '+FLT_MAX/-FLT_MAX (63 boxes, z only = empty range).'),
    ('f389d640_e1', '(u32@0x0 * 16)'): (
        'f389d640_e1.plane16/1', _plane16_decode, _plane16_encode, ('planes_nxyz_d',),
        'stock col_map 7 zm_sat zones: 354/354 records are f32 unit normals (|n|-1 <= 2.9e-8) + finite distance; '
        'tol 1e-4 on decode/encode. Which hull each plane set bounds is not claimed.'),
    ('f388e430_e1', '4'): (
        'word4/1', _word4_decode, _word4_encode, ('v',),
        'stock map_ents ruby+hornet+scarab: 16,786 loader READ|4 words (7 per element, 2,398 elements) decoded '
        'as exact u32 values (rec44 id-word precedent). Values are categorical per ordinal position (at most '
        '~250 distinct each; ordinal 4 is always 0, ordinal 3 zero except two ruby words); what any value '
        'means is UNKNOWN and not claimed.'),
    ('f3847110_e1', '4'): (
        'word4/1', _word4_decode, _word4_encode, ('v',),
        'stock map_fx_objects ruby+hornet+scarab: 2,204 loader READ|4 words decoded as exact u32 '
        'values (word4 precedent); values are hash-like, meaning UNKNOWN and not claimed.'),
    ('f38425e0', '(u32@0xd8 + u32@0xd8)'): (
        'u16list/1', _u16list_decode, _u16list_encode, ('v',),
        'stock map_fx_objects: 1 blob of 6,998 bytes read as exact u16 words (small-int stream in '
        'samples). Exact ints only; what the stream indexes is UNKNOWN.'),
    ('f389a210', 'u32@0x10'): (
        'floatlist/1', _floatlist_decode, _floatlist_encode, ('v',),
        'stock map_fx_objects ruby+hornet+scarab: 8 blobs, 41,856 bytes, 10,464 words ALL finite f32 '
        '(random u32 streams would show ~41 non-finite). Exact f32 list; stream semantics UNKNOWN.'),
    ('f38425e0', '(u32@0xf0 * 28)'): (
        'floatlist/1', _floatlist_decode, _floatlist_encode, ('v',),
        'stock map_fx_objects: 2 blobs, 6,076 bytes, 99.74% finite f32 words pooled; blobs containing '
        'a non-finite word stay raw (per-blob fallback).'),
    ('f38425e0', '((u32@0xa8 + (u32@0xa8 * 4)) * 8)'): (
        'floatlist/1', _floatlist_decode, _floatlist_encode, ('v',),
        'stock map_fx_objects: 3 blobs, 3,800 bytes, 950/950 words finite f32. Exact f32 list; '
        'stream semantics UNKNOWN.'),
}


def _typed_read(table, expr, data):
    spec = _TYPED_READS.get((table, expr))
    if spec is None:
        return None
    f = spec[1](bytes(data))
    if f is None or spec[2](f) != bytes(data):
        return None                                     # invariant fails or not bit-exact: stays raw
    return dict({'read': expr}, **f)


def _typed_read_bytes(table, item):
    spec = _TYPED_READS.get((table, item.get('read')))
    if spec is None or spec[0] != item['typed']:
        raise CodecError('table %s: typed READ layout %r does not belong to %r' % (table, item['typed'], item.get('read')))
    extra = set(item) - {'read', 'typed'} - set(spec[3])
    if extra:
        raise CodecError('table %s: typed READ has unexpected keys %s' % (table, sorted(extra)))
    return spec[2](item)


def _self_fields(p, data, base, size, root=False):
    """split one struct's own bytes into named fields; inline structs become nested nodes.
    root: the u64 at +0 of an asset's root struct is its name hash (bo7_map_inspect.Zone reads it as the asset name,
    tools/re/bo7_native_map.py renames maps by rewriting it), so it is named `name` when nothing else claims it."""
    fields, taken = [], bytearray(size)
    if root and size >= 8 and 0 not in p.ats and 0 not in p.ptrs and 0 not in p.counts and 0 not in p.sels:
        taken[0:8] = b'\1' * 8
        fields.append((0, 8, {'o': 0, 'name': struct.unpack_from('<Q', data, base)[0]}))
    for o, (t, cond) in sorted(p.ats.items()):
        cp = prog(t)
        cs = cp.size if cp.size is not None else 0
        if cond or cp.size is None or o < 0 or o + cs > size or any(taken[o:o + cs]):
            continue                    # union / overlap / conditional: parent keeps the bytes, a view reads the rest
        taken[o:o + cs] = b'\1' * cs
        fields.append((o, cs, {'o': o, 'at': _node(cp, data, base + o, cs)}))
    named = [(o, 8, 'ptr') for o in p.ptrs] + [(o, struct.calcsize(_FMT[w]), 'cnt:' + w) for o, w in p.counts.items()] \
        + [(o, struct.calcsize(_FMT[w]), 'sel:' + w) for o, w in p.sels.items()]
    for o, n, kind in sorted(named, key=lambda x: (x[0], -x[1])):
        if o + n > size or any(taken[o:o + n]):
            continue                                    # overlaps something already named: stays raw, nothing guessed
        taken[o:o + n] = b'\1' * n
        if kind == 'ptr':
            fields.append((o, n, {'o': o, 'ptr': struct.unpack_from('<Q', data, base + o)[0]}))
        else:
            k, w = kind.split(':')
            fields.append((o, n, {'o': o, k: w, 'v': struct.unpack_from('<' + _FMT[w], data, base + o)[0]}))
    o = 0
    while o < size:
        if taken[o]:
            o += 1
            continue
        e = o
        while e < size and not taken[e]:
            e += 1
        raw = bytes(data[base + o:base + e])
        fields.append((o, e - o, _typed_field(p.name, o, raw) or {'o': o, 'raw': raw.hex()}))
        o = e
    fields.sort(key=lambda x: x[0])
    return [f for _, _, f in fields]


def _node(p, data, base, size, root=False):
    return {'t': p.name, 'self': _self_fields(p, data, base, size, root), 'x': []}


def _self_bytes(node, size):
    out = bytearray(size)
    cover = 0
    for f in node['self']:
        o = f['o']
        if 'at' in f:
            cp = prog(f['at']['t'])
            b = _self_bytes(f['at'], cp.size or 0)
        elif 'ptr' in f:
            b = struct.pack('<Q', f['ptr'])
        elif 'name' in f:
            b = struct.pack('<Q', f['name'])
        elif 'cnt' in f or 'sel' in f:
            w = f.get('cnt') or f.get('sel')
            try:
                b = struct.pack('<' + _FMT[w], f['v'])
            except struct.error as e:
                raise CodecError('table %s field 0x%x: %s' % (node['t'], o, e))
        elif 'raw' in f:
            b = bytes.fromhex(f['raw'])
        elif 'typed' in f:
            b = _typed_bytes(node['t'], f)
        else:
            raise CodecError('table %s: unknown field kind at 0x%x' % (node['t'], o))
        if o != cover or o + len(b) > size:
            raise CodecError('table %s: fields do not tile the %d-byte struct at 0x%x' % (node['t'], size, o))
        out[o:o + len(b)] = b
        cover = o + len(b)
    if cover != size:
        raise CodecError('table %s: fields cover %d of %d bytes' % (node['t'], cover, size))
    return out


def _at_child(node, o):
    for f in node['self']:
        if f.get('o') == o and 'at' in f:
            return f['at']
    return None


# ---------------------------------------------------------------- Havok 2024 tagfile section container
def _hk_sections(b, pos, end):
    out = []
    while pos < end:
        if pos + 8 > end:
            raise CodecError('havok section header cut off')
        h = int.from_bytes(b[pos:pos + 4], 'big')
        flags, size = h >> 30, h & 0x3FFFFFFF
        tag = bytes(b[pos + 4:pos + 8])
        if size < 8 or pos + size > end or not all(0x20 < c < 0x7F for c in tag):
            raise CodecError('havok section at 0x%x does not nest' % pos)
        s = {'tag': tag.decode('ascii'), 'flags': flags}
        if flags == 0:
            s['sections'] = _hk_sections(b, pos + 8, pos + size)
        elif tag == b'SDKV' and all(0x20 <= c < 0x7F for c in b[pos + 8:pos + size]):
            s['sdk_version'] = bytes(b[pos + 8:pos + size]).decode('ascii')
        else:
            s['raw'] = bytes(b[pos + 8:pos + size]).hex()
        out.append(s)
        pos += size
    return out


def _hk_bytes(secs):
    out = bytearray()
    for s in secs:
        if 'sections' in s:
            body = _hk_bytes(s['sections'])
        elif 'sdk_version' in s:
            body = s['sdk_version'].encode('ascii')
        else:
            body = bytes.fromhex(s['raw'])
        n = 8 + len(body)
        if n > 0x3FFFFFFF or s['flags'] not in (0, 1, 2, 3):
            raise CodecError('havok section %s too large or bad flags' % s.get('tag'))
        out += ((s['flags'] << 30) | n).to_bytes(4, 'big') + s['tag'].encode('ascii') + body
    return bytes(out)


_REFL = []
REFLECTION_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bo7_havok_reflection_20240200.json')


def _reflection():
    """the Havok reflection donor (make_havok_reflection.py), or None when it has not been generated"""
    if not _REFL:
        r = None
        if os.path.isfile(REFLECTION_FILE):
            import json
            with open(REFLECTION_FILE, encoding='utf-8') as f:
                r = json.load(f)
            if r.get('format') != HK.REFL_FORMAT:
                r = None
        _REFL.append(r)
    return _REFL[0]


def _read_item(expr, data, table=None):
    if table is not None and (table, expr) in _TYPED_READS:
        f = _typed_read(table, expr, data)
        if f is not None:
            return f
    if len(data) >= 16 and data[4:8] == b'TAG0' and int.from_bytes(data[:4], 'big') & 0x3FFFFFFF == len(data):
        try:                                            # full reflection decode (bo7_havok_tag0 verifies its own round trip)
            return {'read': expr, 'havok': HK.parse(data)}
        except (HK.HavokError, IndexError, struct.error, KeyError, OverflowError):
            pass
        refl = _reflection()
        if refl is not None:                            # no TYPE/INDX: decode with the stock reflection donor
            try:
                return {'read': expr, 'havok_ext': HK.parse_external(data, refl)}
            except (HK.HavokError, IndexError, struct.error, KeyError, OverflowError, RecursionError):
                pass
        try:
            secs = _hk_sections(data, 0, len(data))
            if _hk_bytes(secs) == bytes(data):
                return {'read': expr, 'havok_tagfile': secs}
        except CodecError:
            pass
    return {'read': expr, 'raw': bytes(data).hex()}


def _read_bytes(item, table=None):
    if 'typed' in item:
        return _typed_read_bytes(table, item)
    if 'havok' in item:
        try:
            return HK.build(item['havok'])
        except (HK.HavokError, KeyError, IndexError, struct.error, OverflowError, TypeError, ValueError) as e:
            raise CodecError('havok tagfile: %s' % e)
    if 'havok_ext' in item:
        refl = _reflection()
        if refl is None:
            raise CodecError('havok_ext item but no reflection donor file (run make_havok_reflection.py)')
        try:
            return HK.build_external(item['havok_ext'], refl)
        except (HK.HavokError, KeyError, IndexError, struct.error, OverflowError, TypeError, ValueError) as e:
            raise CodecError('havok tagfile (donor reflection): %s' % e)
    if 'havok_tagfile' in item:
        return _hk_bytes(item['havok_tagfile'])
    if 'raw' in item:
        return bytes.fromhex(item['raw'])
    raise CodecError('read item without data')


# ---------------------------------------------------------------- decode
class _Dec:
    def __init__(self, data):
        self.b, self.c = data, 0
        self.env = _Env(data)

    def take(self, n):
        if n < 0 or self.c + n > len(self.b):
            raise CodecError('a read of %d bytes at 0x%x leaves the asset' % (n, self.c))
        o = self.c
        self.c += n
        return o

    def run(self, p, node, P, ix, ops=None):
        for op in (p.ops if ops is None else ops):
            k = op[0]
            if k == 'ptrif':
                v = self.env.ev(op[1], P, ix)
                self.run(p, node, P, ix, op[2] if v & P63 else op[3])
            elif k == 'if':
                self.run(p, node, P, ix, op[2] if self.env.ev(op[1], P, ix) else op[3])
            elif k == 'key':
                o = self.take(8)
                node['x'].append({'key': struct.unpack_from('<Q', self.b, o)[0]})
            elif k == 'read':
                n = self.env.ev(op[1], P, ix)
                o = self.take(n)
                if n:
                    node['x'].append(_read_item(op[2], self.b[o:o + n], p.name))
            elif k == 'text':
                e = self.b.find(b'\0', self.c)
                if e < 0:
                    raise CodecError('text at 0x%x has no end' % self.c)
                node['x'].append({'text': bytes(self.b[self.c:e]).decode('latin1')})
                self.c = e + 1
            elif k == 'mark':
                self.env.W.mark[op[1]] = self.c
            elif k == 'array':
                n, z, t = self.env.ev(op[1], P, ix), op[2], op[3]
                o = self.take(n * z)
                ep = prog(t)
                items = [_node(ep, self.b, o + i * z, z) for i in range(n)]
                node['x'].append({'array': t, 'items': items})
                for i in range(n):
                    self.run(ep, items[i], P + [o + i * z], i)
            elif k == 'at':
                b = P[-1] + op[1]
                child = _at_child(node, op[1])
                if child is None:
                    child = {'t': op[2], 'self': [], 'x': []}
                    node['x'].append({'view': op[2], 'o': op[1], 'x': child['x']})
                self.run(prog(op[2]), child, P + [b], ix)
            else:
                raise CodecError('table %s: unsupported loader op %s' % (p.name, op[1]))


def decode(asset_type, data):
    data = bytes(data)
    p = prog(type_table(asset_type))
    if p.size is None or len(data) < p.size:
        raise CodecError('%s: data shorter than its %s-byte root struct' % (asset_type, p.size))
    d = _Dec(data)
    d.take(p.size)
    root = _node(p, data, 0, p.size, root=True)
    d.run(p, root, [0, 0, 0, 0], 0)
    if d.c != len(data):
        raise CodecError('%s: the loader tables end at 0x%x, the asset has 0x%x bytes' % (asset_type, d.c, len(data)))
    return {'format': FORMAT, 'asset_type': asset_type, 'root': root}


# ---------------------------------------------------------------- encode
class _Enc:
    def __init__(self, recount):
        self.out = bytearray()
        self.env = _Env(self.out)
        self.recount = recount
        self.recounted = []

    def nxt(self, node, want):
        q = node['_q']
        if q >= len(node['x']):
            raise CodecError('table %s: loader wants a %s, the dict has no more items' % (node['t'], want))
        node['_q'] = q + 1
        it = node['x'][q]
        if want not in it:
            raise CodecError('table %s item %d: loader wants a %s, the dict has %s' % (node['t'], q, want, sorted(it)))
        return it

    def fit(self, code, P, ix, actual, p, what):
        n = self.env.ev(code, P, ix)
        if n == actual:
            return
        refs = set(_LOCAL.findall(code[1]))
        if not self.recount or len(refs) != 1 or len(_ANYREF.findall(code[1])) != 1:
            raise CodecError('table %s %s: length %d does not match %s = %d (no single-field recount possible)'
                             % (p.name, what, actual, code[1], n))
        w, o = refs.pop()
        pos, f = P[-1] + int(o, 0), '<' + _FMT[w]
        old = struct.unpack_from(f, self.out, pos)[0]
        try:
            struct.pack_into(f, self.out, pos, 0)
            n0 = self.env.ev(code, P, ix)
            struct.pack_into(f, self.out, pos, 1)
            k = self.env.ev(code, P, ix) - n0
            ok = n0 == 0 and k > 0 and actual % k == 0
            if ok:
                struct.pack_into(f, self.out, pos, actual // k)
                ok = self.env.ev(code, P, ix) == actual
        except struct.error:
            ok = False
        if not ok:
            struct.pack_into(f, self.out, pos, old)
            raise CodecError('table %s %s: cannot re-derive %s for length %d' % (p.name, what, code[1], actual))
        self.recounted.append((p.name, code[1], old, actual // k))

    def run(self, p, node, P, ix, ops=None):
        if ops is None:
            node['_q'] = 0
        for op in (p.ops if ops is None else ops):
            k = op[0]
            if k == 'ptrif':
                v = self.env.ev(op[1], P, ix)
                self.run(p, node, P, ix, op[2] if v & P63 else op[3])
            elif k == 'if':
                self.run(p, node, P, ix, op[2] if self.env.ev(op[1], P, ix) else op[3])
            elif k == 'key':
                self.out += struct.pack('<Q', self.nxt(node, 'key')['key'])
            elif k == 'read':
                if self.env.ev(op[1], P, ix) == 0 and (node['_q'] >= len(node['x']) or 'read' not in node['x'][node['_q']]
                                                       or node['x'][node['_q']]['read'] != op[2]):
                    continue                            # an empty READ leaves no item behind (decode skips it too)
                it = self.nxt(node, 'read')
                b = _read_bytes(it, p.name)
                self.fit(op[1], P, ix, len(b), p, 'READ')
                self.out += b
            elif k == 'text':
                s = self.nxt(node, 'text')['text'].encode('latin1')
                if b'\0' in s:
                    raise CodecError('text contains a NUL')
                self.out += s + b'\0'
            elif k == 'mark':
                self.env.W.mark[op[1]] = len(self.out)
            elif k == 'array':
                it = self.nxt(node, 'array')
                if it['array'] != op[3]:
                    raise CodecError('table %s: loader wants array of %s, dict has %s' % (p.name, op[3], it['array']))
                items, z = it['items'], op[2]
                self.fit(op[1], P, ix, len(items), p, 'ARRAY ' + op[3])
                o = len(self.out)
                for e in items:
                    self.out += _self_bytes(e, z)
                ep = prog(op[3])
                for i, e in enumerate(items):
                    self.run(ep, e, P + [o + i * z], i)
            elif k == 'at':
                b = P[-1] + op[1]
                child = _at_child(node, op[1])
                if child is None:
                    it = self.nxt(node, 'view')
                    if it['view'] != op[2] or it['o'] != op[1]:
                        raise CodecError('table %s: loader wants view %s@0x%x, dict has %s@0x%x'
                                         % (p.name, op[2], op[1], it['view'], it['o']))
                    child = {'t': op[2], 'self': [], 'x': it['x']}
                self.run(prog(op[2]), child, P + [b], ix)
            else:
                raise CodecError('table %s: unsupported loader op %s' % (p.name, op[1]))
        if ops is None:
            q = node.pop('_q')
            if q != len(node['x']):
                raise CodecError('table %s: %d dict item(s) the loader never reads' % (p.name, len(node['x']) - q))


def encode(d, recount=True, report=None):
    if not isinstance(d, dict) or d.get('format') != FORMAT:
        raise CodecError('not a %s dict' % FORMAT)
    t = type_table(d['asset_type'])
    p = prog(t)
    e = _Enc(recount)
    e.out += _self_bytes(d['root'], p.size)
    e.run(p, d['root'], [0, 0, 0, 0], 0)
    out = bytes(e.out)
    decode(t, out)                                      # the loader tables must read the result to its last byte
    if report is not None:
        report.extend(e.recounted)
    return out


def raw_report(d):
    """bytes left as raw hex vs total, split by where they are"""
    tot = {'self_raw': 0, 'read_raw': 0, 'havok_raw': 0}

    def walk(v, hk=False):
        if isinstance(v, dict):
            if 'raw' in v and isinstance(v['raw'], str):
                key = 'havok_raw' if hk else ('read_raw' if 'read' in v else 'self_raw')
                tot[key] += len(v['raw']) // 2
            if 'typed' in v:
                tot['self_raw'] += sum(len(x) // 2 for k, x in v.items() if k.startswith('unk_') and isinstance(x, str))
            for k, x in v.items():
                walk(x, hk or k in ('havok_tagfile', 'havok', 'havok_ext'))
        elif isinstance(v, list):
            for x in v:
                walk(x, hk)
    walk(d)
    return tot
