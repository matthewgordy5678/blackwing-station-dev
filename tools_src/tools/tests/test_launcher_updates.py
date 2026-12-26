"""Offline launcher tests. The --smoke-updates GUI check covers the system clipboard."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from io import BytesIO

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import bw_launcher_updates as u
import blackwing_validate as v


class Updates(unittest.TestCase):
    def test_request(self):
        with patch.object(u, "urlopen", return_value=BytesIO(b'{"tag_name":"v3","body":null}')) as get:
            self.assertEqual(u.fetch("https://github.com/test-owner/repo/releases")["body"], u.NO_NOTES)
            self.assertEqual(get.call_args.args[0].full_url, "https://api.github.com/repos/test-owner/repo/releases/latest")
            self.assertEqual(get.call_args.kwargs["timeout"], 5)
            with self.assertRaises(ValueError):
                u.fetch("https://github.com.evil.invalid/user/repo/releases")
            get.assert_called_once()

    def test_versions(self):
        self.assertEqual(u.state("v2.0", "2.0"), "same")
        self.assertEqual(u.state("dev (unfrozen)", "2.0"), "dev")
        self.assertEqual(u.state("v2", "v3"), "update")
        self.assertNotEqual(u.state("nightly", "nightly"), "same")

    def test_clipboard_options(self):
        raw = "BASE_DIR: C:/Private\nx | MOUNTED | READY | /opt/My Game | D:\\Tools\\extract.exe\n/home/user/data\n" + chr(96)*3
        self.assertEqual(u.build_summary_clipboard_text(raw, True, False), raw)
        safe = u.build_summary_clipboard_text(raw)
        self.assertTrue(safe.startswith(chr(96)*4+"text\n"))
        for word in ("Private", "Game", "Tools", "user"):
            self.assertNotIn(word, safe)

    def test_summary_never_writes_config_or_adapters(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            cfg = base/"launcher_config.json"
            cfg.write_text(json.dumps(dict(token="PRIVATE", releases_url="https://user:PRIVATE@github.com/a/b/releases")))
            adapters = base/"adapters.json"
            adapters.write_text('{"games":{"demo":{}}}')
            before = (cfg.read_bytes(), adapters.read_bytes())
            result = u.summary(base)
            self.assertNotIn("PRIVATE", result)
            self.assertIn("demo | NOT FOUND | NEEDS EXTRACTOR PATH", result)
            self.assertEqual((cfg.read_bytes(), adapters.read_bytes()), before)
            self.assertFalse((base/"exports").exists())

    def test_missing_and_merge(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"launcher_config.json"
            self.assertFalse(u._read(p).get("check_updates_on_startup", False))
            v.save_config(p, {"paths":{"a":"b"}, "other":42})
            initial = p.read_bytes()
            v.save_config(p, {"skipped_update_tag":"v3"})
            self.assertEqual(p.with_name(p.name+".bak").read_bytes(), initial)
            self.assertEqual(u._read(p), {"paths":{"a":"b"}, "other":42, "skipped_update_tag":"v3"})


if __name__ == "__main__":
    unittest.main()
