"""bw_sabers: tables, dry run of one saber, eight crystals, fallbacks, the Armory words. Needs the converted sabers of this PC for the port itself; the rest runs anywhere"""
import copy
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np  # noqa: E402

import bw_sabers as B  # noqa: E402
from bw_port import melee, schema as S  # noqa: E402

HOLD = os.environ.get("BW_TEST_HOLD") or ("F:/Blackwing_Backups/holding" if os.path.isdir("F:/Blackwing_Backups/holding") else None)
LOCAL = os.path.isfile(os.path.join(B.GUNS, B.PREFIX + "frost", "view.cast")) and os.path.isdir(B.recordings())


class Tables(unittest.TestCase):
    def test_every_name_is_in_its_table(self):
        e, m = B.data("elements"), set(B.data("models"))
        self.assertEqual(tuple(e["crystals"]), S.CRYSTALS)
        self.assertEqual(len(e["colours"]), 10)
        for c, d in e["colours"].items():
            self.assertIn(d["crystal"], e["crystals"])
            self.assertIn(d["light_fx"], e["light_fx"])
            for n in ("bw_v_%s", "bw_g_%s", "bw_v_%s_b0", "bw_v_%s_b5", "bw_g_%s_t"):
                self.assertIn(n % (B.PREFIX + c), m)
        for c in e["crystals"].values():
            self.assertIn(c["ribbon"], e["colours"])
            self.assertIn("x_" + c["sound"], B.data("sounds")["sounds"])

    def test_effect_names_are_on_every_zombies_map(self):
        e, k = B.data("elements"), B.known_effects()
        self.assertEqual([x for x in [*e["light_fx"].values(), *e["base"].values(), *(c[f] for c in e["crystals"].values() for f in ("hit_fx", "stay_fx") if c[f])] if x not in k], [])

    def test_a_missing_move_and_sound_fall_back(self):
        k = {"clips": copy.deepcopy(B.data("clips")), "sounds": {"sounds": {}}, "recordings": "", "elements": B.data("elements")}
        del k["clips"]["clips"]["stab"]
        self.assertIsNone(melee.clip(k, "stab"))
        self.assertIsNotNone(melee.clip(k, "block"))
        flags = []
        a = melee.audio(k, "", "luke", flags, "x")
        self.assertEqual({r["method"] for r in a.values()}, {"archetype fallback"})
        self.assertEqual(len(flags), len(S.MELEE_SOUNDS))

    def test_the_hand_stays_in_the_guard(self):
        """the first row of the guard: hand 16 forward, 8.5 right, 8.5 down (inches)"""
        t = melee.clip({"clips": B.data("clips")}, "idle")["tracks"]["tag_weapon"]
        self.assertLess(np.abs(np.array(t["loc"][0][1]) / 2.54 - (16, -8.5, -8.5)).max(), .3)


@unittest.skipUnless(LOCAL, "the converted sabers or the recordings are not on this PC")
class Port(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = tempfile.mkdtemp(prefix="bw_sabers_test_", dir=HOLD)
        cls.r = B.build("frost", cls.out, log=lambda *a: None)
        cls.man, cls.stock, cls.models = cls.r["data"], B.known_effects(), set(B.data("models"))

    def test_dry_run(self):
        self.assertEqual((self.r["result"], self.r["problems"]), ("PASS", []))
        q = B.rows(self.man, self.stock, self.models)
        self.assertEqual(len(q), len(S.SLOTS_MELEE) + len(S.MELEE_SOUNDS) + len(S.MELEE_FX))
        self.assertFalse([x for x in q if x[2] == "MISSING"])
        self.assertFalse([t for t in self.man["textures"] if t["state"] != "ok"])
        self.assertEqual({c["fps"] for c in self.man["melee"]["animations"].values()}, {S.FPS})

    def test_length_and_sockets(self):
        at = {(s["model"], s["name"]): np.array(s["position"]) for s in self.man["sockets"]}
        self.assertAlmostEqual(self.man["models"]["worldmodel"]["bounds"]["maxs"][0], 39, delta=.1)          # inches, not 15
        for w in ("viewmodel", "worldmodel"):
            self.assertTrue(set(S.SOCKETS) | {"tag_blade_start", "tag_blade_tip"} <= {n for m, n in at if m == w})
            self.assertTrue(30 < np.linalg.norm(at[w, "tag_blade_tip"] - at[w, "tag_flash"]) < 40)
            self.assertLess(np.linalg.norm(at[w, "tag_weapon"] - at[w, "tag_ik_loc_ri"]), .01)

    def test_eight_crystals_and_a_bad_one(self):
        self.assertEqual([k for k, t in B.crystal_rows(self.man, self.stock, self.models) if any(t.values())], [])
        bad = copy.deepcopy(self.man)
        p = bad["elemental_variant"]["presets"]
        p["fire"]["light_rgb"], p["cryo"]["impact_fx"], p["void"]["ribbon_model"] = [255, 95, 300], "vfx_placeholder", "nothing_t"
        del p["shock"]["flags"]
        r = dict(B.crystal_rows(bad, self.stock, self.models))
        self.assertTrue(r["fire"]["light"] and r["cryo"]["effects"] and r["void"]["ribbon"] and r["shock"]["fields"])
        self.assertFalse(any(r["toxic"].values()))
        self.assertTrue(S.problems(bad))
        bad = copy.deepcopy(self.man)
        bad["elemental_variant"]["presets"]["fire"]["light_rgb"][0] = 256
        self.assertTrue(any("no colour" in x for x in S.problems(bad)))

    def test_an_older_manifest_is_still_the_same_schema(self):
        old = {k: v for k, v in self.man.items() if k not in ("melee", "elemental_variant")}
        self.assertEqual(S.problems(old), [])
        self.assertEqual(S.compare(old, self.man), [])
        self.assertNotIn("melee", S.json_schema("weapon")["required"])

    def test_the_kit_is_never_taken_from_a_file_beside_the_model(self):
        with self.assertRaises(Exception) as e:
            melee.add(dict(self.man, flags=[]), self.out, {"_hand": set(), "melee": {}})
        self.assertIn("by hand", str(e.exception))


class Card(unittest.TestCase):
    def setUp(self):
        self.k = tempfile.mkdtemp(prefix="bw_sabers_card_", dir=HOLD)
        self.key, self.m = B.PREFIX + "ember", {"bw_v_%sember" % B.PREFIX, "bw_g_%sember_t" % B.PREFIX}

    def put(self, sounds=2):
        e = B.data("elements")
        d = os.path.join(self.k, "mods", B.MOD, "scripts")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "zm_blackwing_lightsaber.gsc"), "w", encoding="utf-8") as f:
            f.write('bwl_add(1, "ember", "Red", "ember", "sith", "red", 1);\nbwl_path(1, "1 2");\nlevel.bwl_sn["a"] = "one";\nlevel.bwl_sn["b"] = "two";\n' + "".join('level thread bwl_load("x", "%s");\n' % n for n in [*e["light_fx"].values(), *e["base"].values()]))
        a = os.path.join(self.k, "Assets", "Audio", "bw_saber")
        os.makedirs(a, exist_ok=True)
        for n in ("one", "two")[:sounds]:
            open(os.path.join(a, n + ".ogg"), "w").close()

    def test_nothing_there(self):
        self.assertEqual(B.card(self.key, self.k, set()), ["no hands yet", "no sound yet", "no fx yet"])

    def test_everything_there(self):
        self.put()
        self.assertEqual(B.card(self.key, self.k, self.m), ["hands OK", "sound OK", "fx OK", "moves OK", "crystal: Fire"])
        self.assertEqual(B.card(self.key, self.k, self.m, on=False), ["hands OK", "no sound yet", "no fx yet"])

    def test_words_for_the_armory(self):
        self.assertIsNone(B.words(self.key, self.k, self.m))
        self.put()
        self.assertIsNone(B.words("t6_dsr50", self.k, self.m))
        self.assertIsNone(B.words(self.key, self.k, self.m, on=lambda m: False))
        self.assertEqual(B.words(self.key, self.k, self.m, on=lambda m: m == B.MOD)[-1], "crystal: Fire")

    def test_half_of_it(self):
        self.put(1)
        self.assertEqual(B.card(self.key, self.k, {"bw_v_" + self.key})[:3], ["hands OK", "1 of 2 sounds", "no fx yet"])


if __name__ == "__main__":
    unittest.main()
