"""Blackwing Map Studio + Blackwing Character Studio (12-22). Run: py -3.12 -B tools/tests/test_bw_studios.py
Works on a small made-up Kronos folder; the real mod and the real settings are never touched. No window comes to the front."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOX = tempfile.mkdtemp(prefix="bw_studios_test_")
K = os.path.join(BOX, "cod25", "kronos")
os.makedirs(os.path.join(BOX, "wb", "data", "enemies"))
os.makedirs(os.path.join(BOX, "wb", "data", "characters"))
shutil.copy2(os.path.join(os.path.dirname(TOOLS), "data", "enemies", "enemies.json"), os.path.join(BOX, "wb", "data", "enemies"))
os.environ.update(BW_ENEMYMAKER_WORKBENCH=os.path.join(BOX, "wb"), BW_ENEMYMAKER_KRONOS=K, BW_ENEMYMAKER_BACKUP=os.path.join(BOX, "backups"),
                  BW_ENEMYMAKER_NO_BUNDLE="1", BW_TOOLS_NO_PROMPT="1")
sys.path.insert(0, TOOLS)
import bw_paths  # noqa: E402
# the check "every game function exists" looks into working mods: the made-up Kronos gets copies of the real sources to read
REAL = os.path.join(bw_paths.kronos() or "", "mods")
for d in ("forge_tool/scripts", "phantom_menu/scripts", "blackwing_menu/gsc_src", "blackwing_menu/scripts", "custom_perks/scripts"):
    if os.path.isdir(os.path.join(REAL, d)):
        os.makedirs(os.path.join(K, "mods", d), exist_ok=True)
        for n in os.listdir(os.path.join(REAL, d)):
            if n.endswith(".gsc") and not n.startswith("zm_bwb_") and n != "zm_blackwing_enemies.gsc":
                shutil.copy2(os.path.join(REAL, d, n), os.path.join(K, "mods", d, n))
import bw_characters as C  # noqa: E402


def put(rel, text, mode="w"):
    p = os.path.join(K, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as fh:
        fh.write(text)
    return p


def module(name):
    ld = importlib.machinery.SourceFileLoader(name, os.path.join(TOOLS, name + ".pyw"))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, ld))
    ld.exec_module(m)
    return m


NAMES = ["stormtrooper_2017", "b1_battle_droid_2005", "yoda", "anakin_skywalker"]
put("mods/pack/characters.json", json.dumps({"format": "blackwing_own_characters/1", "characters": [
    {"idx": i + 1, "name": n.upper(), "era": "X", "model": "bw_ch_" + n, "verts": 80000 if n == "anakin_skywalker" else 900} for i, n in enumerate(NAMES)]}))
put("mods/pack/mod.json", json.dumps({"zone_maps": ["zm_sat_firefly"]}))
put("mods.json", json.dumps({"enabled": {"pack": True, "broken_off": False}}))
with open(C.HEROES, "w", encoding="utf-8") as fh:
    json.dump({"heroes": [{"idx": 1, "row": {"img": "face1"}}]}, fh)
put("mods/blackwing_menu/images/face1.png", b"x", "wb")
for d in ("blackwing_menu", "stock_mod_zones"):
    put("mods/%s/mod.json" % d, "{}")
os.environ["BW_CHARACTER_PACKS"] = os.path.join(BOX, "no_packs")                      # this PC has no finished packs: only the zombies go in
LINK = "gsc: link zm_blackwing_own_maps.gsc failed (-2)"
SAVE = "calling SaveInit\nsave init ok=1 slot=zm_sat_firefly load=0:1\n"


class Facts(unittest.TestCase):
    def log(self, text):
        p = os.path.join(BOX, "t.log")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
        return C.last_match(p)

    def test_cast(self):
        c = {x["model"]: x for x in C.cast()}
        self.assertEqual(len(c), 4)
        self.assertTrue(c["bw_ch_stormtrooper_2017"]["picture"])
        self.assertEqual(c["bw_ch_stormtrooper_2017"]["looks"], ["trooper_white"])
        self.assertTrue(c["bw_ch_anakin_skywalker"]["big"])
        self.assertEqual(c["bw_ch_anakin_skywalker"]["looks"], [])

    def test_put_on_and_take_off(self):
        m = "bw_ch_anakin_skywalker"
        self.assertTrue(C.set_zombie(m, True)[0])
        self.assertEqual({x["model"]: x["looks"] for x in C.cast()}[m], ["robed"])
        self.assertTrue(C.set_zombie(m, True)[0])
        self.assertEqual({x["model"]: x["looks"] for x in C.cast()}[m], ["robed"])          # not twice
        self.assertTrue(C.set_zombie(m, False)[0])
        self.assertEqual({x["model"]: x["looks"] for x in C.cast()}[m], [])
        self.assertFalse(C.set_zombie("bw_ch_pilgrim_1621", True)[0])
        self.assertFalse(C.set_zombie("c_sat_zmb_zombie_frost", True)[0])
        with open(C.B.DATA_JSON, encoding="utf-8") as fh:
            self.assertFalse(any(b["map"] == "own" for b in json.load(fh)["star_wars_zombies"]["bodies"]))      # an older tool can read it

    def test_a_script_without_a_name(self):
        self.assertEqual(C.nameless_scripts(), [])
        put("mods/broken_off/scripts/compiled/a.gscc", b"GSC\0\0\0\0\0" + bytes(16), "wb")                      # switched off: does not count
        put("mods/good/scripts/compiled/b.gscc", b"GSC\0\0\0\0\0" + b"12345678" + bytes(8), "wb")
        self.assertEqual(C.nameless_scripts(), [])
        p = put("mods/bad/scripts/compiled/c.gscc", b"GSC\0\0\0\0\0" + bytes(16), "wb")
        try:
            self.assertEqual(C.nameless_scripts(), [("bad", "c.gscc")])
            self.assertEqual({k: s for k, s, _h, _t in C.checks()}["link"], "bad")
        finally:
            os.remove(p)
        self.assertEqual({k: s for k, s, _h, _t in C.checks()}["link"], "ok")

    def test_ready_list(self):
        now = {k: s for k, s, _h, _t in C.checks()}
        self.assertEqual(now, {"link": "ok", "pack": "warn", "script": "warn", "switch": "warn", "operator": "warn"})     # 3 of 73 characters are there
        C.B.sw_switch(True, 100, True)
        self.assertEqual({k: s for k, s, _h, _t in C.checks()}["switch"], "ok")
        C.B.sw_switch(None, own=False)
        self.assertEqual({k: s for k, s, _h, _t in C.checks()}["switch"], "warn")
        C.B.sw_switch(False)

    def test_the_menu_mod_is_off(self):
        p = os.path.join(K, "mods.json")
        with open(p, encoding="utf-8") as fh:
            old = fh.read()
        put("mods.json", json.dumps({"enabled": {"pack": True, "blackwing_menu": False}}))
        try:
            self.assertEqual({k: s for k, s, _h, _t in C.checks()}["script"], "bad")
        finally:
            put("mods.json", old)

    def test_all_of_the_script_is_in_the_bundle(self):
        import gsc_bundle as G
        src = "#using scripts\\a;\n#namespace x;\nmain()\n{\n    foo(); // ok\n}\n"
        b = G.bundle_text("zm_bwb_t", ["zm_blackwing_enemies", "z"], {"zm_blackwing_enemies": (src,), "z": ("z()\n{\n}\n",)})
        self.assertTrue(C.packed(src, b))
        self.assertFalse(C.packed(src.replace("foo", "bar"), b))
        self.assertFalse(C.packed(src, "nothing"))

    def test_a_look_at_zero(self):
        m = "bw_ch_anakin_skywalker"
        d = C.B.load()
        sec = d["star_wars_zombies"] = C.B.sw_section(d)
        was = sec["classes"]["robed"]["pct"]
        sec["classes"]["robed"]["pct"] = 0
        C.B.save(d)
        self.assertIn("0%", C.set_zombie(m, True)[1])
        d = C.B.load()
        d["star_wars_zombies"] = C.B.sw_section(d)
        d["star_wars_zombies"]["classes"]["robed"]["pct"] = was
        C.B.save(d)
        self.assertTrue(C.set_zombie(m, False)[0])

    def test_last_match(self):
        r = self.log(LINK + "\n" + SAVE)
        self.assertEqual(r["map"], "Ashes of the Damned")
        self.assertEqual([k for k, _t in r["lines"]], ["bad", "bad", "bad"])
        body = "k1 mod: blackwing operators: hero gsc: BODY bw_ch_yoda (third person; arms want '') [B body bw_ch_yoda setmodel returned, model now %s] | path body\n"
        z = "k1 mod: x: k1 swz: "
        r = self.log(SAVE + body % "bw_ch_yoda" + z + "APPLIED own character bw_ch_yoda (Jedi, way 1) map zm_sat_firefly round 2, 7 so far\n" + z +
                     "PROVEN: bullets hurt zombies\n")
        self.assertEqual([k for k, _t in r["lines"]], ["good", "good", "good"])
        self.assertIn("7 wore", r["lines"][1][1])
        r = self.log(SAVE + body % "" + z + "NO HIT: a player shot at a zombie\n")
        self.assertEqual([k for k, _t in r["lines"]], ["bad", "bad"])
        self.assertIn("no body at all", r["lines"][0][1])
        on = z + "APPLIED own character bw_ch_yoda (Jedi, way 1) map zm_sat_firefly round 2, 7 so far\n"
        r = self.log(SAVE + on + z + "NO HIT: way 1\n" + z + "OWN CHARACTERS: given up for this match\n")
        self.assertNotIn("good", [k for k, _t in r["lines"]])
        self.assertIn("bad", [k for k, _t in r["lines"]])
        r = self.log(SAVE + on + z + "NO HIT: way 1\n" + z + "PROVEN: bullets hurt zombies\n")
        self.assertNotIn("bad", [k for k, t in r["lines"] if t.startswith("Zombies")])
        self.assertTrue(self.log("")["lines"])
        self.assertTrue(C.last_match(os.path.join(BOX, "none.log"))["lines"])


class Windows(unittest.TestCase):
    def test_every_tool_is_there_and_in_one_studio(self):
        a, b = module("bw_map_studio"), module("bw_character_studio")
        k1, k2 = [[t[0] for _g, _n, ts in m.GROUPS for t in ts] for m in (a, b)]
        both = {"bw_universal_port"}        # guns, characters and maps in one window: it belongs in both studios
        self.assertEqual(set(k1) & set(k2), both)
        self.assertEqual((len(k1), len(k2)), (len(set(k1)), len(set(k2))))
        for k in k1 + k2:
            self.assertTrue(os.path.isfile(os.path.join(TOOLS, k + ".pyw")), k)
        self.assertLessEqual(a.BESIDE, set(k1))

    def test_character_studio(self):
        """the whole way of the big button: check, write, back up, switch on, undo"""
        import tkinter as tk
        import bw_ui as U
        U.install("test")
        M = module("bw_character_studio")
        M.H.python = lambda: [sys.executable]
        said, U_dialog = [], U.dialog
        U.dialog = lambda _r, _t, text, buttons=(("ok", "OK", "primary"),), **kw: (said.append(text), buttons[0][0])[1]
        root = tk.Tk()
        root.geometry("+-4000+-4000")
        app = M.App(root)
        root.geometry("1400x860+-4000+-4000")

        def until(f, t):
            end = time.time() + t
            while time.time() < end and not f():
                root.update()
                time.sleep(.01)
            return f()
        try:
            until(lambda: False, .5)
            app.shell.show("cast")
            until(lambda: False, .5)
            app.pick("bw_ch_anakin_skywalker", "z")
            self.assertEqual({c["model"]: c["looks"] for c in app.people}["bw_ch_anakin_skywalker"], ["robed"])
            app.typed2("yoda")
            self.assertEqual([c["key"] for s in app.tiles.sections for c in s["cards"]], ["bw_ch_yoda"])
            app.shell.show("start")
            if not os.path.isfile(C.B.ACTS or ""):
                self.skipTest("no acts.exe here")
            import bw_one_button as O
            N, real = O.N, (O.N.room, O.N.todo)                             # new characters have their own test: this one has no hero list, and never looks into the real inbox
            self.addCleanup(lambda: (setattr(N, "room", real[0]), setattr(N, "todo", real[1])))
            N.room, N.todo = lambda: os.path.join(BOX, "new_characters"), lambda game: (False, [])
            if O.first_do():                                                # the scripts copied from this PC have no Station repairs yet: it says so and writes nothing
                app.go()
                self.assertFalse(app.busy)
                self.assertIn("9 PUT STATION REPAIRS IN", said[-1])
                self.assertFalse(os.path.isfile(C.B.MOD_GSC))
                put("mods/blackwing_menu/gsc_src/zm_test_repairs.gsc", "// level.bw_cursed = the repairs are in")
            app.go()
            self.assertTrue(app.busy, said[-1:])
            app.close()                                                     # not while it writes
            self.assertIn("Please wait", said[-1])
            self.assertTrue(until(lambda: not app.busy, 1500), "no end")
            log = [x for x in said if "stopped" in x]
            self.assertEqual(log, [], app.bad)
            self.assertTrue(os.path.isfile(C.B.MOD_GSC))
            self.assertEqual((C.B.sw_state(), C.B.sw_values()["own"]), ((True, "100"), "1"))
            self.assertTrue(app.hero.on)                                    # the packing is switched off in this test, and a script the game does not load is not done
            with open(C.B.MOD_GSC, encoding="utf-8-sig") as fh:
                put("mods/blackwing_menu/scripts/zm_bwb_makers2.gsc", "// ======== source: %s ========\n%s" % (C.B.GSC_NAME, fh.read()))
            app.look()
            self.assertFalse(app.hero.on, app.words4)                       # nothing left to do
            app.undo()
            self.assertTrue(until(lambda: not app.busy, 60))
            self.assertFalse(os.path.isfile(C.B.MOD_GSC))
            app.off()
            self.assertEqual(C.B.sw_values()["own"], "0")
        finally:
            U.dialog = U_dialog
            if not app.busy:
                app.close()

    def test_a_tool_as_a_page(self):
        import tkinter as tk
        import bw_embed
        import bw_ui as U
        U.install("test")
        p = os.path.join(BOX, "little.pyw")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("import sys\nsys.path.insert(0, %r)\nimport bw_ui\nbw_ui.install('Little')\nimport tkinter as tk\nr = tk.Tk()\n"
                     "r.title('Little')\ntk.Label(r, text='hello').pack()\nr.mainloop()\n" % TOOLS)
        root = tk.Tk()
        root.geometry("600x400+-4000+-4000")
        got = []
        g = bw_embed.Page(root, [sys.executable, "-B", p], BOX, "Little")
        g.on_end = lambda t: got.append("end")
        g.pack(fill="both", expand=True)
        root.after(50, g.start)

        def until(f, t):
            end = time.time() + t
            while time.time() < end and not f():
                root.update()
                time.sleep(.01)
            return f()
        self.assertTrue(until(lambda: g.ready or g.bad, 60))
        self.assertEqual(g.bad, "")
        g.ask_close()
        self.assertTrue(until(lambda: bool(got), 15))
        # a tool that cannot start says why
        b = bw_embed.Page(root, [sys.executable, "-c", "raise SystemExit('no such file')"], BOX, "Bad")
        b.pack()
        b.start()
        self.assertTrue(until(lambda: b.bad, 30))
        self.assertIn("no such file", b.bad)
        # a tool that breaks while it is open says so, it does not just vanish
        with open(p, encoding="utf-8") as fh:
            code = fh.read()
        q = os.path.join(BOX, "breaks.pyw")
        with open(q, "w", encoding="utf-8") as fh:
            fh.write(code.replace("r.mainloop()", "import os\nr.after(2500, lambda: (print('out of memory', file=sys.stderr, flush=True), os._exit(3)))\nr.mainloop()"))
        c = bw_embed.Page(root, [sys.executable, "-B", q], BOX, "Breaks")
        c.pack(fill="both", expand=True)
        c.start()
        self.assertTrue(until(lambda: c.ready, 60))
        self.assertTrue(until(lambda: c.bad, 30))
        self.assertIn("by itself", c.bad)
        self.assertIn("out of memory", c.bad)
        root.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
