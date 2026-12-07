# owner: Claude 10 (ALLEN-SALVAGE-141 ideas 1 + 2, 2026-12-07)
"""Tests for tools/bw_mods_ff_guard.py, its pre-live gate row (kino_prelive_check row "f mods .ff"), its Log Doctor finding, and
the 0x1338 crash code (rules.json + log_doctor_crash.norm_code). Temp folders only; the live mods folder is only READ, in
RealMods (24 x 0xE0 header bytes). Run from tools: py -3.12 -m unittest tests.test_mods_ff_guard_141"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import bw_mods_ff_guard as G  # noqa: E402
import kino_prelive_check as K  # noqa: E402
import log_doctor_crash as LDC  # noqa: E402

RULES = HERE.parent / "data" / "log_doctor" / "rules.json"
LIVE_MODS = Path(r"C:/BO7 Kronos/cod25/kronos/mods")
CLEAN = lambda ff: {"assets": 1, "refs": 0, "defs": 2, "undefined": {}, "walk_error": None}


def iwff(version=0x19, platform=b"a", tail=64):
    """a minimal DB_FFHeader: IWff<platform>100 + header version, padded to 0xE0, then some body bytes"""
    h = b"IWff" + platform + b"100" + struct.pack("<IIII", version, 0, 0, 0)
    return h + b"\0" * (0xE0 - len(h)) + b"\x01" * tail


class Base(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="mffg141_"))
        self.addCleanup(shutil.rmtree, self.t, True)
        self.mods = self.t / "kronos" / "mods"
        self.mods.mkdir(parents=True)
        self.mods_json = self.t / "kronos" / "mods.json"

    def mod(self, name, files):
        for rel, data in files.items():
            p = self.mods / name / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        return self.mods / name

    def enabled(self, d):
        self.mods_json.write_text(json.dumps({"enabled": d}), encoding="utf-8")


class CheckFile(Base):
    def one(self, data):
        p = self.t / "x.ff"
        p.write_bytes(data)
        return G.check_file(str(p))

    def test_real_header_ok(self):
        st, why = self.one(iwff())
        self.assertEqual(st, "OK")
        self.assertIn("IWffa100, header version 0x19", why)

    def test_allen_krn7_fails(self):
        st, why = self.one(b"KRN7" + b"\0" * 400)
        self.assertEqual(st, "FAIL")
        self.assertIn("starts with 'KRN7'", why)

    def test_empty_short_wrong_version_binary(self):
        self.assertIn("empty file", self.one(b"")[1])
        st, why = self.one(iwff()[:0x40])
        self.assertEqual((st, "truncated" in why), ("FAIL", True))
        st, why = self.one(iwff(version=0x18))
        self.assertEqual((st, "header version 0x18" in why), ("FAIL", True))
        st, why = self.one(b"\x00\xff\x10\x02" + b"\0" * 300)
        self.assertEqual((st, "00ff1002" in why), ("FAIL", True))

    def test_unreadable(self):
        self.assertEqual(G.check_file(str(self.t / "missing.ff"))[0], "FAIL")


class Scan(Base):
    def test_enabled_disabled_missing_key_nested(self):
        self.mod("good", {"mod.ff": iwff(), "map/zm_x.ff": iwff()})
        self.mod("allen_map", {"zone/cod25/allen_map.ff": b"KRN7" + b"\0" * 50})
        self.mod("off_bad", {"mod.ff": b"KRN7"})
        self.mod("nokey_bad", {"mod.ff": b"junk"})
        self.mod("no_ff", {"mod.json": b"{}"})
        self.enabled({"good": True, "allen_map": True, "off_bad": False})
        r = G.scan(str(self.mods), str(self.mods_json))
        self.assertEqual(r["result"], "FAIL")
        self.assertEqual(r["skipped_disabled"], ["off_bad"])
        bad = sorted(x["mod"] for x in r["rows"] if x["result"] == "FAIL")
        self.assertEqual(bad, ["allen_map", "nokey_bad"])                 # a missing key counts as ON
        self.assertEqual(r["files"], 4)
        self.assertIn("allen_map", G.summary(r))
        r_all = G.scan(str(self.mods), str(self.mods_json), include_disabled=True)
        self.assertIn("off_bad", [x["mod"] for x in r_all["rows"] if x["result"] == "FAIL"])

    def test_all_good_passes_and_extra_folder(self):
        self.mod("good", {"mod.ff": iwff()})
        self.enabled({"good": True})
        pkg = self.t / "staged" / "pkg"
        pkg.mkdir(parents=True)
        (pkg / "mod.ff").write_bytes(b"KRN7")
        self.assertEqual(G.scan(str(self.mods), str(self.mods_json))["result"], "PASS")
        r = G.scan(str(self.mods), str(self.mods_json), extra=[str(pkg)])
        self.assertEqual((r["result"], r["fail"]), ("FAIL", 1))

    def test_unreadable_mods_json_means_all_on(self):
        self.mod("bad", {"mod.ff": b"KRN7"})
        self.mods_json.write_text("{broken", encoding="utf-8")
        self.assertEqual(G.scan(str(self.mods), str(self.mods_json))["result"], "FAIL")

    def test_cli(self):
        self.mod("good", {"mod.ff": iwff()})
        self.enabled({"good": True})
        args = ["--mods-dir", str(self.mods), "--mods-json", str(self.mods_json)]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(G.main(args), 0)
        self.assertIn("MODS .FF GUARD  PASS", buf.getvalue())
        self.mod("allen_map", {"zone/cod25/allen_map.ff": b"KRN7xxxx"})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(G.main(args + ["--json"]), 1)
        self.assertEqual(json.loads(buf.getvalue())["fail"], 1)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(G.main(args + [str(self.t / "nope")]), 2)


class GateRow(Base):
    """kino_prelive_check row 'f mods .ff' (the gate fixture of test_kino_prelive_check, own copy)"""

    def pkg(self, name):
        p = self.t / "cand" / name
        p.mkdir(parents=True)
        (p / "mod.ff").write_bytes(b"FF" + name.encode())
        (p / "mod.json").write_text(json.dumps({"name": name, "zone_load": "per_map", "zone_maps": ["zm_sat_firefly"],
                                                "collision_tiles_off": []}), encoding="utf-8")
        return p

    def rows(self, pkg):
        return {r[0]: (r[1], r[2]) for r in K.gate(str(pkg), "ashes", mods_dir=str(self.mods), mods_json=str(self.mods_json),
                                                    scanner=CLEAN)}

    def test_enabled_krn7_mod_fails_the_gate(self):
        self.mod("bw_own_theater_00", {"mod.ff": iwff()})
        self.mod("allen_map", {"zone/cod25/allen_map.ff": b"KRN7" + b"\0" * 64})
        self.enabled({"bw_own_theater_00": True, "allen_map": True})
        rows = self.rows(self.pkg("bw_coll_probe3b"))
        self.assertEqual(rows["f mods .ff"][0], "FAIL")
        self.assertIn("allen_map", rows["f mods .ff"][1])
        self.assertIn("'KRN7'", rows["f mods .ff"][1])

    def test_disabled_krn7_mod_passes(self):
        self.mod("bw_own_theater_00", {"mod.ff": iwff()})
        self.mod("allen_map", {"zone/cod25/allen_map.ff": b"KRN7"})
        self.enabled({"bw_own_theater_00": True, "allen_map": False})
        rows = self.rows(self.pkg("bw_coll_probe3b"))
        self.assertEqual(rows["f mods .ff"][0], "PASS", rows["f mods .ff"])
        self.assertIn("installed mods in the plan", rows["f mods .ff"][1])

    def test_gate_row_uses_the_planned_mods_json(self):
        self.mod("bw_coll_probe_tp", {"mod.ff": b"KRN7"})
        self.assertEqual(G.gate_row({"enabled": {"bw_coll_probe_tp": False}}, str(self.mods))[1], "PASS")
        self.assertEqual(G.gate_row({"enabled": {"bw_coll_probe_tp": True}}, str(self.mods))[1], "FAIL")
        self.assertEqual(G.gate_row({"enabled": {}}, str(self.mods))[1], "FAIL")            # missing key = ON

    def test_candidate_krn7_fails_in_row_d_not_f(self):
        # row f reads installed mods only; a non-fastfile candidate is failed by row d's real reader (closed)
        p = self.pkg("bw_coll_probe3b")
        (p / "mod.ff").write_bytes(b"KRN7" + b"\0" * 64)
        self.enabled({})
        rows = {r[0]: (r[1], r[2]) for r in K.gate(str(p), "ashes", mods_dir=str(self.mods), mods_json=str(self.mods_json),
                                                    scanner=lambda ff: {"error": "%s SKIP not an IWff fastfile" % ff})}
        self.assertEqual(rows["f mods .ff"][0], "PASS")
        self.assertEqual(rows["d undefined refs"][0], "FAIL")


class LogDoctor(Base):
    def setUp(self):
        super().setUp()
        self.rules = json.loads(RULES.read_text(encoding="utf-8-sig"))

    def test_1338_entry_is_there_and_marked_tbd(self):
        e = self.rules["crash_codes"]["1338"]
        self.assertIn("TBD", e["cause"])
        self.assertIn("bw_mods_ff_guard.py", e["fix"])
        self.assertEqual(e["severity"], 100)

    def test_code_spellings(self):
        for code in ("1338", "0x1338", "0X1338", "00001338"):
            d = LDC.crash_diagnosis(code, self.rules)
            self.assertIsNotNone(d, code)
            self.assertIn("0x1338", d["kind"])
        self.assertEqual(LDC.crash_diagnosis("c0000005", self.rules)["kind"], "Access violation")   # unchanged
        self.assertEqual(LDC.crash_diagnosis("0xC0000005", self.rules)["kind"], "Access violation")
        self.assertIsNone(LDC.crash_diagnosis("0x1339", self.rules))
        self.assertEqual(LDC.norm_code("0x00001338"), "1338")
        self.assertEqual(LDC.code_of("CRASH code 0x1338 at 7ff6 (cod25-cod.exe+1)"), "0X1338")

    def ld(self):
        loader = importlib.machinery.SourceFileLoader("ld_141", str(HERE / "log_doctor.pyw"))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(mod)
        return mod

    def analyze(self, files, enabled):
        for name, fs in files.items():
            self.mod(name, fs)
        self.enabled(enabled)
        LD = self.ld()
        LD.MODS, LD.MODS_JSON = str(self.mods), str(self.mods_json)
        log = self.t / "poi_reg.log"
        log.write_text("---- 2026-12-07 13:00:00 pid 1234\nmods: 2 installed, 2 enabled\n", encoding="utf-8")
        return LD.analyze(str(log), crash_path=str(self.t / "none.txt"))

    def test_finding_for_a_krn7_mod(self):
        res = self.analyze({"good": {"mod.ff": iwff()}, "allen_map": {"zone/cod25/allen_map.ff": b"KRN7" + b"\0" * 50}},
                           {"good": True, "allen_map": True})
        self.assertEqual(res["mods_ff"], {"result": "FAIL", "files": 2, "fail": 1})
        p = [x for x in res["problems"] if "not a BO7 fastfile" in x["title"]]
        self.assertEqual(len(p), 1, res["problems"])
        self.assertIn("allen_map", p[0]["title"])

    def test_no_finding_when_all_good(self):
        res = self.analyze({"good": {"mod.ff": iwff()}}, {"good": True})
        self.assertEqual(res["mods_ff"]["result"], "PASS")
        self.assertFalse([x for x in res["problems"] if "not a BO7 fastfile" in x["title"]])


class RealMods(unittest.TestCase):
    def test_installed_mods_are_real_fastfiles(self):
        if not LIVE_MODS.is_dir():
            self.skipTest("no live mods folder")
        r = G.scan(str(LIVE_MODS), str(LIVE_MODS.parent / "mods.json"), include_disabled=True)
        self.assertEqual(r["result"], "PASS", G.summary(r))
        self.assertGreater(r["files"], 0)


if __name__ == "__main__":
    unittest.main()
