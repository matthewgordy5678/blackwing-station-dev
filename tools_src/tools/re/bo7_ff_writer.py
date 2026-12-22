"""bo7_ff_writer.py (Claude 2, 2026-12-06): write a BO7 (IW header 0x19) fastfile container around a raw zone.
TOOL-ZONE-CHECKSUM-422 (Claude 2, 2026-12-09): the manifest entry's checksum is XXH3_64(blob, seed 0) (proven on 224/224
stock zones, NATIVE-DATA-RE-419). write() now gives a kept manifest a correct stock-layout entry; verify() checks it;
`manifest <ff|dir>...` checks the entry of any zone cheaply.
TOOL-ZONE-ASSETS-425 (Claude 2, 2026-12-09; method Claude 6, NATIVE-LIGHT-424): the raw stream = [prefix][one payload per
manifest record, in manifest order]; a record is {u64 asset id, u32 type hash = HashX32(type name), u32 payload size}; a
payload starts with its asset id. assets() lists them, `split` writes chosen payloads. Type names: bo7_asset_types.json. Needs the installed `xxhash` package (py -3.15, not -I) only
when a zone has a manifest; without it those paths stop with a clear error (nothing is installed, no fallback hash).

The native-map foundation: take a zone's raw (decompressed, optionally .fp-patched) stream, change it or not, and write a
container the game's own integrity checks accept, under any zone name. Everything but the publisher RSA signature is
recomputed; the signature bytes are copied from the template and are then INVALID (the game only accepts such a zone
through a loader that skips publisher signatures, i.e. Stock Mod Zones inside an owner-approved window).

Layout (measured on linker zones and stock zm_sat_ruby / srv_zm_sat_ruby, all relations verified by `verify`):
  0x000  DB_FFHeader, 0xE0 bytes (bo7_ff_reader.parse_header); file_size = file length - IWC offset
  0x0E0  "TAFA" u32 n, n x {u32 id, u32 size, data}, "TAFA", sha256(zone name || TAFA..last entry)
         entry 0x7337dacf = {u64 blob size, u64 XXH3_64(blob, seed 0), 32 zero bytes}: the asset manifest (FlatBuffers),
         an extra blob after the signature. A .fp carries a longer form {new size, XXH3(new blob), delta size, new size,
         old size, ?}; it belongs to the patch only (write() turns it into the stock form).
  ....   publisher RSA signature (256 bytes) + the 0x7337dacf blob
  IWC    "\\x02IWC", then the 0x4000 FS header "IWffs100": +0x0c sha256(+0x12c, 0x1844); +0x2c RSA (256);
         +0x12c zone name (0x40); +0x170 sha256 of hash chunk k at +0x170 + 32k
  hash chunk 0 (0x4000): slot 0 = sha256(compression header), slots 1..511 = blocks 0..510
  compression header (8): u32 uncompressed size, 00 00 01, compression id
  blocks: {u32 csize, u32 usize, u32 0} + data aligned to 4; before block 511 + 512k (k >= 0) one more 0x4000 hash chunk
         holding the sha256 of blocks 511+512k .. 1022+512k (slot j = block 511 + 512k + j); hash = sha256(12-byte header +
         aligned data)
Blocks are written stored (compression 1, 64 KiB), as the BO7 Linker does for zones the game has loaded live through SMZ.

  py -3.15 -I bo7_ff_writer.py verify <file.ff>                           (a zone with a manifest needs xxhash: py -3.15 without -I)
  py -3.15 bo7_ff_writer.py manifest <file.ff|folder>... [--json]       (size + XXH3 checksum + entry layout; exit 2 on a mismatch)
  py -3.15 -I bo7_ff_writer.py split <file.ff> [--type navmesh]... [--id <hex>]... [--out <dir>] [--oodle <dll>] [--patch <file.fp>]
                                (no --out: list the zone's assets as JSON; with --out: write <type>_<id>.bin per chosen asset)
  py -3.15 -I bo7_ff_writer.py roundtrip <stored.ff>                      (rewrite from its own raw: must be byte-identical)
  py -3.15 -I bo7_ff_writer.py repack <file.ff> --name <zone> --out <new.ff> --oodle <oo2core dll> [--patch <file.fp>]
                                [--raw <replacement raw zone>]

Reads only its inputs, writes only --out. Never installs anything; never starts a game.
"""
import argparse
import ctypes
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


# ------------------------------------------------------------------------------------------------ manifest checksum (422)
MANIFEST_ENTRY_BYTES = 48       # stock zone form: u64 size, u64 XXH3_64(blob), 32 zero bytes
NO_XXHASH = ("the manifest checksum needs the installed Python package 'xxhash' (XXH3_64); this Python has none. Run with "
             "py -3.15 without -I (xxhash 4.1.0 is installed there). Nothing is installed or guessed.")


def have_xxhash():
    try:
        import xxhash  # noqa: F401
        return True
    except ImportError:
        return False


def manifest_checksum(blob):
    """XXH3_64(blob, seed 0): the u64 at +8 of TAFA entry 0x7337dacf (NATIVE-DATA-RE-419, 224/224 stock zones)"""
    try:
        import xxhash
    except ImportError:
        raise BadZone(NO_XXHASH) from None
    return xxhash.xxh3_64_intdigest(bytes(blob), seed=0)


def manifest_entry(blob):
    """-> the stock 48-byte TAFA 0x7337dacf entry for this manifest blob"""
    return struct.pack("<QQ", len(blob), manifest_checksum(blob)) + b"\0" * 32


def with_manifest_entry(ents, blob):
    """-> TAFA entries whose 0x7337dacf entry matches `blob` (stock form). No blob or no entry: unchanged."""
    if not blob or not any(e == TAFA_BLOB for e, _d in ents):
        return list(ents)
    return [(e, manifest_entry(blob) if e == TAFA_BLOB else d) for e, d in ents]


def manifest_check(ents, blob):
    """-> None (no manifest) or {size_ok, checksum_ok, stock_layout, stored, computed, extra} for a zone's entry + blob"""
    d = next((d for e, d in ents if e == TAFA_BLOB), None)
    if d is None:
        return None
    size, stored = struct.unpack_from("<QQ", d, 0) if len(d) >= 16 else (struct.unpack_from("<Q", d, 0)[0], None)
    rest = d[16:]
    computed = manifest_checksum(blob)
    return {"size_ok": size == len(blob), "checksum_ok": stored == computed, "stored": "%016x" % (stored or 0),
            "computed": "%016x" % computed, "blob_bytes": len(blob),
            "stock_layout": len(d) == MANIFEST_ENTRY_BYTES and not any(rest),
            "extra": [x for x in struct.unpack_from("<%dQ" % (len(rest) // 8), rest)] if any(rest) else []}


# ------------------------------------------------------------------------------------------------ assets (425)
TYPES_FILE = os.path.join(HERE, "bo7_asset_types.json")
_TYPES = None


def asset_types():
    """{type hash: name} from bo7_asset_types.json (acts bo7.hpp HashX32 names); {} if the file is missing"""
    global _TYPES
    if _TYPES is None:
        try:
            _TYPES = {int(k, 16): v for k, v in json.load(open(TYPES_FILE, encoding="utf-8"))["types"].items()}
        except (OSError, ValueError, KeyError):
            _TYPES = {}
    return _TYPES


def type_hash(name):
    """HashX32: FNV-1a 32 of the lower-cased name (the manifest's type field)"""
    h = 0x811C9DC5
    for c in name.lower().encode("ascii"):
        h = ((h ^ c) * 0x1000193) & 0xFFFFFFFF
    return h


def manifest_records(blob):
    """FlatBuffers manifest -> [(asset id u64, type hash u32, payload size u32)] in order. The root table's field 0 is the
    vector (found through the vtable, not a fixed offset: Claude 6); each record table: field 0 id, 1 type, 2 size."""
    def u32(o):
        return struct.unpack_from("<I", blob, o)[0]

    def fields(t, n):
        vt = t - struct.unpack_from("<i", blob, t)[0]
        vsize = struct.unpack_from("<H", blob, vt)[0]
        return [struct.unpack_from("<H", blob, vt + 4 + 2 * k)[0] if 4 + 2 * k < vsize else 0 for k in range(n)]
    root = u32(0)
    f0 = fields(root, 1)[0]
    if not f0:
        raise BadZone("manifest root has no record vector")
    v = root + f0 + u32(root + f0)
    out = []
    for i in range(u32(v)):
        t = v + 4 + 4 * i + u32(v + 4 + 4 * i)
        fi, ft, fs = fields(t, 3)
        out.append((struct.unpack_from("<Q", blob, t + fi)[0] if fi else 0, u32(t + ft) if ft else 0, u32(t + fs) if fs else 0))
    return out


def assets(raw, blob):
    """raw zone stream + its manifest -> {"prefix", "assets": [{type, type_hash, id, offset, size, id_ok}], "ends_exactly"}"""
    rec = manifest_records(blob)
    pre = len(raw) - sum(sz for _i, _t, sz in rec)
    if pre < 0:
        raise BadZone("manifest sizes (%d) exceed the raw stream (%d)" % (len(raw) - pre, len(raw)))
    names, off, rows = asset_types(), pre, []
    for aid, th, sz in rec:
        rows.append({"type": names.get(th, "0x%08x" % th), "type_hash": "%08x" % th, "id": "%016x" % aid, "offset": off, "size": sz,
                     "id_ok": off + 8 <= len(raw) and struct.unpack_from("<Q", raw, off)[0] == aid})
        off += sz
    return {"prefix": pre, "assets": rows, "ends_exactly": off == len(raw), "id_ok": sum(r["id_ok"] for r in rows)}


def zone_assets(b, oodle=None, fp_bytes=None):
    """zone file bytes (+ optional .fp) -> (raw, blob, assets()); the manifest and raw always come from the same version"""
    p = parse(b)
    if fp_bytes:
        raw, _h, _e, blob = patched(b, p, fp_bytes, oodle)
    else:
        raw, blob = raw_of(b, p, oodle), p["blob"]
    if not blob:
        raise BadZone("zone has no manifest (TAFA 0x7337dacf): its assets cannot be split")
    return raw, blob, assets(raw, blob)


def manifest_check_file(path):
    """cheap check of one .ff: reads its head and the blob only -> dict (zone, manifest: None or manifest_check)"""
    with open(path, "rb") as f:
        head = f.read(0x40000)
        ents, trail = parse_tafa(head, 0xE0)
        d = next((d for e, d in ents if e == TAFA_BLOB), None)
        if d is None:
            return {"file": path, "manifest": None}
        f.seek(trail + 4 + 32 + 256)
        blob = f.read(struct.unpack_from("<Q", d, 0)[0])
    return {"file": path, "manifest": manifest_check(ents, blob)}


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
    m = manifest_check(p["tafa"], p["blob"]) if p["blob"] else None          # 422: only zones with a manifest
    if m is not None:
        c["manifest_checksum"] = m["checksum_ok"]
        c["manifest_entry_stock_layout"] = m["stock_layout"]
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
               "raw_bytes": total, "blob_bytes": len(p["blob"]), "tafa_ids": ["0x%08x" % e for e, _ in p["tafa"]], "manifest": m}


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
OODLE_KRAKEN = 8          # OodleLZ_Compressor: Kraken
OODLE_LEVEL = 6           # OodleLZ_CompressionLevel: Normal
COMP_STORED, COMP_KRAKEN = 1, 6     # ids a BO7 zone's compression header may carry (reader's OODLE set)


class Kraken:
    """OodleLZ_Compress through oo2core -- the call tools/re/bw_oodle_probe drives, proven on this machine
    (68,336 B -> 107 B, decompress round-trip OK). Returns None for a block that does not get smaller."""

    def __init__(self, dll, level=OODLE_LEVEL, compressor=OODLE_KRAKEN):
        self.lib = ctypes.WinDLL(dll)
        need = self.lib.OodleLZ_GetCompressedBufferSizeNeeded
        need.restype = ctypes.c_longlong
        need.argtypes = [ctypes.c_int, ctypes.c_longlong]
        f = self.lib.OodleLZ_Compress
        f.restype = ctypes.c_longlong
        f.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_longlong, ctypes.c_char_p,
                      ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        self.need, self.f, self.level, self.compressor = need, f, level, compressor

    def __call__(self, data):
        buf = ctypes.create_string_buffer(max(self.need(self.compressor, len(data)), len(data) + 4096))
        n = self.f(self.compressor, data, len(data), buf, self.level, None, None, 0, 0)
        if n <= 0 or n >= len(data):
            return None
        return buf.raw[:n]


def write(raw, name, header0xe0, tafa_ents, signature, blob, fs_template, block=BLOCK,
          compress=None, oodle=None):
    """-> container bytes; every relation verify() checks holds.

    compress=None or 1 writes STORED blocks (the shape the BO7 Linker produces for zones it has loaded live) and is
    the default because it needs nothing but the format. compress=6 writes KRAKEN blocks through Oodle, which is what
    stock zones use; it falls back to stored for the whole zone if any block would not shrink, so a valid container is
    always produced. Read either back with bo7_ff_reader.
    """
    nm = name.encode("ascii")
    if not nm or len(nm) >= FS_NAME[1] or b"." in nm:
        raise BadZone("zone name must be 1..63 ascii characters without a dot")
    if blob_size(tafa_ents) != len(blob):
        raise BadZone("blob %d bytes, TAFA says %d" % (len(blob), blob_size(tafa_ents)))
    tafa_ents = with_manifest_entry(tafa_ents, blob)     # 422: size + XXH3_64 checksum, stock form (needs xxhash when blob)
    if len(signature) != 256:
        raise BadZone("signature must be 256 bytes")
    t = tafa_bytes(tafa_ents)
    head = bytearray(header0xe0)
    struct.pack_into("<Q", head, 0x38, len(raw))
    # blocks with their 12-byte headers
    comp = COMP_STORED if compress in (None, 0, COMP_STORED) else int(compress)
    if comp not in (COMP_STORED, COMP_KRAKEN):
        raise BadZone("compression id %r: only 1 (stored) and 6 (Kraken) are written here" % (compress,))
    blocks = []
    if comp == COMP_KRAKEN:
        if not oodle:
            raise BadZone("compression 6 (Kraken) needs the oo2core dll (oodle=...)")
        k = Kraken(oodle)
        for o in range(0, len(raw), block):
            d = raw[o:o + block]
            c = k(d)
            if c is None:                      # one block that will not shrink: store the whole zone instead
                blocks, comp = [], COMP_STORED
                break
            blocks.append(struct.pack("<III", len(c), len(d), 0) + c + b"\0" * ((-len(c)) % 4))
    if comp == COMP_STORED:
        for o in range(0, len(raw), block):
            d = raw[o:o + block]
            blocks.append(struct.pack("<III", len(d), len(d), 0) + d + b"\0" * ((-len(d)) % 4))
    comp8 = struct.pack("<I", len(raw) & 0xFFFFFFFF) + b"\0\0\x01" + bytes([comp])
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


def rebuild(b, name, raw=None, oodle=None, fp_bytes=None, compress=None):
    """b = a zone file; -> new container bytes for zone `name` (its own raw, the .fp-patched raw, or `raw`)."""
    p = parse(b)
    if fp_bytes:
        raw0, hdr, ents, blob = patched(b, p, fp_bytes, oodle)
    else:
        raw0, hdr, ents, blob = None, bytes(b[:0xE0]), p["tafa"], p["blob"]
    if raw is None:
        raw = raw0 if raw0 is not None else raw_of(b, p, oodle)
    return write(raw, name, hdr, ents, p["signature"], blob, b[p["fs_at"]:p["fs_at"] + CHUNK],
                 compress=compress, oodle=oodle)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("cmd", choices=["verify", "roundtrip", "repack", "manifest", "split"])
    a.add_argument("ff", nargs="+", help="zone file (manifest: files and/or folders of .ff)")
    a.add_argument("--json", action="store_true", help="manifest: one JSON document instead of a line per zone")
    a.add_argument("--type", action="append", default=[], help="split: asset type name to write (repeat)")
    a.add_argument("--id", action="append", default=[], help="split: asset id (hex) to write (repeat)")
    a.add_argument("--name")
    a.add_argument("--out")
    a.add_argument("--oodle")
    a.add_argument("--compress", choices=["1", "6"],
                   help="repack: 1 = stored (default, no dependency), 6 = Kraken through --oodle, as stock zones use")
    a.add_argument("--patch")
    a.add_argument("--raw", help="replacement raw zone (as bo7_ff_reader decompress writes it)")
    o = a.parse_args(argv)
    if o.cmd == "manifest":
        return manifest_cli(o.ff, o.json)
    if len(o.ff) != 1:
        sys.exit("%s takes one zone file" % o.cmd)
    o.ff = o.ff[0]
    b = open(o.ff, "rb").read()
    if o.cmd == "verify":
        c, facts = verify(b)
        print(json.dumps({"checks": c, "all_ok": all(c.values()), **facts}, indent=1))
        return 0 if all(c.values()) else 2
    if o.cmd == "split":
        fp = open(o.patch, "rb").read() if o.patch else None
        oodle = o.oodle or os.path.join(os.path.dirname(os.path.abspath(o.ff)), "oo2core_8_win64.dll")
        raw, _blob, a = zone_assets(b, oodle, fp)
        pick = [r for r in a["assets"] if (not o.type or r["type"] in o.type) and (not o.id or r["id"] in [x.lower().zfill(16) for x in o.id])]
        if not o.out:
            print(json.dumps({"zone": name_of(b, parse(b)), "raw_bytes": len(raw), "prefix": a["prefix"], "ends_exactly": a["ends_exactly"],
                              "assets": len(a["assets"]), "id_ok": a["id_ok"], "picked": pick}, indent=1))
            return 0 if a["ends_exactly"] else 2
        os.makedirs(o.out, exist_ok=True)
        wrote = []
        for r in pick:
            dst = os.path.join(o.out, "%s_%s.bin" % (r["type"], r["id"]))
            if os.path.exists(dst):
                sys.exit("%s exists: refusing to overwrite" % dst)
            d = raw[r["offset"]:r["offset"] + r["size"]]
            with open(dst, "wb") as f:
                f.write(d)
            wrote.append(dict(r, file=dst, sha256=hashlib.sha256(d).hexdigest()))
        print(json.dumps({"ends_exactly": a["ends_exactly"], "wrote": wrote}, indent=1))
        return 0 if a["ends_exactly"] else 2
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
    nb = rebuild(b, o.name, raw=raw, oodle=o.oodle, fp_bytes=fp,
                 compress=(int(o.compress) if o.compress else None))
    with open(o.out, "wb") as f:
        f.write(nb)
    c, facts = verify(nb)
    print(json.dumps({"out": o.out, "bytes": len(nb), "checks": c, "all_ok": all(c.values()), **facts}, indent=1))
    return 0 if all(c.values()) else 2


def manifest_cli(paths, as_json=False):
    """`manifest`: per zone MATCH / MISMATCH / LAYOUT (extra u64 fields) / none; exit 2 if any zone is not MATCH + stock"""
    files = []
    for p in paths:
        if os.path.isdir(p):
            files += sorted(os.path.join(p, f) for f in os.listdir(p) if f.lower().endswith(".ff"))
        else:
            files.append(p)
    if not have_xxhash():
        sys.exit(NO_XXHASH)
    rows, bad = [], 0
    for f in files:
        try:
            r = manifest_check_file(f)
        except (BadZone, OSError, struct.error) as e:
            r = {"file": f, "error": str(e)}
        m = r.get("manifest")
        r["verdict"] = ("ERROR" if "error" in r else "none" if m is None else
                        "MISMATCH" if not (m["size_ok"] and m["checksum_ok"]) else "LAYOUT" if not m["stock_layout"] else "MATCH")
        bad += r["verdict"] in ("MISMATCH", "LAYOUT", "ERROR")
        rows.append(r)
        if not as_json:
            extra = " extra u64 %s" % m["extra"] if m and m["extra"] else ""
            print("%-8s %s%s" % (r["verdict"], os.path.basename(f), (" stored %s computed %s" % (m["stored"], m["computed"]) if m and r["verdict"] != "MATCH" else "") + extra))
    summary = {v: sum(1 for r in rows if r["verdict"] == v) for v in ("MATCH", "MISMATCH", "LAYOUT", "none", "ERROR")}
    if as_json:
        print(json.dumps({"summary": summary, "zones": rows}, indent=1))
    else:
        print(json.dumps(summary))
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
