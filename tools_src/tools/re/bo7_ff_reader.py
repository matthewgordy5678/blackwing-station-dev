"""Read-only BO7 (IW header version 0x19) fastfile container reader.

Usage (run with -I, give every path as an argument):
  py -3.15 -I bo7_ff_reader.py probe <file.ff>
  py -3.15 -I bo7_ff_reader.py decompress <file.ff> <out.dec> --oodle <oo2core_8_win64.dll> [--limit-mb N]

What it does: parses the 0xE0-byte DB_FFHeader (version 0x19), skips the TAFA pack header, finds the
"\\x02IWC" marker, skips the signed-file header (FS_Header + one RSA chunk, 0x4000 each) when one is
there, reads the 8-byte compression header and then the blocks: {u32 compressed, u32 uncompressed,
u32 ctr} + data aligned to 4, an RSA chunk (0x4000) before every 0x200th block on signed files.
Blocks are decompressed with Oodle (the game's own oo2core DLL, loaded read-only through ctypes:
OodleLZ_Decompress) or zstd (Python 3.14+ compression.zstd).

It does NOT apply the .fp patch (bdiff); the output is the base zone only. Nothing is written except
<out.dec>.

Reference: the container layout follows atian-cod-tools (ate47), src/core/acts/tools/fastfile/
decompressors/decompressor_iw.cpp (dual GPL-3 / MIT; used under MIT, see THIRD_PARTY.md). This is
our own Python, not a copy of that C++.
"""
import argparse
import ctypes
import json
import struct
import sys

IW_FF_MAGIC = 0x3030310066665749          # "IWff?100", byte 4 = platform letter (masked out below)
IW_FF_MASK = 0xFFFFFF00FFFFFFFF
IWC = 0x43574902                          # "\x02IWC"
IWFF = 0x66665749                         # "IWff"
COMP_NAMES = {1: "none", 2: "zlib_size", 3: "zlib_speed", 4: "lz4hc", 5: "lz4", 6: "kraken_size",
              7: "kraken_speed", 0xC: "leviathan_size", 0xD: "leviathan_speed", 0xE: "mermaid_size",
              0xF: "mermaid_speed", 0x10: "selkie_size", 0x11: "selkie_speed", 0x12: "zstd_size",
              0x13: "zstd_speed"}
OODLE = {6, 7, 0xC, 0xD, 0xE, 0xF, 0x10, 0x11}


def parse_header(b):
    if len(b) < 0xE0:
        raise ValueError("truncated IWff header: need 0xE0 bytes")
    magic = struct.unpack_from("<Q", b, 0)[0]
    if magic & IW_FF_MASK != IW_FF_MAGIC:
        raise ValueError("not an IWff fastfile")
    hv, xv, flags, file_size = struct.unpack_from("<IIII", b, 8)
    if hv != 0x19:
        raise ValueError("header version 0x%x, this reader knows 0x19 (BO6/BO7)" % hv)
    size, preload = struct.unpack_from("<QQ", b, 0x38)
    blocks = list(struct.unpack_from("<16Q", b, 0x48))
    encrypted = struct.unpack_from("<I", b, 0xC8)[0]
    return dict(platform=chr(b[4]), header_version=hv, xfile_version=xv, flags=flags,
                file_size=file_size, size=size, preload_walk=preload, block_sizes=blocks,
                encrypted=encrypted)


def find_blocks(b):
    """Offset of the first block header, the compression id, whether the file is signed."""
    if len(b) < 0xE0:
        raise ValueError("truncated IWff header: need 0xE0 bytes")
    pos = b.find(struct.pack("<I", IWC), 0xE0)
    if pos < 0:
        raise ValueError("no IWC marker")
    pos += 4
    if pos + 8 > len(b):
        raise ValueError("truncated IWC compression header")
    secure = struct.unpack_from("<I", b, pos)[0] == IWFF
    if secure:
        pos += 0x4000 + 0x4000
    if pos + 8 > len(b):
        raise ValueError("truncated secure header or IWC compression header")
    comp = b[pos + 7]
    if comp not in COMP_NAMES:
        raise ValueError("unknown fastfile compression id 0x%x" % comp)
    return pos + 8, comp, secure


class Oodle:
    def __init__(self, dll):
        self.lib = ctypes.WinDLL(dll)
        f = self.lib.OodleLZ_Decompress
        f.restype = ctypes.c_int64
        f.argtypes = [ctypes.c_void_p, ctypes.c_int64, ctypes.c_void_p, ctypes.c_int64,
                      ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int64,
                      ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int64, ctypes.c_int]
        self.f = f

    def __call__(self, src, out_len):
        out = ctypes.create_string_buffer(out_len)
        r = self.f(src, len(src), out, out_len, 0, 0, 0, None, 0, None, None, None, 0, 3)
        if r != out_len:
            raise RuntimeError("oodle returned %d for %d bytes" % (r, out_len))
        return out.raw


def iter_blocks(b, start, secure, expected):
    pos, n, total = start, 0, 0
    while pos + 12 <= len(b):
        if secure and (n & 0x1FF) == 0x1FF:
            pos += 0x4000
        if pos + 12 > len(b):
            break
        if expected and total >= expected:
            break
        csize, usize, ctr = struct.unpack_from("<III", b, pos)
        if csize == 0:
            break
        data_at = pos + 12
        if data_at + csize > len(b):
            raise ValueError("block %d payload exceeds file bounds" % n)
        yield n, data_at, csize, usize
        total += usize
        pos = data_at + ((csize + 3) & ~3)
        n += 1


def validate_container(b):
    """Validate fastfile container bounds and declared block lengths without decoding.

    This is structural validation only. It neither validates publisher signatures nor
    establishes that a fastfile is accepted by BO7 or a runtime loader.
    """
    report = {
        "format": "IWff BO6/BO7 fastfile container",
        "valid": False,
        "file_bytes": len(b),
        "publisher_signature_validation": "not_performed",
        "runtime_loadability": "not_tested",
        "errors": [],
        "warnings": [],
        "blocks": [],
    }
    try:
        h = parse_header(b)
        start, comp, secure = find_blocks(b)
    except (ValueError, struct.error, IndexError) as exc:
        report["errors"].append(str(exc))
        return report

    report.update({
        "header_version": h["header_version"],
        "xfile_version": h["xfile_version"],
        "flags": h["flags"],
        "header_file_size_field": h["file_size"],
        "declared_uncompressed_bytes": h["size"],
        "xblock_sizes": h["block_sizes"],
        "compression_id": comp,
        "compression_name": COMP_NAMES[comp],
        "secure_header_present": secure,
        "first_block_offset": start,
        "iwc_marker_offset": b.find(struct.pack("<I", IWC), 0xE0),
    })
    expected = h["size"]
    pos, total, block_index = start, 0, 0
    ended = False
    while True:
        # Current BO7 layout stores an RSA-sized chunk between periodic secure blocks.
        # Presence/length is reported as container framing only, not signature validity.
        if secure and block_index and (block_index & 0x1FF) == 0x1FF:
            if pos + 0x4000 > len(b):
                report["errors"].append("secure framing chunk exceeds file bounds before block %d" % block_index)
                break
            pos += 0x4000
        if pos + 12 > len(b):
            if total == expected:
                ended = True
            else:
                report["errors"].append("truncated block header at offset 0x%x" % pos)
            break
        csize, usize, counter = struct.unpack_from("<III", b, pos)
        if csize == 0:
            ended = True
            report["terminator_offset"] = pos
            break
        data_at = pos + 12
        payload_end = data_at + csize
        aligned_end = data_at + ((csize + 3) & ~3)
        if payload_end > len(b) or aligned_end > len(b):
            report["errors"].append("block %d compressed payload/alignment exceeds file bounds" % block_index)
            break
        if usize == 0:
            report["errors"].append("block %d declares zero uncompressed bytes" % block_index)
            break
        if expected and total + usize > expected:
            report["errors"].append("block %d makes uncompressed total exceed header declaration" % block_index)
            break
        report["blocks"].append({
            "index": block_index,
            "header_offset": pos,
            "compressed_bytes": csize,
            "uncompressed_bytes": usize,
            "counter": counter,
        })
        total += usize
        pos = aligned_end
        block_index += 1
        if expected and total == expected:
            ended = True
            break
    report["block_count"] = len(report["blocks"])
    report["observed_uncompressed_bytes"] = total
    report["framing_complete"] = ended
    if expected and total != expected:
        report["errors"].append("uncompressed block total %d does not match header declaration %d" % (total, expected))
    if not ended:
        report["errors"].append("block stream did not reach a complete declared end")
    if pos < len(b):
        report["trailing_bytes"] = len(b) - pos
        report["warnings"].append("bytes remain after the parsed block stream; their semantics are not interpreted")
    report["valid"] = not report["errors"]
    return report


def decoder(comp, oodle):
    if comp in OODLE:
        if not oodle:
            sys.exit("--oodle <oo2core dll> needed for this compression")
        return Oodle(oodle)
    if comp in (0x12, 0x13):
        from compression import zstd
        return lambda src, n: zstd.decompress(src)
    if comp == 1:
        return lambda src, n: bytes(src)
    sys.exit("compression %d not handled" % comp)


# ---- .fp patch: IWffd100 header, the previous and new ff headers, TAFA, IWC, blocks -> a VCDIFF
# stream (RFC 3284) whose source is the decompressed .ff. IW variant: window flag 4 = one more
# source position (the segment starts at the first one), flag 8 = a 4-byte checksum after the
# addresses (xxh64 folded; not verified here: no xxhash in the standard library).

def _code_table():
    """RFC 3284 section 5.6 default code table, built from its rules: (op, size, mode) pairs."""
    NOOP, ADD, RUN, COPY = 0, 1, 2, 3
    t = [((RUN, 0, 0), (NOOP, 0, 0))]
    t += [((ADD, s, 0), (NOOP, 0, 0)) for s in range(0, 18)]
    for m in range(9):
        t += [((COPY, 0, m), (NOOP, 0, 0))]
        t += [((COPY, s, m), (NOOP, 0, 0)) for s in range(4, 19)]
    for m in range(6):
        for a in range(1, 5):
            t += [((ADD, a, 0), (COPY, c, m)) for c in range(4, 7)]
    for m in range(6, 9):
        t += [((ADD, a, 0), (COPY, 4, m)) for a in range(1, 5)]
    t += [((COPY, 4, m), (ADD, 1, 0)) for m in range(9)]
    assert len(t) == 256
    return t


CODE_TABLE = _code_table()


def _varint(b, p):
    v = 0
    while True:
        c = b[p]
        p += 1
        v = (v << 7) | (c & 0x7F)
        if not c & 0x80:
            return v, p


def vcdiff_apply(src, patch):
    if patch[:3] != b"\xd6\xc3\xc4" or patch[4] & 0xF3:
        raise ValueError("not a plain VCDIFF stream")
    p, out, windows = 5, bytearray(), 0
    while p < len(patch):
        win = patch[p]
        p += 1
        seg, seg_len = None, 0
        if win & 3:
            seg_len, p = _varint(patch, p)
            pos_ex, p = _varint(patch, p)
            if win & 4:
                _, p = _varint(patch, p)
            seg = memoryview(src)[pos_ex:pos_ex + seg_len]
        _delta_len, p = _varint(patch, p)
        tlen, p = _varint(patch, p)
        if patch[p]:
            raise ValueError("compressed VCDIFF sections are not handled")
        p += 1
        dlen, p = _varint(patch, p)
        ilen, p = _varint(patch, p)
        alen, p = _varint(patch, p)
        dp, ip = p, p + dlen
        ap_, iend = ip + ilen, ip + ilen
        end = ap_ + alen + (4 if win & 8 else 0)
        tgt = bytearray()
        near, nslot, same = [0, 0, 0, 0], 0, [0] * 768
        while ip < iend:
            op = patch[ip]
            ip += 1
            for kind, size, mode in CODE_TABLE[op]:
                if kind == 0:
                    continue
                if size == 0:
                    size, ip = _varint(patch, ip)
                if kind == 1:
                    tgt += patch[dp:dp + size]
                    dp += size
                elif kind == 2:
                    tgt += bytes([patch[dp]]) * size
                    dp += 1
                else:
                    here = seg_len + len(tgt)
                    if mode == 0:
                        addr, ap_ = _varint(patch, ap_)
                    elif mode == 1:
                        v, ap_ = _varint(patch, ap_)
                        addr = here - v
                    elif mode >= 6:
                        addr = same[(mode - 6) * 256 + patch[ap_]]
                        ap_ += 1
                    else:
                        v, ap_ = _varint(patch, ap_)
                        addr = near[mode - 2] + v
                    near[nslot] = addr
                    nslot = (nslot + 1) & 3
                    same[addr % 768] = addr
                    if addr < seg_len:
                        n1 = min(size, seg_len - addr)
                        tgt += seg[addr:addr + n1]
                        rest, at = size - n1, 0
                    else:
                        rest, at = size, addr - seg_len
                    while rest > 0:        # may overlap the bytes it writes
                        chunk = tgt[at:at + rest]
                        tgt += chunk
                        at += len(chunk)
                        rest -= len(chunk)
        if len(tgt) != tlen:
            raise ValueError("window %d: %d bytes, header says %d" % (windows, len(tgt), tlen))
        out += tgt
        windows += 1
        p = end
    return bytes(out), windows


def read_fp(fp_bytes, oodle):
    """The VCDIFF stream inside a .fp (its blocks decompressed)."""
    b = fp_bytes
    if struct.unpack_from("<Q", b, 0)[0] != 0x3030316466665749:
        raise ValueError("not an IWffd100 patch")
    loc = 0x38
    nxt = loc + 8
    while True:
        nxt = b.find(b"IWff", nxt)
        if nxt < 0:
            raise ValueError("no new header")
        if struct.unpack_from("<Q", b, nxt)[0] & IW_FF_MASK == IW_FF_MAGIC:
            break
        nxt += 1
    hsize = nxt - loc
    new_header = parse_header(b[nxt:nxt + 0xE0] + b"\0" * 0xE0)
    start, comp, secure = find_blocks(b[:])
    dec = decoder(comp, oodle)
    parts = [dec(b[at:at + cs], us) for _, at, cs, us in iter_blocks(b, start, secure, 0)]
    return b"".join(parts), new_header, hsize, comp, secure


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["validate", "probe", "decompress"])
    ap.add_argument("ff")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--oodle")
    ap.add_argument("--patch", help="the .fp beside the .ff: apply it (output = the current zone)")
    ap.add_argument("--limit-mb", type=int, default=0, help="stop after this many output MB (no --patch)")
    a = ap.parse_args()
    with open(a.ff, "rb") as fh:
        b = fh.read()
    report = validate_container(b)
    if a.cmd == "validate":
        print(json.dumps(report, indent=2))
        return 0 if report["valid"] else 2
    if not report["valid"]:
        print(json.dumps(report, indent=2), file=sys.stderr)
        return 2
    h = parse_header(b)
    start, comp, secure = find_blocks(b)
    print("header:", {k: (hex(v) if isinstance(v, int) else v) for k, v in h.items() if k != "block_sizes"})
    print("xblock sizes:", [hex(x) for x in h["block_sizes"] if x])
    print("blocks start 0x%x, compression %d (%s), signed %s" % (start, comp, COMP_NAMES.get(comp, "?"), secure))
    blocks = list(iter_blocks(b, start, secure, h["size"]))
    print("blocks: %d, uncompressed total 0x%x (header size 0x%x)" % (
        len(blocks), sum(x[3] for x in blocks), h["size"]))
    if a.cmd == "probe":
        return 0
    dec = decoder(comp, a.oodle)
    limit = 0 if a.patch else a.limit_mb << 20
    parts, written = [], 0
    for n, at, cs, us in blocks:
        parts.append(dec(b[at:at + cs], us))
        written += us
        if limit and written >= limit:
            break
    data = b"".join(parts)
    del parts
    if a.patch:
        with open(a.patch, "rb") as fh:
            fpb = fh.read()
        vc, nh, hsize, pcomp, psecure = read_fp(fpb, a.oodle)
        print("patch: header pair 0x%x bytes each, compression %d, signed %s, vcdiff 0x%x bytes, new zone size 0x%x" % (
            hsize, pcomp, psecure, len(vc), nh["size"]))
        data, windows = vcdiff_apply(data, vc)
        print("patched: %d windows -> 0x%x bytes (new header says 0x%x)" % (windows, len(data), nh["size"]))
    with open(a.out, "wb") as o:
        o.write(data)
    print("wrote 0x%x bytes to %s" % (len(data), a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
