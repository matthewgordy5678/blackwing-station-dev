"""bo7_ff_listing.py -- read-only BO7 fastfile listing (offline research tooling).

Lists what a BO7 fastfile (.ff, IW header version 0x19) contains, WITHOUT
touching BO7, without loading anything into the game, without writing
fastfiles or packing assets.

THIS DOES NOT MAKE BO7 LOAD BO3 MODELS, CHARACTERS OR WEAPONS IN-GAME.
There is no supported model/character/weapon loader in Kronos v1.42, and
this tool does not create one. It only reads fastfile containers offline so
the team can see which compression a zone uses and which asset-name strings
a decompressed zone contains.

What it does
------------
1. Container: parses the 0xE0-byte DB_FFHeader (version 0x19), finds the
   "\\x02IWC" marker, skips the signed-file header when present, and walks
   the 12-byte block headers -- the same layout as tools_src/tools/re/
   bo7_ff_reader.py (dev repo, commits c2f86e7 / 700d62e, identical file in
   both). The container code here mirrors that reader so this module works
   standalone; the patch in patches/ wires the new decoders into the repo
   reader instead, so the repo keeps a single copy.
2. Decompression -- compression ids are the ones in bo7_ff_reader.COMP_NAMES
   and in atian-cod-tools' fastfile_data_iw.cpp (GetFastFileCompression-
   Algorithm), which maps each id to a real codec:
       1  none/stored  -- handled (was already handled)
       2  zlib_size    -- handled NOW, stdlib zlib (COMP_ZLIB, window 15)
       3  zlib_speed   -- handled NOW, stdlib zlib (same codec; the
                          size/speed difference is only a compression level)
       4  lz4hc        -- handled NOW, pure-Python LZ4 block decoder below
       5  lz4          -- handled NOW, same decoder (COMP_LZ4 in both cases;
                          LZ4_decompress_safe on a raw LZ4 block)
       6,7,0xC-0x11 Oodle (kraken/leviathan/mermaid/selkie)
                        -- NOT handled without the game's own oo2core DLL,
                          loaded read-only via --oodle (unchanged behaviour)
       0x12,0x13 zstd  -- handled only on Python 3.14+ (compression.zstd);
                          on older Pythons this raises Unsupported-
                          CompressionError naming the type, never silently
                          skips the file
       anything else    -- UnsupportedCompressionError naming the type
   A block whose decompressed length does not match its header is an error,
   never a silent truncation.
3. Asset listing -- BEST EFFORT, with a documented limit (see README.md):
   no verified BO7 asset-table layout exists in the dev repo. The repo's
   readers decompress a zone to raw bytes and stop; the per-type loader
   tables live in GrayWolf zonekit profiles (types.json) on the owner's PC,
   not in the repo, and even acts parses a decompressed zone by hooking the
   game's own loader rather than from a documented on-disk table. So this
   module does NOT pretend to parse an XAsset table. It lists the
   printable-ASCII strings inside the decompressed zone (with file offsets),
   groups path-like strings by first path segment as a *heuristic*, and can
   load a zonekit types.json (type id -> type name) so a future verified
   entry parser can map ids to names. If you need a true asset table, see
   README.md "What is still missing" -- it needs the owner's PC, not more
   guessing here.

Usage (run with -I, stdlib only):
  py -3.12 -I bo7_ff_listing.py probe <file.ff>
  py -3.12 -I bo7_ff_listing.py list <file.ff> [--oodle <oo2core_8_win64.dll>] [--out report.json]
  py -3.12 -I bo7_ff_listing.py list <file.dec> --decompressed [--types types.json]

Read-only: the input file is never modified. The only file this tool ever
writes is the JSON report named by --out. No game files are included and
the tests use synthetic data only -- never a real game fastfile.
"""
import argparse
import json
import os
import re
import struct
import sys
import zlib

# ---------------------------------------------------------------------------
# Container constants (mirror bo7_ff_reader.py @ c2f86e7 / 700d62e)
# ---------------------------------------------------------------------------
IW_FF_MAGIC = 0x3030310066665749          # "IWff?100", byte 5 = platform letter
IW_FF_MASK = 0xFFFFFF00FFFFFFFF
IWC = 0x43574902                          # "\x02IWC"
IWFF = 0x66665749                         # "IWff"
COMP_NAMES = {1: "none", 2: "zlib_size", 3: "zlib_speed", 4: "lz4hc", 5: "lz4", 6: "kraken_size",
              7: "kraken_speed", 0xC: "leviathan_size", 0xD: "leviathan_speed", 0xE: "mermaid_size",
              0xF: "mermaid_speed", 0x10: "selkie_size", 0x11: "selkie_speed", 0x12: "zstd_size",
              0x13: "zstd_speed"}
OODLE = {6, 7, 0xC, 0xD, 0xE, 0xF, 0x10, 0x11}
ZLIB_COMPS = {2, 3}
LZ4_COMPS = {4, 5}
ZSTD_COMPS = {0x12, 0x13}

# The BO7 asset-table layout is NOT verified (see module docstring). This
# flag exists so no caller can mistake the string scan for a real table.
ASSET_TABLE_FORMAT = "UNKNOWN -- not determinable from the dev repo or synthetic data alone"


class FastfileError(ValueError):
    """Any failure reading/listing a fastfile. Messages always name the cause."""


class UnsupportedCompressionError(FastfileError):
    """A block uses a compression this tool cannot decode. Never a silent skip."""

    def __init__(self, comp, reason):
        self.comp = comp
        self.name = COMP_NAMES.get(comp, "unknown")
        super().__init__("compression %d (%s) not handled: %s" % (comp, self.name, reason))


class LZ4Error(FastfileError):
    """A raw LZ4 block is malformed, truncated, or decodes to the wrong size."""


# ---------------------------------------------------------------------------
# Pure-Python LZ4 block decoder (raw block format, as LZ4_decompress_safe
# consumes it -- NOT the LZ4 frame format, which has a magic + headers).
#
# Block format (one sequence after another until the input is exhausted):
#   token byte: high nibble = literal length, low nibble = match length - 4
#   a nibble of 15 means "15 + extra bytes, each 255 continues the count"
#   literals, then (except possibly the last sequence) a 2-byte little-endian
#   match offset and a match of (low nibble + 4 + extra) bytes copied from
#   `offset` bytes back in the output (overlapping copies repeat the pattern).
# No stdlib LZ4 exists, but the block format is small enough to implement
# exactly; it is verified against the `lz4` package and hand-built vectors
# in test_bo7_ff_listing.py. The shipped module never imports `lz4`.
# ---------------------------------------------------------------------------
def _lz4_read_length(src, pos, first):
    """Read an LZ4 extended length: `first` is the nibble; extra 255-bytes add on."""
    length = first
    if first == 15:
        while True:
            if pos >= len(src):
                raise LZ4Error("truncated LZ4 block in extended length")
            b = src[pos]
            pos += 1
            length += b
            if b != 255:
                break
    return length, pos


def lz4_block_decompress(src, expected_len, *, allow_stored=False):
    """Decompress one raw LZ4 block to exactly `expected_len` bytes.

    Raises LZ4Error on any malformed, truncated, or wrong-sized input.
    If `allow_stored` is true and the input cannot be decoded as LZ4 but is
    exactly `expected_len` bytes long, the input is returned unchanged (a
    stored-raw block); otherwise a decode failure is an error. The default
    is False: fail loudly rather than guess that a block is stored.
    """
    src = bytes(src)
    if expected_len == 0:
        if src:
            raise LZ4Error("LZ4 block: expected 0 bytes, got %d input bytes" % len(src))
        return b""
    try:
        return _lz4_block_decompress_inner(src, expected_len)
    except LZ4Error:
        if allow_stored and len(src) == expected_len:
            return src
        raise


def _lz4_block_decompress_inner(src, expected_len):
    out = bytearray()
    pos = 0
    while pos < len(src):
        token = src[pos]
        pos += 1
        lit_len, pos = _lz4_read_length(src, pos, token >> 4)
        if pos + lit_len > len(src):
            raise LZ4Error("truncated LZ4 block in literals (need %d, have %d)"
                           % (lit_len, len(src) - pos))
        out += src[pos:pos + lit_len]
        pos += lit_len
        if len(out) > expected_len:
            raise LZ4Error("LZ4 block overruns expected size (%d > %d)"
                           % (len(out), expected_len))
        if pos >= len(src):
            break  # last sequence: literals only
        if pos + 2 > len(src):
            raise LZ4Error("truncated LZ4 block in match offset")
        offset = struct.unpack_from("<H", src, pos)[0]
        pos += 2
        if offset == 0:
            raise LZ4Error("LZ4 block has a zero match offset")
        if offset > len(out):
            raise LZ4Error("LZ4 match offset %d reaches before the start of the output (%d bytes)"
                           % (offset, len(out)))
        match_len, pos = _lz4_read_length(src, pos, token & 0x0F)
        match_len += 4
        if len(out) + match_len > expected_len:
            raise LZ4Error("LZ4 block overruns expected size (%d + %d > %d)"
                           % (len(out), match_len, expected_len))
        if offset >= match_len:
            # No overlap: one bulk copy.
            start = len(out) - offset
            out += out[start:start + match_len]
        else:
            # Overlapping copy: byte-by-byte so the pattern repeats.
            for _ in range(match_len):
                out.append(out[-offset])
    if len(out) != expected_len:
        raise LZ4Error("LZ4 block decoded to %d bytes, header says %d"
                       % (len(out), expected_len))
    return bytes(out)


# ---------------------------------------------------------------------------
# Per-block decompression
# ---------------------------------------------------------------------------
def _zlib_block_decompress(src, expected_len, comp):
    """zlib blocks (types 2/3): a standard zlib stream (window bits 15).

    atian-cod-tools maps both types to COMP_ZLIB with no window-bits flag,
    i.e. inflateInit2 window 15 -- the zlib wrapper, not raw deflate. A raw
    deflate stream (window -15) is tried as a fallback and reported in the
    note, because the BO1-remaster variant of this container is raw deflate
    and a mislabelled block should still be diagnosable, not silently lost.
    Returns (data, note) where note is "" or "raw-deflate-fallback".
    """
    try:
        data = zlib.decompress(src)
        note = ""
    except zlib.error:
        try:
            data = zlib.decompress(src, -15)
            note = "raw-deflate-fallback"
        except zlib.error as e:
            raise FastfileError(
                "zlib block (compression %d, %s) failed to inflate as zlib or raw deflate: %s"
                % (comp, COMP_NAMES.get(comp, "?"), e))
    if len(data) != expected_len:
        raise FastfileError(
            "zlib block (compression %d, %s) inflated to %d bytes, header says %d"
            % (comp, COMP_NAMES.get(comp, "?"), len(data), expected_len))
    return data, note


def _zstd_block_decompress(src, expected_len, comp):
    """zstd blocks (types 0x12/0x13). Needs Python 3.14+ (compression.zstd)."""
    try:
        from compression import zstd
    except ImportError:
        raise UnsupportedCompressionError(
            comp, "zstd needs Python 3.14+ (compression.zstd); this Python is %s" % sys.version.split()[0])
    data = zstd.decompress(src)
    if len(data) != expected_len:
        raise FastfileError(
            "zstd block (compression %d, %s) decompressed to %d bytes, header says %d"
            % (comp, COMP_NAMES.get(comp, "?"), len(data), expected_len))
    return data


def decompress_block(comp, src, expected_len, oodle=None, *, allow_stored_lz4=False):
    """Decompress one fastfile block. Returns (data, note).

    `oodle` is a bo7_ff_reader.Oodle callable (or compatible) for the Oodle
    types; it is only consulted for those types. `note` is "" normally, or
    "raw-deflate-fallback" when a zlib block only inflated as raw deflate.
    Raises UnsupportedCompressionError (named type, never a silent skip) or
    FastfileError on a corrupt / wrong-sized block.
    """
    src = bytes(src)
    if comp == 1:
        if len(src) != expected_len:
            raise FastfileError("stored block is %d bytes, header says %d"
                                % (len(src), expected_len))
        return src, ""
    if comp in ZLIB_COMPS:
        return _zlib_block_decompress(src, expected_len, comp)
    if comp in LZ4_COMPS:
        try:
            return lz4_block_decompress(src, expected_len, allow_stored=allow_stored_lz4), ""
        except LZ4Error as e:
            raise FastfileError("LZ4 block (compression %d, %s): %s"
                                % (comp, COMP_NAMES.get(comp, "?"), e))
    if comp in ZSTD_COMPS:
        return _zstd_block_decompress(src, expected_len, comp), ""
    if comp in OODLE:
        if oodle is None:
            raise UnsupportedCompressionError(
                comp, "needs --oodle <oo2core_8_win64.dll> (the game's own Oodle DLL, read-only)")
        data = oodle(src, expected_len)
        if len(data) != expected_len:
            raise FastfileError("oodle block (compression %d, %s) returned %d bytes, header says %d"
                                % (comp, COMP_NAMES.get(comp, "?"), len(data), expected_len))
        return data, ""
    raise UnsupportedCompressionError(comp, "no decoder in this tool")


def decoder(comp, oodle=None, *, allow_stored_lz4=False):
    """Drop-in for bo7_ff_reader.decoder(): (src, expected_len) -> bytes.

    Raises UnsupportedCompressionError / FastfileError instead of exiting,
    so a caller can report the named failure instead of dying mid-listing.
    """
    def _dec(src, n):
        data, _note = decompress_block(comp, src, n, oodle, allow_stored_lz4=allow_stored_lz4)
        return data
    return _dec


# ---------------------------------------------------------------------------
# Container parsing (mirrors bo7_ff_reader.py @ c2f86e7 / 700d62e)
# ---------------------------------------------------------------------------
def parse_header(b):
    magic = struct.unpack_from("<Q", b, 0)[0]
    if magic & IW_FF_MASK != IW_FF_MAGIC:
        raise FastfileError("not an IWff fastfile")
    hv, xv, flags, file_size = struct.unpack_from("<IIII", b, 8)
    if hv != 0x19:
        raise FastfileError("header version 0x%x, this reader knows 0x19 (BO6/BO7)" % hv)
    size, preload = struct.unpack_from("<QQ", b, 0x38)
    blocks = list(struct.unpack_from("<16Q", b, 0x48))
    encrypted = struct.unpack_from("<I", b, 0xC8)[0]
    return dict(platform=chr(b[5]), header_version=hv, xfile_version=xv, flags=flags,
                file_size=file_size, size=size, preload_walk=preload, block_sizes=blocks,
                encrypted=encrypted)


def find_blocks(b):
    """Offset of the first block header, the compression id, whether the file is signed."""
    pos = b.find(struct.pack("<I", IWC), 0xE0)
    if pos < 0:
        raise FastfileError("no IWC marker")
    pos += 4
    secure = struct.unpack_from("<I", b, pos)[0] == IWFF
    if secure:
        pos += 0x4000 + 0x4000
    comp = b[pos + 7]
    return pos + 8, comp, secure


def iter_blocks(b, start, secure, expected):
    """Yield (index, data_offset, compressed_size, uncompressed_size) per block."""
    pos, n, total = start, 0, 0
    while pos + 12 <= len(b):
        if secure and (n & 0x1FF) == 0x1FF:
            pos += 0x4000
        if expected and total >= expected:
            break
        csize, usize, ctr = struct.unpack_from("<III", b, pos)
        if csize == 0:
            break
        data_at = pos + 12
        if data_at + csize > len(b):
            raise FastfileError("block %d is truncated (needs %d bytes at 0x%x, file is 0x%x)"
                                % (n, csize, data_at, len(b)))
        yield n, data_at, csize, usize
        total += usize
        pos = data_at + ((csize + 3) & ~3)
        n += 1


def decompress_zone(ff_bytes, oodle=None, *, allow_stored_lz4=False, limit_mb=0):
    """Decompress a whole .ff to its raw zone bytes.

    Returns a dict with the header, compression id/name, signed flag, the
    raw zone bytes, and one entry per block ({index, compressed, uncompressed,
    note}). `limit_mb` stops after that many output MB (probe use). Raises
    UnsupportedCompressionError / FastfileError -- never returns partial data
    pretending to be a whole zone.
    """
    b = bytes(ff_bytes)
    if len(b) < 0xE0:
        raise FastfileError("file is %d bytes, shorter than the 0xE0-byte fastfile header" % len(b))
    header = parse_header(b)
    start, comp, secure = find_blocks(b)
    blocks = list(iter_blocks(b, start, secure, header["size"]))
    limit = limit_mb << 20 if limit_mb else 0
    parts, written, info = [], 0, []
    for n, at, cs, us in blocks:
        data, note = decompress_block(comp, b[at:at + cs], us, oodle,
                                      allow_stored_lz4=allow_stored_lz4)
        parts.append(data)
        written += us
        info.append(dict(index=n, compressed=cs, uncompressed=us, note=note))
        if limit and written >= limit:
            break
    raw = b"".join(parts)
    if limit == 0 and written != header["size"]:
        raise FastfileError("decompressed 0x%x bytes, header says the zone is 0x%x"
                            % (written, header["size"]))
    return dict(header=header, compression=comp, compression_name=COMP_NAMES.get(comp, "?"),
                signed=secure, blocks=info, raw=raw)


# ---------------------------------------------------------------------------
# Asset listing -- BEST EFFORT (see module docstring). String scan only.
# ---------------------------------------------------------------------------
def scan_strings(data, min_len=4):
    """All printable-ASCII runs of >= min_len bytes: [{offset, text}].

    Asset names in a CoD zone are stored as strings, so this is the only
    format-independent way to list candidate names from a decompressed zone
    offline. These are CANDIDATE strings, not a verified asset table: a
    string can also be a log line, a path inside another asset's data, or
    binary that happens to be printable.
    """
    if min_len < 1:
        raise ValueError("min_len must be >= 1")
    pattern = rb"[\x20-\x7e]{%d,}" % min_len
    return [{"offset": m.start(), "text": m.group().decode("ascii")}
            for m in re.finditer(pattern, bytes(data))]


def is_path_like(text):
    """Heuristic: does this string look like an asset path (a/b, a.b, a\\b)?"""
    return ("/" in text or "\\" in text) and any(c.isalnum() for c in text)


def load_type_names(path):
    """Read a GrayWolf zonekit types.json: {"names": {"4": "xmodel", ...}}.

    Returns {type_id (int): type_name (str)}. The file lives on the owner's
    PC (C:\\Tools\\GrayWolf\\app\\zonekit\\profiles\\bo7\\types.json) and is
    NOT in the dev repo; this only maps ids to names for a future verified
    entry parser. Raises FastfileError if the file is unreadable.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        raise FastfileError("cannot read type-names file %s: %s" % (path, e))
    names = doc.get("names", doc if isinstance(doc, dict) else {})
    out = {}
    for k, v in names.items():
        try:
            out[int(k)] = str(v)
        except (TypeError, ValueError):
            continue
    return out


def list_assets(data, min_len=4, type_names=None):
    """Best-effort listing of a decompressed zone (see module docstring).

    Returns a dict:
      asset_table_format -- "UNKNOWN ..." (honest: no verified table layout)
      strings            -- [{offset, text}] candidate strings
      path_like          -- the subset that looks like an asset path
      by_first_segment   -- path-like strings grouped by first path segment
                            (a HEURISTIC grouping, not an asset type)
      type_names         -- the type id -> name map supplied, if any
      counts             -- totals
    """
    strings = scan_strings(data, min_len=min_len)
    paths = [s for s in strings if is_path_like(s["text"])]
    groups = {}
    for s in paths:
        first = re.split(r"[/\\]", s["text"], 1)[0]
        groups.setdefault(first, []).append(s)
    return dict(asset_table_format=ASSET_TABLE_FORMAT,
                strings=strings,
                path_like=paths,
                by_first_segment={k: [s["text"] for s in v] for k, v in sorted(groups.items())},
                type_names={str(k): v for k, v in sorted((type_names or {}).items())},
                counts=dict(bytes=len(data), strings=len(strings), path_like=len(paths),
                            first_segments=len(groups)))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _load_oodle(path):
    if not path:
        return None
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    try:
        from bo7_ff_reader import Oodle
    except ImportError:
        # Standalone copy: minimal ctypes wrapper, same call as bo7_ff_reader.
        import ctypes

        class Oodle:  # noqa: N801 - mirrors the repo reader's class name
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
    return Oodle(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read-only BO7 fastfile listing (offline).")
    ap.add_argument("cmd", choices=["probe", "list"])
    ap.add_argument("ff", help=".ff file, or a decompressed zone with --decompressed")
    ap.add_argument("--oodle", help="oo2core_8_win64.dll for Oodle-compressed zones")
    ap.add_argument("--decompressed", action="store_true",
                    help="input is already a decompressed zone, not a .ff container")
    ap.add_argument("--min-len", type=int, default=4, help="shortest string to list (default 4)")
    ap.add_argument("--types", help="GrayWolf zonekit types.json (type id -> name)")
    ap.add_argument("--out", help="write the listing as JSON to this file (only file written)")
    ap.add_argument("--limit-mb", type=int, default=0, help="list: stop decompressing after N MB")
    ap.add_argument("--allow-stored-lz4", action="store_true",
                    help="treat an undecodable LZ4 block whose stored size equals its "
                         "uncompressed size as stored raw data (see README)")
    ap.add_argument("--show-strings", action="store_true", help="print every candidate string")
    a = ap.parse_args(argv)
    with open(a.ff, "rb") as fh:
        blob = fh.read()
    type_names = load_type_names(a.types) if a.types else None
    if a.decompressed:
        zone = dict(header=None, compression=None, compression_name="decompressed-input",
                    signed=False, blocks=[], raw=blob)
    else:
        oodle = _load_oodle(a.oodle) if a.oodle else None
        zone = decompress_zone(blob, oodle, allow_stored_lz4=a.allow_stored_lz4,
                               limit_mb=a.limit_mb)
    if a.cmd == "probe":
        h = zone["header"]
        if h is None:
            print("decompressed input: 0x%x bytes" % len(blob))
        else:
            print("header: platform %s, version 0x%x, xfile 0x%x, size 0x%x, encrypted %d"
                  % (h["platform"], h["header_version"], h["xfile_version"], h["size"], h["encrypted"]))
            print("blocks start: compression %s (%s), signed %s, %d blocks, uncompressed 0x%x"
                  % (zone["compression"], zone["compression_name"], zone["signed"],
                     len(zone["blocks"]), sum(b["uncompressed"] for b in zone["blocks"])))
        return 0
    listing = list_assets(zone["raw"], min_len=a.min_len, type_names=type_names)
    report = dict(source=a.ff, decompressed_input=bool(a.decompressed),
                  compression=zone["compression"], compression_name=zone["compression_name"],
                  signed=zone["signed"], blocks=zone["blocks"], listing=listing)
    print("zone: 0x%x bytes, compression %s (%s), %d candidate strings (%d path-like, %d first segments)"
          % (len(zone["raw"]), zone["compression"], zone["compression_name"],
             listing["counts"]["strings"], listing["counts"]["path_like"],
             listing["counts"]["first_segments"]))
    print("asset table: %s" % ASSET_TABLE_FORMAT)
    for seg, names in listing["by_first_segment"].items():
        print("  %-24s %d" % (seg, len(names)))
    if a.show_strings:
        for s in listing["strings"]:
            print("  0x%08x %s" % (s["offset"], s["text"]))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
        print("wrote %s" % a.out)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except FastfileError as e:
        sys.exit("bo7_ff_listing: %s" % e)
