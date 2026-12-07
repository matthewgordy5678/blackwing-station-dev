"""bo7_ff_writer.py (Claude 2, 2026-12-06): write a BO7 (IW header 0x19) fastfile container around a raw zone.

The native-map foundation: take a zone's raw (decompressed, optionally .fp-patched) stream, change it or not, and write a
container the game's own integrity checks accept, under any zone name. Everything but the publisher RSA signature is
recomputed; the signature bytes are copied from the template and are then INVALID (the game only accepts such a zone
through a loader that skips publisher signatures, i.e. Stock Mod Zones inside an owner-approved window).

Layout (measured on linker zones and stock zm_sat_ruby / srv_zm_sat_ruby, all relations verified by `verify`):
  0x000  DB_FFHeader, 0xE0 bytes (bo7_ff_reader.parse_header); file_size = file length - IWC offset
  0x0E0  "TAFA" u32 n, n x {u32 id, u32 size, data}, "TAFA", sha256(zone name || TAFA..last entry)
         entry 0x7337dacf = {u64 blob size, u64 blob hash, ...}: an extra blob after the signature (map zones)
  ....   publisher RSA signature (256 bytes) + the 0x7337dacf blob
  IWC    "\\x02IWC", then the 0x4000 FS header "IWffs100": +0x0c sha256(+0x12c, 0x1844); +0x2c RSA (256);
         +0x12c zone name (0x40); +0x170 sha256 of hash chunk k at +0x170 + 32k
  hash chunk 0 (0x4000): slot 0 = sha256(compression header), slots 1..511 = blocks 0..510
  compression header (8): u32 uncompressed size, 00 00 01, compression id
  blocks: {u32 csize, u32 usize, u32 0} + data aligned to 4; before block 511 + 512k (k >= 0) one more 0x4000 hash chunk
         holding the sha256 of blocks 511+512k .. 1022+512k (slot j = block 511 + 512k + j); hash = sha256(12-byte header +
         aligned data)
Blocks are written stored (compression 1, 64 KiB), as the BO7 Linker does for zones the game has loaded live through SMZ.

  py -3.15 -I bo7_ff_writer.py verify <file.ff>
  py -3.15 -I bo7_ff_writer.py roundtrip <stored.ff>                      (rewrite from its own raw: must be byte-identical)
  py -3.15 -I bo7_ff_writer.py repack <file.ff> --name <zone> --out <new.ff> --oodle <oo2core dll> [--patch <file.fp>]
                                [--raw <replacement raw zone>]

Reads only its inputs, writes only --out. Never installs anything; never starts a game.
"""
import argparse
import hashlib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bo7_ff_reader as R  # noqa: E402

BLOCK = 0x10000
CHUNK = 0x4000
FS_HASHED = (0x12C, 0x1844)
FS_NAME = (0x12C, 0x40)
FS_CHUNKS = 0x170
TAFA_BLOB = 0x7337DACF
TAFA_PREV = 0x92382A93          # in a .fp only: the previous version's id; not part of the zone's own TAFA


def H(b):
    return hashlib.sha256(b).digest()


class BadZone(ValueError):
    pass


# ------------------------------------------------------------------------------------------------ parse
def parse_tafa(b, at):
    if b[at:at + 4] != b"TAFA":
        raise BadZone("no TAFA at 0x%x" % at)
    n = struct.unpack_from("<I", b, at + 4)[0]
    p, ents = at + 8, []
    for _ in range(n):
        eid, size = struct.unpack_from("<II", b, p)
        ents.append((eid, bytes(b[p + 8:p + 8 + size])))
        p += 8 + size
    if b[p:p + 4] != b"TAFA":
        raise BadZone("no trailing TAFA")
    return ents, p          # p = trailing "TAFA"


def tafa_bytes(ents):
    return b"TAFA" + struct.pack("<I", len(ents)) + b"".join(struct.pack("<II", e, len(d)) + d for e, d in ents)


def blob_size(ents):
    for e, d in ents:
        if e == TAFA_BLOB:
            return struct.unpack_from("<Q", d, 0)[0]
    return 0


def parse(b):
    """-> dict with every part of the container (offsets and bytes), without decompressing."""
    h = R.parse_header(b)
    ents, trail = parse_tafa(b, 0xE0)
    sig_at = trail + 4 + 32
    iwc = b.find(struct.pack("<I", R.IWC), sig_at)
    if iwc < 0:
        raise BadZone("no IWC marker")
    fs_at = iwc + 4
    if b[fs_at:fs_at + 8] != b"IWffs100":
        raise BadZone("not a signed-layout BO7 zone (no IWffs100 after IWC)")
    comp_at = fs_at + 2 * CHUNK
    usize, comp = struct.unpack_from("<I", b, comp_at)[0], b[comp_at + 7]
    blocks, chunks, pos, k = [], [fs_at + CHUNK], comp_at + 8, 0
    while pos + 12 <= len(b):
        if (k & 0x1FF) == 0x1FF:
            chunks.append(pos)
            pos += CHUNK
        if pos + 12 > len(b):
            break
        cs, us, ctr = struct.unpack_from("<III", b, pos)
        if cs == 0:
            break
        end = pos + 12 + ((cs + 3) & ~3)
        blocks.append((pos, end, cs, us, ctr))
        pos = end
        k += 1
    gap = b[sig_at:iwc]
    return {"header": h, "tafa": ents, "tafa_trail": trail, "sig_at": sig_at, "iwc": iwc, "fs_at": fs_at,
            "signature": bytes(gap[:256]), "blob": bytes(gap[256:]), "comp_at": comp_at, "usize": usize, "comp": comp,
            "chunks": chunks, "blocks": blocks, "end": pos}


def name_of(b, p):
    o = p["fs_at"] + FS_NAME[0]
    return bytes(b[o:o + FS_NAME[1]]).split(b"\0")[0].decode("ascii", "replace")


# ------------------------------------------------------------------------------------------------ verify
def verify(b):
    """Every integrity relation of the container except the publisher RSA signature. -> {check: bool} + facts"""
    p = parse(b)
    name = name_of(b, p)
    fs = b[p["fs_at"]:p["fs_at"] + CHUNK]
    c = {}
    c["tafa_hash"] = H(name.encode("ascii") + b[0xE0:p["tafa_trail"]]) == bytes(b[p["tafa_trail"] + 4:p["tafa_trail"] + 36])
    c["blob_size_matches_tafa"] = blob_size(p["tafa"]) == len(p["blob"])
    c["fs_sha"] = H(fs[FS_HASHED[0]:FS_HASHED[0] + FS_HASHED[1]]) == bytes(fs[0xC:0x2C])
    c["fs_byte_16b_zero"] = fs[0x16B] == 0
    c["chunk_hashes_in_fs"] = all(bytes(fs[FS_CHUNKS + 32 * k:FS_CHUNKS + 32 * k + 32]) == H(b[a:a + CHUNK]) for k, a in enumerate(p["chunks"]))
    c0 = p["chunks"][0]
    c["comp_header_hash"] = bytes(b[c0:c0 + 32]) == H(b[p["comp_at"]:p["comp_at"] + 8])
    ok = True
    for i, (s, e, *_r) in enumerate(p["blocks"]):
        k, j = (0, i + 1) if i < 511 else (1 + (i - 511) // 512, (i - 511) % 512)
        a = p["chunks"][k] + 32 * j
        if bytes(b[a:a + 32]) != H(b[s:e]):
            ok = False
            break
    c["block_hashes"] = ok
    total = sum(x[3] for x in p["blocks"])
    c["sizes"] = total == p["header"]["size"] == p["usize"]
    c["file_size_field"] = p["header"]["file_size"] == len(b) - p["iwc"]
    c["ends_after_last_block"] = p["end"] == len(b)
    return c, {"name": name, "blocks": len(p["blocks"]), "chunks": len(p["chunks"]), "compression": p["comp"],
               "raw_bytes": total, "blob_bytes": len(p["blob"]), "tafa_ids": ["0x%08x" % e for e, _ in p["tafa"]]}


# ------------------------------------------------------------------------------------------------ raw zone
def raw_of(b, p, oodle=None):
    dec = R.decoder(p["comp"], oodle)
    return b"".join(dec(b[s + 12:s + 12 + cs], us) for s, e, cs, us, _c in p["blocks"])


def patched(b, p, fp_bytes, oodle):
    """apply a .fp: -> (raw zone, new 0xE0 header, new TAFA entries, new blob)"""
    raw = raw_of(b, p, oodle)
    vc, nh, hsize, _pc, _ps = R.read_fp(fp_bytes, oodle)
    raw2, _w = R.vcdiff_apply(raw, vc)
    if len(raw2) != nh["size"]:
        raise BadZone("patched zone 0x%x bytes, new header says 0x%x" % (len(raw2), nh["size"]))
    new_hdr = fp_bytes[0x38 + 0xE0:0x38 + 2 * 0xE0]
    if fp_bytes[0x38:0x38 + 0xE0] != b[:0xE0]:
        raise BadZone("the .fp was made for another version of this zone (previous header differs)")
    ents, trail = parse_tafa(fp_bytes, 0x38 + 2 * 0xE0)
    blob = p["blob"]
    need = blob_size(ents)
    if need:
        bsig = trail + 36
        iwc = fp_bytes.find(struct.pack("<I", R.IWC), bsig)
        delta = fp_bytes[bsig + 256:iwc]
        if delta[:3] == b"\xd6\xc3\xc4":
            blob, _w = R.vcdiff_apply(p["blob"], delta)
        else:
            blob = delta
        if len(blob) != need:
            raise BadZone("patched blob 0x%x bytes, TAFA says 0x%x" % (len(blob), need))
    ents = [(e, d) for e, d in ents if e != TAFA_PREV]
    return raw2, new_hdr, ents, blob


# ------------------------------------------------------------------------------------------------ write
def write(raw, name, header0xe0, tafa_ents, signature, blob, fs_template, block=BLOCK):
    """-> bytes of a stored (compression 1) container; every relation verify() checks holds."""
    nm = name.encode("ascii")
    if not nm or len(nm) >= FS_NAME[1] or b"." in nm:
        raise BadZone("zone name must be 1..63 ascii characters without a dot")
    if blob_size(tafa_ents) != len(blob):
        raise BadZone("blob %d bytes, TAFA says %d" % (len(blob), blob_size(tafa_ents)))
    if len(signature) != 256:
        raise BadZone("signature must be 256 bytes")
    t = tafa_bytes(tafa_ents)
    head = bytearray(header0xe0)
    struct.pack_into("<Q", head, 0x38, len(raw))
    # blocks with their 12-byte headers
    blocks = []
    for o in range(0, len(raw), block):
        d = raw[o:o + block]
        blocks.append(struct.pack("<III", len(d), len(d), 0) + d + b"\0" * ((-len(d)) % 4))
    comp8 = struct.pack("<I", len(raw) & 0xFFFFFFFF) + b"\0\0\x01\x01"
    # hash chunks: chunk 0 = [sha(comp8)] + blocks 0..510, chunk k>=1 = blocks 511+512(k-1) ..
    groups = [[H(comp8)] + [H(x) for x in blocks[:511]]]
    for s in range(511, len(blocks), 512):
        groups.append([H(x) for x in blocks[s:s + 512]])
    chunks = [b"".join(g).ljust(CHUNK, b"\0") for g in groups]
    if len(chunks) > (FS_HASHED[0] + FS_HASHED[1] - FS_CHUNKS) // 32:
        raise BadZone("zone too big for one FS header (%d hash chunks)" % len(chunks))
    fs = bytearray(fs_template[:CHUNK])
    fs[FS_NAME[0]:FS_NAME[0] + FS_NAME[1]] = nm.ljust(FS_NAME[1], b"\0")
    # the slots after the used ones keep the template's bytes (the linker leaves its template's filler there too)
    for k, c in enumerate(chunks):
        fs[FS_CHUNKS + 32 * k:FS_CHUNKS + 32 * k + 32] = H(c)
    fs[0xC:0x2C] = H(bytes(fs[FS_HASHED[0]:FS_HASHED[0] + FS_HASHED[1]]))
    # body after IWC
    body = [bytes(fs), chunks[0], comp8]
    for i, x in enumerate(blocks):
        if i >= 511 and (i - 511) % 512 == 0:
            body.append(chunks[1 + (i - 511) // 512])
        body.append(x)
    pre = bytes(head) + t + b"TAFA" + H(nm + t) + signature + blob
    iwc = len(pre)
    out = bytearray(pre + struct.pack("<I", R.IWC) + b"".join(body))
    struct.pack_into("<I", out, 0x14, len(out) - iwc)        # file_size
    return bytes(out)


def rebuild(b, name, raw=None, oodle=None, fp_bytes=None):
    """b = a zone file; -> new container bytes for zone `name` (its own raw, the .fp-patched raw, or `raw`)."""
    p = parse(b)
    if fp_bytes:
        raw0, hdr, ents, blob = patched(b, p, fp_bytes, oodle)
    else:
        raw0, hdr, ents, blob = None, bytes(b[:0xE0]), p["tafa"], p["blob"]
    if raw is None:
        raw = raw0 if raw0 is not None else raw_of(b, p, oodle)
    return write(raw, name, hdr, ents, p["signature"], blob, b[p["fs_at"]:p["fs_at"] + CHUNK])


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("cmd", choices=["verify", "roundtrip", "repack"])
    a.add_argument("ff")
    a.add_argument("--name")
    a.add_argument("--out")
    a.add_argument("--oodle")
    a.add_argument("--patch")
    a.add_argument("--raw", help="replacement raw zone (as bo7_ff_reader decompress writes it)")
    o = a.parse_args(argv)
    b = open(o.ff, "rb").read()
    if o.cmd == "verify":
        c, facts = verify(b)
        print(json.dumps({"checks": c, "all_ok": all(c.values()), **facts}, indent=1))
        return 0 if all(c.values()) else 2
    if o.cmd == "roundtrip":
        p = parse(b)
        if p["comp"] != 1:
            sys.exit("roundtrip needs a stored (compression 1) zone")
        nb = rebuild(b, name_of(b, p))
        same = nb == b
        print(json.dumps({"byte_identical": same, "in": len(b), "out": len(nb),
                          "first_diff": None if same else next((i for i in range(min(len(b), len(nb))) if b[i] != nb[i]), min(len(b), len(nb)))}))
        return 0 if same else 2
    if not (o.name and o.out):
        sys.exit("repack needs --name and --out")
    if os.path.exists(o.out):
        sys.exit("%s exists: refusing to overwrite" % o.out)
    fp = open(o.patch, "rb").read() if o.patch else None
    raw = open(o.raw, "rb").read() if o.raw else None
    nb = rebuild(b, o.name, raw=raw, oodle=o.oodle, fp_bytes=fp)
    with open(o.out, "wb") as f:
        f.write(nb)
    c, facts = verify(nb)
    print(json.dumps({"out": o.out, "bytes": len(nb), "checks": c, "all_ok": all(c.values()), **facts}, indent=1))
    return 0 if all(c.values()) else 2


if __name__ == "__main__":
    sys.exit(main())
