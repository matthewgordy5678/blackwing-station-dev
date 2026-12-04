"""Tests for the Blackwing Menu Maker (tools/menu_maker_core.py, menu_maker.pyw).

    py -3.12 -m unittest tools/tests/test_menu_maker.py -v      (from blackwing_bo7_prototype)

Reads the installed F7 menu Lua (read only). Everything written goes to temp folders; the game, kronos\\mods,
data\\menu_layout.json and the staging folders are never touched.
"""
import copy
import os
import re
import shutil
import sys
import tempfile
import unittest

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import menu_maker_core as C  # noqa: E402

SRC = C.read_menu_source()
from lupa import lua51  # noqa: E402


def fresh_layout():
    return C.default_layout(SRC)


def run_lua(code):
    L = lua51.LuaRuntime(unpack_returned_tuples=True)
    return L, L.execute(code)


HARNESS_HEAD = r'''
local G = _G
local M = { tab = 1, sel = 1, scroll = 0 }
local DV, CMDS = {}, {}
local function log(s) M.lastLog = s end
local function getDvar(n, d) local v = DV[n]; if v == nil then return d end; return v end
local function setDvar(n, v) DV[n] = tostring(v) end
local function sendCmd(c) CMDS[#CMDS + 1] = c end
local function setStatus(s) M.status = s end
local function buildView()
  return {
    { id = "a", title = "A", rows = { { "T", "one", "One", "d1", "toggle" }, { "T", "two", "Two", "d2", "button", needs = "phantom" } } },
    { id = "heroes", title = "H", hero = true, rows = {} },
    { id = "b", title = "B", rows = { { "T", "three", "Three", "d3", "cycle" }, { "T", "four", "Four", "d4", "info" } } },
  }
end
local VIEW = buildView()
local VIEW_HIDDEN = { ["T/four"] = "on purpose" }
'''
HARNESS_TAIL = r'''
local function ids()
  local s = {}
  for _, vt in ipairs(VIEW) do
    local r = {}
    for _, row in ipairs(vt.rows) do r[#r + 1] = row[3] .. ((row.lhide == true) and "(h)" or "") end
    s[#s + 1] = vt.id .. ":" .. vt.title .. "[" .. table.concat(r, ",") .. "]"
  end
  return table.concat(s, " ")
end
return { ids = ids, VIEW = VIEW, M = M, DV = DV, CMDS = CMDS, SRC = LAYOUT_SRC }
'''


def harness(layout_lua=""):
    """the real LAYOUT_BLOCK of the patch, on a mock menu; layout_lua runs first (sets BLACKWING_MENU_LAYOUT)"""
    code = layout_lua + "\n" + "do\n" + HARNESS_HEAD + C.LAYOUT_BLOCK + HARNESS_TAIL + "end\n"
    # the menu publishes itself; the layout file looks for it (mock: M as BLACKWING_MENU after the block)
    L = lua51.LuaRuntime(unpack_returned_tuples=True)
    res = L.execute(code)
    return L, res


class Layout(unittest.TestCase):
    def test_default_matches_f7(self):
        L = fresh_layout()
        self.assertEqual([t["id"] for t in L["tabs"]], ["setup", "heroes", "perks", "relics", "squad", "cheats", "more"])
        self.assertEqual([t["special"] for t in L["tabs"]][:4], ["", "hero", "perks", "relics"])
        shown = sum(1 for t in L["tabs"] for r in t["rows"] if not r["hidden"] and r["needs"] != "phantom")
        self.assertEqual(shown, 60)     # 38 (AUDIT.md) + Zombie Difficulty + the 19 rows re-implemented 12-01 + Lobby Bots, Bot Button (12-02)
        hidden = [r["key"] for t in L["tabs"] for r in t["rows"] if r["hidden"]]
        self.assertIn("PLAY/HUD Style", hidden)
        self.assertEqual(len(hidden), 5)

    def test_round_trip(self):
        L = fresh_layout()
        L["tabs"][0]["rows"][0]["label"] = "Map \"Pick\""
        L["tabs"].append({"id": "mine", "title": "MINE", "rows": [
            {"key": "LAYOUT/x", "label": "X", "custom": True, "kind": "cycle",
             "export": {"dvar": "bw_x", "values": ["0", "1"], "labels": ["OFF", "ON"]}}]})
        d = tempfile.mkdtemp()
        try:
            p = C.save_layout(L, os.path.join(d, "l.json"))
            back = C.load_layout(p)
            a, b = C.normalize(L), back
            a.pop("stamp", None)
            b.pop("stamp", None)
            self.assertEqual(a, b)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_audit_status(self):
        audit = C.parse_audit()
        if not audit:
            self.skipTest("AUDIT.md not on this PC")
        L = fresh_layout()
        st = {r["key"]: C.row_status(r, audit)[0] for t in L["tabs"] for r in t["rows"]}
        self.assertEqual(st["SANDBOX/God Mode"], "works")
        self.assertEqual(st["WEAPONS/Wonder Weapon"], "works")   # 12-01 re-implemented in BO7 GSC
        self.assertEqual(st["PLAY/Lobby Max Players"], "unknown")
        self.assertEqual(st["RELICS/Career: Total Kills"], "info")
        self.assertNotIn("broken", st.values())   # every BROKEN row of the audit is a missing mod

    def test_check_catches_mistakes(self):
        L = fresh_layout()
        self.assertEqual(C.check_layout(L, src=SRC)[0], [])
        bad = copy.deepcopy(L)
        bad["tabs"][3]["rows"].append(copy.deepcopy(bad["tabs"][0]["rows"][0]))
        bad["tabs"].append({"id": "x1", "title": "X", "rows": [{"key": "LAYOUT/y", "label": "Y", "custom": True,
                                                               "export": {"dvar": "bad name"}}]})
        errs = C.check_layout(bad, src=SRC)[0]
        self.assertTrue(any("in two tabs" in e for e in errs), errs)
        self.assertTrue(any("not valid" in e for e in errs), errs)
        self.assertTrue(any("visible tabs" in e for e in errs), errs)


class ThemePresets(unittest.TestCase):
    """12-01 BO7 LOOK: BO7 default + Classic Blackwing preset, style word reaches the menu"""
    def test_presets_complete(self):
        keys = set(C.THEME_DEFAULT)
        for name, pr in C.THEME_PRESETS.items():
            self.assertEqual(set(pr["colors"]), keys, name)
            self.assertIn(pr["style"], C.STYLES)
            self.assertTrue(all(C.hex_ok(v) for v in pr["colors"].values()), name)
        self.assertEqual(set(C.THEME_NAMES), keys)

    def test_classic_preset_to_lua(self):
        L = C.apply_theme_preset(fresh_layout(), "classic blackwing")
        L = C.normalize(L)
        self.assertEqual((L["style"], L["theme"]["accent"]), ("classic", "#e8611a"))
        lr, _ = run_lua(C.gen_bo7_layout_lua(L) + "\nreturn BLACKWING_MENU_LAYOUT")
        g = lr.globals().BLACKWING_MENU_LAYOUT
        self.assertEqual((g.style, g.theme.accent, g.theme.panel), ("classic", 0xe8611a, 0x0d1729))
        with self.assertRaises(ValueError):
            C.apply_theme_preset(fresh_layout(), "nope")

    def test_old_layout_migrates_to_bo7(self):
        old = fresh_layout()
        old.pop("theme_preset"); old.pop("style")
        old["theme"] = {k: C.THEME_PRESETS["Classic Blackwing"]["colors"][k] for k in
                        ("accent", "tabIdle", "tabText", "tabTextIdle", "toastOk", "toastBad", "valOn", "valOff", "valOther")}
        L = C.normalize(old)
        self.assertEqual((L["theme_preset"], L["style"], L["theme"]["accent"]), ("BO7", "bo7", "#7b5cff"))
        old["theme"]["accent"] = "#123456"          # a colour the owner chose is kept
        L = C.normalize(old)
        self.assertEqual((L["theme_preset"], L["theme"]["accent"]), ("custom", "#123456"))

    def test_classic_style_in_block(self):
        lay = 'rawset(_G, "BLACKWING_MENU_LAYOUT", { stamp = "t", style = "classic", theme = { accent = 0x112233 }, tabs = { { id = "a", title = "A", rows = {} } } })'
        _L, res = harness(lay)
        self.assertEqual(res.M.themeStyle, "classic")


class BO7Lua(unittest.TestCase):
    def test_layout_lua_rules(self):
        L = fresh_layout()
        L["tabs"][5]["rows"].insert(0, {"key": "LAYOUT/cam", "label": "Cam", "desc": "d", "custom": True, "kind": "cycle",
                                        "export": {"dvar": "cg_fov", "values": ["65", "90"], "labels": ["65", "90"]}})
        text = C.gen_bo7_layout_lua(L)
        chk = C.lua_check(text, "layout")
        self.assertIsNone(chk["error"])
        self.assertEqual(chk["globals"], [])
        self.assertLess(chk["max_constants"], C.MAX_CONSTANTS)
        self.assertEqual(C.closures_in_loops(text), [])
        lr, _ = run_lua(text + "\nreturn BLACKWING_MENU_LAYOUT")
        g = lr.globals().BLACKWING_MENU_LAYOUT
        self.assertEqual([g.tabs[i].id for i in range(1, 8)], [t["id"] for t in L["tabs"]])
        self.assertEqual(g.theme.accent, 0x7b5cff)          # 12-01 BO7 look default
        self.assertEqual(g.style, "bo7")
        self.assertEqual(g.tabs[6].rows[1].dvar, "cg_fov")

    def test_closure_scanner_works(self):
        self.assertEqual(C.closures_in_loops("for i = 1, 3 do\n  local f = function() end\nend\n"), [2])
        self.assertEqual(C.closures_in_loops("local function f()\n  for i = 1, 3 do x = i end\nend\n"), [])

    def test_patch(self):
        patched = C.patch_menu_lua(SRC)
        self.assertIn(C.PATCH_MARK, patched)
        self.assertEqual(C.patch_menu_lua(patched), patched)          # idempotent
        a, b = C.lua_check(SRC, "orig"), C.lua_check(patched, "patched")
        self.assertIsNone(b["error"])
        self.assertEqual({x[0] for x in b["globals"]} - {x[0] for x in a["globals"]}, set())
        self.assertLess(b["max_constants"], C.MAX_CONSTANTS)
        with self.assertRaises(ValueError):
            C.patch_menu_lua("local x = 1\n")
        self.assertNotIn("0xe8611a or 0x162238", patched)

    def test_layout_applied_in_place(self):
        lay = (r'''rawset(_G, "BLACKWING_MENU_LAYOUT", { stamp = "t", theme = { accent = 0x112233, nope = 5 }, tabs = {
          { id = "b", title = "BEE", rows = { { key = "T/one", label = "Uno", hidden = false },
                                               { key = "T/four", label = "Four!", hidden = false },
                                               { key = "LAYOUT/fov", label = "FOV", kind = "cycle", dvar = "cg_fov", values = { "65", "90" }, labels = { "Low", "High" } },
                                               { key = "LAYOUT/go", label = "Go", kind = "button", cmd = "go_now" } } },
          { id = "a", title = "AY", rows = {} },
          { id = "heroes", title = "HEROES", hidden = true, rows = {} } } })''')
        _L, res = harness(lay)
        self.assertEqual(res.ids(), "b:BEE[Uno,Four!,FOV,Go,Three(h)] a:AY[Two(h)]")
        self.assertEqual(res.M.theme.accent, 0x112233)
        self.assertEqual(res.M.theme.tabIdle, 0x0e1118)
        self.assertEqual(res.M.themeStyle, "bo7")
        self.assertEqual(res.M.layoutStamp, "t")
        # custom dvar row: val / act through the shared LAYOUT_SRC, the row comes in as the item
        fov = res.VIEW[1].rows[3]
        item = _L.table_from({"row": fov})
        self.assertEqual(res.SRC.val(item), "Low")
        res.SRC.act(None, item)
        self.assertEqual(res.DV["cg_fov"], "90")
        self.assertEqual(res.SRC.val(item), "High")
        res.SRC.act(1, item)
        self.assertEqual(res.DV["cg_fov"], "65")
        res.SRC.act(None, _L.table_from({"row": res.VIEW[1].rows[4]}))
        self.assertEqual(res.CMDS[1], "go_now")

    def test_no_layout_keeps_builtin_and_late_layout_applies(self):
        L, res = harness("")
        self.assertEqual(res.ids(), "a:A[One,Two] heroes:H[] b:B[Three,Four]")
        self.assertIsNone(res.M.layoutStamp)
        L.execute('rawset(_G, "BLACKWING_MENU_LAYOUT", { stamp = "late", tabs = { { id = "b", title = "B2", rows = {} } } })')
        res.M.applyLayout()
        self.assertEqual(res.ids(), "b:B2[Three(h),Four(h)]")
        L.execute('rawset(_G, "BLACKWING_MENU_LAYOUT", nil)')
        res.M.applyLayout()
        self.assertEqual(res.ids(), "a:A[One,Two] heroes:H[] b:B[Three,Four]")

    def test_broken_layout_keeps_menu(self):
        _L, res = harness('rawset(_G, "BLACKWING_MENU_LAYOUT", { tabs = { "junk", { id = 5 }, { id = "zz", rows = { 7 } } } })')
        self.assertEqual(res.ids(), "zz:zz[]")
        _L, res = harness('rawset(_G, "BLACKWING_MENU_LAYOUT", { tabs = {} })')
        self.assertEqual(res.ids(), "a:A[One,Two] heroes:H[] b:B[Three,Four]")

    def test_build_bo7_stages_only(self):
        d = tempfile.mkdtemp()
        try:
            r = C.build_bo7(fresh_layout(), out_dir=d)
            self.assertTrue(r["ok"], r["problems"])
            names = sorted(os.path.basename(f) for f in r["files"])
            self.assertEqual(names, ["README.txt", C.LAYOUT_LUA, C.MENU_LUA, "menu_layout.json"])
            self.assertTrue(all(os.path.commonpath([d, f]) == d for f in r["files"]))
            # install into a sandbox folder (dest_dir set: no BO7-running check, no kronos write)
            dest = os.path.join(d, "fake_mod_lua")
            os.makedirs(dest)
            ir = C.install_bo7(staged_dir=d, dest_dir=dest, backup_root=os.path.join(d, "bk"))
            self.assertTrue(ir["ok"], ir)
            self.assertTrue(os.path.isfile(os.path.join(dest, C.LAYOUT_LUA)))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class OtherGames(unittest.TestCase):
    def test_bo3(self):
        lua = C.gen_bo3_lua(fresh_layout())
        chk = C.lua_check(lua, "bo3")
        self.assertIsNone(chk["error"])
        self.assertEqual(chk["globals"], [])
        self.assertIn('SendMenuResponse(controller, "bw_menu"', lua)
        self.assertNotIn("Phantom", lua)
        gsc = C.gen_bo3_gsc(fresh_layout())
        self.assertEqual(C.gsc_brace_problems(gsc), [])
        self.assertIn('menu != "bw_menu"', gsc)
        d = tempfile.mkdtemp()
        try:
            r = C.build_bo3(fresh_layout(), out=os.path.join(d, "menu"))
            self.assertTrue(r["ok"], r["problems"])
            self.assertEqual(len(r["files"]), 3)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_oldcod_menus(self):
        L = fresh_layout()
        for game in ("waw", "bo1"):
            menus, mlist, names = C.gen_oldcod_menus(L, game)
            self.assertEqual(len(menus), 4)        # MATCH SETUP, SQUAD, CHEATS, MORE (grids are BO7 only)
            for fn, text in menus.items():
                self.assertEqual(C.menu_problems(text, names), [], fn)
                self.assertIn(fn[:-5], names)
            for n in names:
                self.assertIn('loadMenu { "ui/%s.menu" }' % n, mlist)
            gsc = C.gen_oldcod_gsc(L, game)
            import oldcod_target as OT
            self.assertEqual(OT.lint_gsc(gsc, game, extra_known={"precacheMenu", "spawnStruct", "strTok", "getDvar",
                             "setDvar", "openMenu", "setClientDvar", "iPrintLn", "isDefined"}), [])
            # every row a menu answers with is defined in the GSC
            ids = set(re.findall(r'r\.id = "(r\d+_\d+)"', gsc))
            for text in menus.values():
                for rid in re.findall(r'scriptMenuResponse "(?:row|info)\|(r\d+_\d+)"', text):
                    self.assertIn(rid, ids)
        self.assertEqual(C.menu_problems("{ menuDef { } "), ["unbalanced braces 2 / 1", "menuDef has no name",
                                                             'missing #include "ui/menudef.h"'])

    def test_build_oldcod_temp(self):
        d = tempfile.mkdtemp()
        try:
            for g in ("waw", "bo1"):
                r = C.build_oldcod(fresh_layout(), g, out=os.path.join(d, g))
                self.assertTrue(r["ok"], r["problems"])
                with open(os.path.join(d, g, "README.txt"), encoding="utf-8") as fh:
                    readme = fh.read()
                self.assertIn("UNVERIFIED", readme)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
