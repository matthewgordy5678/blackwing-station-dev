"""Every map alone: host_map_registry.json, own folders, the isolation check. Self-made samples only (about two minutes; nothing outside the test folder is touched)"""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np

import bw_host_registry as H
from bw_port import PortError, isolation as I, maps, registry as G, samples, schema as S

HOLD = "F:/Blackwing_Backups/holding"
ROOT = tempfile.mkdtemp(prefix="bw_alone_", dir=HOLD if os.path.isdir(HOLD) else None)
QUIET = lambda *a: None
LANES = samples.all_(os.path.join(ROOT, "samples"))["map"]
A = {"host_map_id": "zm_bw_a", "zone_prefix": "zone_bw_a_", "worldspawn_id": "ws_bw_a"}
ZM = ("generic", "a", "zombies")


def two():
    """two maps, one after the other, with one list"""
    if not hasattr(two, "r"):
        out, reg = os.path.join(ROOT, "both"), os.path.join(ROOT, "both", "host_map_registry.json")
        two.reg, two.r = reg, [maps.port(LANES, out, name=n, registry=reg, log=QUIET) for n in ("first hall", "second hall")]
    return two.r


def copy_of(r, name):
    d = os.path.join(ROOT, name, os.path.basename(r["folder"]))
    shutil.copytree(r["folder"], d)
    return d, S.read(os.path.join(d, S.FILE["map"]))


def bad(rows):
    return [q["check"][12:] for q in rows if q["ok"] is False]


class List(unittest.TestCase):
    def reg(self, *rows):
        p = os.path.join(tempfile.mkdtemp(dir=ROOT), "host_map_registry.json")
        for key, ids in rows or [(ZM, A)]:
            H.stamp_last_built(p, *key, ids)
        return p

    def test_same_map_keeps_its_place(self):
        p = self.reg()
        self.assertEqual(H.check_before_build(p, *ZM, **A)[0], True)
        self.assertFalse(H.check_before_build(p, *ZM, **dict(A, host_map_id="zm_bw_b"))[0])
        H.stamp_last_built(p, *ZM, A)
        self.assertEqual(len(H.read(p)["entries"]), 1)
        self.assertRegex(H.read(p)["entries"][0]["last_built"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_every_taken_id_stops_another_map(self):
        p, was = self.reg(), None
        for f in H.UNIQUE_FIELDS:
            was = open(p, encoding="utf-8").read()
            b = {"host_map_id": "zm_bw_b", "zone_prefix": "zone_bw_b_", "worldspawn_id": "ws_bw_b", f: A[f]}
            ok, said, ids = H.check_before_build(p, "generic", "b", "zombies", **b)
            self.assertFalse(ok)
            self.assertIn(f, said)
            with self.assertRaises(ValueError):
                H.stamp_last_built(p, "generic", "b", "zombies", b)
            self.assertEqual(open(p, encoding="utf-8").read(), was)
            ok, said, ids = H.check_before_build(p, "generic", "b", "zombies", **b, auto_resolve=True)
            self.assertTrue(ok)
            self.assertEqual(ids[f], {"host_map_id": "zm_bw_a_2", "zone_prefix": "zone_bw_a_2_", "worldspawn_id": "ws_bw_a_2"}[f])

    def test_a_name_of_bo7_or_a_broken_list_stops(self):
        self.assertFalse(H.check_before_build(self.reg(), "bo3", "x", "zombies", "zm_sat_firefly", "zone_bw_x_", "ws_bw_x")[0])
        p = self.reg()
        d = H.read(p)
        d["entries"].append(dict(d["entries"][0], source_map="b"))
        H.write(p, d)
        self.assertEqual(len(H.validate_registry(p)), 4)
        with self.assertRaisesRegex(PortError, "not right"):
            G.claim(p, "generic", "c", "zombies", LANES)
        with open(p, "w") as f:
            f.write("{")
        self.assertEqual(len(H.validate_registry(p)), 1)

    def test_the_list_of_the_owner(self):
        p = next((q for q in (os.path.join(os.path.dirname(os.path.abspath(__file__)), "host_map_registry.json"), os.path.join(G.TOOLS, "..", "data", "host_map_registry.json")) if os.path.isfile(q)))
        self.assertEqual(H.validate_registry(p), [])
        for mode, ident in (("extinction_preservation", "zm_bw_mp_alien_town"), ("extinction_to_zombies", "zm_bw_mp_alien_town_zm")):
            self.assertEqual(G.claim(p, "ghosts", "mp_alien_town", mode, LANES, ROOT)["host_map_id"], ident)
        self.assertEqual(G.claim(p, "t7", "zm_factory", "zombies", LANES, ROOT)["zone_prefix"], "zone_bw_giant_")

    def test_two_files_with_one_name(self):
        p, other = os.path.join(tempfile.mkdtemp(dir=ROOT), "host_map_registry.json"), os.path.join(ROOT, "other.bin")
        with open(other, "wb") as f:
            f.write(b"another map")
        e = G.claim(p, "generic", "scene", "zombies", LANES, ROOT)
        G.done(p, e)
        with self.assertRaisesRegex(PortError, "CONFLICT"):
            G.claim(p, "generic", "scene", "zombies", other, ROOT)
        q = G.claim(p, "generic", "scene", "zombies", other, ROOT, auto=True)
        G.done(p, q)
        self.assertEqual([x["host_map_id"] for x in H.read(p)["entries"]], ["zm_bw_scene", "zm_bw_scene_2"])
        self.assertEqual(G.claim(p, "generic", "scene", "zombies", LANES, ROOT)["host_map_id"], "zm_bw_scene")

    def test_a_name_that_was_asked_for_stays(self):
        """the second zm_moon called the_giant gets that name, not zm_bw_moon_2; a rebuild finds it again"""
        d = tempfile.mkdtemp(dir=ROOT)
        p, other = os.path.join(d, "host_map_registry.json"), os.path.join(d, "zm_moon.glb")
        with open(other, "wb") as f:
            f.write(b"another moon")
        G.done(p, G.claim(p, "bo3", "zm_moon", "zombies", LANES, d))
        for _ in "ab":
            q = G.claim(p, "bo3", "zm_moon", "zombies", other, d, name="the_giant", auto=True)
            self.assertEqual((q["host_map_id"], q["source_map"], q["display_name"]), ("zm_bw_the_giant", "zm_moon_2", "the_giant"))
            G.done(p, q)
        self.assertEqual([x["host_map_id"] for x in H.read(p)["entries"]], ["zm_bw_moon", "zm_bw_the_giant"])

    def test_a_place_claimed_twice_goes_to_one(self):
        """two files called scene ask before either is in the list: the second is stopped, the first stays as it is"""
        d = tempfile.mkdtemp(dir=ROOT)
        p, other = os.path.join(d, "host_map_registry.json"), os.path.join(d, "scene.bin")
        with open(other, "wb") as f:
            f.write(b"another map")
        one, two_ = (G.claim(p, "generic", "scene", "zombies", q, d) for q in (LANES, other))
        self.assertEqual(one["host_map_id"], two_["host_map_id"])
        with G.Slot(p, one, QUIET) as s:
            with open(os.path.join(s.home, "first"), "w") as f:
                f.write("x")
            G.done(p, one)
            s.good = True
        was = open(p, encoding="utf-8").read()
        with self.assertRaisesRegex(PortError, "CONFLICT"):
            G.Slot(p, two_, QUIET).__enter__()
        with self.assertRaisesRegex(PortError, "CONFLICT"):      # with another --out the folders do not meet, the list does
            G.done(p, two_)
        self.assertIn("first", os.listdir(s.home))
        self.assertFalse(os.path.exists(s.before))
        self.assertEqual(open(p, encoding="utf-8").read(), was)
        with G.Slot(p, one, QUIET):                              # its own rebuild goes on, also when the file was changed
            G.done(p, dict(one, source_sha256="0" * 64))

    def test_the_game_of_a_folder_is_read_from_its_file(self):
        for said, game in (("bo3", "bo3"), ("iw6", "iw6")):
            d = tempfile.mkdtemp(dir=ROOT)
            f = os.path.join(d, "mp_x.glb")
            S.write(f[:-4] + ".materials.json", {"game": said, "materials": []})
            with mock.patch.object(maps.IS, "ghosts_maps", lambda p: {"mp_x": f}):
                g, old, mode = maps.which(d, "cod", "auto", "preserve")
            self.assertEqual((G.game_of(g), old, mode), (game, "mp_x", "zombies"))

    def test_an_obj_of_ghosts_is_ghosts_without_a_word_in_its_path(self):
        """Husky's .obj does not say its game; the claim and the build have to say the same"""
        for d, m, in_folder, game, mode in (("plain", "mp_x", True, "iw6", "zombies"), ("plain", "mp_alien_town", True, "iw6", "extinction_preservation"), ("plain", "mp_alien_town", False, "iw6", "extinction_preservation"),
                                            ("plain", "mp_x", False, "call_of_duty", "zombies"), ("bo2", "mp_x", True, "t6", "zombies")):
            f = os.path.join(tempfile.mkdtemp(dir=ROOT), d, m + ".obj")
            os.makedirs(os.path.dirname(f))
            with open(f, "w") as h:
                h.write("v 0 0 0\n")
            path, raw = os.path.dirname(f) if in_folder else f, {"game": "auto", "files": [], "flags": []}
            with mock.patch.object(maps.IS, "ghosts_maps", lambda p: {m: f}), mock.patch.object(maps.IS, "ghosts_import", side_effect=maps.IS.SourceError("far enough")):
                g, old, kind = maps.which(path, "cod", "auto", "preserve")
                with self.assertRaisesRegex(maps.IS.SourceError, "far enough"):
                    maps.cod(path, "zm_x", ROOT, raw, log=QUIET)
            self.assertEqual((G.game_of(g), old, kind, G.game_of(raw["game"])), (game, m, mode, game), (d, m, in_folder))

    def test_a_line_taken_by_its_name(self):
        """harvest = any file, once; zm_factory = only that file, also before its first build"""
        d = tempfile.mkdtemp(dir=ROOT)
        p, one, two = (os.path.join(d, n) for n in ("host_map_registry.json", "zm_harvest_feast.glb", "zm_moon.glb"))
        for q in (one, two):
            with open(q, "w") as f:
                f.write(q)
        row = lambda src, n: {"source_game": "bo3", "source_map": src, "display_name": n, "host_map_id": "zm_bw_" + n, "zone_prefix": "zone_bw_%s_" % n, "worldspawn_id": "ws_bw_" + n, "mode": "zombies", "output_folder": n}
        H.write(p, {"entries": [row("zm_factory", "the_giant"), row("harvest", "harvest")]})
        for n in ("the_giant", "zm_bw_the_giant"):
            with self.assertRaisesRegex(PortError, "CONFLICT"):
                G.claim(p, "bo3", "zm_moon", "zombies", two, d, name=n)
        self.assertEqual(G.claim(p, "bo3", "zm_moon", "zombies", two, d, name="the_giant", auto=True)["host_map_id"], "zm_bw_the_giant_2")
        for _ in "ab":                                           # the first build and a rebuild
            q = G.claim(p, "bo3", "zm_harvest_feast", "zombies", one, d, name="harvest")
            self.assertEqual((q["host_map_id"], q["source_map"]), ("zm_bw_harvest", "harvest"))
            G.done(p, q)
        with self.assertRaisesRegex(PortError, "CONFLICT"):
            G.claim(p, "bo3", "zm_moon", "zombies", two, d, name="harvest")
        self.assertEqual(len(H.read(p)["entries"]), 2)

    def test_long_names_stay_apart_and_short(self):
        p = os.path.join(tempfile.mkdtemp(dir=ROOT), "host_map_registry.json")
        for t in "xy":
            e = G.claim(p, "generic", "a_very_long_name_of_a_map_that_never_ends_" + t, "zombies", LANES, ROOT, auto=True)
            G.done(p, e)
            self.assertLess(len(e["zone_prefix"]), 31)
            self.assertLessEqual(len(e["host_map_id"]), 48)
        self.assertEqual(H.validate_registry(p), [])


class Place(unittest.TestCase):
    def slot(self):
        d = tempfile.mkdtemp(dir=ROOT)
        reg = os.path.join(d, "host_map_registry.json")
        return reg, G.claim(reg, "generic", "a", "zombies", LANES, d)

    def test_cleared_before_a_build_and_the_last_one_is_kept(self):
        reg, e = self.slot()
        for i in range(3):
            with G.Slot(reg, e, QUIET) as s:
                self.assertEqual((os.listdir(s.home), os.listdir(s.work)), ([G.MARK], [G.MARK]))
                for p in (s.home, s.work):
                    with open(os.path.join(p, "old_%d" % i), "w") as f:
                        f.write("x")
                s.good = True
        self.assertIn("old_1", os.listdir(s.work + ".before"))

    def test_failed_builds_never_take_the_last_clean_one(self):
        """finished with problems, broken off, or a crash (the mark stays): as often as you like"""
        reg, e = self.slot()

        def build(name, end=None, crash=False):
            s = G.Slot(reg, e, QUIET)
            s.__enter__()
            with open(os.path.join(s.home, name), "w") as f:
                f.write("x")
            s.good = end is None and not crash
            if crash:
                s.lock.close()
            else:
                s.__exit__(type(end) if end else None, end, None)
            return s
        s = build("clean_1")
        for name, k in (("problems", {"end": None}), ("stop", {"end": ValueError()}), ("stop", {"end": ValueError()}), ("crash", {"crash": True}), ("crash", {"crash": True})):
            if name == "problems":                               # it ran to its end but is not clean: it stays to be looked at
                for _ in range(2):
                    with G.Slot(reg, e, QUIET) as q, open(os.path.join(q.home, name), "w") as f:
                        f.write("x")
                self.assertIn("problems", os.listdir(s.home))
                self.assertIn("clean_1", os.listdir(s.before))
                continue
            build(name, **k)
            self.assertIn("clean_1", os.listdir(s.before if name == "crash" else s.home), name)
        with G.Slot(reg, e, QUIET):
            with self.assertRaisesRegex(PortError, "right now"):      # the one that is turned away touches nothing
                G.Slot(reg, e, QUIET).__enter__()
            self.assertIn("clean_1", os.listdir(s.before))
        build("clean_2")
        self.assertIn("clean_2", os.listdir(s.home))
        self.assertIn("clean_1", os.listdir(s.before))
        self.assertFalse(os.path.exists(s.open))

    def test_the_mark_can_not_be_written(self):
        """the clean build is moved aside and then the disk is full, or the program dies: it comes back"""
        reg, e = self.slot()
        with G.Slot(reg, e, QUIET) as s:
            with open(os.path.join(s.home, "clean"), "w") as f:
                f.write("x")
            s.good = True
        real = open

        def full(p, *a, **k):
            if p == s.open:
                raise OSError("disk full")
            return real(p, *a, **k)
        with mock.patch.object(G, "open", full, create=True), self.assertRaisesRegex(OSError, "disk full"):
            G.Slot(reg, e, QUIET).__enter__()
        self.assertIn("clean", os.listdir(s.home))
        self.assertFalse(os.path.exists(s.before))
        os.replace(s.home, s.before)                             # died between the two steps: the next build keeps it, and brings it back when it breaks off
        with self.assertRaises(ValueError), G.Slot(reg, e, QUIET):
            self.assertIn("clean", os.listdir(s.before))
            raise ValueError()
        self.assertIn("clean", os.listdir(s.home))
        self.assertFalse(os.path.exists(s.open))
        move = os.replace

        def stuck(a, b):
            if b == s.home:
                raise OSError("in use")
            return move(a, b)
        with mock.patch.object(G.os, "replace", stuck), self.assertRaises(ValueError), G.Slot(reg, e, QUIET):
            raise ValueError()                                   # it can not be put back now: still there, and no mark calls it unfinished
        self.assertIn("clean", os.listdir(s.before))
        self.assertFalse(os.path.exists(s.open))
        with self.assertRaises(ValueError), G.Slot(reg, e, QUIET):
            raise ValueError()
        self.assertIn("clean", os.listdir(s.home))

    def test_a_folder_of_somebody_else_is_not_touched(self):
        reg, e = self.slot()
        d = G.folder(reg, e)
        os.makedirs(d)
        with open(os.path.join(d, "my work.txt"), "w") as f:
            f.write("keep")
        with self.assertRaisesRegex(PortError, "not made by this tool"):
            with G.Slot(reg, e, QUIET):
                pass
        self.assertEqual(os.listdir(d), ["my work.txt"])

    def test_one_build_at_a_time(self):
        reg, e = self.slot()
        with G.Slot(reg, e, QUIET):
            with self.assertRaisesRegex(PortError, "right now"):
                G.Slot(reg, e, QUIET).__enter__()
        with G.Slot(reg, e, QUIET):
            pass


class Alone(unittest.TestCase):
    def test_two_builds_share_nothing(self):
        r = two()
        self.assertEqual([q["result"] for q in r], ["PASS", "PASS"], [q["problems"] for q in r])
        c = I.compare([q["folder"] for q in r], two.reg)
        twins = [q for q in c["pairs"] if "same building" in q["check"]]
        self.assertEqual((c["result"], len(twins)), ("PASS", 1), c)
        self.assertEqual([e["host_map_id"] for e in H.read(two.reg)["entries"]], ["zm_bw_first_hall", "zm_bw_second_hall"])
        t = S.read(os.path.join(r[0]["folder"], "tour_report.json"))
        self.assertEqual(t["standalone"]["result"], "PASS")

    def test_a_real_level_file_with_left_overs_never_passes(self):
        r = two()[0]
        d = tempfile.mkdtemp(dir=ROOT)
        os.makedirs(os.path.join(d, "map"))
        with open(os.path.join(d, "map", "a.ff"), "w") as f:
            f.write("a")
        m = {"map": r["data"]["name"], "replaces_stock_map": None, "inherits": None, "files": {"a.ff": G.sha(os.path.join(d, "map", "a.ff"))}, "open": [],
             "left": {"entities": [{}] * 83, "drawn_parts": {"xmodel": 15}}, "bound_to": {"map": r["data"]["name"], "touches_left_overs": [], "squares_the_studio_lacks": [], "result": "PASS"}}

        def got():
            S.write(os.path.join(d, "empty_host_manifest.json"), m)
            c = I.compare([r["folder"]], two.reg, [d])
            return c["result"], c["own_level_in_bo7"], [q["result"] for q in next(iter(c["level_files"].values()))]
        self.assertEqual(got(), ("PASS", "OPEN", ["PASS", "PASS", "PASS", "OPEN", "PASS"]))
        m["inherits"] = "zm_sat_firefly"
        self.assertEqual(got()[0], "FAIL")
        m.update(inherits=None, left={"entities": []})
        self.assertEqual(got()[1], "built, never loaded")
        m["map"] = "zm_bw_other"
        with self.assertRaises(PortError):
            got()

    def test_a_taken_name_is_stopped_and_nothing_is_written(self):
        two()
        was = open(two.reg, encoding="utf-8").read()
        p = os.path.join(ROOT, "samples", "stranger.obj")
        with open(p, "w") as f:
            f.write("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
        with self.assertRaisesRegex(PortError, "CONFLICT"):
            maps.port(p, os.path.join(ROOT, "both"), name="first hall", registry=two.reg, log=QUIET)
        self.assertEqual(open(two.reg, encoding="utf-8").read(), was)

    def test_what_the_check_finds(self):
        r = two()[0]
        key = r["data"]["name"]

        def ents(change):
            def go(d, m):
                e = S.read(os.path.join(d, "entities.json"))
                change(e)
                S.write(os.path.join(d, "entities.json"), e)
            return go

        def host(d, m):
            q = S.read(os.path.join(d, "host_map", "host_manifest.json"))
            q["holds"]["props"] = 12
            S.write(os.path.join(d, "host_map", "host_manifest.json"), q)

        def places(d, m):
            with open(os.path.join(d, "host_map", key + ".map_ents"), "a") as f:
                f.write('{\n"classname" "misc_model"\n}\n')
        spawn = lambda e: next(q for q in e["entities"] if q["role"] == "zombie_spawn")
        cases = [
            ("no BO7 map underneath", ents(lambda e: e["entities"][3]["kv"].update(script_string="zm_sat_firefly"))),
            ("no include or parent", ents(lambda e: e.update(include="some_map"))),
            ("no include or parent", ents(lambda e: e["entities"].append(dict(e["entities"][3], id="p1", kv={"classname": "misc_prefab", "model": "x.map"})))),
            ("no other map", ents(lambda e: e["entities"][3]["kv"].update(target="zm_theater_door"))),
            ("one worldspawn", ents(lambda e: e["entities"].append(dict(e["entities"][0], id="w2")))),
            ("one worldspawn", ents(lambda e: e["entities"][0]["kv"].update(worldspawn_id="ws_bw_other"))),
            ("places stand in this map", ents(lambda e: spawn(e).update(origin=[90000.0, 0.0, 0.0]))),
            ("every name once", ents(lambda e: e["entities"].append(dict(e["entities"][3])))),
            ("plan of an empty level", host), ("plan of an empty level", places),
            ("own prefix", lambda d, m: m["textures"][0].update(name="wood")),
            ("everything is in the folder", lambda d, m: os.replace(os.path.join(d, "nav.json"), os.path.join(d, "x.txt"))),
            ("everything is in the folder", lambda d, m: os.replace(os.path.join(d, "host_map", key + ".map_ents"), os.path.join(d, "y.txt"))),
            ("its place in the list", lambda d, m: m["standalone"].update(zone_prefix="zone_bw_second_hall_")),
        ]
        for i, (name, change) in enumerate(cases):
            d, m = copy_of(r, "case_%d" % i)
            change(d, m)
            found = bad(I.check(d, m, registry=two.reg))
            self.assertIn(name, found, "case %d" % i)

    def test_shared_things_are_found(self):
        a, b = two()
        d, m = copy_of(b, "shared")
        m["textures"][0]["name"] = a["data"]["textures"][0]["name"]
        m["source"]["files"][0]["sha256"] = "0" * 64
        S.write(os.path.join(d, S.FILE["map"]), m)
        c = I.compare([a["folder"], d])
        self.assertEqual({q["check"] for q in c["pairs"] if q["result"] == "FAIL"}, {"pair: no shared materials", "pair: no shared geometry"})
        with self.assertRaisesRegex(PortError, "CONFLICT"):
            I.compare([a["folder"], copy_of(a, "twin")[0]])

    def test_a_copied_door_is_found(self):
        """doors lie in geometry/rooms/map/movers.gltf and count like walls"""
        r = two()[0]
        d, m = copy_of(r, "door")
        folder = os.path.join(d, "geometry", "rooms", "map")
        self.assertIn("movers.gltf", os.listdir(folder))
        both = I.triangles(d, m)
        os.remove(os.path.join(folder, "map.gltf"))
        door = I.triangles(d, m)
        self.assertTrue(door and door < both)

    def test_names_of_models_are_not_turned_round(self):
        e = [{"classname": "actor_spawner_zm_factory_zombie", "model": "zm_factory_x", "a": "zm_factory_door", "zbarrierboardModel1": "p7_zm_factory_y", "b": "xzm_factory"}]
        I.rename(e, {"zm_factory"}, "zm_bw_the_giant")
        self.assertEqual(e[0], {"classname": "actor_spawner_zm_factory_zombie", "model": "zm_factory_x", "a": "zm_bw_the_giant_door", "zbarrierboardModel1": "p7_zm_factory_y", "b": "xzm_factory"})
        self.assertEqual(I.renamed("zm_bw_mp_alien_town mp_alien_town", {"mp_alien_town"}, "zm_bw_mp_alien_town"), "zm_bw_mp_alien_town zm_bw_mp_alien_town")


if __name__ == "__main__":
    unittest.main()
