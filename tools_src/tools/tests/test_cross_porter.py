"""Tests for the Blackwing Cross-Game Porter (tools/cross_porter_core.py). Synthetic fixtures only (made in a temp
folder by this file: skinned xmodel_export, SEModel, OBJ, weapon file, GDT, PNG) - no game files are read.
Run: py -3.12 tools\\tests\\test_cross_porter.py"""
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import cross_porter_core as CP  # noqa: E402

BODY_BONES = [("tag_origin", -1), ("j_mainroot", 0), ("j_spinelower", 1), ("j_spineupper", 2), ("j_spine4", 3),
              ("j_neck", 4), ("j_head", 5), ("j_brow_le", 6), ("j_cheek_ri", 6), ("j_jaw", 6),
              ("j_clavicle_le", 4), ("j_shoulder_le", 10), ("j_elbow_le", 11), ("j_wrist_le", 12),
              ("j_clavicle_ri", 4), ("j_shoulder_ri", 14), ("j_elbow_ri", 15), ("j_wrist_ri", 16),
              ("j_hip_le", 1), ("j_knee_le", 18), ("j_ankle_le", 19), ("j_hip_ri", 1), ("j_knee_ri", 21),
              ("j_ankle_ri", 22), ("j_pouch_helper", 3)]


def make_body(path, bones=BODY_BONES, weights_per_vert=6, material="bw_test_body"):
    """a small skinned body: one quad strip per bone, each vertex weighted to several bones"""
    m = CP.Model("synthetic_body", path)
    m.bones = [CP.Bone(n, p, (0.0, 0.0, float(i))) for i, (n, p) in enumerate(bones)]
    nb = len(bones)
    for i in range(nb):
        z = float(i)
        for x, y in ((0, 0), (1, 0), (1, 1), (0, 1)):
            ws = [((i + k) % nb, 1.0 / weights_per_vert) for k in range(weights_per_vert)]
            m.verts.append(((float(x), float(y), z), ws))
        b = 4 * i
        for tri in ((b, b + 1, b + 2), (b, b + 2, b + 3)):
            m.faces.append((0, 0, [(v, (0.0, 0.0, 1.0), (1, 1, 1, 1), (0.25, 0.75)) for v in tri]))
    m.objects = ["body"]
    m.materials = [(material, material + "_c.png")]
    m.skinned = True
    CP.write_xmodel_export(path, m)
    return path


def make_semodel(path, bone_names=("tag_origin", "j_gun", "j_muzzle", "j_eject"), material="wpn_test"):
    nb = len(bone_names)
    out = bytearray(b"SEModel")
    out += struct.pack("<H", 1)
    out += struct.pack("<H", 0x14) + struct.pack("<BBBIII", 7, 1, 1 | 2 | 4 | 8, nb, 1, 1) + b"\0\0\0"
    for n in bone_names:
        out += n.encode() + b"\0"
    for i in range(nb):
        out += struct.pack("<Bi", 0, i - 1 if i else -1) + struct.pack("<3f", float(i), 0, 0) + struct.pack("<4f", 0, 0, 0, 1)
    vc, fc = 4, 2
    out += struct.pack("<BBBII", 0, 1, 2, vc, fc)
    for p in ((0, 0, 0), (10, 0, 0), (10, 0, 3), (0, 0, 3)):
        out += struct.pack("<3f", *p)
    for uv in ((0, 0), (1, 0), (1, 1), (0, 1)):
        out += struct.pack("<2f", *uv)
    for _ in range(vc):
        out += struct.pack("<3f", 0, -1, 0)
    out += bytes([255, 255, 255, 255]) * vc
    for v in range(vc):
        out += struct.pack("<Bf", v % nb, 0.75) + struct.pack("<Bf", 0, 0.25)
    out += struct.pack("<3B", 0, 1, 2) + struct.pack("<3B", 0, 2, 3)
    out += struct.pack("<i", 0)
    out += material.encode() + b"\0" + b"\1" + (material + "_c.png").encode() + b"\0" + b"\0" + b"\0"
    with open(path, "wb") as fh:
        fh.write(bytes(out))
    return path


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def make_png(path, size=96):
    from PIL import Image
    Image.new("RGB", (size, size), (120, 80, 40)).save(path)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bw_port_test_")
        self.inp = os.path.join(self.tmp, "Greyhound", "exported_files", "bo3", "xmodels", "hero")
        os.makedirs(self.inp)
        self.out = os.path.join(self.tmp, "ports")
        self.hash = os.path.join(self.tmp, "hashes.json")
        os.environ["BW_PORTS_OUT"] = self.out

    def tearDown(self):
        os.environ.pop("BW_PORTS_OUT", None)
        shutil.rmtree(self.tmp, ignore_errors=True)


class Bones(unittest.TestCase):
    def test_aliases(self):
        self.assertEqual(CP.alias_bone("mixamorig:LeftForeArm"), "j_elbow_le")
        self.assertEqual(CP.alias_bone("RightUpLeg"), "j_hip_ri")
        self.assertEqual(CP.alias_bone("upperarm_l"), "j_shoulder_le")
        self.assertEqual(CP.alias_bone("hand_r"), "j_wrist_ri")
        self.assertEqual(CP.alias_bone("index_02_l"), "j_index_le_2")
        self.assertEqual(CP.alias_bone("mixamorig:LeftHandMiddle1"), "j_mid_le_1")
        self.assertEqual(CP.alias_bone("Hips"), "j_mainroot")
        self.assertEqual(CP.alias_bone("J_Head"), "j_head")
        self.assertEqual(CP.alias_bone("j_muzzle", "weapon_view"), "tag_flash")
        self.assertEqual(CP.alias_bone("tag_eject", "weapon_world"), "tag_brass")
        self.assertEqual(CP.alias_bone("some_cape_bone"), "some_cape_bone")

    def test_blocked_target(self):
        for g in ("bo6", "Cold War", "mw2019", "bo4"):
            with self.assertRaises(CP.PortError):
                CP.norm_game(g, as_target=True)
        self.assertEqual(CP.norm_game("bo6"), "bo6")          # a source is fine (local files)
        self.assertEqual(CP.norm_game("T4", as_target=True), "waw")
        self.assertEqual(CP.norm_game("MW2", as_target=True), "iw4x")

    def test_matrix(self):
        rows = {(s, d): lv for s, d, lv, _ in CP.matrix("character")}
        self.assertEqual(rows[("bo3", "bo2")], "mapped")
        self.assertEqual(rows[("waw", "bo7")], "mapped")
        self.assertIn(rows[("bo3", "waw")], ("full", "partial"))
        self.assertNotIn(("bo3", "bo6"), rows)


class XModel(Base):
    def test_round_trip(self):
        p = make_body(os.path.join(self.inp, "body.xmodel_export"))
        m = CP.read_xmodel_export(p)
        self.assertEqual(len(m.bones), len(BODY_BONES))
        self.assertEqual(m.bones[7].name, "j_brow_le")
        self.assertEqual(m.bones[7].parent, 6)
        self.assertEqual(len(m.faces), 2 * len(BODY_BONES))
        self.assertEqual(len(m.verts[0][1]), 6)
        self.assertAlmostEqual(m.faces[0][2][0][3][1], 0.75, places=5)
        self.assertTrue(m.skinned)

    def test_remap_waw_collapses_face_and_caps(self):
        m = CP.read_xmodel_export(make_body(os.path.join(self.inp, "body.xmodel_export")))
        r = CP.remap_rig(m, "body", "waw")
        names = [b.name for b in m.bones]
        self.assertNotIn("j_brow_le", names)
        self.assertIn("j_brow_le", r["collapsed"])
        self.assertEqual(r["missing_required"], [])
        self.assertTrue(all(len(ws) <= 4 for _, ws in m.verts))
        self.assertTrue(all(abs(sum(w for _, w in ws) - 1) < 1e-6 for _, ws in m.verts))
        for i, b in enumerate(m.bones):
            self.assertLess(b.parent, i)                     # parent before child

    def test_remap_bo3_keeps_face(self):
        m = CP.read_xmodel_export(make_body(os.path.join(self.inp, "body.xmodel_export")))
        CP.remap_rig(m, "body", "bo3")
        self.assertIn("j_brow_le", [b.name for b in m.bones])

    def test_bone_budget(self):
        bones = BODY_BONES + [("j_extra_%d" % i, 3) for i in range(200)]
        m = CP.read_xmodel_export(make_body(os.path.join(self.inp, "big.xmodel_export"), bones, 2))
        r = CP.remap_rig(m, "body", "waw")
        self.assertLessEqual(r["bones_after"], 128)
        self.assertEqual(r["missing_required"], [])

    def test_mixamo_rig_binds(self):
        bones = [("mixamorig:Hips", -1), ("mixamorig:Spine", 0), ("mixamorig:Spine1", 1), ("mixamorig:Neck", 2),
                 ("mixamorig:Head", 3), ("mixamorig:LeftArm", 2), ("mixamorig:LeftForeArm", 5),
                 ("mixamorig:LeftHand", 6), ("mixamorig:RightArm", 2), ("mixamorig:RightForeArm", 8),
                 ("mixamorig:RightHand", 9), ("mixamorig:LeftUpLeg", 0), ("mixamorig:LeftLeg", 11),
                 ("mixamorig:LeftFoot", 12), ("mixamorig:RightUpLeg", 0), ("mixamorig:RightLeg", 14),
                 ("mixamorig:RightFoot", 15)]
        m = CP.read_xmodel_export(make_body(os.path.join(self.inp, "mix.xmodel_export"), bones, 2))
        r = CP.remap_rig(m, "body", "bo3")
        self.assertEqual(r["missing_required"], [])
        self.assertTrue(r["added_tag_origin"])
        self.assertEqual(m.bones[0].name, "tag_origin")


class SEModel(Base):
    def test_read(self):
        m = CP.read_semodel(make_semodel(os.path.join(self.inp, "gun.semodel")))
        self.assertEqual([b.name for b in m.bones], ["tag_origin", "j_gun", "j_muzzle", "j_eject"])
        self.assertEqual(len(m.faces), 2)
        self.assertEqual(m.materials[0][0], "wpn_test")
        self.assertTrue(m.skinned)
        self.assertEqual(len(m.verts[1][1]), 2)


class CharacterPorts(Base):
    def test_bo3_to_waw_full_output(self):
        body = make_body(os.path.join(self.inp, "hero_body.xmodel_export"))
        make_png(os.path.join(self.inp, "bw_test_body_c.png"))
        r = CP.port_character("Test Hero", "bo3", "waw", body, hash_file=self.hash, log=lambda *_: None)
        d = r["dir"]
        self.assertTrue(d.startswith(self.out))
        self.assertTrue(os.path.isfile(os.path.join(d, "README.txt")))
        self.assertTrue(os.path.isfile(os.path.join(d, "source_data", "bw_port_test_hero.gdt")))
        xm = os.path.join(d, "model_export", "blackwing_ports", "test_hero", "c_bw_test_hero_fb.xmodel_export")
        self.assertTrue(os.path.isfile(xm))
        back = CP.read_xmodel_export(xm)
        self.assertNotIn("j_brow_le", [b.name for b in back.bones])
        self.assertEqual(r["gsc_lint"], [])
        self.assertEqual(r["licence"]["id"], "game-asset-local-only")     # Greyhound folder
        self.assertGreater(r["licence"]["hashes_registered"], 0)
        self.assertTrue(r["textures"]["files"], r["textures"])
        self.assertTrue(any(f.lower().endswith(".tga") for f in r["textures"]["files"]))
        with open(self.hash, encoding="utf-8") as fh:
            self.assertTrue(json.load(fh)["local_only"])
        import publish_safety as PS
        rep = PS.scan([d])
        blocks = [f for f in rep["findings"] if f["sev"] == PS.BLOCK]
        self.assertTrue(any("LOCAL USE ONLY" in f["why"] or "local use only" in f["why"] for f in blocks))

    def test_bo3_target_entry(self):
        body = make_body(os.path.join(self.inp, "b.xmodel_export"))
        hands = make_body(os.path.join(self.inp, "v.xmodel_export"),
                          [("tag_view", -1), ("tag_torso", 0), ("j_shoulder_le", 1), ("j_elbow_le", 2),
                           ("j_wrist_le", 3), ("j_shoulder_ri", 1), ("j_elbow_ri", 5), ("j_wrist_ri", 6)], 2)
        r = CP.port_character("Port Guy", "waw", "bo3", body, hands=hands, licence="own", hash_file=self.hash,
                              log=lambda *_: None)
        with open(os.path.join(r["dir"], "sheets", "player_characters_port.json"), encoding="utf-8") as fh:
            row = json.load(fh)[0]
        self.assertEqual(row["body"], "c_bw_port_guy_fb")
        self.assertEqual(row["viewhands"], "c_bw_port_guy_viewhands")
        self.assertEqual(r["parts"]["viewhands"]["rig"]["missing_required"], [])
        self.assertEqual(r["licence"]["publish"], "ok (own)")
        self.assertFalse(os.path.exists(self.hash))                       # own: nothing registered

    def test_script_targets_map_to_stock(self):
        body = make_body(os.path.join(self.inp, "soldier_body.xmodel_export"))
        res = {}
        for dst in ("bo2", "iw4x", "iw5"):
            r = CP.port_character("Arctic Soldier", "bo3", dst, body, hints="soldier arctic", hash_file=self.hash,
                                  log=lambda *_: None)
            self.assertEqual(r["result"], "mapped")
            self.assertEqual(r["gsc_lint"], [], (dst, r["gsc_lint"]))
            self.assertTrue(any("CANNOT load custom models" in x for x in r["manual"]))
            self.assertFalse(os.path.isdir(os.path.join(r["dir"], "model_export")))
            res[dst] = r
        self.assertIn("arctic", res["iw4x"]["mapped"][0])

    def test_bo7_nearest_body(self):
        body = make_body(os.path.join(self.inp, "jedi_robe.xmodel_export"))
        r = CP.port_character("Robed Jedi", "bo3", "bo7", body, hints="robe jedi", hash_file=self.hash,
                              log=lambda *_: None)
        self.assertEqual(r["result"], "mapped")
        with open(os.path.join(r["dir"], "bo7", "hero_body_port.json"), encoding="utf-8") as fh:
            row = json.load(fh)["row"]
        self.assertTrue(row["body"].startswith("body_"))


class WeaponPorts(Base):
    WF = ("WEAPONFILE\\displayName\\WEAPON_TEST\\weaponClass\\rifle\\fireType\\Full Auto\\fireTime\\0.08\\damage\\40"
          "\\minDamage\\25\\maxDamageRange\\1200\\minDamageRange\\2400\\clipSize\\30\\maxAmmo\\180\\reloadTime\\2.1"
          "\\reloadEmptyTime\\2.6\\idleAnim\\viewmodel_test_idle\\fireSound\\weap_test_fire")

    def stats(self):
        p = os.path.join(self.inp, "test_ar")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(self.WF)
        return p

    def test_parse_weaponfile(self):
        s = CP.read_stats(self.stats())
        self.assertEqual(s["class"], "ar")
        self.assertAlmostEqual(s["rpm"], 750.0)
        self.assertEqual(s["mag"], 30)
        self.assertEqual(s["fire"], "auto")
        self.assertEqual(s["anims"]["idleAnim"], "viewmodel_test_idle")

    def test_gdt_parse(self):
        p = os.path.join(self.inp, "w.gdt")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write('{\n\t"my_smg" ( "weapon.gdf" )\n\t{\n\t\t"damage" "35"\n\t\t"fireTime" "0.06"\n'
                     '\t\t"clipSize" "32"\n\t\t"weaponClass" "smg"\n\t}\n}\n')
        s = CP.read_stats(p)
        self.assertEqual(s["class"], "smg")
        self.assertAlmostEqual(s["rpm"], 1000.0)

    def test_bo1_to_bo3_weapon(self):
        view = make_semodel(os.path.join(self.inp, "gun_view.semodel"))
        r = CP.port_weapon("Test AR", "bo1", "bo3", view=view, stats=self.stats(), hash_file=self.hash,
                           log=lambda *_: None)
        gdt = read(os.path.join(r["dir"], "source_data", "bw_port_test_ar_weapons.gdt"))
        self.assertIn('"test_ar" ( "weapon.gdf" )', gdt)
        self.assertIn('"test_ar_upgraded" ( "weapon.gdf" )', gdt)
        self.assertIn('"fireTime" "0.0800"', gdt)
        self.assertEqual(r["pap_out"]["damage"], "80")
        self.assertEqual(r["pap_out"]["maxAmmo"], "270")
        rig = r["parts"]["weapon_view"]["rig"]
        self.assertEqual(rig["renamed"].get("j_muzzle"), "tag_flash")
        self.assertEqual(rig["renamed"].get("j_eject"), "tag_brass")
        self.assertEqual(rig["renamed"].get("j_gun"), "tag_weapon")
        self.assertEqual(rig["missing_required"], [])
        csv = read(os.path.join(r["dir"], "gamedata", "weapons", "zm", "bw_port_test_ar.csv"))
        self.assertTrue(csv.splitlines()[1].startswith("test_ar,test_ar_upgraded,"))

    def test_to_waw_weapon_file(self):
        r = CP.port_weapon("Test AR", "bo3", "waw", stats=self.stats(), hash_file=self.hash, log=lambda *_: None)
        wf = read(os.path.join(r["dir"], "raw", "weapons", "sp", "test_ar"))
        kv = CP.parse_weaponfile(wf)
        self.assertEqual(kv["clipSize"], "30")
        self.assertEqual(kv["weaponClass"], "rifle")
        self.assertTrue(os.path.isfile(os.path.join(r["dir"], "raw", "weapons", "sp", "test_ar_upgraded")))
        self.assertTrue(any("anims + sounds" in x for x in r["manual"]))   # different family, Mod Tools not here

    def test_obj_world_model_to_cod4(self):
        obj = os.path.join(self.inp, "gun_world.obj")
        with open(obj, "w") as fh:
            fh.write("v 0 0 0\nv 10 0 0\nv 10 0 3\nv 0 0 3\nvt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\nvn 0 -1 0\n"
                     "f 1/1/1 2/2/1 3/3/1\nf 1/1/1 3/3/1 4/4/1\n")
        r = CP.port_weapon("Obj Gun", "own", "cod4", world=obj, cls="smg", hash_file=self.hash, log=lambda *_: None)
        self.assertEqual(r["licence"]["id"], "game-asset-local-only")     # Greyhound folder name wins over 'own'
        self.assertTrue(os.path.isfile(os.path.join(r["dir"], "raw", "weapons", "mp", "obj_gun_mp")))
        self.assertEqual(r["parts"]["weapon_world"]["rig"]["missing_required"], ["tag_flash"])
        self.assertTrue(any("no zombies mode" in w for w in r["warnings"]))

    def test_iw5_nearest_gun(self):
        p = os.path.join(self.inp, "fast.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"class": "ar", "rpm": 900, "mag": 40, "reserve": 200, "damage": 30}, fh)
        r = CP.port_weapon("Fast AR", "bo3", "iw5", stats=p, hash_file=self.hash, log=lambda *_: None)
        self.assertIn("iw5_fad_mp", r["mapped"][0])
        self.assertEqual(r["gsc_lint"], [], r["gsc_lint"])
        r2 = CP.port_weapon("Fast AR", "bo3", "bo2", stats=p, hash_file=self.hash, log=lambda *_: None)
        self.assertEqual(r2["gsc_lint"], [], r2["gsc_lint"])

    def test_bo7_gun_key(self):
        r = CP.port_weapon("MR6 Port", "bo3", "bo7", gun_key="pistol_standard", licence="own", hash_file=self.hash,
                           log=lambda *_: None)
        self.assertIn("sat_pi_alcor", r["mapped"][0])
        self.assertEqual(r["result"], "mapped")


class Licence(Base):
    def test_manifest_licence_wins(self):
        lib = os.path.join(self.tmp, "asset_library", "own", "crate")
        os.makedirs(lib)
        with open(os.path.join(lib, "asset_manifest.json"), "w", encoding="utf-8") as fh:
            json.dump({"format": "blackwing_asset_manifest", "licence": {"id": "CC0"}}, fh)
        p = make_body(os.path.join(lib, "crate.xmodel_export"))
        self.assertEqual(CP.detect_licence([p], "bo3")["id"], "CC0")
        self.assertEqual(CP.detect_licence([os.path.join(self.inp, "x")], "own")["id"], "game-asset-local-only")

    def test_out_dir_guard(self):
        d = CP.port_dir_for("..\\..\\evil name", "bo3", "waw", self.out)
        self.assertEqual(os.path.dirname(d), os.path.abspath(self.out))
        self.assertEqual(CP.safe_id("..\\..\\x"), "x")


if __name__ == "__main__":
    unittest.main(verbosity=1)
