from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import bw_build_cache as cache  # noqa: E402


class IncrementalCacheTests(unittest.TestCase):
    def test_fingerprint_covers_source_stage_version_and_output_options(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source.bin"
            source.write_bytes(b"alpha")
            base = cache.fast_content_key(source, "models", "v1", {"lod": 2})
            self.assertNotEqual(base, cache.fast_content_key(source, "textures", "v1", {"lod": 2}))
            self.assertNotEqual(base, cache.fast_content_key(source, "models", "v2", {"lod": 2}))
            self.assertNotEqual(base, cache.fast_content_key(source, "models", "v1", {"lod": 1}))
            source.write_bytes(b"bravo")
            self.assertNotEqual(base, cache.fast_content_key(source, "models", "v1", {"lod": 2}))

    def test_second_build_uses_hash_verified_cache_and_keeps_output_identical(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "input.bin"
            output = root / "out" / "result.bin"
            source.write_bytes(b"source bytes")
            calls = []

            def build(src, dst):
                calls.append(1)
                Path(dst).parent.mkdir(parents=True, exist_ok=True)
                Path(dst).write_bytes(Path(src).read_bytes().upper())
                return {"built": True}

            first = cache.run_cached("asset", source, output, build, options={"quality": "fidelity"},
                                     cache_root=root / "cache")
            second = cache.run_cached("asset", source, output, build, options={"quality": "fidelity"},
                                      cache_root=root / "cache")
            self.assertFalse(first["cache_hit"])
            self.assertTrue(second["cache_hit"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(output.read_bytes(), b"SOURCE BYTES")
            self.assertEqual(second["output_sha256"], hashlib.sha256(output.read_bytes()).hexdigest())

    def test_tampered_cached_output_is_a_miss_and_is_rebuilt(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "input.bin"
            output = root / "output.bin"
            cache_root = root / "cache"
            source.write_bytes(b"abc")
            calls = []

            def build(src, dst):
                calls.append(1)
                Path(dst).write_bytes(Path(src).read_bytes() + b"!")

            first = cache.run_cached("world", source, output, build, cache_root=cache_root)
            cache_path = cache_root / f"world_{first['key']}.bin"
            cache_path.write_bytes(b"corrupted")
            output.unlink()
            second = cache.run_cached("world", source, output, build, cache_root=cache_root)
            self.assertFalse(second["cache_hit"])
            self.assertEqual(len(calls), 2)
            self.assertEqual(output.read_bytes(), b"abc!")

    def test_full_hash_detects_same_size_middle_edit_even_when_mtime_is_restored(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "large.bin"
            source.write_bytes(b"A" * 200_000)
            before_stat = source.stat()
            before = cache.fast_content_key(source, "light", "v1", full_hash=True)
            source.write_bytes(b"A" * 100_000 + b"B" + b"A" * 99_999)
            os.utime(source, ns=(before_stat.st_atime_ns, before_stat.st_mtime_ns))
            after = cache.fast_content_key(source, "light", "v1", full_hash=True)
            self.assertNotEqual(before, after)

    def test_refuses_source_overwrite_and_invalid_stage(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source.bin"
            source.write_bytes(b"safe")
            with self.assertRaisesRegex(ValueError, "must not overwrite"):
                cache.run_cached("asset", source, source, lambda *_: None, cache_root=Path(temp) / "cache")
            with self.assertRaisesRegex(ValueError, "stage must"):
                cache.fast_content_key(source, "../asset")

    def test_missing_output_is_not_cached(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.bin"
            source.write_bytes(b"safe")
            result = cache.run_cached("asset", source, root / "missing.bin", lambda *_: {"ok": True},
                                      cache_root=root / "cache")
            self.assertFalse(result["cache_hit"])
            self.assertFalse(result["cacheable"])
            self.assertFalse((root / "cache").exists())


if __name__ == "__main__":
    unittest.main()
