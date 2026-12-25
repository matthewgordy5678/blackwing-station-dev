"""Offline test of the map groups (lua/blackwing_native_modes_post.lua v1.9) and of tools/own_map_rows.py.
The whole Lua file runs in lupa (Lua 5.1) on a small mock of BO7's playlist model and the Kronos launcher catalogue.
This proves our own logic only; it says nothing about how BO7 itself draws the lists.
    py -3.12 -m pytest tools/tests/test_own_map_rows.py      (or: py -3.12 -m unittest tools.tests.test_own_map_rows)
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import own_map_rows as T  # noqa: E402

try:
    from lupa import lua51
except ImportError:
    lua51 = None

SRC = Path(os.environ.get("BW_MENU_LUA") or TOOLS.parent / "lua" / "blackwing_native_modes_post.lua")
GOLDEN = Path(__file__).parent / "fixtures" / "native_modes_v18_rows.json"  # rows of v1.8 on this same mock
BASE = "frontEnd.playlists.category"
CLASSIC = "sat_zm_category_classic"
HEADS = ["WORLD AT WAR", "BLACK OPS", "BLACK OPS 2", "BLACK OPS 3", "BLACK OPS 4", "COLD WAR", "BLACK OPS 6", "BLACKWING MAPS"]

MOCK = r"""
M, DV, LOG, STARTED = {}, { kronos_bo6_var = "bwhero=3.1;bwown=zm_stale;" }, {}, {}
local BASE = "frontEnd.playlists.category"
CLUA = { PushXHash = function(s) return "h_" .. tostring(s) end, PushXHashAsset = function(s) return "a_" .. tostring(s) end,
         PushXHashDvar = function(s) return s end }
KRONOS = { log = function(s) LOG[#LOG + 1] = s end, onRequire = function() end }
Dvar = { GetDvarString = function(n) return DV[n] end, SetDvarString = function(n, v) DV[n] = v end }
Engine = { InFrontend = function() return true end, ["0xf06093d047200548"] = function(r) return r end,
  ExecNow = function(c) local n, v = c:match('^set (%S+) "(.*)"$'); DV[n] = v end }
LUI = { DataSourceInGlobalModel = { new = function(p)
  return { GetValue = function() return M[p] end, SetValue = function(_, _, v) M[p] = v end } end } }

local cat = { by_id = {}, by_pair = {}, unavailable_pairs = {}, categories = {}, publish = function() end }
LUMEN_ZM_LOCAL_START = { catalogue = cat }
local NAMES = { zm_sat_ruby = "Astra", zm_sat_firefly = "Ashes", zm_sat_mantis = "Paradox", zm_sat_locust = "Locust",
  zm_sat_hornet = "Kowakujo", zm_sat_scarab = "Scarab" }
local META = {}
local function add_row(c, id, map)
  local pre = BASE .. "." .. c .. ".playlist"
  local p = M[pre .. ".count"]
  M[pre .. ".ID." .. p], M[pre .. ".index." .. p], M[pre .. ".name." .. p] = id, p, NAMES[map]
  M[pre .. ".mapName." .. p], M[pre .. ".playMenuRef." .. p] = map, "card_" .. map
  M[pre .. ".subCategoryName." .. p], M[pre .. ".image." .. p] = "STOCK", "img_" .. map
  M[pre .. ".count"] = p + 1
  META[id] = { name = NAMES[map], ID = id, mapName = map }
  return pre, p
end
-- ref, index, BO7's own rows, launcher rows { id, map, template id }, launcher mode: native mode it stands on
CATS = {
  { "sat_zm_category_classic", 10, { { 72, "zm_sat_ruby" }, { 50, "zm_sat_ruby" }, { 58, "zm_sat_firefly" }, { 24, "zm_sat_firefly" } },
    { { 1000000000, "zm_sat_mantis", 58 }, { 1000000001, "zm_sat_mantis", 24 }, { 1000000002, "zm_sat_locust", 58 },
      { 1000000003, "zm_sat_locust", 24 }, { 1000000004, "zm_sat_hornet", 58 }, { 1000000005, "zm_sat_hornet", 24 },
      { 1000000006, "zm_sat_scarab", 58 }, { 1000000007, "zm_sat_scarab", 24 } } },
  { "sat_zm_category_guided", 11, { { 287, "zm_sat_ruby" }, { 285, "zm_sat_ruby" }, { 290, "zm_sat_firefly" }, { 288, "zm_sat_firefly" } },
    { { 1000000035, "zm_sat_hornet", 290 }, { 1000000033, "zm_sat_hornet", 288 } } },
  { "sat_zm_category_survival", 12, { { 900, "zm_sat_ruby" }, { 901, "zm_sat_ruby" } },
    { { 1000000010, "zm_sat_ruby", 900 }, { 1000000011, "zm_sat_ruby", 901 }, { 1000000008, "zm_sat_firefly", 900 },
      { 1000000009, "zm_sat_firefly", 901 }, { 1000000016, "zm_sat_hornet", 900 }, { 1000000017, "zm_sat_hornet", 901 } } },
  { "sat_zm_category_r_mod", 13, { { 416, "zm_sat_ruby" }, { 414, "zm_sat_ruby" }, { 197, "zm_sat_firefly" }, { 172, "zm_sat_firefly" } },
    { { 1000000031, "zm_sat_hornet", 197 }, { 1000000030, "zm_sat_hornet", 172 } } },
  { "sat_zm_category_starting_room", 1000001000, {}, { { 1000000046, "zm_sat_mantis", 58 }, { 1000000047, "zm_sat_mantis", 24 } }, 10 },
  { "sat_zm_category_echo", 1000001001, {}, {}, 10 },
  { "sat_zm_category_r_mod_survival", 1000001002, {}, { { 1000000070, "zm_sat_ruby", 900 }, { 1000000071, "zm_sat_ruby", 901 },
      { 1000000068, "zm_sat_firefly", 900 }, { 1000000069, "zm_sat_firefly", 901 }, { 1000000076, "zm_sat_hornet", 900 },
      { 1000000077, "zm_sat_hornet", 901 } }, 12 },
}
M[BASE .. ".count"] = #CATS
function ADD_LAUNCHER(c, r)
  local d = CATS[c + 1]
  local pre, p = add_row(c, r[1], r[2])
  local e = { id = r[1], template_id = r[3], category = d[2], playlist_index = p, template_index = 0, source_category = d[5] or d[2],
    prefix = pre, row = {}, metadata = META[r[1]], category_ref = d[1] }
  cat.by_id[r[1]] = e; cat.by_pair[d[2] .. ":" .. p] = e
end
for i, d in ipairs(CATS) do
  local c = i - 1
  M[BASE .. ".index." .. c], M[BASE .. ".playMenuRef." .. c], M[BASE .. ".name." .. c] = d[2], d[1], "NAME " .. d[1]
  M[BASE .. ".desc." .. c], M[BASE .. ".image." .. c], M[BASE .. "." .. c .. ".playlist.count"] = "DESC " .. d[1], "pic", 0
  if d[5] then cat.categories[d[2]] = { native_index = d[5], position = c, spec = { ref = d[1], index = d[2] } } end
  for _, r in ipairs(d[3]) do add_row(c, r[1], r[2]) end
  for _, r in ipairs(d[4]) do if not (LATE and r[2] == LATE) then ADD_LAUNCHER(c, r) end end
end

local function menu_row(ref)
  for i, d in ipairs(CATS) do
    if d[1] == ref then return { playlistRef = "a_" .. ref, index = d[2], name = "NAME " .. ref, desc = "DESC " .. ref } end
  end
  return { playlistRef = "a_" .. ref }
end
Lobby = { PartyUIData = { PLAYLIST_ID = "pid" }, ["0xbe6e03a0292da533"] = function() end,
  ["0x10ee58fa8f81e28a"] = function(b) return b end,
  ["0x6c04ce0f78723cd7"] = function(tab)
    local o = {}
    if tab == "featured" then
      for _, r in ipairs({ "sat_zm_category_classic", "sat_zm_category_guided", "sat_zm_category_survival", "sat_zm_category_r_mod" }) do
        o[#o + 1] = menu_row(r) end
      if LIST_ALL then o[#o + 1] = { playlistRef = "a_bw_zm_category_maps_bo1" } end
    else
      for _, r in ipairs({ "sat_zm_category_starting_room", "sat_zm_category_echo", "sat_zm_category_r_mod_survival" }) do
        o[#o + 1] = menu_row(r) end
      if LIST_ALL then -- BO7 lists every other category of the model itself
        for c = 7, M[BASE .. ".count"] - 1 do o[#o + 1] = { playlistRef = "a_" .. M[BASE .. ".playMenuRef." .. c], byBO7 = true } end
      end
    end
    return o
  end }
Playlist = { ["0x2d93afc74cfe7ce0"] = function() return {} end,
  ["0xcf9235692c85c724"] = function(id) local e = cat.by_id[id]; return e and e.metadata or META[id] end,
  DoPlaylistId = function(id) STARTED[#STARTED + 1] = id; LUMEN_ZM_LOCAL_START.request = { id = id }; return true end }
PLAY_MENU = { ["0x15b97d8cf426b333"] = function(r) return { ref = r, ["0x1a03af08b21e93ad"] = "host_picture" } end,
  ["0x9ae1e225e2dd2df4"] = function() return "host title" end, ["0x2792b7f52ad7cc62"] = function() return "host text" end,
  ["0x38eb2c388629179b"] = function() return "host card" end }
MP = { ["0xa781132808ca573a"] = function() return "Ashes" end }
-- the tab strip as BO7's file 3479061555f4eb43 makes it; PART = which part of the list is shown
PART = "featured"
Lobby["0x900c59327cc736c4"] = function(menu, c)
  local function f(what) return function(self, ctrl) PART = what; FOCUSED = ctrl end end
  local s = menu["0xe7207fad9cee4361"]
  s:SetTabs({ { name = "FEATURED", hasDefaultFocus = true, disabled = false, focusFunction = f("featured") },
    { name = "ADDITIONAL MODES", hasDefaultFocus = false, disabled = false, isVisible = true, focusFunction = f("additional") } })
end
Lobby["0x61750438fe062999"] = function(c, want)
  for _, part in ipairs({ "featured", "additional" }) do
    for i, r in ipairs(Lobby["0x6c04ce0f78723cd7"](part)) do if r.playlistRef == "a_" .. want then PART = part; return i end end
  end
end
STRIP = { SetTabs = function(self, t) self.tabs = t; t[1].focusFunction(self, 0) end }
function OPEN() Lobby["0x900c59327cc736c4"]({ ["0xe7207fad9cee4361"] = STRIP }, 0) end
function PRESS(i) STRIP.tabs[i].focusFunction(STRIP, 0) end
function PUBLISH() Lobby["0x10ee58fa8f81e28a"](BASE) end
"""


def recipe(name, title, game, host="zm_sat_firefly", **more):
    return dict({"format": T.FORMAT, "map": name, "title": title, "game": game, "host": host}, **more)


class Menu:
    """one run of the Lua file on the mock"""

    def __init__(self, source, setup=""):
        self.L = lua51.LuaRuntime(unpack_returned_tuples=True)
        self.L.execute(setup)
        self.L.execute(MOCK)
        self.before = set(self.L.eval("(function() local t = {} for k in pairs(_G) do t[#t + 1] = k end return t end)()").values())
        self.L.execute(source)
        g = self.L.globals()
        self.M, self.DV, self.cat = g.M, g.DV, g.LUMEN_ZM_LOCAL_START.catalogue
        self.A = self.cat.bw_native_modes
        self.log = list(g.LOG.values())
        assert self.A is not None, self.log
        assert not [x for x in self.log if "publish failed" in x], self.log

    def cats(self):
        return {self.M["%s.playMenuRef.%d" % (BASE, c)]: c for c in range(self.M[BASE + ".count"])}

    def rows(self, ref):
        pre = "%s.%d.playlist" % (BASE, self.cats()[ref])
        out = []
        for p in range(self.M[pre + ".count"]):
            r = {f: self.M["%s.%s.%d" % (pre, f, p)] for f in ("ID", "name", "subCategoryName", "image", "mapName", "index", "playMenuRef")}
            out.append(r)
        return out

    def ours(self):
        return [r for ref in self.cats() for r in self.rows(ref) if 1000000400 <= r["ID"]]

    def tab(self, name):
        lists = self.L.globals().Lobby["0x6c04ce0f78723cd7"]
        lists("featured")  # Select Match opens on this tab; the Lua takes its template row from it (v1.5)
        rows = lists(name)
        return [re.sub("^a_", "", r.playlistRef) for r in rows.values()]

    def start(self, row_id):
        self.L.globals().Playlist.DoPlaylistId(row_id)
        return list(self.L.globals().STARTED.values())[-1]

    def handoff(self):
        return dict(e.split("=", 1) for e in self.DV["kronos_bo6_var"].split(";") if e)


def snapshot(m):
    """what a player has of every old row: mode, place, names, picture, real row"""
    out = {}
    for ref in m.cats():
        for p, r in enumerate(m.rows(ref)):
            if 1000000400 <= r["ID"] <= 1000000999:
                a = m.A.rows[r["ID"]]
                out[str(r["ID"])] = {"mode": ref, "place": p, "name": r["name"], "sub": r["subCategoryName"], "image": r["image"],
                                     "map": a.map, "launch": a.launch, "title": a.title}
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.lua = self.dir / SRC.name
        empty = T.make_block({}, {})
        text = T.read_text(str(SRC))
        b, e = T.block_span(text)  # the tests do not depend on what is in the block today
        self.lua.write_text(text[:b] + empty + text[e:], encoding="utf-8", newline="")
        (self.dir / "own").mkdir()

    def put(self, *recipes):
        for r in recipes:
            d = self.dir / "own" / r["map"]
            d.mkdir(exist_ok=True)
            (d / "recipe.json").write_text(json.dumps(r), encoding="utf-8")

    def plan(self, everything=True):
        return T.plan(str(self.lua), [str(self.dir / "own")], [str(self.dir / "mods")], everything)

    def text(self, *recipes):
        self.put(*recipes)
        new, _, _, _, _, bad = self.plan()
        self.assertEqual(bad, [])
        return new


class ToolTests(Base):
    def test_first_game_wins_and_bad_recipes_are_left_out(self):
        self.put(recipe("zm_tomb", "Origins", "BO3"), recipe("zm_new", "New", "BO9"), recipe("zm_far", "Far", "BO6", "zm_nowhere"))
        _, _, go, _, _, bad = self.plan()
        self.assertEqual({n: m["game"] for n, m in go.items()}, {"zm_tomb": "BO2"})
        self.assertEqual(len(bad), 2)

    def test_unfinished_maps_wait(self):
        self.put(recipe("zm_prototype", "Nacht", "WaW"), recipe("zm_moon", "Moon", "BO1"), recipe("zm_zod", "SoE", "BO3", ready=True),
                 recipe("zm_tomb", "Origins", "BO2", ready=False))
        d = self.dir / "mods" / "bw_own_zm_moon" / "lua"
        d.mkdir(parents=True)
        (d / "own_post.lua").write_text('BLACKWING_OWN_MAPS = BLACKWING_OWN_MAPS or {}; BLACKWING_OWN_MAPS["zm_moon"] = true')
        _, _, go, _, wait, _ = self.plan(everything=False)
        self.assertEqual(set(go), {"zm_moon", "zm_zod"})
        self.assertEqual(set(wait), {"zm_prototype", "zm_tomb"})

    def test_slots_stay_when_maps_come_and_go(self):
        self.put(recipe("zm_prototype", "Nacht", "WaW"), recipe("zm_moon", "Moon", "BO1"), recipe("zm_zod", "SoE", "BO3"))
        new, old, _, first, _, _ = self.plan()
        T.write(str(self.lua), new, old, str(self.dir / "backups"))
        shutil.rmtree(self.dir / "own" / "zm_moon")
        self.put(recipe("zm_asylum", "Verruckt", "WaW"))
        _, _, _, second, _, _ = self.plan()
        self.assertEqual((second["zm_prototype"], second["zm_zod"]), (first["zm_prototype"], first["zm_zod"]))
        self.assertEqual(second["zm_asylum"], first["zm_moon"])

    def test_write_keeps_the_rest_backs_up_and_is_stable(self):
        self.put(recipe("zm_prototype", 'Nacht "der" Untöten\\', "WaW"))
        new, old, _, _, _, _ = self.plan()
        d = T.write(str(self.lua), new, old, str(self.dir / "backups"))
        self.assertEqual(T.read_text(os.path.join(d, SRC.name)), old)
        again, now, _, _, _, _ = self.plan()
        self.assertEqual(again, now)
        (b, e), (b2, e2) = T.block_span(old), T.block_span(now)
        self.assertEqual((old[:b], old[e:]), (now[:b2], now[e2:]))

    def test_more_than_40_maps_and_the_game_folder_are_refused(self):
        self.put(*[recipe("zm_m%02d" % i, "M%d" % i, "BO6") for i in range(41)])
        with self.assertRaises(SystemExit):
            self.plan()
        p = self.dir / "cod25" / "x.lua"
        p.parent.mkdir()
        p.write_text("a")
        with self.assertRaises(SystemExit):
            T.write(str(p), "b", "a", str(self.dir / "backups"))
        self.assertEqual(p.read_text(), "a")


@unittest.skipIf(lua51 is None, "lupa is needed (py -3.12)")
class MenuTests(Base):
    MAPS = [recipe("zm_prototype", "Nacht der Untoten", "WaW", pictures={"card": "bw_own_zm_prototype_card"}),
            recipe("zm_asylum", "Verruckt", "WaW", "zm_sat_hornet"), recipe("zm_moon", "Moon", "BO1"),
            recipe("zm_tomb", "Origins", "BO2"), recipe("zm_libertyfalls", "Liberty Falls", "BO6")]

    # 12-06: the owner moved our maps out of Standard into their game groups (GROUPS.maps_only = true, live).
    # This class keeps proving the old placement, which stays in the file as the maps_only = false fallback;
    # GroupedMenuTests below proves the live layout.
    MAPS_ONLY = False

    def menu(self, *recipes, setup=""):
        text = self.text(*recipes)
        flag = "  GROUPS.maps_only = true"
        self.assertIn(flag, text)
        if not self.MAPS_ONLY:
            text = text.replace(flag, "  GROUPS.maps_only = false")
        return Menu(text, setup)

    def heads(self, m, ref=CLASSIC):
        """headings in list order, repeated if a heading is split in two"""
        out = []
        for r in m.rows(ref):
            if not out or out[-1] != r["subCategoryName"]:
                out.append(r["subCategoryName"])
        return out

    def test_headings_in_standard(self):
        m = self.menu(*self.MAPS)
        self.assertEqual(self.heads(m), ["STOCK", "BLACKWING STATION", "WORLD AT WAR", "BLACK OPS", "BLACK OPS 2", "BLACK OPS 6"])
        by = {}
        for r in m.rows(CLASSIC):
            by.setdefault(r["subCategoryName"], []).append(r["name"])
        self.assertEqual(by["WORLD AT WAR"], ["Nacht der Untoten"] * 2 + ["Verruckt"] * 2)
        self.assertEqual(by["BLACK OPS"], ["Moon"] * 2)  # the kino_real row is hidden since 12-06 (owner)
        for ref in m.cats():
            if ref not in (CLASSIC, "sat_zm_category_r_mod", "sat_zm_category_r_mod_survival") and "_maps_" not in ref:
                self.assertFalse(set(self.heads(m, ref)) & set(HEADS), ref)

    def test_own_tabs(self):
        m = Menu(self.text(recipe("zm_moon", "Moon", "BO1"), recipe("zm_harvest_feast", "Harvest Feast", "Blackwing")))
        g = m.L.globals()
        g.OPEN()
        self.assertEqual([x.name for x in g.STRIP.tabs.values()], ["FEATURED", "ADDITIONAL MODES", "CUSTOM MAPS", "GAME MODES"])
        seen = {}
        for i, what in enumerate(("featured", "additional", "custom", "modes"), 1):
            g.PRESS(i)
            self.assertEqual((g.PART, g.FOCUSED), ("featured" if i == 1 else "additional", 0))
            seen[what] = m.tab(g.PART)
        self.assertEqual(seen["featured"][0], "sat_zm_category_classic")
        self.assertEqual(seen["additional"], ["sat_zm_category_starting_room", "sat_zm_category_echo", "sat_zm_category_r_mod_survival"])
        self.assertEqual(seen["custom"], ["bw_zm_category_maps_" + x for x in ("waw", "bo1", "bo2", "bo3", "bo4", "cw", "bo6", "own")])
        self.assertEqual(seen["modes"][0], "bw_zm_category_outbreak")
        self.assertFalse([x for x in seen["modes"] if "maps" in x])
        g.PRESS(1)                                                              # back from a match: BO7 finds the last mode, the tab goes with it
        self.assertEqual(g.Lobby["0x61750438fe062999"](0, "bw_zm_category_maps_own"), 8)
        self.assertEqual(m.tab("additional"), seen["custom"])

    def test_group_entries_have_only_their_maps(self):
        m = self.menu(*self.MAPS)
        got = {ref: [r["name"] for r in m.rows(ref)][::2] for ref in m.cats() if "_maps_" in ref}
        self.assertEqual(got, {"bw_zm_category_maps_waw": ["Nacht der Untoten", "Verruckt"],
                               "bw_zm_category_maps_bo1": ["Moon"],
                               "bw_zm_category_maps_bo2": ["Origins"], "bw_zm_category_maps_bo6": ["Liberty Falls"],
                               **{"bw_zm_category_maps_" + x: ["Coming Soon"] for x in ("bo3", "bo4", "cw")}})
        c = m.cats()["bw_zm_category_maps_bo1"]
        self.assertEqual(m.M["%s.name.%d" % (BASE, c)], "Black Ops 1")
        self.assertEqual(m.cat.categories[1000001201].native_index, 10)

    def test_entries_stand_right_of_cursed_survival(self):
        for setup in ("", "LIST_ALL = true"):
            m = self.menu(*self.MAPS, setup=setup)
            self.assertFalse([r for r in m.tab("featured") if r.startswith("bw_")])
            tab = m.tab("additional")
            self.assertEqual(tab[2:11], ["sat_zm_category_r_mod_survival"] + ["bw_zm_category_maps_" + x for x in ("waw", "bo1", "bo2", "bo3", "bo4", "cw", "bo6")]
                             + ["bw_zm_category_outbreak"])
            self.assertEqual(len(tab), len(set(tab)))
            self.assertEqual(len(tab), 3 + 7 + 9)
            self.assertEqual(m.tab("additional"), tab)

    def test_games_without_a_map_say_coming_soon(self):
        m = self.menu()
        every = ["bw_zm_category_maps_" + x for x in ("waw", "bo1", "bo2", "bo3", "bo4", "cw", "bo6")]
        self.assertEqual([r for r in m.cats() if "_maps_" in r], every)
        self.assertEqual([[x["name"] for x in m.rows(r)] for r in every if not r.endswith("bo1")], [["Coming Soon"]] * 6)
        self.assertEqual(self.heads(m), ["STOCK", "BLACKWING STATION"])
        self.assertEqual([r for r in m.tab("additional") if "_maps_" in r], every)

    def test_group_waits_for_its_host_row_and_headings_stay_whole(self):
        maps = [recipe("zm_prototype", "Nacht", "WaW", "zm_sat_hornet"), recipe("zm_asylum", "Verruckt", "WaW", "zm_sat_hornet")]
        m = self.menu(*maps, setup='LATE = "zm_sat_hornet"')
        self.assertNotIn("bw_zm_category_maps_waw", m.cats())
        self.assertNotIn("bw_zm_category_maps_waw", m.tab("additional"))
        m.L.execute("for c, d in ipairs(CATS) do for _, r in ipairs(d[4]) do if r[2] == LATE then ADD_LAUNCHER(c - 1, r) end end end PUBLISH()")
        self.assertEqual(len(m.rows("bw_zm_category_maps_waw")), 4)
        self.assertIn("bw_zm_category_maps_waw", m.tab("additional"))
        own = [h for h in self.heads(m) if h != "STOCK"]
        # the host rows came after ours, so BO7's own heading may stand inside BLACKWING STATION; the new heading is whole and last
        self.assertEqual((own[-1], own.count("WORLD AT WAR"), set(own)), ("WORLD AT WAR", 1, {"BLACKWING STATION", "WORLD AT WAR"}))
        # ... and the host rows gone again: the entry must not stay as a dead button
        m.L.execute("local by = LUMEN_ZM_LOCAL_START.catalogue.by_id for id, e in pairs(by) do if id < 1000000100 then "
                    "for _, r in pairs(CATS[1][4]) do if r[1] == id and r[2] == LATE then by[id] = nil; M[e.prefix .. '.ID.' .. e.playlist_index] = -id end end end end PUBLISH()")
        self.assertNotIn("bw_zm_category_maps_waw", m.tab("additional"))
        self.assertNotIn("WORLD AT WAR", self.heads(m))

    def test_publishing_again_changes_nothing(self):
        m = self.menu(*self.MAPS)
        one = dict(m.M.items())
        m.L.execute("PUBLISH() PUBLISH()")
        self.assertEqual(dict(m.M.items()), one)

    def test_40_maps_and_no_id_twice(self):
        maps = [recipe("zm_m%02d" % i, "M%02d" % i, T.GAMES[i % 8], T.HOSTS[i % 6]) for i in range(40)]
        m = self.menu(*maps)
        ids = [r["ID"] for ref in m.cats() for r in m.rows(ref)]
        self.assertEqual(len(ids), len(set(ids)))
        new = [i for i in ids if 1000002000 <= i < 1000002300]
        self.assertEqual(len(new), 40 * 4)
        self.assertEqual((min(new), max(new)), (1000002000, 1000002179))
        idx = [m.M["%s.index.%d" % (BASE, c)] for c in range(m.M[BASE + ".count"])]
        self.assertEqual(len(idx), len(set(idx)))
        self.assertFalse(set(idx) & set(ids))
        self.assertEqual(self.heads(m), ["STOCK", "BLACKWING STATION"] + HEADS)
        for r in m.ours():  # what the lists show is what the catalogue answers
            self.assertEqual(m.cat.by_id[r["ID"]].row.name, r["name"])
        # Mode Maker can not give an id of the new ranges away
        import mode_build
        self.assertLess(max(mode_build.ROW_BLOCKS) + 20, T.STD_BASE)
        self.assertLess(mode_build.INDEX_HI, 1000001200)

    def test_handoff_is_written_and_cleared(self):
        m = self.menu(*self.MAPS)
        nacht = [r["ID"] for ref in (CLASSIC, "bw_zm_category_maps_waw") for r in m.rows(ref) if r["name"] == "Nacht der Untoten"]
        self.assertEqual(len(nacht), 4)
        for row, real in zip(nacht, (58, 24, 58, 24)):
            self.assertEqual(m.start(row), real)
            h = m.handoff()
            self.assertEqual((h["bwown"], h["bwkino"], h["bwsr"], h["bwmap"], h["bwhero"]), ("zm_prototype", "-", "-", "-", "3.1"))
            self.assertEqual(m.L.globals().LUMEN_ZM_LOCAL_START.request.bw_native_title, "Nacht der Untoten")
            self.assertEqual(m.L.globals().MP["0xa781132808ca573a"](0), "Nacht der Untoten")
            self.assertEqual((m.DV["bw_kino"], m.DV["bw_blackwing"]), ("0", "0"))
            self.assertEqual(m.start(58), 58)  # BO7's own Ashes of the Damned
            self.assertEqual(m.handoff()["bwown"], "-")
        m.start(nacht[0])
        m.start(1000000400)  # a MODES row
        self.assertEqual(m.handoff()["bwown"], "-")
        kino = [r["ID"] for r in m.rows(CLASSIC) if r["name"] == "Kino der Toten (Hybrid)"]
        self.assertEqual(kino, [1000000564, 1000000565])  # the row of 12-16
        for row in kino:
            m.start(nacht[0])
            m.start(row)
            self.assertEqual((m.handoff()["bwown"], m.handoff()["bwkino"], m.DV["bw_kino"]), ("-", "1", "1"))

    def test_waiting_import_pick_is_not_used_by_an_own_map(self):
        m = self.menu(*self.MAPS)
        m.DV["bw_import_pick"] = "imp_blackwing_ashes_v2"
        m.start(1000002000)
        self.assertEqual((m.handoff()["bwmap"], m.handoff()["bwown"]), ("-", "zm_prototype"))
        self.assertEqual(m.DV["bw_import_pick"], "imp_blackwing_ashes_v2")

    def test_picture_only_when_the_map_mod_is_loaded(self):
        def image(setup):
            m = self.menu(*self.MAPS, setup=setup)
            row = m.rows("bw_zm_category_maps_waw")[0]
            card = m.L.globals().PLAY_MENU["0x15b97d8cf426b333"](row["playMenuRef"])
            m.start(row["ID"])
            return row["image"], card["0x1a03af08b21e93ad"], m.L.globals().LUMEN_ZM_LOCAL_START.request.bw_native_image
        none = ("img_zm_sat_firefly", "host_picture", None)
        self.assertEqual(image(""), none)
        self.assertEqual(image("BLACKWING_OWN_MAPS = { zm_moon = true }"), none)
        self.assertEqual(image("BLACKWING_OWN_MAPS = { zm_prototype = true }"), ("bw_own_zm_prototype_card",) * 3)

    def test_old_rows_are_as_in_v18(self):
        old = json.loads(GOLDEN.read_text(encoding="utf-8"))
        for r in range(1000000506, 1000000510):  # both Kino rows of v1.8 are gone (owner 12-06)
            old.pop(str(r))
        later = {"1000000560": "The Giant", "1000000561": "The Giant", "1000000562": "Origins", "1000000563": "Origins",  # 12-06
                 "1000000564": "Kino der Toten (Hybrid)", "1000000565": "Kino der Toten (Hybrid)"}                         # 12-16
        for snap in (snapshot(self.menu()), snapshot(self.menu(*self.MAPS))):
            for r, title in later.items():
                self.assertEqual(snap.pop(r)["title"], title)
            self.assertEqual(snap, old)

    def test_cursed_rows(self):
        """12-20: our maps stand in Cursed and Cursed Survival too; no number is used twice as long as cursed_clash() finds none"""
        m = self.menu(*self.MAPS)
        for ref in ("sat_zm_category_r_mod", "sat_zm_category_r_mod_survival"):
            rows = [r for r in m.rows(ref) if r["name"] == "Nacht der Untoten"]
            self.assertEqual(len(rows), 2, ref)
            for r in rows:
                m.start(r["ID"])
                self.assertEqual(m.handoff()["bwown"], "zm_prototype")

    def test_no_new_globals(self):
        m = self.menu(*self.MAPS)
        after = set(m.L.eval("(function() local t = {} for k in pairs(_G) do t[#t + 1] = k end return t end)()").values())
        self.assertEqual(after - m.before, set())

    def test_the_real_file_runs(self):
        m = Menu(T.read_text(str(SRC)))
        self.assertTrue(any("v1.9 installed" in x for x in m.log), m.log)


class GroupedMenuTests(Base):
    """The LIVE layout (GROUPS.maps_only = true, owner 12-06): Standard shows only BO7's own maps; every map of ours
    stands only in its game's list on the Custom Maps tab. The start rules (handoff, isolation) must hold there too."""
    MAPS = MenuTests.MAPS

    def menu(self, *recipes):
        text = self.text(*recipes)
        self.assertIn("  GROUPS.maps_only = true", text)
        return Menu(text)

    def test_standard_has_only_bo7_maps(self):
        m = self.menu(*self.MAPS)
        self.assertEqual({r["subCategoryName"] for r in m.rows(CLASSIC)}, {"STOCK"})
        # BO7's own maps only (the Kronos launcher lists some of them with ids from 1000000000)
        self.assertEqual({r["mapName"] for r in m.rows(CLASSIC)},
                         {"zm_sat_ruby", "zm_sat_firefly", "zm_sat_mantis", "zm_sat_locust", "zm_sat_hornet", "zm_sat_scarab"})
        self.assertFalse({r["name"] for r in m.rows(CLASSIC)} & {"Nacht der Untoten", "Kino der Toten", "Moon",
                                                                 "Kino der Toten (Hybrid)", "The Giant"})

    def test_each_map_only_in_its_game(self):
        m = self.menu(*self.MAPS)
        where = {}
        for ref in m.cats():
            if ref == CLASSIC:
                continue
            for r in m.rows(ref):
                if r["ID"] >= 1000000000 and "_maps_" in ref:
                    where.setdefault(r["name"], set()).add(ref)
        for name, ref in (("Nacht der Untoten", "bw_zm_category_maps_waw"), ("Moon", "bw_zm_category_maps_bo1"),
                          ("Kino der Toten (Hybrid)", "bw_zm_category_maps_bo1"), ("Liberty Falls", "bw_zm_category_maps_bo6"),
                          ("The Giant", "bw_zm_category_maps_bo3")):
            self.assertEqual(where.get(name), {ref}, name)
        ids = [r["ID"] for ref in m.cats() for r in m.rows(ref)]
        self.assertEqual(len(ids), len(set(ids)))

    def test_handoff_is_written_and_cleared(self):
        m = self.menu(*self.MAPS)
        nacht = [r["ID"] for r in m.rows("bw_zm_category_maps_waw") if r["name"] == "Nacht der Untoten"]
        self.assertEqual(len(nacht), 2)
        for row in nacht:
            m.start(row)
            h = m.handoff()
            self.assertEqual((h["bwown"], h["bwkino"], h["bwsr"], h["bwmap"]), ("zm_prototype", "-", "-", "-"))
            self.assertEqual(m.L.globals().LUMEN_ZM_LOCAL_START.request.bw_native_title, "Nacht der Untoten")
            self.assertEqual(m.start(58), 58)  # BO7's own Ashes of the Damned clears it
            self.assertEqual(m.handoff()["bwown"], "-")
        kino = [r["ID"] for r in m.rows("bw_zm_category_maps_bo1") if r["name"] == "Kino der Toten (Hybrid)"]
        self.assertTrue(kino)
        for row in kino:
            m.start(nacht[0])
            m.start(row)
            self.assertEqual((m.handoff()["bwown"], m.handoff()["bwkino"], m.DV["bw_kino"]), ("-", "1", "1"))

    def test_waiting_import_pick_is_not_used_by_an_own_map(self):
        m = self.menu(*self.MAPS)
        m.DV["bw_import_pick"] = "imp_blackwing_ashes_v2"
        nacht = [r["ID"] for r in m.rows("bw_zm_category_maps_waw") if r["name"] == "Nacht der Untoten"]
        m.start(nacht[0])
        self.assertEqual((m.handoff()["bwmap"], m.handoff()["bwown"]), ("-", "zm_prototype"))
        self.assertEqual(m.DV["bw_import_pick"], "imp_blackwing_ashes_v2")


if __name__ == "__main__":
    unittest.main()
