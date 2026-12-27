"""Guns of our own Call of Duty export keep their own moves (12-26). No game files are needed."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from bw_port import adapters as AD, assets as A

GALIL = ["viewmodel_galil_" + n for n in (
    "idle_loop fire reload reload_empty sprint_in sprint_loop sprint_out pullout first_raise putaway ads_up ads_down flame_ft_idle flame_reload flame_reload_empty "
    "flame_fire flame_pullout flame_putaway flame_sprint_loop flame_ads_up flame_ads_down flame_idle_loop acog_ads_up").split()]


def clip(**tracks):
    return {"slot": "reload", "tracks": {b: {"loc": v, "rot": [(0, (0, 0, 0, 1))]} for b, v in tracks.items()}, "modifiers": {}, "anim_type": 0,
            "modes": {b: {"loc": "absolute", "rot": "absolute"} for b in tracks}}


class Moves(unittest.TestCase):
    def test_the_gun_and_not_its_flamethrower(self):
        self.assertEqual(A.gun_stem(GALIL), "viewmodel_galil")
        got = A.choose("weapon", GALIL, ["viewmodel_galil"])
        self.assertEqual({k: v[16:] for k, v in got.items()}, {"idle": "idle_loop", "fire": "fire", "reload": "reload", "reload_empty": "reload_empty", "sprint": "sprint_loop",
                                                               "raise": "pullout", "drop": "putaway", "ads_in": "ads_up", "ads_out": "ads_down"})

    def test_one_foreign_clip_names_no_gun(self):
        self.assertIsNone(A.gun_stem(["o_command_01_05_theprestige_gun_fiveseven"]))

    REST = {"j_gun": ((0, 0, 0), (0, 0, 0, 1)), "tag_clip": ((10.7, 0, .7), (0, 0, 0, 1)), "j_bolt": ((16.7, -2.5, 7.9), (0, 0, 0, 1))}

    def test_a_magazine_that_starts_at_zero_counts_from_its_place(self):
        c = clip(tag_clip=[(0, (0, 0, 0)), (20, (5, -9, -60)), (40, (0, 0, 0))], j_wrist_ri=[(0, (-29.4, 0, 0))])
        self.assertEqual(A.from_rest([c], self.REST), {"tag_clip"})
        self.assertEqual(c["modes"]["j_wrist_ri"]["loc"], "absolute")          # arms are not in the gun: their word stays
        flags = []
        t = A.absolute(c, self.REST, flags, "x")["tracks"]
        self.assertEqual([tuple(round(x, 3) for x in v) for _f, v in t["tag_clip"]["loc"]], [(10.7, 0, .7), (15.7, -9, -59.3), (10.7, 0, .7)])
        self.assertEqual(t["j_wrist_ri"]["loc"], [(0, (-29.4, 0, 0))])

    def test_real_places_stay(self):
        c = clip(tag_clip=[(0, (10.7, 0, .7)), (20, (15, -9, -60)), (40, (10.7, 0, .7))])
        self.assertEqual(A.from_rest([c], self.REST), set())
        both = clip(tag_clip=[(0, (0, 0, 0))], j_bolt=[(0, (16.7, -2.5, 7.9))])      # one says so, one says the other: nothing is changed
        self.assertEqual(A.from_rest([both], self.REST), set())

    def test_the_cast_is_taken_only_inside_our_export(self):
        with tempfile.TemporaryDirectory() as d:
            g = os.path.join(d, "geometry")
            os.makedirs(g)
            for n in ("a_view_LOD0.glb", "a_view_LOD0.cast", "a_world_LOD0.glb"):
                open(os.path.join(g, n), "w").close()
            p, k = os.path.join(g, "a_view_LOD0.glb"), {"more": ["called=A", "world=a_world_LOD0.glb"]}
            self.assertEqual(AD._twin(p, k), (p, k))                                 # no export
            open(os.path.join(d, "export_report.json"), "w").close()
            self.assertEqual(AD._twin(p, k), (p, k))                                 # the world shape has no .cast: all stays as it was
            open(os.path.join(g, "a_world_LOD0.cast"), "w").close()
            self.assertEqual(AD._twin(p, k), (p[:-4] + ".cast", {"more": ["called=A", "world=a_world_LOD0.cast"]}))


if __name__ == "__main__":
    unittest.main()
