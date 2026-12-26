"""Tests for bo7_ff_listing.py -- synthetic data ONLY.

No real game fastfiles, no game assets, no BO7. Every .ff here is built
in-memory by build_ff() from invented bytes, following the container layout
in bo7_ff_reader.py (0xE0 header, IWC marker, 8-byte compression header,
12-byte block headers). The LZ4 tests also cross-check the pure-Python
decoder against the third-party `lz4` package when it is installed; when it
is not, those cross-checks are skipped (the hand-built vectors still run).

Run:  py -3.12 -I test_bo7_ff_listing.py        (or: python3 -m unittest -v)
"""
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bo7_ff_listing as ff

try:
    import lz4.block as _lz4_block
    HAS_LZ4_PKG = True
except ImportError:
    _lz4_block = None
    HAS_LZ4_PKG = False

try:
    from compression import zstd as _zstd
    HAS_ZSTD = True
except ImportError:
    _zstd = None
    HAS_ZSTD = False


# ---------------------------------------------------------------------------
# Synthetic .ff builder (layout mirrors bo7_ff_reader.py @ c2f86e7 / 700d62e)
# ---------------------------------------------------------------------------
def build_ff(comp, chunk_pairs):
    """chunk_pairs: list of (compressed_bytes, uncompressed_len)."""
    total = sum(us for _cs, us in chunk_pairs)
    header = bytearray(0xE0)
    struct.pack_into("<Q", header, 0, ff.IW_FF_MAGIC)
    struct.pack_into("<IIII", header, 8, 0x19, 0x01, 0, 0xE0)
    struct.pack_into("<Q", header, 0x38, total)
    struct.pack_into("<Q", header, 0x40, 0)
    body = bytearray(header)
    body += struct.pack("<I", ff.IWC)
    body += bytes(7) + bytes([comp])          # 8-byte compression header
    for cs, us in chunk_pairs:
        body += struct.pack("<III", len(cs), us, 0)
        body += cs
        body += b"\x00" * ((-len(cs)) % 4)    # blocks are 4-byte aligned
    body += struct.pack("<III", 0, 0, 0)      # terminator block
    return bytes(body)


def zlib_chunks(*raws, level=9):
    return [(zlib.compress(r, level), len(r)) for r in raws]


def raw_deflate_chunks(*raws):
    out = []
    for r in raws:
        co = zlib.compressobj(9, zlib.DEFLATED, -15)
        out.append((co.compress(r) + co.flush(), len(r)))
    return out


# ---------------------------------------------------------------------------
# Compression
# ---------------------------------------------------------------------------
class TestZlib(unittest.TestCase):
    def test_zlib_size_roundtrip(self):
        raw = (b"Blackwing Station test zone. " * 40) + bytes(range(256)) * 4
        data = build_ff(2, zlib_chunks(raw, raw[::-1]))
        zone = ff.decompress_zone(data)
        self.assertEqual(zone["compression"], 2)
        self.assertEqual(zone["compression_name"], "zlib_size")
        self.assertEqual(zone["raw"], raw + raw[::-1])
        self.assertEqual(zone["blocks"][0]["note"], "")

    def test_zlib_speed_roundtrip(self):
        raw = b"speed variant decodes with the same codec. " * 100
        zone = ff.decompress_zone(build_ff(3, zlib_chunks(raw, level=1)))
        self.assertEqual(zone["compression_name"], "zlib_speed")
        self.assertEqual(zone["raw"], raw)

    def test_zlib_raw_deflate_fallback(self):
        raw = b"raw deflate block, no zlib wrapper. " * 30
        zone = ff.decompress_zone(build_ff(2, raw_deflate_chunks(raw)))
        self.assertEqual(zone["raw"], raw)
        self.assertEqual(zone["blocks"][0]["note"], "raw-deflate-fallback")

    def test_zlib_garbage_is_named_error(self):
        bad = build_ff(2, [(b"this is not a zlib stream at all", 64)])
        with self.assertRaises(ff.FastfileError) as cm:
            ff.decompress_zone(bad)
        self.assertIn("zlib", str(cm.exception))
        self.assertIn("2", str(cm.exception))

    def test_zlib_wrong_size_is_error(self):
        raw = b"size mismatch " * 10
        # Claim a larger uncompressed size than the stream holds.
        bad = build_ff(2, [(zlib.compress(raw), len(raw) + 50)])
        with self.assertRaises(ff.FastfileError):
            ff.decompress_zone(bad)


class TestStored(unittest.TestCase):
    def test_stored_roundtrip(self):
        raw = b"stored block, nothing to decode." * 5
        zone = ff.decompress_zone(build_ff(1, [(raw, len(raw))]))
        self.assertEqual(zone["raw"], raw)


class TestLZ4Vectors(unittest.TestCase):
    """Hand-built LZ4 blocks; expected output computed by hand."""

    def test_literals_only(self):
        self.assertEqual(ff.lz4_block_decompress(bytes([0x50]) + b"hello", 5), b"hello")

    def test_simple_match(self):
        blk = bytes([0x40]) + b"abcd" + struct.pack("<H", 4)
        self.assertEqual(ff.lz4_block_decompress(blk, 8), b"abcdabcd")

    def test_extended_literal_length(self):
        lit = b"0123456789abcdefghij"  # 20 bytes
        blk = bytes([0xF0, 5]) + lit
        self.assertEqual(ff.lz4_block_decompress(blk, 20), lit)

    def test_extended_match_length(self):
        # Token 0x2F: 2 literals, match-length nibble 15 + extra byte 1,
        # so the match is 15 + 1 + 4 = 20 bytes copied from offset 2.
        blk = bytes([0x2F]) + b"ab" + struct.pack("<H", 2) + bytes([1])
        self.assertEqual(ff.lz4_block_decompress(blk, 22), b"ab" * 11)

    def test_overlapping_match_offset_1(self):
        blk = bytes([0x10]) + b"a" + struct.pack("<H", 1)
        self.assertEqual(ff.lz4_block_decompress(blk, 5), b"a" * 5)

    def test_overlapping_match_extended(self):
        # token 0x1F: 1 literal, match nibble 15 + extra 0 -> match 19.
        blk = bytes([0x1F]) + b"a" + struct.pack("<H", 1) + bytes([0])
        self.assertEqual(ff.lz4_block_decompress(blk, 20), b"a" * 20)

    def test_zero_offset_is_error(self):
        blk = bytes([0x40]) + b"abcd" + struct.pack("<H", 0)
        with self.assertRaises(ff.LZ4Error):
            ff.lz4_block_decompress(blk, 8)

    def test_offset_before_start_is_error(self):
        blk = bytes([0x40]) + b"abcd" + struct.pack("<H", 99)
        with self.assertRaises(ff.LZ4Error):
            ff.lz4_block_decompress(blk, 8)

    def test_truncated_literals_is_error(self):
        with self.assertRaises(ff.LZ4Error):
            ff.lz4_block_decompress(bytes([0x50]) + b"hel", 5)

    def test_overrun_is_error(self):
        with self.assertRaises(ff.LZ4Error):
            ff.lz4_block_decompress(bytes([0x50]) + b"hello", 4)

    def test_short_output_is_error(self):
        with self.assertRaises(ff.LZ4Error):
            ff.lz4_block_decompress(bytes([0x50]) + b"hello", 6)

    def test_empty_block(self):
        self.assertEqual(ff.lz4_block_decompress(b"", 0), b"")

    def test_stored_fallback_off_by_default(self):
        src = bytes(range(16))  # not valid LZ4, length == expected size
        with self.assertRaises(ff.LZ4Error):
            ff.lz4_block_decompress(src, 16)
        self.assertEqual(ff.lz4_block_decompress(src, 16, allow_stored=True), src)

    def test_ff_container_lz4hc_and_lz4(self):
        raw = (b"lz4 block payload, repeated repeated repeated. " * 60)
        for comp in (4, 5):
            if HAS_LZ4_PKG:
                c = _lz4_block.compress(raw, store_size=False)
            else:
                # Fallback: literal-only block built by hand (token 0xF0 loop
                # is overkill here; use the decoder path via a stored-style
                # literal run through the test compressor below).
                c = _test_lz4_compress(raw)
            zone = ff.decompress_zone(build_ff(comp, [(c, len(raw))]))
            self.assertEqual(zone["raw"], raw)
            self.assertEqual(zone["compression"], comp)


def _test_lz4_compress(data):
    """Minimal LZ4 block compressor, TEST ONLY (not shipped behaviour).

    Greedy: emits literal runs and 4-byte matches found by a tiny hash of
    the last 4 bytes. Only used to build test vectors when the `lz4`
    package is absent; the decoder is validated against hand-built vectors
    and (when installed) the real `lz4` package either way.
    """
    out = bytearray()
    pos, lit_start = 0, 0
    n = len(data)
    table = {}
    while pos < n:
        match = None
        if pos + 4 <= n:
            key = data[pos:pos + 4]
            prev = table.get(key)
            if prev is not None and pos - prev <= 65535:
                # Measure the match.
                end = pos + 4
                while end < n and data[end] == data[end - (pos - prev)] and end - pos < 65535:
                    end += 1
                if end - pos >= 4:
                    match = (prev, end - pos)
            table[key] = pos
        if match is None:
            pos += 1
            continue
        off_pos, mlen = match
        lit_len = pos - lit_start
        token = bytearray()
        ml = mlen - 4
        tok_lit = min(lit_len, 15)
        tok_match = min(ml, 15)
        token.append((tok_lit << 4) | tok_match)
        if lit_len >= 15:
            rem = lit_len - 15
            while rem >= 255:
                token.append(255)
                rem -= 255
            token.append(rem)
        out += token
        out += data[lit_start:pos]
        out += struct.pack("<H", pos - off_pos)
        if ml >= 15:
            rem = ml - 15
            while rem >= 255:
                out.append(255)
                rem -= 255
            out.append(rem)
        pos += mlen
        lit_start = pos
    # Trailing literals (last sequence).
    lit_len = n - lit_start
    token = bytearray()
    token.append(min(lit_len, 15) << 4)
    if lit_len >= 15:
        rem = lit_len - 15
        while rem >= 255:
            token.append(255)
            rem -= 255
        token.append(rem)
    out += token
    out += data[lit_start:]
    return bytes(out)


class TestLZ4Oracle(unittest.TestCase):
    @unittest.skipUnless(HAS_LZ4_PKG, "lz4 package not installed; hand vectors still cover the decoder")
    def test_decoder_matches_lz4_package(self):
        import random
        rnd = random.Random(20261201)
        payloads = [
            b"",
            b"a",
            b"a" * 1000,
            b"abcdefgh" * 200,
            bytes(rnd.randrange(256) for _ in range(5000)),
            (b"The quick brown fox jumps over the lazy dog. " * 300),
            bytes((i * 7 + 3) % 251 for i in range(10000)),
        ]
        for raw in payloads:
            if not raw:
                continue
            c = _lz4_block.compress(raw, store_size=False)
            mine = ff.lz4_block_decompress(c, len(raw))
            ref = _lz4_block.decompress(c, uncompressed_size=len(raw))
            self.assertEqual(mine, ref)
            self.assertEqual(mine, raw)

    def test_test_compressor_roundtrips_through_decoder(self):
        import random
        rnd = random.Random(7)
        raw = (b"pattern-0123456789 " * 50) + bytes(rnd.randrange(256) for _ in range(200))
        c = _test_lz4_compress(raw)
        self.assertEqual(ff.lz4_block_decompress(c, len(raw)), raw)


class TestUnsupported(unittest.TestCase):
    def test_oodle_without_dll_is_named(self):
        raw = b"oodle block bytes"
        bad = build_ff(6, [(raw, 64)])
        with self.assertRaises(ff.UnsupportedCompressionError) as cm:
            ff.decompress_zone(bad)
        self.assertEqual(cm.exception.comp, 6)
        self.assertIn("kraken_size", str(cm.exception))
        self.assertIn("oodle", str(cm.exception).lower())

    def test_unknown_type_is_named(self):
        bad = build_ff(0x99, [(b"xx", 2)])
        with self.assertRaises(ff.UnsupportedCompressionError) as cm:
            ff.decompress_zone(bad)
        self.assertEqual(cm.exception.comp, 0x99)
        self.assertIn("153", str(cm.exception))

    def test_zstd_without_py314_is_named(self):
        if HAS_ZSTD:
            self.skipTest("this Python has compression.zstd; zstd path tested below")
        bad = build_ff(0x12, [(b"xx", 2)])
        with self.assertRaises(ff.UnsupportedCompressionError) as cm:
            ff.decompress_zone(bad)
        self.assertIn("3.14", str(cm.exception))

    @unittest.skipUnless(HAS_ZSTD, "needs Python 3.14+ compression.zstd")
    def test_zstd_roundtrip(self):
        raw = b"zstd payload " * 100
        zone = ff.decompress_zone(build_ff(0x12, [(_zstd.compress(raw), len(raw))]))
        self.assertEqual(zone["raw"], raw)


class TestContainerErrors(unittest.TestCase):
    def test_bad_magic(self):
        with self.assertRaises(ff.FastfileError):
            ff.decompress_zone(b"\x00" * 0x200)

    def test_no_iwc_marker(self):
        header = bytearray(0xE0)
        struct.pack_into("<Q", header, 0, ff.IW_FF_MAGIC)
        struct.pack_into("<IIII", header, 8, 0x19, 0x01, 0, 0xE0)
        with self.assertRaises(ff.FastfileError) as cm:
            ff.decompress_zone(bytes(header) + b"\x00" * 64)
        self.assertIn("IWC", str(cm.exception))

    def test_wrong_header_version(self):
        header = bytearray(0xE0)
        struct.pack_into("<Q", header, 0, ff.IW_FF_MAGIC)
        struct.pack_into("<IIII", header, 8, 0x18, 0x01, 0, 0xE0)
        with self.assertRaises(ff.FastfileError):
            ff.decompress_zone(bytes(header) + b"\x00" * 64)

    def test_truncated_block(self):
        body = bytearray(build_ff(1, [(b"abc", 3)]))
        # Cut 14 bytes off the end: the 12-byte terminator, the pad byte and
        # the last byte of the block's data, so the block header promises
        # 3 bytes that are no longer in the file.
        del body[-14:]
        with self.assertRaises(ff.FastfileError):
            ff.decompress_zone(bytes(body))


class TestAssetListing(unittest.TestCase):
    ZONE = (b"\x00\x01\x02\xff"
            b"xmodel/p7_barrel\x00"
            b"material/metal_iron\x00"
            b"ab\x00"
            b"some log line here\x00"
            b"\xfe\xfd binary \x00\x01\x02"
            b"image/sky_night\x00"
            b"xmodel/p7_barrel\x00")  # duplicate on purpose

    def test_strings_found_with_offsets(self):
        hits = ff.scan_strings(self.ZONE)
        texts = [h["text"] for h in hits]
        self.assertIn("xmodel/p7_barrel", texts)
        self.assertIn("material/metal_iron", texts)
        self.assertIn("some log line here", texts)
        self.assertNotIn("ab", texts)  # below min_len=4
        off = next(h["offset"] for h in hits if h["text"] == "material/metal_iron")
        self.assertEqual(self.ZONE[off:off + 19], b"material/metal_iron")

    def test_listing_groups_are_heuristic_not_types(self):
        listing = ff.list_assets(self.ZONE)
        self.assertTrue(listing["asset_table_format"].startswith("UNKNOWN"))
        self.assertEqual(sorted(listing["by_first_segment"]),
                         ["image", "material", "xmodel"])
        self.assertEqual(listing["counts"]["path_like"], 4)  # incl. duplicate
        self.assertEqual(len(listing["strings"]), 6)

    def test_empty_zone(self):
        listing = ff.list_assets(b"")
        self.assertEqual(listing["counts"], dict(bytes=0, strings=0, path_like=0, first_segments=0))

    def test_min_len_respected(self):
        hits = ff.scan_strings(b"abcd\x00abc\x00abcde\x00", min_len=5)
        self.assertEqual([h["text"] for h in hits], ["abcde"])

    def test_load_type_names(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"names": {"4": "xmodel", "5": "material", "bad": "nope"}}, f)
            path = f.name
        try:
            self.assertEqual(ff.load_type_names(path), {4: "xmodel", 5: "material"})
        finally:
            os.unlink(path)

    def test_load_type_names_missing_file(self):
        with self.assertRaises(ff.FastfileError):
            ff.load_type_names("/nonexistent/types.json")


class TestCLI(unittest.TestCase):
    def test_probe_and_list_end_to_end(self):
        raw = b"xmodel/p7_barrel\x00material/metal_iron\x00" + b"z" * 500
        data = build_ff(2, zlib_chunks(raw))
        with tempfile.TemporaryDirectory() as d:
            ffpath = os.path.join(d, "synthetic.ff")
            outpath = os.path.join(d, "report.json")
            with open(ffpath, "wb") as f:
                f.write(data)
            mod = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bo7_ff_listing.py")
            r = subprocess.run([sys.executable, "-I", mod, "probe", ffpath],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("zlib_size", r.stdout)
            r = subprocess.run([sys.executable, "-I", mod, "list", ffpath, "--out", outpath],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(outpath, encoding="utf-8") as f:
                report = json.load(f)
            texts = [s["text"] for s in report["listing"]["strings"]]
            self.assertIn("xmodel/p7_barrel", texts)
            self.assertTrue(report["listing"]["asset_table_format"].startswith("UNKNOWN"))

    def test_list_decompressed_input(self):
        with tempfile.TemporaryDirectory() as d:
            decpath = os.path.join(d, "synthetic.dec")
            with open(decpath, "wb") as f:
                f.write(b"image/sky_night\x00plain text here\x00")
            mod = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bo7_ff_listing.py")
            r = subprocess.run([sys.executable, "-I", mod, "list", decpath, "--decompressed",
                                "--show-strings"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("image/sky_night", r.stdout)

    def test_unsupported_compression_exits_named(self):
        data = build_ff(6, [(b"oodle bytes", 64)])
        with tempfile.TemporaryDirectory() as d:
            ffpath = os.path.join(d, "synthetic.ff")
            with open(ffpath, "wb") as f:
                f.write(data)
            mod = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bo7_ff_listing.py")
            r = subprocess.run([sys.executable, "-I", mod, "list", ffpath],
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("compression 6 (kraken_size)", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
