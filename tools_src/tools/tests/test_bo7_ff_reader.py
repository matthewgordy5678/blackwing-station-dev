import json
import struct
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
READER = REPO / "tools" / "re" / "bo7_ff_reader.py"
sys.path.insert(0, str(REPO / "tools" / "re"))
import bo7_ff_reader as ff  # noqa: E402


def make_fastfile(*, payload=b"abc", declared=None, comp=1, secure=False):
    declared = len(payload) if declared is None else declared
    data = bytearray(0xE0)
    struct.pack_into("<Q", data, 0, ff.IW_FF_MAGIC)
    struct.pack_into("<IIII", data, 8, 0x19, 1, 0, 0)
    struct.pack_into("<QQ", data, 0x38, declared, 0)
    data.extend(struct.pack("<I", ff.IWC))
    if secure:
        data.extend(struct.pack("<I", ff.IWFF))
        data.extend(b"\0" * (0x8000 - 4))
    data.extend(b"\0" * 7 + bytes([comp]))
    if payload:
        data.extend(struct.pack("<III", len(payload), len(payload), 0))
        data.extend(payload)
        data.extend(b"\0" * (-len(payload) % 4))
    data.extend(b"\0" * 12)
    return bytes(data)


class BO7FastfileReaderTests(unittest.TestCase):
    def test_valid_unsigned_container_reports_structure_only(self):
        report = ff.validate_container(make_fastfile())
        self.assertTrue(report["valid"], report["errors"])
        self.assertEqual(report["block_count"], 1)
        self.assertEqual(report["observed_uncompressed_bytes"], 3)
        self.assertEqual(report["compression_name"], "none")
        self.assertFalse(report["secure_header_present"])
        self.assertEqual(report["publisher_signature_validation"], "not_performed")
        self.assertEqual(report["runtime_loadability"], "not_tested")

    def test_valid_secure_framing_does_not_claim_signature_validity(self):
        report = ff.validate_container(make_fastfile(secure=True))
        self.assertTrue(report["valid"], report["errors"])
        self.assertTrue(report["secure_header_present"])
        self.assertEqual(report["publisher_signature_validation"], "not_performed")

    def test_short_and_wrong_headers_fail_cleanly(self):
        for data in (b"", b"x" * 0xDF):
            with self.subTest(length=len(data)):
                report = ff.validate_container(data)
                self.assertFalse(report["valid"])
                self.assertIn("truncated IWff header", report["errors"][0])
        bad_magic = bytearray(make_fastfile())
        bad_magic[0] ^= 0xFF
        self.assertIn("not an IWff fastfile", ff.validate_container(bad_magic)["errors"][0])
        bad_version = bytearray(make_fastfile())
        struct.pack_into("<I", bad_version, 8, 0x18)
        self.assertIn("header version", ff.validate_container(bad_version)["errors"][0])

    def test_missing_marker_truncated_compression_header_and_unknown_compression_fail(self):
        no_marker = bytearray(0xE0)
        struct.pack_into("<Q", no_marker, 0, ff.IW_FF_MAGIC)
        struct.pack_into("<I", no_marker, 8, 0x19)
        self.assertIn("no IWC marker", ff.validate_container(no_marker)["errors"][0])

        cut = bytearray(0xE0)
        struct.pack_into("<Q", cut, 0, ff.IW_FF_MAGIC)
        struct.pack_into("<I", cut, 8, 0x19)
        cut.extend(struct.pack("<I", ff.IWC) + b"\0\0")
        self.assertIn("truncated IWC compression header", ff.validate_container(cut)["errors"][0])

        unknown = ff.validate_container(make_fastfile(comp=0xFE))
        self.assertIn("unknown fastfile compression id", unknown["errors"][0])

    def test_truncated_secure_header_and_overrun_payload_fail(self):
        secure_cut = bytearray(0xE0)
        struct.pack_into("<Q", secure_cut, 0, ff.IW_FF_MAGIC)
        struct.pack_into("<I", secure_cut, 8, 0x19)
        secure_cut.extend(struct.pack("<I", ff.IWC) + struct.pack("<I", ff.IWFF) + b"x" * 100)
        self.assertIn("truncated secure header", ff.validate_container(secure_cut)["errors"][0])

        bad_payload = bytearray(make_fastfile())
        start, _, _ = ff.find_blocks(bad_payload)
        struct.pack_into("<I", bad_payload, start, 1000)
        report = ff.validate_container(bad_payload)
        self.assertFalse(report["valid"])
        self.assertIn("payload/alignment exceeds", " ".join(report["errors"]))

    def test_declared_uncompressed_size_must_match_block_total(self):
        under = ff.validate_container(make_fastfile(declared=4))
        over = ff.validate_container(make_fastfile(declared=2))
        self.assertFalse(under["valid"])
        self.assertIn("does not match header declaration", " ".join(under["errors"]))
        self.assertFalse(over["valid"])
        self.assertIn("exceed header declaration", " ".join(over["errors"]))

    def test_validate_cli_and_help_are_read_only_and_do_not_invoke_a_loader(self):
        with self.subTest("help"):
            result = subprocess.run([sys.executable, "-I", str(READER), "--help"],
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("validate", result.stdout)
            self.assertNotIn("Oodle", result.stdout)
        with self.subTest("validate report"):
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / "synthetic.ff"
                source.write_bytes(make_fastfile())
                result = subprocess.run([sys.executable, "-I", str(READER), "validate", str(source)],
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertTrue(report["valid"])
                self.assertEqual(report["publisher_signature_validation"], "not_performed")


if __name__ == "__main__":
    unittest.main()
