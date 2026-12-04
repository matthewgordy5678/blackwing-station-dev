"""test_bo7_texture_pack.py - name finder, texture pack and camo maker on pretend folders. Never touches the game."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bo7_texture_pack as T  # noqa: E402
import camo_maker as C  # noqa: E402
from PIL import Image  # noqa: E402

HID = "ximage_0123456789abcdef"


def data(png):
    def m(colour, files, pic, rgb=(120, 120, 120), **k):
        return dict({"slots": {"47": colour, "48": colour + "_n"}, "models": [], "files": files, "picture_in": pic, "rgb": list(rgb),
                     "size": [256, 256], "png": png, "chance": "one file"}, **k)
    d = {"m8/floor_a": m("pic_a", ["zm_sat_firefly.ff"], ["global.ff"], models=["zm_sat_firefly_ins_1_high"]),
         "tw/wall_b": m("pic_b", ["zm_sat_firefly.ff"], ["zm_sat_firefly.ff"]),
         "tw/wall_c": m("pic_a", ["zm_sat_firefly.ff"], ["global.ff"]),
         "m/chair": m("pic_d", ["zm_sat_firefly.ff"], ["global.ff"])}
    by = {}
    for k, v in d.items():
        by.setdefault(v["slots"]["47"], []).append(k)
    return {"materials": d, "images": by}


class T1(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.old = T.PACKS, T.MODS, T.NAMES, T.P.KRONOS, C.MADE, C.NAMES
        self.k = os.path.join(self.t, "kronos")
        T.PACKS, T.MODS, T.NAMES = self.t + "/packs", self.k + "/mods", self.t + "/names.json"
        T.P.KRONOS, C.MADE, C.NAMES = self.k, self.t + "/camos", self.t + "/camo_names.json"
        os.makedirs(T.MODS)
        os.makedirs(self.k + "/Assets/Images")
        self.png = os.path.join(self.t, "ours.png")
        Image.new("RGB", (300, 200), (200, 10, 10)).save(self.png)
        self.d = data(self.png)

    def tearDown(self):
        T.PACKS, T.MODS, T.NAMES, T.P.KRONOS, C.MADE, C.NAMES = self.old
        shutil.rmtree(self.t)

    def build(self, rows, **k):
        return T.build(dict({"name": "x", "map": "zm_sat_firefly", "rows": rows}, **k), data=self.d, namer=lambda im, log=None: {i: i for i in im})

    def test_hash_forms(self):
        self.assertEqual(T.image_hash("c_zmb_reveal_cloudy_tile"), "78d690db79305c6d")
        self.assertEqual(T.image_hash("bwt_n40hkaenqzcabnzg"), "78d690db79305c6d")
        self.assertEqual(T.image_hash("ximage_f8d690db79305c6d"), "78d690db79305c6d")      # bit 63 does not count
        self.assertTrue(T.is_hidden(HID) and not T.is_hidden("pic_a"))

    def test_names_remembered_and_checked(self):
        h = "78d690db79305c6d"
        T.jsave(T.NAMES, {h: "bwt_n40hkaenqzcabnzg"})
        self.assertEqual(T.names_for(["ximage_" + h], finder="nothing"), {"ximage_" + h: "bwt_n40hkaenqzcabnzg"})
        T.jsave(T.NAMES, {h: "wrong_name"})                                  # a wrong remembered name is not used
        with self.assertRaises(RuntimeError):
            T.names_for(["ximage_" + h], finder=self.t + "/no.exe")

    @unittest.skipUnless(os.path.isfile(T.FINDER) and os.environ.get("BW_SLOW"), "slow: set BW_SLOW=1")
    def test_finder_itself(self):
        n = T.names_for([HID])[HID]
        self.assertEqual(T.image_hash(n), T.image_hash(HID))

    def test_kind_and_chance(self):
        m = self.d["materials"]
        self.assertEqual([T.surface_kind(n, r) for n, r in m.items()], ["world", "world", "world", "prop"])
        self.assertEqual(T.chance_on(m["m8/floor_a"], "zm_sat_firefly"), "shared file")
        self.assertEqual(T.chance_on(m["tw/wall_b"], "zm_sat_firefly"), "one file")
        self.assertEqual(T.chance_on(m["tw/wall_b"], "zm_sat_mantis"), "unknown")

    def test_auto_plan_each_picture_once(self):
        s = [{"name": "our_floor", "surface": "floor", "rgb": [0, 0, 0], "colour": self.png, "normal": None, "gloss": None},
             {"name": "our_wall", "surface": "wall", "rgb": [0, 0, 0], "colour": self.png, "normal": None, "gloss": None},
             {"name": "our_wall2", "surface": "wall", "rgb": [0, 0, 0], "colour": self.png, "normal": None, "gloss": None}]
        p = T.plan_from_map("mus", "zm_sat_firefly", data=self.d, surfaces=s)
        self.assertEqual([(r["from"], r["material"]) for r in p["rows"]], [("our_floor", "m8/floor_a"), ("our_wall", "tw/wall_b")])

    def test_build_conflict_and_missing(self):
        p = self.build([{"material": "m8/floor_a", "colour": self.png, "normal": self.png}, {"material": "tw/wall_c", "colour": self.png},
                        {"material": "no/such", "colour": self.png}, {"material": "tw/wall_b", "colour": "gone.png"}])
        self.assertEqual([r["file"] for r in p["rows"]], ["pic_a.png", "pic_a_n.png"])
        self.assertEqual(p["rows"][0]["also_on"], ["tw/wall_c"])
        self.assertEqual(p["rows"][0]["size"], [256, 256])
        self.assertTrue(any("CONFLICT" in n for n in p["notes"]) and len(p["notes"]) == 3)
        self.assertTrue(os.path.isfile(T.PACKS + "/x/preview.png"))

    def test_same_material_channel_conflict_is_reported(self):
        other = os.path.join(self.t, "other.png")
        Image.new("RGB", (300, 200), (10, 20, 200)).save(other)
        p = self.build([{"material": "m8/floor_a", "colour": self.png},
                        {"material": "m8/floor_a", "colour": other}])
        self.assertEqual(len(p["rows"]), 1)
        self.assertTrue(any("different content" in n and "pic_a" in n for n in p["notes"]))

    def test_packed_normal(self):
        n = os.path.join(self.t, "n.png")
        Image.new("RGB", (8, 8), (10, 20, 255)).save(n)
        self.assertEqual(T.convert({"colour": self.png, "normal": n}, (4, 4))["48"].getpixel((1, 1)), (80, 20, 255, 10))

    def test_install_restore(self):
        self.build([{"material": "m8/floor_a", "colour": self.png}])
        with self.assertRaises(RuntimeError):
            T.install("x", running=True)
        d = T.install("x", running=False)
        self.assertEqual(sorted(os.listdir(d)), [T.MARK, "images", "mod.json"])
        os.makedirs(T.MODS + "/bw_tex_foreign")                          # no mark: not ours, must stay
        self.assertEqual(T.restore(running=False), ["bw_tex_x"])
        self.assertEqual(os.listdir(T.MODS), ["bw_tex_foreign"])

    def test_someone_else_has_the_picture(self):
        self.build([{"material": "m8/floor_a", "colour": self.png}])
        os.makedirs(T.MODS + "/other/images")
        shutil.copy(self.png, T.MODS + "/other/images/pic_a.png")
        self.assertTrue(any(k == "STOP" and "already replaced" in t for k, t in T.check("x")))
        with self.assertRaises(RuntimeError):
            T.install("x", running=False)

    def test_fair_test(self):
        p = T.fair_test(data=self.d, folder=self.t + "/fp")
        self.assertEqual([r["material"] for r in p["rows"]], ["m8/floor_a"])              # same picture only once, wall_b has no floor word

    # ---- camo maker
    def test_camo(self):
        live = self.k + "/Assets/Camos"
        d = C.make("My Camo!", self.png, "camo_gold", "0-2,35", 64)
        self.assertEqual((d["name"], d["slots"]), ("my_camo", [0, 1, 2, 35]))
        with self.assertRaises(RuntimeError):
            C.install("my_camo", live, running=True)
        dst = C.install("my_camo", live, running=False)
        self.assertEqual(sorted(os.listdir(dst + "/camo_gold")), ["0.png", "1.png", "2.png", "35.png"])
        with Image.open(dst + "/camo_gold/0.png") as im:
            self.assertEqual(im.size, (64, 64))
        C.make_test("CAMO_gold")
        self.assertTrue(any(k == "STOP" for k, _ in C.check("slot_test", live)))          # same camo twice
        self.assertEqual(C.restore(live=live, running=False), ["my_camo"])
        self.assertFalse(any(k == "STOP" for k, _ in C.check("slot_test", live)))

    def test_camo_bad_input(self):
        for s in ("36", "a", "0-99", "-1"):
            with self.assertRaises(RuntimeError):
                C.slots_of(s)
        with self.assertRaises(RuntimeError):
            C.make("a", self.png, "../../evil", "0", 64)
        self.assertEqual(C.packs(), [])


if __name__ == "__main__":
    unittest.main()
