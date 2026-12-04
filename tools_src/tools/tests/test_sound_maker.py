"""Tests for the Blackwing Music & Sound Maker (tools\\sound_maker_core.py).

    py -3 tools\\tests\\test_sound_maker.py      (~10 s; ffmpeg + acts.exe used when present)

Nothing touches the real Kronos folder, mod or data files: a sandbox in %TEMP% gets a copy of sounds.json and of
Assets\\Audio\\bw_menu_music; the BO7-running check is faked only inside the sandbox install test.
"""
import os
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import sound_maker_core as S  # noqa: E402
import voice_maker_core as V  # noqa: E402

REAL = S.Paths()
MENU = os.path.join(REAL.audio, "bw_menu_music", "hash_6526fc73ec97ec7a.ogg")
BO3 = os.path.expanduser(r"~\Desktop\zm_battlefront_outbreak\zm_battlefront_outbreak\sound_assets")
SONG = os.path.join(BO3, "zm_outbreak", "song_empire.wav")
CHIME = os.path.join(BO3, "zm_outbreak", "log_chime.wav")


class Box(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="bw_sm_test_")
        os.makedirs(os.path.join(self.d, "Audio"))
        os.makedirs(os.path.join(self.d, "data"))
        os.makedirs(os.path.join(self.d, "scripts"))
        shutil.copy2(REAL.sounds, os.path.join(self.d, "data"))
        if os.path.isfile(MENU):
            shutil.copytree(os.path.dirname(MENU), os.path.join(self.d, "Audio", "bw_menu_music"))
        self.p = S.Paths(audio=os.path.join(self.d, "Audio"), data=os.path.join(self.d, "data"),
                         backups=os.path.join(self.d, "backups"), mod_scripts=os.path.join(self.d, "scripts"),
                         store_dir=os.path.join(self.d, "store"), cache=os.path.join(self.d, "cache"))
        self._run = V.bo7_running
        V.bo7_running = lambda: []

    def tearDown(self):
        V.bo7_running = self._run
        shutil.rmtree(self.d, ignore_errors=True)

    def test_hashes(self):
        self.assertEqual("%016x" % V.fnv64("bw_voice_test_luke"), "9af298fc9a928296")  # poi_reg.log
        m = S.Model(self.p)
        self.assertEqual(m.target(m.slot("menu_music"))[1], "hash_6526fc73ec97ec7a.ogg")
        self.assertEqual(m.target(m.slot("round_start"))[1], "bw_snd_round_start.ogg")

    def test_refuses_while_bo7_runs(self):
        V.bo7_running = lambda: ["cod25-cod.exe"]
        r = S.Model(self.p).install("menu_music")
        self.assertFalse(r["ok"])
        self.assertIn("BO7 is running", r["error"])

    @unittest.skipUnless(os.path.isfile(MENU) and os.path.isfile(SONG) and V.ffmpeg_exe(), "needs menu music, BO3 song, ffmpeg")
    def test_swap_and_back(self):
        m = S.Model(self.p)
        cur = os.path.join(self.p.audio, "bw_menu_music", "hash_6526fc73ec97ec7a.ogg")
        orig = S.sha1_file(cur)
        staged = os.path.join(self.d, "staged.ogg")
        shutil.copy2(cur, staged)
        m.set_source("menu_music", SONG, trim_len=8.0, fade_out=2.0)
        r = m.install("menu_music")
        self.assertTrue(r["ok"], r)
        self.assertNotEqual(S.sha1_file(cur), orig)
        self.assertEqual((r["probe"]["codec"], r["probe"]["rate"], r["probe"]["channels"]), ("opus", 48000, 2))
        m.set_source("menu_music", staged, trim_len=0.0, fade_out=0.0)
        r = m.install("menu_music")
        self.assertTrue(r["ok"], r)
        self.assertIn("copied as is", r["how"])
        self.assertEqual(S.sha1_file(cur), orig)
        r = m.uninstall("menu_music")
        self.assertTrue(r["ok"])
        self.assertEqual(S.sha1_file(cur), orig)  # the original came back

    @unittest.skipUnless(os.path.isfile(CHIME) and V.ffmpeg_exe(), "needs log_chime.wav + ffmpeg")
    def test_hook_install_uninstall(self):
        m = S.Model(self.p)
        m.set_source("round_start", CHIME)
        r = m.install("round_start")
        self.assertTrue(r["ok"], r)
        self.assertTrue(os.path.isfile(os.path.join(self.p.audio, "bw_snd_round_start", "bw_snd_round_start.ogg")))
        self.assertEqual([s["id"] for s in m.hook_slots()], ["round_start"])
        m.uninstall("round_start")
        self.assertFalse(os.path.isdir(os.path.join(self.p.audio, "bw_snd_round_start")))

    @unittest.skipUnless(REAL.acts, "needs acts.exe")
    def test_gsc_all_hooks_compile(self):
        m = S.Model(self.p)
        text = S.gsc_text(m.hook_slots(only_ready=False))
        for word in ("on_round_end", "game_ended", "perk_bought", "weapon_level_changed", "magicbox_used", "player_powerup",
                     "bw_snd_play", "nengine_store_load"):
            self.assertIn(word, text)
        r = S.gsc_check(self.p, text, log=lambda *_a: None)
        self.assertTrue(r["ok"], r)

    def test_hooks_switch(self):
        m = S.Model(self.p)
        self.assertFalse(m.hooks_on())
        m.set_hooks(True, log=lambda *_a: None)
        self.assertTrue(m.hooks_on())
        m.set_hooks(False, log=lambda *_a: None)
        self.assertFalse(m.hooks_on())


if __name__ == "__main__":
    unittest.main(verbosity=2)
