"""bw_xxh3.py: XXH3, 64 bit, seed 0, in numpy (the check sum line of a BO7 zone file), so the tool needs no extra package. Same numbers as the xxhash package (test_bw_xxh3.py).
   digest(data) -> 8 bytes, high byte first, like xxhash.xxh3_64_digest"""
import struct
import numpy as np
M = (1 << 64) - 1
P32 = (0x9E3779B1, 0x85EBCA77, 0xC2B2AE3D)
P64 = (0x9E3779B185EBCA87, 0xC2B2AE3D27D4EB4F, 0x165667B19E3779F9, 0x85EBCA77C2B2AE63, 0x27D4EB2F165667C5)
SECRET = bytes.fromhex('b8fe6c3923a44bbe7c01812cf721ad1cded46de9839097db7240a4a4b7b3671fcb79e64eccc0e578825ad07dccff7221b8084674f743248ee03590e6813a264c3c2852bb91c300cb88d0658b1b532ea371644897a20df94e3819ef46a9deacd8a8fa763fe39c343ff9dcbbc7c70b4f1d8a51e04bcdb45931c89f7ec9d9787364eac5ac8334d3ebc3c581a0fffa1363eb170ddd51b7f0da49d316552629d4689e2b16be587d47a1fc8ff8b8d17ad031ce45cb3a8f95160428afd7fbcabb4b407e')


def _fold(a, b):
    p = a * b; return (p & M) ^ (p >> 64)


def _avalanche(h):
    h ^= h >> 37; h = h * 0x165667919E3779F9 & M; return h ^ h >> 32


def _short(d, n):
    r8 = lambda b, o: struct.unpack_from('<Q', b, o)[0]; r4 = lambda b, o: struct.unpack_from('<I', b, o)[0]; S = SECRET

    def end(h):                                                # the mixing of XXH64
        h ^= h >> 33; h = h * P64[1] & M; h ^= h >> 29; h = h * P64[2] & M; return h ^ h >> 32

    def mix(o, k): return _fold(r8(d, o) ^ r8(S, k), r8(d, o + 8) ^ r8(S, k + 8))
    if n == 0: return end(r8(S, 56) ^ r8(S, 64))
    if n <= 3: return end((d[0] << 16 | d[n >> 1] << 24 | d[n - 1] | n << 8) ^ (r4(S, 0) ^ r4(S, 4)))
    if n <= 8:
        h = (r4(d, n - 4) + (r4(d, 0) << 32) & M) ^ (r8(S, 8) ^ r8(S, 16)); rot = lambda x, k: (x << k | x >> 64 - k) & M
        h ^= rot(h, 49) ^ rot(h, 24); h = h * 0x9FB21C651E98DF25 & M; h ^= (h >> 35) + n; h = h * 0x9FB21C651E98DF25 & M; return h ^ h >> 28
    if n <= 16:
        a = r8(d, 0) ^ (r8(S, 24) ^ r8(S, 32)); b = r8(d, n - 8) ^ (r8(S, 40) ^ r8(S, 48))
        return _avalanche(n + int.from_bytes(a.to_bytes(8, 'little'), 'big') + b + _fold(a, b) & M)
    h = n * P64[0] & M
    if n <= 128:
        for i in range((n - 1) // 32, -1, -1): h += mix(16 * i, 32 * i) + mix(n - 16 * (i + 1), 32 * i + 16)
        return _avalanche(h & M)
    for i in range(8): h += mix(16 * i, 16 * i)
    h = _avalanche(h & M)
    for i in range(8, n // 16): h += mix(16 * i, 16 * (i - 8) + 3)
    return _avalanche(h + mix(n - 16, 136 - 17) & M)


def digest(data):
    n = len(data)
    if n <= 240: return struct.pack('>Q', _short(bytes(data), n))
    s = np.frombuffer(SECRET, 'u1'); lo = np.uint64(0xFFFFFFFF); k32 = np.uint64(32)
    keys = np.stack([np.frombuffer(SECRET[8 * i:8 * i + 64], '<u8') for i in range(16)])
    acc = np.array([P32[2], P64[0], P64[1], P64[2], P64[3], P32[1], P64[4], P32[0]], 'u8')
    blocks = (n - 1) // 1024; swap = [1, 0, 3, 2, 5, 4, 7, 6]; last = np.frombuffer(SECRET[128:192], '<u8'); prime = np.uint64(P32[0])

    def stripes(d, k):
        v = d ^ k; return (d[:, swap] + (v & lo) * (v >> k32)).sum(0, dtype='u8')
    with np.errstate(over='ignore'):
        for at in range(0, blocks, 4096):                       # the sums of many blocks at one time, then the mixing one after another
            m = min(4096, blocks - at); d = np.frombuffer(data, '<u8', m * 128, at * 1024).reshape(m, 16, 8); v = d ^ keys
            S = (d[:, :, swap] + (v & lo) * (v >> k32)).sum(1, dtype='u8')
            a = [int(x) for x in acc]; L = [int(x) for x in last]; R = S.tolist()
            for row in R:
                for i in range(8):
                    q = a[i] + row[i] & M; q = (q ^ q >> 47 ^ L[i]) * P32[0] & M; a[i] = q
            acc = np.array(a, 'u8')
        rest = (n - 1 - blocks * 1024) // 64
        if rest: acc = acc + stripes(np.frombuffer(data, '<u8', rest * 8, blocks * 1024).reshape(rest, 8), keys[:rest])
        acc = acc + stripes(np.frombuffer(bytes(data[n - 64:n]), '<u8').reshape(1, 8), np.frombuffer(SECRET[192 - 64 - 7:192 - 7], '<u8').reshape(1, 8))
    a = [int(x) for x in acc]; K = struct.unpack('<8Q', SECRET[11:75]); h = n * P64[0] & M
    for i in range(4): h = h + _fold(a[2 * i] ^ K[2 * i], a[2 * i + 1] ^ K[2 * i + 1]) & M
    return struct.pack('>Q', _avalanche(h))


def as_xxhash():
    """an object with the three calls of the xxhash package that our zone tools use"""
    import types
    m = types.ModuleType('xxhash'); m.xxh3_64_digest = lambda d, seed=0: digest(d); m.xxh3_64_intdigest = lambda d, seed=0: int.from_bytes(digest(d), 'big'); m.xxh3_64_hexdigest = lambda d, seed=0: digest(d).hex()
    return m
