"""The launcher's converter (bw_auto_port.py): helpers side by side, finished maps of a full export, single parts of characters. Made-up files only.
Run: py -3.12 -B -m unittest tools.tests.test_auto_port_helpers"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(Path(__file__).resolve().parent)]
from PIL import Image  # noqa: E402
import bw_auto_port as auto  # noqa: E402
from bw_port import assets, maps, model, port  # noqa: E402


def work(n, what="", failed=None):
    """something for a helper. It has to be found by name in another process, so it stands out here"""
    if failed:
        return n, failed, 0
    if what == "dies":
        os._exit(3)
    if what == "dies once":                                      # the second helper finds the note of the first
        if not os.path.exists(n):
            Path(n).write_text("x")
            os._exit(3)
        return n, "second time", os.getpid()
    if what == "hangs":
        time.sleep(60)
    return n, "ok", os.getpid()


class Folder(unittest.TestCase):
    def setUp(self):
        top = os.environ.get("BW_TEST_TMP")
        if top:
            os.makedirs(top, exist_ok=True)
        self.d = Path(tempfile.mkdtemp(dir=top))
        self.addCleanup(shutil.rmtree, self.d, True)


class SideBySide(Folder):
    def test_all_answers_in_order(self):
        got = list(auto.side_by_side(work, [(i,) for i in range(9)], 3))
        self.assertEqual([q[:2] for q in got], [(i, "ok") for i in range(9)])
        self.assertNotIn(os.getpid(), {q[2] for q in got})
        self.assertLessEqual(len({q[2] for q in got}), 3)

    def test_full_memory_only_waits_and_a_dead_helper_is_replaced(self):
        with mock.patch.object(auto, "has_room", lambda *_: False):
            got = list(auto.side_by_side(work, [(i,) for i in range(5)], 3))
            self.assertEqual([q[:2] for q in got], [(i, "ok") for i in range(5)])
            self.assertEqual(len({q[2] for q in got}), 1)
            self.assertEqual([q[0] for q in auto.side_by_side(work, [(0,), (1, "dies"), (2,)], 2)], [0, 1, 2])

    def test_one_helper_or_one_thing_needs_no_other_process(self):
        for todo, jobs in (([(1,), (2,)], 1), ([(1,)], 4)):
            self.assertEqual({q[2] for q in auto.side_by_side(work, todo, jobs)}, {os.getpid()})

    def test_only_the_thing_that_breaks_it_is_lost(self):
        once = str(self.d / "once")
        got = [q[:2] for q in auto.side_by_side(work, [(0,), (1, "dies"), (2,), (once, "dies once"), (4,)], 2)]
        self.assertEqual(got[0::2], [(0, "ok"), (2, "ok"), (4, "ok")])
        self.assertIn("broke down", got[1][1])
        self.assertEqual(got[3], (once, "second time"))

    def test_a_thing_that_never_ends_is_stopped(self):
        """12-26: 45 minutes without a word, main program and helpers"""
        t = time.monotonic()
        with mock.patch.object(auto, "PATIENCE", 3):
            got = [q[:2] for q in auto.side_by_side(work, [(0,), (1, "hangs"), (2,), (3,)], 2)]
        self.assertLess(time.monotonic() - t, 40)
        self.assertEqual([got[i] for i in (0, 2, 3)], [(i, "ok") for i in (0, 2, 3)])
        self.assertIn("was stopped", got[1][1])

    def test_no_helper_is_left_when_nobody_wants_the_rest(self):
        import multiprocessing
        rows = auto.side_by_side(work, [(i,) for i in range(6)], 2)
        next(rows)
        rows.close()
        self.assertEqual(multiprocessing.active_children(), [])

    def test_the_rows_say_why(self):
        row = auto._one(self.d, "pictures", self.d / "a.png", self.d, "x", "waw", "thing", None, [], failed="It took longer")
        self.assertEqual((row["error"], row["item"], row["source"]), ("It took longer", "thing", "a.png"))
        home = self.d / "waw" / "thing"
        home.mkdir(parents=True)
        (home / "export_report.json").write_text(json.dumps({"what": "sounds", "thing": "bang"}))
        row = auto._report(self.d, home / "export_report.json", {}, failed="It took longer")
        self.assertEqual((row["state"], row["detail"], row["item"], row["kind"]), ("Failed", "It took longer", "bang", "sounds"))

    def test_an_older_tool_that_stops_with_exit_is_an_error_like_others(self):
        with mock.patch.object(auto, "convert_one", side_effect=SystemExit("no floor at the start")):
            self.assertEqual(auto._one(self.d, "maps", self.d / "a.glb", self.d, "x", "waw", "thing", None, [])["error"], "no floor at the start")


class ReadyMap(Folder):
    def export(self, collision="made", errors=(), rules=None, named=True, minutes=1):
        home = self.d / ("waw_x_%d" % len(os.listdir(self.d)))
        folder = home / "playable" / "zm_bw_x"
        folder.mkdir(parents=True)
        (home / "geometry").mkdir()
        glb = home / "geometry" / "x.glb"
        glb.write_bytes(b"glTF of the map")
        now = datetime.now()
        rep = {"collision": collision, "playable": "playable/zm_bw_x", "made_at": now.isoformat(timespec="seconds") + "-05:00", "seconds": 180}
        if named:
            rep["playable_for"] = {"file": "geometry/x.glb", "sha256": hashlib.sha256(glb.read_bytes()).hexdigest()}
        (home / "export_report.json").write_text(json.dumps(rep))
        (folder / "map_manifest.json").write_text(json.dumps({"kind": "map", "rules": maps.RULES if rules is None else rules}))
        (folder / "validation.json").write_text(json.dumps({"errors": list(errors), "made": (now - timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M")}))
        return glb, folder.resolve()

    def test_it_is_not_made_a_second_time(self):
        for named in (True, False):
            glb, folder = self.export(named=named)
            self.assertEqual(auto.ready_map(glb), folder)

    def test_older_or_other_ones_are_made_again(self):
        self.assertIsNone(auto.ready_map(self.export(rules=maps.RULES - 1)[0]))
        glb, _f = self.export()
        glb.write_bytes(b"another map")
        self.assertIsNone(auto.ready_map(glb))                                         # the export was made again since
        self.assertIsNone(auto.ready_map(self.export(named=False, minutes=90)[0]))      # out of another run
        self.assertIsNone(auto.ready_map(self.export(collision="not made: no floor")[0]))
        self.assertIsNone(auto.ready_map(self.export(collision="not asked for")[0]))
        glb, folder = self.export()
        (folder / "map_manifest.json").unlink()
        self.assertIsNone(auto.ready_map(glb))

    def test_one_that_failed_is_not_tried_again(self):
        """2 to 5 minutes for each map, only to hear the same"""
        for kw, want in ((dict(collision="made, but its own checks are not all green: the way to room 3 is shut"), "the way to room 3 is shut"), (dict(errors=["a door leads nowhere"]), "a door leads nowhere")):
            with self.assertRaisesRegex(ValueError, want):
                auto.ready_map(self.export(**kw)[0])
        glb, _f = self.export(errors=["a door leads nowhere"], rules=maps.RULES - 1)
        self.assertIsNone(auto.ready_map(glb))                                         # by older rules it is worth a try

    def test_the_rules_of_maps_only_touch_maps(self):
        made = []

        def items(base, doc, out, prefix, jobs):
            out.mkdir(parents=True)
            (out / "r.txt").write_text("x")
            (out / "conversion.json").write_text(json.dumps({"results": [{"output": "o", "review": []}]}))
            made.append(doc)
        rows = {}
        for what in ("maps", "models"):
            home = self.d / "waw" / what
            (home / "geometry").mkdir(parents=True)
            (home / "geometry" / "x.glb").write_bytes(b"x")
            (home / "export_report.json").write_text(json.dumps({"what": what, "thing": what}))
            rows[what] = home / "export_report.json"
        doc = ({"items": [{"kind": "models"}]}, [(rows["maps"].parent / "geometry" / "x.glb", None)])
        with mock.patch.object(auto, "convert_items", items), mock.patch.object(auto.bundles, "inventory", lambda *a: doc), mock.patch.object(auto.bundles, "safe", lambda p: None), \
                mock.patch.object(auto.mounts, "check_output", lambda *a: None):
            for _i in range(2):
                self.assertEqual([auto._report(self.d, rows[w], {})["state"] for w in rows], ["Converted"] * 2)
            self.assertEqual(len(made), 2)                                             # the second round found both
            with mock.patch.object(maps, "RULES", maps.RULES + 1):
                self.assertEqual([auto._report(self.d, rows[w], {})["reused"] for w in rows], [False, True])


class Things(Folder):
    def test_a_hat_is_a_model(self):
        """158 of 300 "characters" of BO1 are heads, hats, wires: no hand holds a gun there"""
        home = self.d / "out" / "bw_ch_hat"

        def operator(path, out, **k):
            home.mkdir(parents=True)
            return {"result": "FAIL", "problems": why, "folder": str(home), "manifest": "", "review": []}
        real, done = auto.convert_one, []

        def one(kind, *a, **k):
            if kind == "models":
                done.append(a)
                return self.d / "hat.cast", [{"level": "review", "text": "no picture"}]
            return real(kind, *a, **k)
        with mock.patch.object(port, "operator", operator), mock.patch.object(auto, "convert_one", one):
            why = ["bw_ch_hat: the weapon bone is 25.5 inches away from the skin: the gun would float"]
            target, flags = real("characters", self.d / "hat.glb", self.d / "out", "hat", "bo1", called="hat")
            self.assertEqual((target.name, [f["level"] for f in flags], len(done)), ("hat.cast", ["info", "review"], 1))
            self.assertFalse(home.exists())                                            # nothing of the first try is left
            why = why + ["the skeleton is not BO7's"]
            with self.assertRaisesRegex(ValueError, "skeleton"):
                real("characters", self.d / "hat.glb", self.d / "out", "hat", "bo1")
            self.assertTrue(home.exists())

    def test_a_note_without_need_to_look_is_no_review(self):
        for level, want in (("info", "Converted"), ("review", "Review")):
            home = self.d / level
            home.mkdir()
            (home / "export_report.json").write_text(json.dumps({"what": "characters", "thing": "hat " + level}))

            def items(base, doc, out, prefix, jobs):
                out.mkdir(parents=True)
                (out / "conversion.json").write_text(json.dumps({"results": [{"output": "o", "review": [{"level": level, "text": "a single part"}]}]}))
            with mock.patch.object(auto, "convert_items", items), mock.patch.object(auto.bundles, "inventory", lambda *a: ({}, [])), mock.patch.object(auto.bundles, "safe", lambda p: None), \
                    mock.patch.object(auto.mounts, "check_output", lambda *a: None):
                row = auto._report(self.d, home / "export_report.json", {})
            self.assertEqual((row["state"], row["detail"]), (want, "a single part"))

    def test_a_picture_in_the_right_form_is_copied(self):
        a, b = self.d / "a.png", self.d / "b.png"
        Image.new("RGBA", (6, 5), (1, 2, 3, 4)).save(a, compress_level=1)
        Image.new("RGB", (6, 5), (1, 2, 3)).save(b)
        got, _f = auto.convert_one("pictures", a, self.d / "o", "a", "waw")
        self.assertEqual(got.read_bytes(), a.read_bytes())
        got, _f = auto.convert_one("pictures", b, self.d / "o", "b", "waw")
        with Image.open(got) as im:
            self.assertEqual((im.mode, im.getpixel((0, 0))), ("RGBA", (1, 2, 3, 255)))
        a.write_bytes(a.read_bytes()[:-20])                                            # half a file is found
        with self.assertRaises(Exception):
            auto.convert_one("pictures", a, self.d / "o2", "a", "waw")


class Names(Folder):
    def test_what_a_gun_file_is(self):
        for name, want in (("t6_wpn_pistol_fiveseven_view_LOD0", ("t6_pistol_fiveseven", "view", 0)), ("t6_wpn_pistol_fiveseven_world_LOD2", ("t6_pistol_fiveseven", "world", 2)),
                           ("t6_wpn_pistol_fiveseven_prop", ("t6_pistol_fiveseven", "prop", 0)), ("viewmodel_honeybadger_LOD0", ("honeybadger", "view", 0)),
                           ("weapon_honeybadger", ("honeybadger", "", 0)), ("t5_weapon_galil_viewmodel", ("t5_galil", "view", 0)), ("w_mp5", ("w_mp5", "", 0)), ("viewmodel", ("viewmodel", "", 0))):
            self.assertEqual(auto.gun_part(Path(name + ".glb")), want, name)

    def test_the_shapes_of_a_gun_are_one_gun(self):
        g = Path("x/weapons")
        files = [g / n for n in ("wpn_a_world_LOD1.glb", "wpn_a_view_LOD1.glb", "wpn_a_view_LOD0.glb", "wpn_a_world_LOD0.glb", "wpn_a_prop.glb", "wpn_b_world.glb", "c.glb")] + [Path("y/weapons/wpn_a_world.glb")]
        self.assertEqual([(str(a.name), b and b.name, sorted(p.name for p in rest)) for a, b, rest in auto.guns(files)],
                         [("c.glb", None, []), ("wpn_a_view_LOD0.glb", "wpn_a_world_LOD0.glb", ["wpn_a_prop.glb", "wpn_a_view_LOD1.glb", "wpn_a_world_LOD1.glb"]),
                          ("wpn_b_world.glb", None, []), ("wpn_a_world.glb", None, [])])       # the same name in another export is another gun

    def test_the_finished_copy_of_a_map_is_told_from_the_map(self):
        batch = self.d / "asset_bundles" / "b1"
        home = batch / "maps" / "fort"
        (home / "geometry").mkdir(parents=True)
        for p, want in ((home / "geometry" / "fort.glb", "fort"), (home / "playable" / "zm_bw_fort" / "geometry" / "scene.glb", "fort")):
            self.assertEqual(auto.own_folder(batch, p), want)                          # no report: the old rule
        (home / "export_report.json").write_text("{}")
        self.assertEqual(auto.own_folder(batch, home / "geometry" / "fort.glb"), "geometry")
        self.assertEqual(auto.own_folder(batch, home / "playable" / "zm_bw_fort" / "geometry" / "scene.glb"), "playable")

    def test_the_kind_of_a_gun_out_of_its_name(self):
        """the names the games themselves use"""
        for kind, names in {"pistol": ("t6_wpn_pistol_fiveseven", "m1911", "beretta_93r", "weapon_makarov", "bryar_pistol"), "ar": ("t5_weapon_galil", "weapon_honeybadger", "assault_rifle", "ak47", "t6_wpn_ar_an94", "weapon_g11", "m16a1"),
                            "smg": ("weapon_mp40", "ak74u", "t6_wpn_smg_pdw57", "thompson", "ppsh41", "mp5k"), "lmg": ("weapon_hk21", "t6_wpn_lmg_lsat", "browning30cal", "rpd", "mg42"),
                            "shotgun": ("spas_12", "weapon_trenchgun", "olympia", "remington870_mcs", "ks23_sh_"), "sniper": ("dragunov", "l96a1", "t6_wpn_sniper_ballista", "kar98k"),
                            "launcher": ("rocket_launcher", "weapon_m72_law_", "china_lake", "panzerschrek"), "melee": ("lightsaber", "bowie_knife_", "energy_blade")}.items():
            for n in names:
                self.assertEqual(assets.kind_of_gun(n), kind, n)
        self.assertIsNone(assets.kind_of_gun("ray_thing", None, ""))
        self.assertEqual(assets.kind_of_gun("bw_thing_7", "weapon_mp40"), "smg")       # the next name is asked when the first says nothing
        flags = []
        self.assertEqual(assets.archetype_of("bw_x", {}, None, flags, "guns/pistols/t6_wpn_ar_an94"), "ar")      # the thing itself goes before its folder
        self.assertEqual([f["level"] for f in flags], ["info"])

    def test_a_name_people_can_read(self):
        for name, want in (("t6_wpn_pistol_fiveseven", "Pistol Fiveseven"), ("weapon_honeybadger_LOD0", "Honeybadger"), ("objects/weapons/assault_rifle/assault_rifle", "Assault Rifle"), ("viewmodel", "viewmodel")):
            self.assertEqual(assets.title(name), want, name)

    def test_only_our_own_older_files_were_too_small(self):
        doc = {"asset": {"generator": "Blackwing"}, "nodes": [{"name": "cod_to_gltf", "matrix": [.01, 0, 0, 0]}]}
        self.assertTrue(model.old_scale(doc))
        for k, v in (("asset", {"generator": "Greyhound"}), ("nodes", [{"name": "cod_to_gltf", "matrix": [.0254, 0, 0, 0]}]), ("nodes", [{"name": "root", "matrix": [.01]}]), ("nodes", [])):
            self.assertFalse(model.old_scale(dict(doc, **{k: v})), (k, v))


if __name__ == "__main__":
    unittest.main()
