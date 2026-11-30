"""Tests for the Blackwing Voice Maker (tools\\voice_maker_core.py + bo3_vo_pack.py --plan/--hash + install_pack.ps1).

    py -3 tools\\tests\\test_voice_maker.py            all tests (the pack build converts with ffmpeg, ~10-30 s)
    py -3 tools\\tests\\test_voice_maker.py Quick      only the fast ones

Nothing touches the real data files, packs or the game: every test works on copies in a sandbox
(%TEMP% for data, E:\\zm_bo7_voices\\_vm_test_<pid> for packs because the builder refuses C:), deleted afterwards.
The install test points install_pack.ps1 at a sandbox Audio folder; while BO7 runs it must REFUSE.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import voice_maker_core as V  # noqa: E402

REAL = V.Paths()


def rd(p):
    with open(p, "rb") as f:
        return f.read()


def wr(path, text):
    with open(path, "w") as f:
        f.write(text)


def sandbox_paths(tmp, packs=None):
    data = os.path.join(tmp, "data")
    os.makedirs(os.path.join(data, "characters"), exist_ok=True)
    for f in ("bo7_vo_slots_real.json", "bo3_hero_vo_lines.json", "hero_vo_assign_real.json"):
        shutil.copy2(REAL.d(f), os.path.join(data, f))
    shutil.copy2(REAL.characters, os.path.join(data, "characters", "characters.json"))
    return V.Paths(data=data, packs=packs or REAL.packs, kronos_audio=os.path.join(tmp, "Audio"),
                   backups=os.path.join(tmp, "backups"), cache=os.path.join(tmp, "cache"))


class Quick(unittest.TestCase):
    # ---------------------------------------------------------------- hashes
    def test_hash_known_pairs(self):
        # pairs read from the game: the soundevent key of dx_op_bttl_promotionreact_<op>, and Kronos' own poi_reg.log
        # lines "audio: <name> -> <hash>" for named files (all 64 bits)
        known = {"dx_op_bttl_promotionreact_": 0x20D89C54A6C4D8BE,
                 "uin_cer_zm_squadvote_accept": 0xB917D1F507EA6148,
                 "bw_voice_test_luke": 0x9AF298FC9A928296,
                 "evt_boat_race_checkpoint": 0x7D3D5347DF7F1DD2,
                 "": 0xCBF29CE484222325}
        for s, h in known.items():
            self.assertEqual(V.fnv64(s), h, s)
        self.assertEqual(V.fnv64("UIN_CER_ZM_SquadVote_Accept"), 0xB917D1F507EA6148, "Kronos lower-cases the name")
        # the old tool's bug: acts / the banks print the value with bit 63 cleared, Kronos does not
        self.assertEqual(V.bank63(0xB917D1F507EA6148), 0x3917D1F507EA6148)
        self.assertNotEqual(V.bank63(V.fnv64("bw_voice_test_luke")), V.fnv64("bw_voice_test_luke"))
        self.assertEqual(V.kronos_name("8a65174e1ae2087f"), "hash_8a65174e1ae2087f.ogg")
        # continuing a key over the operator code = hashing prefix + code in one go
        self.assertEqual(V.fnv_continue(V.fnv64("dx_op_bttl_promotionreact_"), "carv"), V.fnv64("dx_op_bttl_promotionreact_carv"))

    def test_slot_data_hashes(self):
        sd = V.load_json(REAL.slots)
        n = top = 0
        for e in sd["events"]:
            key = int(e["key_fnv_prefix"], 16)
            for op, v in e["operators"].items():
                full = V.fnv_continue(key, op)
                self.assertEqual("%016x" % full, v["fnv64_full"], (e["conversation"], op))
                self.assertEqual("%016x" % V.bank63(full), v["alias_hash"], (e["conversation"], op))
                n += 1
                top += full >> 63
        self.assertGreater(n, 10000)
        self.assertGreater(top, n // 4, "about half of the slots have bit 63 set (the names differ there)")

    # ---------------------------------------------------------------- round trip
    def test_round_trip_no_changes(self):
        tmp = tempfile.mkdtemp(prefix="vm_rt_")
        try:
            p = sandbox_paths(tmp)
            before = {f: rd(f) for f in (p.assign, p.characters, p.slots, p.lines)}
            m = V.Model(p)
            self.assertEqual(m.assign_out_text(), V.read_text(p.assign), "assign file must come out byte-identical")
            self.assertEqual(m.chars_text, V.read_text(p.characters))
            pend = [x[0] for x in m.pending()]
            self.assertEqual(pend, [p.plan], "first start: only the new plan file is to be written")
            r = m.save(log=lambda s: None)
            self.assertTrue(r["ok"], r)
            for f, b in before.items():
                self.assertEqual(rd(f), b, "unchanged file was rewritten: " + f)
            plan1 = rd(p.plan)
            # load -> save with no changes -> identical
            m2 = V.Model(p)
            self.assertEqual(m2.pending(), [])
            r2 = m2.save(log=lambda s: None)
            self.assertEqual(r2["written"], [])
            self.assertEqual(rd(p.plan), plan1)
            self.assertEqual(m2.plan_text().encode("utf-8"), plan1)
            for f, b in before.items():
                self.assertEqual(rd(f), b)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_import_matches_built_packs(self):
        tmp = tempfile.mkdtemp(prefix="vm_im_")
        self.addCleanup(shutil.rmtree, tmp, True)
        m = V.Model(sandbox_paths(tmp))      # no plan file in the sandbox: imported from the built packs
        checked = 0
        for op in [o for o in m.plan["ops"] if m.ops[o]["selectable"]]:
            pk = m.pack_json(op)
            if not pk or pk.get("hero") != m.hero_of(op):
                continue
            idx = m.line_index[m.hero_of(op)]
            for f in pk["files"]:
                lid = m.plan["ops"][op]["slots"].get(f["alias_hash"])
                self.assertIsNotNone(lid, (op, f["alias_hash"]))
                self.assertEqual(os.path.normcase(idx[lid]["wav"]), os.path.normcase(f["wav"]), (op, f["alias_hash"]))
                checked += 1
        self.assertGreater(checked, 2000)

    # ---------------------------------------------------------------- edits
    def test_slot_edits_autofill_undo(self):
        tmp = tempfile.mkdtemp(prefix="vm_ed_")
        try:
            m = V.Model(sandbox_paths(tmp))
            op = "brie"
            snap = m.snapshot()
            c0 = m.coverage(op)
            self.assertEqual(c0["filled"], c0["slots"])
            self.assertIn("62 of 62 slots filled", m.coverage_text(op))
            slots = [s["alias"] for s in m.ops[op]["slots"]]
            for a in slots[:10]:
                m.set_slot(op, a, None)
            c1 = m.coverage(op)
            self.assertEqual(c1["empty"], 10)
            n = m.autofill(op, "any")
            self.assertEqual(n, 10)
            self.assertEqual(m.coverage(op)["empty"], 0)
            weak = m.clear_generic(op)
            self.assertEqual(m.coverage(op)["generic"], 0)
            self.assertEqual(m.coverage(op)["empty"], weak)
            m.autofill(op, "fit")       # good/close fits only: weak slots stay empty
            self.assertEqual(m.coverage(op)["generic"], 0)
            m.restore_snapshot(snap)
            self.assertEqual(m.plan_text(), V.Model(sandbox_paths(tmp)).plan_text())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_swap_heroes(self):
        tmp = tempfile.mkdtemp(prefix="vm_sw_")
        try:
            p = sandbox_paths(tmp)
            m = V.Model(p)
            m.save(log=lambda s: None)              # plan file first (first start)
            chars_before = V.read_text(p.characters)
            luke_rows = m.characters_linked("carv")
            vader_rows = m.characters_linked("weav")
            perk = "zm_general_perk_juggernog_use"
            a_c, a_w = m.ops["carv"]["by_conv"][perk], m.ops["weav"]["by_conv"][perk]
            luke_jugg = m.plan["ops"]["carv"]["slots"][a_c]
            snap = m.snapshot()
            msg = m.move_hero("carv", "weav")
            self.assertIn("Luke Skywalker now voices weav", msg)
            self.assertEqual(m.hero_of("weav"), "luke")
            self.assertEqual(m.hero_of("carv"), "vader")
            self.assertEqual(m.plan["ops"]["weav"]["slots"][a_w], luke_jugg, "the line follows the BO7 moment")
            self.assertEqual(m.characters_linked("weav"), luke_rows)
            self.assertEqual(m.characters_linked("carv"), vader_rows)
            row = next(r for r in m.assign_doc["assign"] if r["op"] == "weav")
            self.assertEqual((row["op_name"], row["hero"]), ("Weaver", "luke"))
            self.assertEqual(m.coverage("weav")["filled"], m.coverage("weav")["slots"])
            # undo = identical again
            m.restore_snapshot(snap)
            self.assertEqual(m.pending(), [])
            # swap + save: only the voice fields change in characters.json, CRLF layout of the assign file kept
            m.move_hero("carv", "weav")
            r = m.save(log=lambda s: None)
            self.assertTrue(r["ok"], r)
            self.assertEqual(set(r["written"]), {p.plan, p.assign, p.characters})
            a_txt = V.read_text(p.assign)
            self.assertIn("\r\n", a_txt)
            self.assertEqual(json.loads(a_txt), m.assign_doc)
            diff = [(x, y) for x, y in zip(chars_before.splitlines(), V.read_text(p.characters).splitlines()) if x != y]
            self.assertEqual(len(diff), len(luke_rows) + len(vader_rows))
            self.assertTrue(all('"voice"' in x for x, _ in diff))
            m2 = V.Model(p)
            self.assertEqual(m2.pending(), [])
            self.assertEqual(m2.hero_of("weav"), "luke")
            # backup was made and restore puts the files back
            n = m2.restore(m2.last_backup(), log=lambda s: None)
            self.assertGreaterEqual(n, 3)
            self.assertEqual(V.read_text(p.characters), chars_before)
            # move to a free operator and back
            m3 = V.Model(p)
            free = [o for o in m3.free_ops() if not m3.ops[o]["selectable"]][0]
            m3.move_hero("iris", free)
            self.assertIsNone(m3.hero_of("iris"))
            self.assertEqual(m3.hero_of(free), "ahsoka")
            self.assertIn("iris", m3.assign_doc["free_operators"])
            self.assertNotIn(free, m3.assign_doc["free_operators"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_merge_with_character_maker_save(self):
        """the Character Maker saved characters.json after we loaded: only our voice edits go onto its new file"""
        tmp = tempfile.mkdtemp(prefix="vm_mg_")
        try:
            p = sandbox_paths(tmp)
            m = V.Model(p)
            m.save(log=lambda s: None)
            luke_rows = [i for i, _ in m.characters_linked("carv")]
            m.move_hero("carv", "weav")
            doc = json.loads(V.read_text(p.characters))
            doc["heroes"][1]["row"]["desc"] = "edited by the Character Maker"
            V.write_text(p.characters, json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
            r = m.save(log=lambda s: None)
            self.assertTrue(r["ok"], r)
            out = json.loads(V.read_text(p.characters))
            self.assertEqual(out["heroes"][1]["row"]["desc"], "edited by the Character Maker")
            self.assertEqual([h["idx"] for h in out["heroes"] if h.get("voice") == "weav"], luke_rows)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ---------------------------------------------------------------- BO3
    def test_bo3_checks_find_dropped_silent_missing(self):
        tmp = tempfile.mkdtemp(prefix="vm_b3_")
        try:
            root = os.path.join(tmp, "bo3")
            for d in ("sound/aliases", "sound/zoneconfig", "sound_assets/zm_outbreak", "sheets", "map3/sheets"):
                os.makedirs(os.path.join(root, d), exist_ok=True)
            hdr = "Name,Behavior,Storage,FileSpec\n"
            rows = ["zmb_outbreak_vox_chr_tfu2_starkiller_01,,,zm_outbreak\\sk1.wav",
                    "zmb_outbreak_vox_quiet,,,zm_outbreak\\quiet.wav",
                    "zmb_outbreak_vox_gone,,,zm_outbreak\\nofile.wav"]
            wr(os.path.join(root, "sound/aliases/zm_outbreak_aliases.csv"), hdr + "\n".join(rows) + "\n")
            wr(os.path.join(root, "sound/zoneconfig/zm_battlefront_outbreak.szc"), 
                '{ "Name" : "zm_outbreak_aliases", "Filename" : "zm_outbreak_aliases.csv" }')
            import array
            import math
            for name, amp in (("sk1.wav", 9000), ("quiet.wav", 0)):
                with wave.open(os.path.join(root, "sound_assets/zm_outbreak", name), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(48000)
                    w.writeframes(array.array("h", [int(amp * math.sin(i / 7.0)) for i in range(24000)]).tobytes())
            line = lambda i, a, sp: {"id": i, "kind": "line", "event": "round_start", "speaker": sp, "file": "x.wav",
                                     "alias": a, "text": i, "film": "test"}
            wr(os.path.join(root, "sheets/voices.json"), json.dumps([line("a", "zmb_outbreak_vox_chr_tfu2_starkiller_01", "tfu2_starkiller"),
                       line("b", "zmb_outbreak_vox_quiet", "radio"), line("c", "zmb_outbreak_vox_gone", "radio"),
                       line("d", "zmb_outbreak_vox_norow", "radio")]))
            wr(os.path.join(root, "map3/sheets/voices.json"), json.dumps([line("a3", "zmb_outbreak_vox_chr_tfu2_starkiller_01", "tfu2_starkiller")]))
            # the 11-29 Thanksgiving bug: the strip sheet still dropped the TFU2 lines
            wr(os.path.join(root, "map3/zone_strip.json"), json.dumps({"sound_drop": ["zmb_outbreak_vox_chr_tfu2_\\w+"]}))
            b = V.BO3Voices(root, os.path.join(tmp, "cache"))
            probs = {(l["id"], l["map"]): " | ".join(p[1] for p in l["problems"]) for l in b.lines}
            self.assertEqual(probs[("a", "Blackwing + Mustafar")], "")
            self.assertIn("dropped from the Thanksgiving bank", probs[("a3", "Thanksgiving")])
            self.assertIn("silent WAV", probs[("b", "Blackwing + Mustafar")])
            self.assertIn("WAV file missing", probs[("c", "Blackwing + Mustafar")])
            self.assertIn("no alias row", probs[("d", "Blackwing + Mustafar")])
            self.assertIn("Starkiller", b.speaker_name("tfu2_starkiller"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_bo3_live_project_starkiller_fixed(self):
        tmp = tempfile.mkdtemp(prefix="vm_b3l_")
        try:
            b = V.BO3Voices(REAL.bo3, os.path.join(tmp, "cache"), scan_wavs=False)
            sk = [l for l in b.lines if l["speaker"] == "tfu2_starkiller" and l["map"] == "Thanksgiving"]
            self.assertGreater(len(sk), 0)
            self.assertEqual([l["id"] for l in sk if l["problems"]], [], "Starkiller must be heard on Thanksgiving (fixed 11-29)")
            self.assertTrue(all(c["lines"] <= c["cap"] for c in b.csvs))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Build(unittest.TestCase):
    """bo3_vo_pack.py build --plan --hash full into a temp folder, then install_pack.ps1 into a sandbox Audio folder"""

    def test_build_temp_and_install_sandbox(self):
        if not V.ffmpeg_exe():
            self.skipTest("ffmpeg not on PATH")
        tmp = tempfile.mkdtemp(prefix="vm_bd_")
        packs = r"E:\zm_bo7_voices\_vm_test_%d" % os.getpid()
        try:
            p = sandbox_paths(tmp, packs=packs)
            m = V.Model(p)
            op = "brie"
            slots = m.ops[op]["slots"]
            top = next(s for s in slots if int(s["full"], 16) >> 63)        # a slot whose two names differ
            empty = next(s for s in slots if s is not top)
            hero = m.hero_of(op)
            chosen = sorted(m.heroes[hero]["lines"], key=lambda l: l["id"])[0]
            m.set_slot(op, top["alias"], chosen["id"])
            m.set_slot(op, empty["alias"], None)
            self.assertTrue(m.save(log=lambda s: None)["ok"])
            logs = []
            r = m.build([op], log=logs.append)
            self.assertTrue(r["ok"], "%s\n%s" % (r, "\n".join(logs)))
            pk = m.pack_json(op)
            self.assertEqual(pk["hash_rule"], "full64")
            self.assertEqual(pk["empty_slots"], [empty["alias"]])
            folder = os.path.join(packs, op, pk["folder"])
            names = set(os.listdir(folder))
            self.assertEqual(len(names), len(slots) - 1)
            self.assertIn(V.kronos_name(top["full"]), names)
            self.assertNotIn(V.kronos_name(top["alias"]), names, "old 63-bit name must not be written")
            self.assertNotIn(V.kronos_name(empty["full"]), names)
            f = next(x for x in pk["files"] if x["alias_hash"] == top["alias"])
            self.assertEqual((f["line_id"], f["source"], f["file"]), (chosen["id"], "plan", V.kronos_name(top["full"])))
            for x in pk["files"]:
                self.assertEqual(x["file"], "hash_%s.ogg" % x["fnv64_full"])
            self.assertTrue(os.path.isfile(os.path.join(packs, "install_pack.ps1")))
            self.assertTrue(os.path.isfile(os.path.join(packs, "coverage.md")))
            # the preview path: built .ogg -> temp WAV Windows can play
            wav = V.Player(p.cache).as_wav(os.path.join(folder, V.kronos_name(top["full"])))
            with wave.open(wav) as w:
                self.assertGreater(w.getnframes(), 1000)
            # install into a sandbox Audio folder (never the real Kronos one)
            os.makedirs(p.kronos_audio, exist_ok=True)
            running = V.bo7_running()
            ri = m.install(op, target=p.kronos_audio, log=lambda s: None)
            code, out = m._ps(["-Op", op], p.kronos_audio)
            if running:
                self.assertFalse(ri["ok"])
                self.assertIn("BO7 is running", ri["error"])
                self.assertEqual(code, 1, out)
                self.assertIn("BO7 seems to be running", out, "install_pack.ps1 must see Kronos' cod25-cod.exe")
            else:
                self.assertTrue(ri["ok"], ri)
                self.assertEqual(code, 0, out)
                inst = m.installed(p.kronos_audio)
                self.assertEqual(inst[pk["folder"]]["files"], len(slots) - 1)
                self.assertEqual(inst[pk["folder"]]["rule"], "full")
                ru = m.uninstall(op, target=p.kronos_audio, log=lambda s: None)
                self.assertTrue(ru["ok"], ru)
                self.assertEqual(m.installed(p.kronos_audio), {})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            shutil.rmtree(packs, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
