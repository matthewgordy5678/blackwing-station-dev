"""Tests for tools/own_map_pictures.py (map card + loading screen of every own map) and tools/own_map_loading_template.lua.

    py -3.12 -m unittest tools/tests/test_own_map_pictures.py -v      (from blackwing_bo7_prototype)

Writes only in a temp folder, starts no game and needs no BO3: the art, the movies and the render are replaced by small test pictures.
The Lua runs in lupa against a small stand-in for BO7's UI; this is no proof that it works in the live game."""
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
import own_map_pictures as P  # noqa: E402

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None


def picture(w, h):
    y, x = np.mgrid[0:h, 0:w]
    return Image.fromarray(np.dstack([x * 255 // w, y * 255 // h, np.full((h, w), 120)]).astype(np.uint8))


QUIET = dict(log=lambda *a: None)


class Make(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.out = os.path.join(self.t.name, "images")

    def notes(self, name):
        with open(os.path.join(self.t.name, "pictures_%s.json" % name), encoding="utf-8") as f:
            return json.load(f)

    def check(self, name, r):
        self.assertEqual(r, {"card": "bw_own_%s_card" % name, "loading": "bw_own_%s_loading" % name})
        for k, size in (("card", (1280, 720)), ("loading", (1920, 1080))):
            with Image.open(os.path.join(self.out, r[k] + ".png")) as im:
                self.assertEqual((im.size, im.mode, im.format), (size, "RGB", "PNG"))
                if k == "loading":                      # free place for the loading bar
                    self.assertLess(np.asarray(im)[P.BAR:].max(), 16)
                self.assertGreater(np.asarray(im)[:size[1] // 2].std(), 10)

    def art(self, w):
        p = os.path.join(self.t.name, "art%d.png" % w)
        picture(w, w * 9 // 16).save(p)
        return p

    def test_loading_background_has_no_baked_labels(self):
        art = picture(640, 360)
        loading = P.compose(art, P.LOADING, "Nacht der Untoten")
        self.assertEqual(loading.getpixel((960, 950)), P.DARK)
        self.assertTrue(np.all(np.asarray(loading)[840:] == P.DARK))
        card = P.compose(art, P.CARD, "Nacht der Untoten")
        self.assertTrue(np.any(np.asarray(card)[560:] != P.DARK))

    def test_bo3_art_is_first(self):
        with mock.patch.object(P, "art", return_value=self.art(1280)), mock.patch.object(P, "render") as r:
            self.check("zm_factory", P.make({"map": "zm_factory", "title": "The Giant"}, self.out, **QUIET))
        r.assert_not_called()
        n = self.notes("zm_factory")
        self.assertEqual((n["card"]["source"], n["loading"]["source"]), ("bo3_art", "bo3_art"))
        self.assertIn("do not publish", n["note"])

    def test_kino_names_and_whole_comic_page(self):
        with mock.patch.object(P, "art", return_value=self.art(324)), mock.patch.object(P, "still", return_value=picture(1920, 1080)):
            self.check("zm_theater", P.make({"map": "zm_theater", "title": "Kino der Toten"}, self.out, **QUIET))
        self.assertEqual(sorted(os.listdir(self.out)), ["blackwing_kino_real_card.png", "blackwing_kino_real_loading.png",
                                                        "bw_own_zm_theater_card.png", "bw_own_zm_theater_loading.png"])

    def test_small_menu_picture_is_no_loading_screen(self):
        view = (picture(1280, 544), [1, 2, 3], [4, 5, 6])
        with mock.patch.object(P, "art", return_value=self.art(324)), mock.patch.object(P, "render", return_value=view):
            self.check("zm_sumpf", P.make({"map": "zm_sumpf", "title": "Shi No Numa"}, self.out, **QUIET))
        n = self.notes("zm_sumpf")
        self.assertEqual((n["card"]["source"], n["loading"]["source"], n["loading"]["eye"]), ("bo3_art", "render", [1, 2, 3]))

    def test_small_menu_picture_when_nothing_else(self):
        with mock.patch.object(P, "art", return_value=self.art(324)), mock.patch.object(P, "render", side_effect=FileNotFoundError("no map")):
            self.check("zm_moon", P.make({"map": "zm_moon", "title": "Moon"}, self.out, **QUIET))
        self.assertEqual(self.notes("zm_moon")["loading"]["source"], "bo3_art")

    def test_unknown_map_and_own_eye_are_rendered_once(self):
        view = (picture(1280, 544), [1, 2, 3], [4, 5, 6])
        for name, kw in (("zm_harvest_feast", {}), ("zm_factory", {"eye": [1, 2, 3], "look": [4, 5, 6]})):
            with mock.patch.object(P, "art", side_effect=AssertionError), mock.patch.object(P, "render", return_value=view) as r:
                self.check(name, P.make({"map": name, "title": "A very long map name that has to fit into the picture anyway"}, self.out, **kw, **QUIET))
            self.assertEqual(r.call_count, 1)
            self.assertNotIn("note", self.notes(name))

    def test_bad_input(self):
        for r, kw in (({"map": "../x"}, {}), ({}, {}), ({"map": "zm_a"}, {"eye": [0, 0, 0]})):
            with self.assertRaises(ValueError):
                P.make(r, self.out, **kw, **QUIET)
        self.assertFalse(os.path.exists(self.out))


class Views(unittest.TestCase):
    def test_score(self):
        s, rng = (64, 27), np.random.default_rng(1)
        n = s[0] * s[1]
        room, lit = rng.uniform(150, 1800, n), rng.uniform(0, .7, n)
        good = P.score(room, lit, s)
        self.assertGreater(good, P.score(np.full(n, 40.), lit, s))         # face against a wall
        self.assertGreater(good, P.score(room, np.zeros(n), s))            # dark
        self.assertGreater(good, P.score(np.full(n, np.inf), lit, s))      # only sky

    def test_start_points(self):
        e = [{"targetname": "initial_spawn_points", "origin": "0 0 0"}, {"targetname": "player_respawn_point", "origin": "900 0 0"},
             {"targetname": "player_respawn_point", "origin": "910 0 0"}, {"targetname": "lamp", "origin": "5000 0 0"}]
        self.assertEqual(P.start_points({"starts": [[0, 0, 5]]}, e), [[0, 0, 5], [900, 0, 0]])


# a small stand-in for what the Lua uses of BO7
GAME = r"""
DV, FRONT, LOADED, SHOWN, CLOSED = "", false, {}, {}, 0
CLUA = { PushXHash = function(s) return "#" .. s end, PushXHashAsset = function(s) return s end, PushXHashDvar = function(s) return s end }
Dvar = { GetDvarString = function(n) if n == "kronos_bo6_var" then return DV end return "" end }
Engine = { InFrontend = function() return FRONT end }
RegisterMaterial = function(n) if LOADED[n] then return n end end
local function element()
  return { SetHandleMouse = function() end, addElement = function() end, SetAnchorsAndPosition = function() end, SetAlpha = function() end,
    setImage = function(s, m) s.mat = m end, addElementAfter = function(s, v) SHOWN[#SHOWN + 1] = s.mat end, closeTree = function() CLOSED = CLOSED + 1 end,
    Wait = function(s) ANIM = {}; return ANIM end }
end
SCREEN = { ["0x4bb93bee689a4d0e"] = element() }
MANAGER = { _loadingScreen = SCREEN }
HOSTS = 0
LUI = { GetRoot = function() return element() end, UIElement = { new = function() HOSTS = HOSTS + 1; return element() end }, UIImage = { new = element },
  LoadingScreenManager = { ["0x862bc1029dcfe464"] = function() return MANAGER end } }
"""


class Template(unittest.TestCase):
    def test_marker_and_names(self):
        t = P.loading_lua(["zm_factory", "zm_prototype", "zm_factory"])
        self.assertNotIn("--MAPS", t)
        self.assertEqual(set(re.findall(r"\bzm_[a-z0-9_]+\b", t)), {"zm_factory", "zm_prototype"})      # own_map_rows.built_maps reads these
        for bad in ([], ['zm"x'], ["-"]):
            with self.assertRaises(ValueError):
                P.loading_lua(bad)

    @unittest.skipIf(LuaRuntime is None, "lupa is not installed")
    def test_runs(self):
        with open(os.path.join(TOOLS, "own_map_loading_template.lua"), encoding="utf-8") as f:
            LuaRuntime().compile(f.read())                                  # the template itself is good Lua
        L = LuaRuntime()
        L.execute(GAME)
        g = L.globals()
        L.execute("BLACKWING_OWN_MAPS = { zm_old = true }")
        g.LOADED["bw_own_zm_factory_loading"] = g.LOADED["bw_own_zm_prototype_loading"] = True
        L.execute(P.loading_lua(["zm_factory"]))
        L.execute(P.loading_lua(["zm_prototype"]))                          # a second mod adds its map, no second watcher
        self.assertEqual(sorted(g.BLACKWING_OWN_MAPS), ["zm_factory", "zm_old", "zm_prototype"])
        self.assertEqual(g.HOSTS, 1)

        def step(dv, front=False):
            g.DV, g.FRONT = dv, front
            g.ANIM.onComplete()
            return list(g.SHOWN.values()), g.CLOSED
        self.assertEqual(step("bwkino=2;bwown=-;"), ([], 0))
        self.assertEqual(step("bwown=zm_factory;", True), ([], 0))          # still in the menu
        self.assertEqual(step("bwown=zm_factory_2;"), ([], 0))
        self.assertEqual(step("xbwown=zm_factory;"), ([], 0))
        one = ["bw_own_zm_factory_loading"]
        self.assertEqual(step("bwmap=3;bwown=zm_factory;bwset=1"), (one, 0))
        self.assertEqual(step("bwmap=3;bwown=zm_factory;bwset=1"), (one, 0))
        self.assertEqual(step("bwown=zm_prototype;"), (one + ["bw_own_zm_prototype_loading"], 1))
        self.assertEqual(step("bwown=-;")[1], 2)

    @unittest.skipIf(LuaRuntime is None, "lupa is not installed")
    def test_quiet_without_the_game(self):
        L = LuaRuntime()
        L.execute(P.loading_lua(["zm_factory"]))
        self.assertTrue(L.globals().BLACKWING_OWN_MAPS["zm_factory"])


if __name__ == "__main__":
    unittest.main()
