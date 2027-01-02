"""Tests for bo3_map_checker.py (12-01, claude-bo3-checker). Synthetic data only: a fake Mod Tools folder and a fake
BO3 project in a temp dir. Never touches the real project, the Mod Tools or the game.

Run:  py -3.12 tools\\tests\\test_bo3_map_checker.py
"""
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import bo3_map_checker as C  # noqa: E402


def write(path, text, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        f.write(text)


def png(path, w, h):
    raw = b"".join(b"\x00" + b"\x80\x80\x80" * w for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    write(path, data, "wb")


def gdt(entries):
    out = ["{"]
    for name, kind, keys in entries:
        out.append('\t"%s" ( "%s.gdf" )' % (name, kind))
        out.append("\t{")
        for k, v in keys.items():
            out.append('\t\t"%s" "%s"' % (k, v.replace("\\", "\\\\")))
        out.append("\t}")
    out.append("}")
    return "\n".join(out) + "\n"


GOOD_GSC = """#using scripts\\codescripts\\struct;
#using scripts\\zm\\helper;
#insert scripts\\shared\\shared.gsh;
#define ICON "hud_icon_b"
#precache( "material", "hud_icon_a" );
#precache( "material", ICON );

function main()
{
    for ( i = 0; i < 3; i++ )
        level.x = i;
    if ( isdefined( level.y ) &&
         level.y )
        return;
    level thread helper::go();
}
"""


class Fixture:
    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="bo3chk_")
        self.tools = os.path.join(self.tmp, "Call of Duty Black Ops III")
        self.proj = os.path.join(self.tmp, "zm_test", "zm_test")
        t, p = self.tools, self.proj
        write(os.path.join(t, "bin", "linker_modtools.exe"), "")
        write(os.path.join(t, "source_data", "stock.gdt"), gdt([("stock_model", "xmodel", {"filename": "x.xmodel_bin"}),
                                                                ("stock_mat", "material", {"colorMap": "stock_img"}),
                                                                ("stock_img", "image", {"baseImage": "texture_assets\\s.tif"})]))
        write(os.path.join(t, "zone_source", "all", "assetlist", "zm_common.csv"), "xmodel,listed_model\nweapon,ar_standard_zm\n")
        write(os.path.join(t, "share", "raw", "scripts", "codescripts", "struct.csc"), "// stock\n")
        write(os.path.join(t, "share", "raw", "scripts", "codescripts", "struct.gsc"), "// stock\n")
        write(os.path.join(t, "share", "raw", "scripts", "shared", "shared.gsh"), "// stock\n")
        write(os.path.join(t, "share", "raw", "fx", "fire", "fx_test.efx"), "x")
        os.makedirs(os.path.join(t, "share", "raw", "maps", "zm"), exist_ok=True)
        # the project
        write(os.path.join(p, "zone_source", "zm_test.zone"), "\n".join([
            ">class,zm_mod_level", "xmodel,stock_model", "xmodel,listed_model", "xmodel,our_model", "material,our_mat",
            "material,mc/stock_mat", "weapon,ar_standard_zm", "fx,fire/fx_test", "sound,zm_test",
            "scriptparsetree,scripts/zm/zm_test.gsc", "col_map,maps/zm/zm_test.d3dbsp", "include,our_pkg"]) + "\n")
        write(os.path.join(p, "zone_source", "our_pkg.zpkg"), "image,our_img\n")
        png(os.path.join(p, "texture_assets", "t", "our_img_c.png"), 64, 64)
        write(os.path.join(p, "model_export", "t", "our_model.xmodel_bin"), "m" * 100)
        write(os.path.join(p, "source_data", "zm_test.gdt"), gdt([
            ("our_model", "xmodel", {"filename": "t\\our_model.xmodel_bin"}),
            ("our_mat", "material", {"colorMap": "our_img"}),
            ("our_img", "image", {"baseImage": "texture_assets\\t\\our_img_c.png", "semantic": "diffuseMap",
                                  "compressionMethod": "compressed high color"})]))
        write(os.path.join(p, "scripts", "zm", "zm_test.gsc"), GOOD_GSC)
        write(os.path.join(p, "scripts", "zm", "helper.gsc"), "function go()\n{\n    wait 1;\n}\n")
        write(os.path.join(p, "sound", "zoneconfig", "zm_test.szc"),
              '{ "Name" : "zm_test", "Sources" : [ { "Type" : "ALIAS", "Name" : "a", "Filename" : "zm_test.csv", "Specs" : [ ] },\n] }')
        write(os.path.join(p, "sound", "aliases", "zm_test.csv"),
              "Name,Behavior,Storage,FileSpec\nzm_hello,,,zm_test\\hello.wav\n")
        write(os.path.join(p, "sound_assets", "zm_test", "hello.wav"), "RIFF")
        write(os.path.join(p, "map_source", "zm", "zm_test.map"),
              'iwmap 4\n// entity 0\n{\n"classname" "worldspawn"\n}\n// entity 1\n{\n"classname" "misc_model"\n"model" "stock_model"\n}\n'
              '// entity 2\n{\n"classname" "actor_spawner_zm"\n"model" "preview_only_model"\n}\n')
        write(os.path.join(t, "share", "raw", "maps", "zm", "zm_test.d3dbsp"), "bsp")
        now = time.time()
        os.utime(os.path.join(p, "map_source", "zm", "zm_test.map"), (now - 3600, now - 3600))
        write(os.path.join(p, "zone", "workshop.json"), json.dumps({"Title": "Test", "Description": "d", "FolderName": "zm_test",
                                                                     "Type": "map", "Tags": "Zombies", "PublisherID": "1"}))
        png(os.path.join(p, "zone", "previewimage.png"), 64, 36)

    def run(self):
        return C.run_check(self.proj, tools_root=self.tools, use_cache=False)

    def findings(self, rep, check=None, level=None):
        return [f for f in rep.findings if (check is None or f["check"] == check) and (level is None or f["level"] == level)]

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class CheckerTests(unittest.TestCase):
    def setUp(self):
        self.old_cache = C.CACHE_DIR
        self.fx = Fixture()
        C.CACHE_DIR = os.path.join(self.fx.tmp, "cache")

    def tearDown(self):
        C.CACHE_DIR = self.old_cache
        self.fx.close()

    def test_clean_project_is_green(self):
        rep = self.fx.run()
        bad = [f for f in rep.findings if f["level"] in ("red", "yellow")]
        self.assertEqual(bad, [], json.dumps(bad, indent=1))
        self.assertEqual(rep.verdict(), "green")
        self.assertEqual(rep.stats["hud_materials"], 2)   # one literal + one #define

    def test_missing_zone_asset_and_script(self):
        z = os.path.join(self.fx.proj, "zone_source", "zm_test.zone")
        with open(z, "a", encoding="utf-8") as f:
            f.write("xmodel,no_such_model\nscriptparsetree,scripts/zm/gone.gsc\ninclude,no_pkg\n")
        rep = self.fx.run()
        msgs = " | ".join(f["message"] for f in self.fx.findings(rep, "zone_refs", "red"))
        self.assertIn("no_such_model", msgs)
        self.assertIn("gone.gsc", msgs)
        self.assertIn("include,no_pkg", msgs)
        f = [x for x in rep.findings if "no_such_model" in x["message"]][0]
        self.assertEqual(f["line"], 13)
        self.assertTrue(f["fix"])

    def test_gdt_missing_file_red_when_zone_uses_it(self):
        os.remove(os.path.join(self.fx.proj, "model_export", "t", "our_model.xmodel_bin"))
        rep = self.fx.run()
        reds = self.fx.findings(rep, "gdt_files", "red")
        self.assertTrue(any("our_model" in f["message"] for f in reds), reds)

    def test_using_and_syntax(self):
        g = os.path.join(self.fx.proj, "scripts", "zm", "zm_test.gsc")
        with open(g, "a", encoding="utf-8") as f:
            f.write("#using scripts\\zm\\not_there;\nfunction broken()\n{\n    a = 1\n    b = 2;\n    if ( a )\n    {\n}\n")
        rep = self.fx.run()
        self.assertTrue(any("not_there" in f["message"] for f in self.fx.findings(rep, "scripts", "red")))
        syn = self.fx.findings(rep, "gsc_syntax")
        self.assertTrue(any(f["level"] == "red" and "never closed" in f["message"] for f in syn), syn)
        self.assertTrue(any(f["level"] == "yellow" and "';'" in f["message"] for f in syn), syn)

    def test_semicolon_heuristic_no_false_positive_on_for(self):
        code = C.strip_code("f()\n{\n    for (i = 0; i < 3; i++)\n        x = i;\n    s = \"a;b\" // c;\n    ;\n}\n")
        self.assertEqual(C.semicolon_suspects(code), [])
        self.assertEqual(C.balance_problems(code), [])

    def test_hud_limit(self):
        g = os.path.join(self.fx.proj, "scripts", "zm", "helper.gsc")
        with open(g, "a", encoding="utf-8") as f:
            for i in range(C.HUD_SAFE + 5):
                f.write('#precache( "material", "pic_%d" );\n' % i)
        rep = self.fx.run()
        self.assertEqual(rep.status("hud_materials"), "red")

    def test_sound_missing_file_and_row_limit(self):
        os.remove(os.path.join(self.fx.proj, "sound_assets", "zm_test", "hello.wav"))
        rows = "".join("zm_r%d,,,zm_test\\hello.wav\n" % i for i in range(C.ALIAS_ROWS_HARD + 1))
        write(os.path.join(self.fx.proj, "sound", "aliases", "zm_test.csv"), "Name,Behavior,Storage,FileSpec\n" + rows)
        rep = self.fx.run()
        msgs = [f["message"] for f in self.fx.findings(rep, "sound_aliases", "red")]
        self.assertTrue(any("not in sound_assets" in m for m in msgs))
        self.assertTrue(any("per-CSV limit" in m for m in msgs))

    def test_image_problems_and_duplicates(self):
        png(os.path.join(self.fx.proj, "texture_assets", "t", "odd.png"), 30, 30)
        extra = gdt([("odd_img", "image", {"baseImage": "texture_assets\\t\\odd.png", "semantic": "diffuseMap",
                                           "compressionMethod": "compressed"}),
                     ("our_model", "xmodel", {"filename": "t\\our_model.xmodel_bin"})])
        write(os.path.join(self.fx.proj, "source_data", "zm_test_more.gdt"), extra)
        rep = self.fx.run()
        self.assertTrue(any("multiple of 4" in f["message"] for f in self.fx.findings(rep, "images")))
        self.assertTrue(any("our_model" in f["message"] for f in self.fx.findings(rep, "duplicates", "red")))

    def test_stale_bsp(self):
        m = os.path.join(self.fx.proj, "map_source", "zm", "zm_test.map")
        now = time.time()
        os.utime(m, (now, now))
        b = os.path.join(self.fx.tools, "share", "raw", "maps", "zm", "zm_test.d3dbsp")
        os.utime(b, (now - 7200, now - 7200))
        rep = self.fx.run()
        self.assertTrue(any("BSP STALE" in f["message"] for f in self.fx.findings(rep, "bsp", "red")))

    def test_map_models_only_placed_props(self):
        m = os.path.join(self.fx.proj, "map_source", "zm", "zm_test.map")
        with open(m, "a", encoding="utf-8") as f:
            f.write('{\n"classname" "misc_model"\n"model" "ghost_prop"\n}\n')
        rep = self.fx.run()
        msgs = [f["message"] for f in self.fx.findings(rep, "zone_refs")]
        self.assertTrue(any("ghost_prop" in x for x in msgs))
        self.assertFalse(any("preview_only_model" in x for x in msgs))

    def test_workshop(self):
        write(os.path.join(self.fx.proj, "zone", "workshop.json"), json.dumps({"Title": "", "FolderName": "other", "Type": "map"}))
        os.remove(os.path.join(self.fx.proj, "zone", "previewimage.png"))
        rep = self.fx.run()
        msgs = " | ".join(f["message"] for f in self.fx.findings(rep, "workshop", "red"))
        self.assertIn("Title", msgs)
        self.assertIn("FolderName", msgs)
        self.assertIn("previewimage", msgs)

    def test_workshop_download_inventory_is_not_a_build_pass(self):
        pkg = os.path.join(self.fx.tmp, "123456")
        write(os.path.join(pkg, "workshop.json"), json.dumps({
            "FolderName": "zm_sample", "Type": "Map", "PublisherID": "123456"}))
        write(os.path.join(pkg, "zm_sample.ff"), "sample")
        write(os.path.join(pkg, "zm_sample.xpak"), "sample")
        rep = C.run_check(pkg, tools_root=self.fx.tools, use_cache=False)
        self.assertEqual(rep.env["map_name"], "zm_sample")
        self.assertEqual(rep.env["workshop_inventory"]["scripts"], 0)
        self.assertEqual(rep.env["workshop_inventory"]["animations"], 0)
        self.assertEqual(rep.env["workshop_inventory"]["packs"], 2)
        self.assertNotEqual(rep.verdict(), "green")
        self.assertIn("compiled", rep.to_text().lower())

    def test_workshop_subscription_is_not_an_install(self):
        root = os.path.join(self.fx.tmp, "workshop")
        pkg = os.path.join(root, "content", "311210", "123456")
        meta = '{"FolderName":"zm_demo"}'
        write(os.path.join(pkg, "workshop.json"), meta)
        write(os.path.join(pkg, "zm_demo.ff"), "sample")
        acf = os.path.join(root, "appworkshop_311210.acf")
        entry = '"123456" { "size" "%d" "manifest" "77" }' % (len(meta) + 6)
        def status():
            return C.run_check(pkg, tools_root=self.fx.tools, use_cache=False).env["steam_status"]
        write(acf, '"WorkshopItemsInstalled" {} "WorkshopItemDetails" { %s }' % entry)
        self.assertEqual(status(), "unconfirmed")
        write(acf, '"WorkshopItemsInstalled" { %s } "WorkshopItemDetails" {}' % entry)
        self.assertEqual(status(), "manifest size matched")
        write(os.path.join(pkg, "zm_demo.ff"), "s")
        self.assertEqual(status(), "size mismatch")

    def test_workshop_root_reports_loose_motion_files(self):
        pkg = os.path.join(self.fx.tmp, "123456")
        write(os.path.join(pkg, "workshop.json"), '{"FolderName":"test"}')
        write(os.path.join(pkg, "scripts", "sample.gsc"), "sample")
        write(os.path.join(pkg, "anim", "run.seanim"), "sample")
        rep = C.run_check(pkg, tools_root=self.fx.tools, use_cache=False)
        self.assertEqual(rep.env["workshop_inventory"]["scripts"], 1)
        self.assertEqual(rep.env["workshop_inventory"]["animations"], 1)

    def test_package_layout(self):
        pkg = os.path.join(self.fx.tmp, "bo3_perks")
        write(os.path.join(pkg, "zone", "add_to_zone.txt"), "// lines\nscriptparsetree,scripts/zm/zm_bw_x.gsc\nmaterial,bw_x\n")
        write(os.path.join(pkg, "scripts", "zm", "zm_bw_x.gsc"), "function f()\n{\n    wait 1;\n}\n")
        png(os.path.join(pkg, "texture_assets", "bw", "bw_x.png"), 64, 64)
        write(os.path.join(pkg, "source_data", "zm_bw_x.gdt"), gdt([
            ("i_bw_x", "image", {"baseImage": "texture_assets\\bw\\bw_x.png", "semantic": "2d"}),
            ("bw_x", "material", {"colorMap": "i_bw_x"})]))
        rep = C.run_check(pkg, tools_root=self.fx.tools, use_cache=False)
        self.assertEqual(rep.verdict(), "green", rep.to_text())
        self.assertIn("workshop", rep.skipped)

    def test_reports_and_cli(self):
        rep = self.fx.run()
        jp, tp = C.save_reports(rep, os.path.join(self.fx.tmp, "r.json"), os.path.join(self.fx.tmp, "r.txt"))
        d = json.load(open(jp, encoding="utf-8"))
        self.assertEqual(d["verdict"], "green")
        self.assertEqual(len(d["checks"]), len(C.CHECKS))
        self.assertIn("RESULT: GREEN", open(tp, encoding="utf-8").read())
        code = C.main([self.fx.proj, "--tools-root", self.fx.tools, "--no-cache", "--quiet",
                       "--json", jp, "--txt", tp])
        self.assertEqual(code, 0)

    def test_read_only(self):
        before = {}
        for dp, _dn, fn in os.walk(self.fx.proj):
            for f in fn:
                p = os.path.join(dp, f)
                before[p] = (os.path.getsize(p), os.path.getmtime(p))
        self.fx.run()
        after = {}
        for dp, _dn, fn in os.walk(self.fx.proj):
            for f in fn:
                p = os.path.join(dp, f)
                after[p] = (os.path.getsize(p), os.path.getmtime(p))
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main(verbosity=2)
