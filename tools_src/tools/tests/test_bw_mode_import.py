import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bw_mode_import as modes


class TestImport(unittest.TestCase):
    def read(self, text, ext="json"):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ("Raid." + ext)
            p.write_text(text, encoding="utf8")
            return modes.convert(p, lambda x: x)

    def test_json(self):
        rs, notes = self.read('{"rules":{"startingPoints":500,"pointsPerKill":12,"bossInterval":4,"exec":"ignored"}}')
        self.assertEqual(rs["blocks"]["economy"]["per_kill"],12)
        self.assertEqual(rs["blocks"]["waves"]["first"],4)
        self.assertFalse(rs["ship"])
        self.assertIn("rules.exec", str(notes))
        self.assertNotIn("ignored",str(rs))
        self.assertTrue(modes.blocks.preview(rs, rounds=8))

    def test_ini(self):
        rs,_ = self.read("[Game]\nStartingCash=1000\nRoundReward=30","ini")
        self.assertEqual(rs["blocks"]["economy"]["start"],1000)

    def test_cfg(self):
        rs,_ = self.read('mp_startmoney "800" // server\nmp_maxmoney 16000',"cfg")
        self.assertEqual(rs["blocks"]["economy"]["cap"],16000)

    def test_extinction(self):
        rs,_ = self.read("gamemode=extinction","ini")
        self.assertTrue(modes.blocks.ext_on(rs))

    def test_invalid(self):
        for text in ('{"exec":"anything"}','{"startingCash":-1}','{"bossInterval":0}',
                     '{"startMoney":1,"startingCash":2}','{"startingCash":1,"startingCash":2}',
                     '{"bossCount":1}', '{"mode":"extinction","startingPoints":0}','[]'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.read(text)
