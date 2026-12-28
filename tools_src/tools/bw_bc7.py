"""bw_bc7.py: BO7's picture formats made here: BC7 (colour with or without metal mask, surface pictures), BC1 (plain colour), BC4 / BC5 (one or two numbers a dot), BC3 (old).
The work is done by bw_bc7.dll (bw_bc7.cpp, build with build_bw_bc7.bat); without the dll the same formats come out of numpy, slower and a little less exact.
    encode(a, 'bc7')   (also 'rgba8': the dots as they are)
                              (h, w, 4) uint8 -> blocks of one size (h, w multiples of 4 or smaller than 4: edges are repeated)
    chain(levels, 'bc7')      all sizes one after another, as BO7 stores them
    decode(data, w, h, fmt)   (h, w, 4) uint8 through Pillow, an independent reader for tests"""
import ctypes, io, os, struct
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); SIZE = dict(bc1=8, bc3=16, bc4=8, bc5=16, bc7=16); DXGI = dict(bc1=71, bc3=77, bc4=80, bc5=83, bc7=98)
_dll = None; DLL = os.environ.get('BW_BC7_DLL') or H + '/bw_bc7.dll'
if os.path.isfile(DLL) and not os.environ.get('BW_BC7_SLOW'):
    try: _dll = ctypes.CDLL(DLL).bw_encode; _dll.restype = None; _dll.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    except (OSError, AttributeError): _dll = None
CODE = dict(bc1=1, bc3=3, bc4=4, bc5=5, bc7=7)


def rgba(a):
    """anything (h, w), (h, w, 1..4) uint8 -> (h, w, 4)"""
    a = np.asarray(a); a = a[..., None] if a.ndim == 2 else a
    if a.dtype != np.uint8: raise TypeError('whole numbers 0..255 wanted, not %s' % a.dtype)
    n = a.shape[2]; return a if n == 4 else np.concatenate([a, np.zeros((*a.shape[:2], 3 - n), 'u1'), np.full((*a.shape[:2], 1), 255, 'u1')], 2) if n < 4 else a[..., :4]


def length(w, h, fmt, mips=True):
    """bytes of a picture; every size starts on 16 (as in BO7's own files: BC1 512 x 512 with ten sizes = 174,800, not 174,776)"""
    n = 0
    while 1:
        z = w * h * 4 if fmt == 'rgba8' else max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * SIZE[fmt]; n += z + -z % 16
        if not mips or max(w, h) == 1: return n
        w, h = max(1, w // 2), max(1, h // 2)


def encode(a, fmt='bc7', threads=1, effort=1):
    """effort 0 = quick (one line of colours a block), 1 = good, 2 = slow and best"""
    a = rgba(a); h, w = a.shape[:2]
    if fmt == 'rgba8': return a.tobytes()
    if h % 4 or w % 4: a = np.pad(a, ((0, -h % 4), (0, -w % 4), (0, 0)), 'edge'); h, w = a.shape[:2]
    a = np.ascontiguousarray(a); out = np.empty(h // 4 * (w // 4) * SIZE[fmt], np.uint8)
    if _dll: _dll(a.ctypes.data, w, h, CODE[fmt], int(threads), int(effort), out.ctypes.data); return out.tobytes()
    p = a.reshape(h // 4, 4, w // 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 4); o = out.reshape(len(p), -1)
    for s in range(0, len(p), 16384):
        q = p[s:s + 16384].astype(np.float32)
        o[s:s + 16384] = _mode6(q) if fmt == 'bc7' else _colour(q[..., :3], True) if fmt == 'bc1' else np.hstack([_one(q[..., 3]), _colour(q[..., :3], False)]) if fmt == 'bc3' else _one(q[..., 0]) if fmt == 'bc4' else np.hstack([_one(q[..., 0]), _one(q[..., 1])])
    return out.tobytes()


def chain(levels, fmt='bc7', threads=1, effort=1): return b''.join(x + bytes(-len(x) % 16) for x in (encode(x, fmt, threads, effort) for x in levels))


def decode(data, w, h, fmt):
    if fmt == 'rgba8': return np.frombuffer(data, 'u1', w * h * 4).reshape(h, w, 4)
    from PIL import Image
    W, G = max(4, w + 3 & ~3), max(4, h + 3 & ~3); n = W * G // 16 * SIZE[fmt]; d = data[:n]
    if len(d) != n: raise ValueError('%d bytes, %d wanted' % (len(d), n))
    f = b'DDS ' + struct.pack('<7I44x2I4s5I5I', 124, 0x1007, G, W, n, 0, 1, 32, 4, b'DX10', 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0) + struct.pack('<5I', DXGI[fmt], 3, 0, 1, 0) + d
    return rgba(np.asarray(Image.open(io.BytesIO(f))))[:h, :w]


def psnr(a, b):
    e = float(np.mean((np.asarray(a, np.float32) - np.asarray(b, np.float32)) ** 2)); return 99. if e < 1e-9 else min(99., 10 * np.log10(65025 / e))


# ---------------------------------------------------------------------------- the same without the dll
W4 = np.array([0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64], np.int32); W3 = np.array([1., 0., 2 / 3, 1 / 3], np.float32)


def _line(px):
    m = px.mean(1, keepdims=True); d = px - m; a = np.linalg.eigh(np.einsum('nij,nik->njk', d, d))[1][:, :, -1]; t = np.einsum('nij,nj->ni', d, a); return m[:, 0] + a * t.min(1)[:, None], m[:, 0] + a * t.max(1)[:, None]


def _best(px, w, e0, e1):
    """ends that suit the steps w best (least squares)"""
    a, b, c = ((1 - w) ** 2).sum(1), (w * w).sum(1), ((1 - w) * w).sum(1); D = a * b - c * c; ok = D > 1e-4; x, y = np.einsum('ni,nij->nj', 1 - w, px), np.einsum('ni,nij->nj', w, px); D = np.where(ok, D, 1)[:, None]
    return np.where(ok[:, None], (x * b[:, None] - y * c[:, None]) / D, e0), np.where(ok[:, None], (y * a[:, None] - x * c[:, None]) / D, e1)


def _mode6(px):
    def ends(e):
        best = None
        for p in (0, 1):
            q = np.clip(np.rint((e - p) / 2), 0, 127).astype(np.int32); err = ((q * 2 + p - e) ** 2).sum(1)
            if best is None: best = [q, np.zeros(len(e), np.int32), err]
            else: m = err < best[2]; best[0][m], best[1][m] = q[m], p
        return best[:2]
    e0, e1 = _line(px); best = None
    for turn in range(3):
        (q0, p0), (q1, p1) = ends(np.clip(e0, 0, 255)), ends(np.clip(e1, 0, 255)); c0, c1 = q0 * 2 + p0[:, None], q1 * 2 + p1[:, None]; pal = ((64 - W4)[None, :, None] * c0[:, None] + W4[None, :, None] * c1[:, None] + 32) >> 6
        err = ((px[:, :, None] - pal[:, None]) ** 2).sum(-1); k = err.argmin(-1); new = q0, q1, p0, p1, k, np.take_along_axis(err, k[..., None], -1)[..., 0].sum(-1)
        if best is None: best = [x.copy() for x in new]
        else:
            m = new[5] < best[5]
            for x, y in zip(best, new): x[m] = y[m]
        e0, e1 = _best(px, W4[k] / 64, e0, e1)
    q0, q1, p0, p1, k, _t = best; m = k[:, 0] > 7; q0[m], q1[m] = q1[m].copy(), q0[m].copy(); p0[m], p1[m] = p1[m].copy(), p0[m].copy(); k[m] = 15 - k[m]     # the first step has one bit less: turn the line round
    bits = np.zeros((len(px), 128), np.uint8); bits[:, 6] = 1; at = 7
    for c in range(4):
        for q in (q0, q1): bits[:, at:at + 7] = q[:, c, None] >> np.arange(7) & 1; at += 7
    bits[:, at], bits[:, at + 1] = p0, p1; at += 2
    for i in range(16): n = 3 if i == 0 else 4; bits[:, at:at + n] = k[:, i, None] >> np.arange(n) & 1; at += n
    return np.packbits(bits, axis=1, bitorder='little')


def _colour(px, bc1):
    px = px / 255; e1, e0 = _line(px); top = np.array([31, 63, 31], np.float32); best = None
    for turn in range(3):
        a, b = np.rint(np.clip(e0, 0, 1) * top), np.rint(np.clip(e1, 0, 1) * top); pal = (a / top)[:, None] * W3[None, :, None] + (b / top)[:, None] * (1 - W3)[None, :, None]; err = ((px[:, :, None] - pal[:, None]) ** 2).sum(-1); k = err.argmin(-1); new = a, b, k, np.take_along_axis(err, k[..., None], -1)[..., 0].sum(-1)
        if best is None: best = [x.copy() for x in new]
        else:
            m = new[3] < best[3]
            for x, y in zip(best, new): x[m] = y[m]
        e1, e0 = _best(px, W3[k], e1, e0)
    a, b, k, _t = best; f = lambda q: (q.astype(np.uint32) << np.array([11, 5, 0], np.uint32)).sum(1); a, b, k = f(a), f(b), k.astype(np.uint32)
    if bc1: s = a < b; a, b = np.where(s, b, a), np.where(s, a, b); k = np.where(s[:, None], k ^ 1, k); k = np.where((a == b)[:, None], 0, k)
    o = np.empty((len(px), 8), np.uint8); o[:, :2] = a.astype('<u2').view('u1').reshape(-1, 2); o[:, 2:4] = b.astype('<u2').view('u1').reshape(-1, 2); o[:, 4:] = (k << (2 * np.arange(16, dtype=np.uint32))[None]).sum(1).astype('<u4').view('u1').reshape(-1, 4); return o


def _one(x):
    a, b = x.max(1).astype(np.int64), x.min(1).astype(np.int64); d = np.maximum(a - b, 1); s = np.clip(np.rint((a[:, None] - x) / d[:, None] * 7), 0, 7).astype(np.int64); k = np.where(s == 0, 0, np.where(s == 7, 1, s + 1)); k = np.where((a == b)[:, None], 0, k)
    o = np.empty((len(a), 8), np.uint8); o[:, 0], o[:, 1] = a, b; o[:, 2:] = (k.astype(np.uint64) << (3 * np.arange(16, dtype=np.uint64))[None]).sum(1).astype('<u8').view('u1').reshape(-1, 8)[:, :6]; return o
