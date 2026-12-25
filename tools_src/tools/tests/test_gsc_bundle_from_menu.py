"""a menu mod that has only its finished bundles: splitting them gives the sources back, and packing loses no script. No compiler, made-up folders."""
import json, os, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import gsc_bundle as G


class Case(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="bw_frommenu_")
        self.old = {k: getattr(G, k) for k in ("MOD", "SCRIPTS", "COMPILED", "STATE", "DATA", "CONFIG", "STAGE", "check_gsc", "ACTS", "KRONOS")}
        G.KRONOS = self.d
        G.MOD = self.d + "/mods/blackwing_menu"
        G.SCRIPTS, G.DATA, G.STAGE = G.MOD + "/scripts", self.d + "/data", self.d + "/stage"
        G.COMPILED, G.STATE, G.CONFIG = G.SCRIPTS + "/compiled", G.DATA + "/state.json", G.DATA + "/bundles.json"
        G.ACTS = __file__
        os.makedirs(G.SCRIPTS)

        def check(path, work, kronos_name=None):
            os.makedirs(work, exist_ok=True)
            g = work + "/k.gscc"
            open(g, "wb").write(b"x")
            return {"ok": "BROKEN" not in G.read(path), "detail": "made up", "gscc": g, "bytes": 1}
        G.check_gsc = check
        self.src = {s: ("#using scripts\\%s_a;\n#using scripts\\both;\n\nfunction %s()\n{\n}\n%s" % (s, s, e), "", "src")
                    for s, e in (("zm_blackwing_menu", ""), ("zm_blackwing_perks", "\n\n"), ("zm_blackwing_weapons", "// end"), ("zm_blackwing_enemies", ""))}
        for b, s in G.plan(self.src).items():
            G.write(G.SCRIPTS + "/" + b + ".gsc", G.bundle_text(b, s, self.src))
        os.environ["BW_BACKUPS"] = self.d + "/backups"
        import bw_backup
        self.bk, bw_backup.backup = (bw_backup, bw_backup.backup), lambda *a, **k: "made_up"

    def tearDown(self):
        for k, v in self.old.items():
            setattr(G, k, v)
        self.bk[0].backup = self.bk[1]

    def srcs(self):
        return {f[:-4]: G.read(G.src_dir() + "/" + f) for f in os.listdir(G.src_dir())}

    def test_split_is_the_reverse(self):
        got = {}
        for f in os.listdir(G.SCRIPTS):
            if f.endswith(".gsc"):
                got.update(G.split_bundle(G.read(G.SCRIPTS + "/" + f)))
        self.assertEqual(got, {k: v[0] for k, v in self.src.items()})

    def test_one_new_script_loses_nothing(self):
        G.write(G.src_dir() + "/zm_blackwing_weapons.gsc", "// new guns\n")
        self.assertTrue(G.install(False)["ok"])
        self.assertEqual(self.srcs(), {**{k: v[0] for k, v in self.src.items()}, "zm_blackwing_weapons": "// new guns\n"})
        all_ = "".join(G.read(G.SCRIPTS + "/" + f) for f in os.listdir(G.SCRIPTS) if f.endswith(".gsc"))
        for s in self.src:
            self.assertIn("source: %s.gsc" % s, all_)
        self.assertIn("// new guns", all_)

    def test_menu_update_is_taken_own_change_is_kept(self):
        G.write(G.src_dir() + "/zm_blackwing_weapons.gsc", "// new guns\n")
        self.assertTrue(G.install(False)["ok"])
        up = dict(self.src, zm_blackwing_enemies=("// enemies of the next menu\n", "", "src"))
        for b, s in G.plan(up).items():
            G.write(G.SCRIPTS + "/" + b + ".gsc", G.bundle_text(b, s, up))
        G.write(G.src_dir() + "/zm_blackwing_weapons.gsc", "// newer guns\n")
        self.assertTrue(G.install(False)["ok"])
        self.assertEqual(self.srcs()["zm_blackwing_enemies"], "// enemies of the next menu\n")
        self.assertEqual(self.srcs()["zm_blackwing_weapons"], "// newer guns\n")

    def test_undo_brings_the_menus_own_script_back(self):
        self.assertEqual(G.fill_sources(), len(self.src))
        self.assertEqual(G.fill_sources(), 0)
        w = G.src_dir() + "/zm_blackwing_weapons.gsc"
        old = G.read(w)
        G.write(w, "// new guns\n")
        self.assertTrue(G.install(False)["ok"])
        self.assertEqual(self.srcs()["zm_blackwing_weapons"], "// new guns\n")
        G.write(w, old)
        self.assertTrue(G.install(False)["ok"])
        self.assertEqual(self.srcs(), {k: v[0] for k, v in self.src.items()})
        self.assertIn("// end", G.read(G.SCRIPTS + "/zm_bwb_makers2.gsc"))
        self.assertNotIn("// new guns", G.read(G.SCRIPTS + "/zm_bwb_makers2.gsc"))

    def test_a_silent_stop_is_tried_once_more(self):
        from unittest import mock
        R = G.subprocess.CompletedProcess
        for answers, want, calls in (([R([], 1, "", ""), R([], 0, "ok", "")], 0, 2), ([R([], 1, "", "")] * 2, 1, 2), ([R([], 1, "bad line 3", "")], 1, 1)):
            with mock.patch.object(G.subprocess, "run", side_effect=answers) as m, mock.patch.object(G.time, "sleep"):
                self.assertEqual((G.run(["x"])[0], m.call_count), (want, calls))

    def test_makers_pc_is_unchanged(self):
        """with a state of a normal install: a source that was taken out stays out"""
        G.write(G.src_dir() + "/zm_blackwing_weapons.gsc", "// guns\n")
        G.write(G.STATE, json.dumps({"sources": {}, "bundles": {}}))
        self.assertEqual(set(G.collect_sources()[0]), {"zm_blackwing_weapons"})
        self.assertEqual(G.fill_sources(), 0)

    def test_a_script_that_does_not_compile_changes_nothing(self):
        p = G.SCRIPTS + "/zm_bwb_makers2.gsc"
        G.write(p, G.read(p).replace("function zm_blackwing_enemies", "BROKEN zm_blackwing_enemies"))
        old = G.read(p)
        G.write(G.src_dir() + "/zm_blackwing_weapons.gsc", "// new guns\n")
        self.assertFalse(G.install(False)["ok"])
        self.assertEqual(G.read(p), old)


if __name__ == "__main__":
    unittest.main()
