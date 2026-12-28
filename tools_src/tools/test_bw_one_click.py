"""Tests of the one-click map tool. No game, no linker, no compiler: a small made-up Kronos folder in a temp place.
Run: py -3.12 -B tools\\test_bw_one_click.py     (temp folders are left where BW_TEST_TMP says, default F:\\bw_p0_run\\oneclick_tests)"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
TOOLS = os.environ.get('BW_TOOLS') or (HERE if os.path.isfile(os.path.join(HERE, 'own_map_rows.py')) else r'C:\BO7 Kronos\blackwing_bo7_prototype\tools')
sys.path.insert(1, TOOLS)
from map_port import convert, env, gate, gsc, install as I, lookalike as L, menu, pipeline, zones as Z  # noqa: E402

TMP = os.environ.get('BW_TEST_TMP') or r'F:\bw_p0_run\oneclick_tests'
SCRIPT = '''// head
bw_kia_init()
{
    level.bw_kia_z = int("0");
    waitframe();
    level.bw_cfg = strtok("a b", " ");
}

bw_kib_door(name, cost, plane, x, y, z, width, pts)
{
}

bw_kib_wallfrag(wn, x, y, z, a, cost)
{
}

bw_a_look(name, at, see)
{
}

bw_a_pt(s)
{
}

bw_sc_probe()
{
    level.bw_sc_p = "bw_own_" + level.bw_own;
    level.bw_sc_l = [];
}

bw_sc_run()
{
    if (level.bw_own != "zm_theater" && level.bw_own != "zm_prototype")
    {
        return 1;
    }
}

bw_m_is(n)
{
    return n == "zm_theater";
}

bw_m_set()
{
    if (level.bw_own == "zm_theater")
    {
        bw_m3_set();
    }
}

bw_m_load()
{
}

bw_m_looks()
{
}

bw_m_build()
{
}

bw_m3_set()
{
    level.bw_m_tiles = "bw_own_theater_coll2d";
}
'''
DATA = '''bw_m0_set()
{
    level.bw_kib_o = (100, level.bw_kia_z - 50, 4500);
    level.bw_m_start = (1, 2, 14);
    level.bw_m_c = (10, level.bw_kia_z - 5, 4);
}

bw_m0_load()
{
    bw_a_pt("0,0,0,1|10,0,0,0");
}

bw_m0_looks()
{
    bw_a_look("bw_own_test_00_01", (1, 2, 3), 100);
}

bw_m0_build()
{
    bw_kib_door("d1", 750, level.bw_kia_z, 1, 2, 3, 96, "1");
}
'''
RECIPE = {'map': 'zm_test', 'start': [0, 0, 0], 'start_floor': 4, 'floor_box': [0] * 6,
          'bw_script': {'starts': [[1, 2, 0], [5, 6, 0]], 'start_yaw': 90, 'wallfrag_rows': [{'pos': [1, 2, 3], 'yaw': 90, 'cost': 250}], 'wallfrag_arity': 4}}
MENU = '''  local SR_CUSTOM = {
    { key = "sr_a", title = "A" },
  }
  -- OWN MAPS BEGIN (x)
  local OWN = {
    { slot = 0, key = "own_zm_theater", own = "zm_theater", title = "Kino",
      game = "BO1", map = "zm_sat_firefly",
      desc = "x" },
  }
  -- OWN MAPS END
  local x = { cursed_base = 1000002300, cursed_surv_base = 1000002320 }
  -- { cursed_base = 1000002306 } an old row, switched off
  local ext_base = (1 == 1) and 1000002306 or 1000002326
'''


def new(name):
    os.makedirs(TMP, exist_ok=True)
    return tempfile.mkdtemp(prefix=name + '_', dir=TMP)


class Script(unittest.TestCase):
    def make(self):
        return gsc.map_text('zm_test', 4, DATA, RECIPE, 'bw_own_test_coll', [497, 498], 6)

    def test_in_and_out_is_the_same(self):
        t = gsc.insert(SCRIPT, 'zm_test', self.make())
        self.assertEqual(gsc.maps_in(t), {'zm_theater': 3, 'zm_test': 4})
        self.assertEqual(gsc.placed_by_us(t), ['zm_test'])
        self.assertEqual(gsc.remove(t, 'zm_test'), SCRIPT)
        self.assertEqual(gsc.lint(t, SCRIPT), [])

    def test_map_another_tool_put_in(self):
        """own_map_merge.py leaves a remark behind its line (Station, 12-22): the script is still read, and ours goes in and out"""
        line = 'if (level.bw_own == "zm_theater")\n    {\n        bw_m3_set();'
        t = SCRIPT.replace(line, line.replace(')\n', ')   // own_map_merge zm_theater\n', 1))
        self.assertNotEqual(t, SCRIPT)
        self.assertEqual(gsc.maps_in(t), {'zm_theater': 3})
        self.assertEqual(gsc.remove(gsc.insert(t, 'zm_test', self.make()), 'zm_test'), t)

    def test_two_maps(self):
        a = gsc.insert(SCRIPT, 'zm_test', self.make())
        b = gsc.insert(a, 'zm_two', gsc.map_text('zm_two', 5, DATA, {}, 'bw_own_two_coll', [497], 6))
        self.assertEqual(gsc.remove(gsc.remove(b, 'zm_test'), 'zm_two'), SCRIPT)

    def test_repairs(self):
        t = self.make()
        self.assertIn('= (5, 6, 14);', t)                                      # 14 above the floor, not in it
        self.assertIn('bw_kib_wallfrag("sat_frag_grenade_zm", 1, 2, 3, 90, 250);', t)
        self.assertIn('level.bw_m_tcut = strtok("8192 -8192 24576 0", " ");', t)
        self.assertEqual(gsc.tcut([497, 498, 529]), '8192 -8192 24576 8192')            # an L: the box round it
        self.assertEqual(gsc.tcut([497, 498, 529]), gsc.tcut([497, 498, 529, 530]))
        with self.assertRaises(env.Stop):
            gsc.tcut([511, 512])                                                       # the end of one row and the start of the next do not touch
        self.assertEqual(gsc.exact_arity(t, SCRIPT), [])

    def test_refuses(self):
        t = gsc.insert(SCRIPT, 'zm_test', self.make())
        for f in (lambda: gsc.insert(t, 'zm_test', self.make()), lambda: gsc.remove(SCRIPT, 'zm_theater'), lambda: gsc.tcut([497, 530]),
                  lambda: gsc.insert(SCRIPT, '../x', self.make()), lambda: gsc.functions('a()\n{\n}\n\na()\n{\n}\n'),
                  lambda: gsc.remove(t.replace('bw_m4_load();\n    }\n', 'bw_m4_load();\n        x();\n    }\n'), 'zm_test')):
            self.assertRaises(env.Stop, f)

    def test_lint(self):
        bad = gsc.lint(SCRIPT + '\nx()\n{\n    nothing_like_it();\n    bw_a_pt(1, 2);\n    y = "%s";\n}\n' % ('a' * 256), SCRIPT)
        self.assertEqual(len(bad), 3, bad)
        self.assertEqual(gsc.lint(SCRIPT + '\nx()\n{\n    // nothing_like_it();\n    y = "gone(1)";\n    waitframe();\n}\n', SCRIPT), [])

    def test_zero(self):
        t, rows = gsc.no_zero('a = 0; // 0 stays\nb = "0 0"; c = x0 + 10 + 0.5 + y[0];\n#using 0;\nd = (0, 1.0, -0);\n/* 0 */\n')
        self.assertEqual(t, 'a = level.bw_kia_z; // 0 stays\nb = "0 0"; c = x0 + 10 + 0.5 + y[level.bw_kia_z];\n#using 0;\nd = (level.bw_kia_z, 1.0, level.bw_kia_z);\n/* 0 */\n')
        self.assertEqual([r[0] for r in rows], [1, 2, 4])

    def test_doors(self):
        self.assertEqual(gsc.spots(DATA), (2, [], []))
        self.assertTrue(gsc.spots(DATA.replace('96, "1"', '96, "7"'))[1])
        self.assertEqual(gsc.spots(DATA.replace('96, "1"', '96, ""'))[1:], ([], ['d1']))
        rows = gate.lines(SCRIPT, DATA.replace('96, "1"', '96, ""'))
        self.assertTrue(gate.passed(rows))
        self.assertFalse(all(r['ok'] for r in rows))


class Slim(unittest.TestCase):
    """the script of all maps has one small room: a map brings only what the game reads"""
    TILES = '    level.bw_m_tiles = "bw_own_x_coll";\n'
    TEXT = ('bw_m3_set()\n{\n%s}\n\nbw_m3_load()\n{\n    bw_m3_rows0();\n    waitframe();\n    bw_m3_pts0();\n    waitframe();\n    bw_m3_grd0();\n    waitframe();\n    bw_m3_grd1();\n    waitframe();\n}\n\n'
            'bw_m3_rows0()\n{\n    bw_a_row("0 0 0", "C,1,2,3,0,0,0");\n    bw_a_row("0 0 1", "A,1,2,3,0,0,0");   // a note\n\n}\n\nbw_m3_pts0()\n{\n    bw_a_pt("0,0,0");\n}\n\n'
            'bw_m3_grd0()\n{\n    level.bw_f_o = level.bw_a_o + (1, 2, 3);\n    bw_f_row("0 5", "0,452,14|1,452,14|2,452,14|3,452,22|5,452,22");\n    bw_f_row("0 6", "0,452,14|1,452,14|2,452,14");\n}\n\n'
            'bw_m3_grd1()\n{\n    bw_f_row("0 6", "3,452,22|5,452,22");\n    bw_f_row("7 7", "0,1,2,30,4");\n}\n')

    def cells(self, t):
        return gsc._cells(gsc.GRID.findall(t))

    def test_same_floor_less_text(self):
        a = self.TEXT % self.TILES
        b = gsc.slim(a, 3, True)
        self.assertEqual(self.cells(a), self.cells(b))
        self.assertIn('bw_f_row("0 5/0 6", "0-2,452,14|3,452,22|5,452,22");', b)
        self.assertEqual(self.cells(b)['7 7', 0], '1,2,30,4')
        self.assertNotIn('bw_a_row', b)
        self.assertNotIn('bw_m3_rows0', b)
        self.assertNotIn('bw_m3_grd1', b)
        self.assertEqual(b.count('level.bw_f_o'), 1)
        self.assertIn('bw_a_pt("0,0,0");', b)
        self.assertEqual(gsc.slim(b, 3, True), b)

    def test_old_pieces_stay_without_a_floor_file(self):
        self.assertIn('bw_a_row', gsc.slim(self.TEXT % '', 3, False))

    def test_what_it_does_not_know_stays(self):
        a = (self.TEXT % self.TILES).replace('    bw_a_row("0 0 0"', '    level.x = 1;\n    bw_a_row("0 0 0"').replace('    bw_f_row("7 7"', '    level.y = 1;\n    bw_f_row("7 7"')
        self.assertEqual(gsc.slim(a, 3, True), a)

    def test_floor_row_by_row(self):
        flat = {(x, y): '%d,14' % (x // 5 * 8 - 40) for x in range(120) for y in range(9) if (x + y) % 11 and x not in (40, 41, 42)}
        s = gsc.runs(flat)
        self.assertEqual(gsc.unrun(s), flat)
        self.assertTrue(all(len(q) <= 230 for q in s))
        cells = {('%d %d' % (x // 4, y // 4), x % 4 * 4 + y % 4): v for (x, y), v in flat.items()}
        self.assertEqual(gsc._flat(cells), flat)

    def test_script_it_does_not_know_stays(self):
        self.assertEqual(gsc.floor_runs(self.TEXT % self.TILES), self.TEXT % self.TILES)

    def test_rows_in_a_file(self):
        t = ('bw_m3_load()\n{\n    bw_m3_pts0();\n    waitframe();\n    bw_m3_grd0();\n    waitframe();\n}\n\nbw_m3_pts0()\n{\n    bw_a_pt("0,0,0,1");\n    bw_a_pt("5,0,0,0");\n}\n\n'
             'bw_m3_grd0()\n{\n    level.bw_f_o = level.bw_a_o + (level.bw_kia_z - 8928, 12, level.bw_kia_z);\n    bw_f_run("4:0:9:9,16,4");\n}\n\nother()\n{\n}\n')
        s, folder, rows = gsc.to_store(t, 3, 'zm_x', 'A "map"')
        self.assertEqual(folder, 'blackwing_own_maps_x')
        self.assertTrue(I.STORE.match(folder + '/floor.json'))
        self.assertEqual([(rows['k%d' % i], rows['r%d' % i]) for i in range(len(rows) // 2)], [('p', '0,0,0,1'), ('p', '5,0,0,0'), ('o', '-8928 12 0'), ('f', '4:0:9:9,16,4')])
        self.assertIn('level.bw_fs_i < 4;', s)
        self.assertNotIn('bw_m3_pts0', s)
        self.assertNotIn('bw_m3_grd0', s)
        self.assertIn('other()', s)
        self.assertEqual(sorted(gsc.functions(s)), ['bw_m3_load', 'other'])
        self.assertIsNone(gsc.to_store(s, 3, 'zm_x', 'x'))                                                    # it is in a file already
        for hand in ('    // by hand\n    bw_a_pt("5', '    level.x = 1;\n    bw_a_pt("5'):                      # a line somebody wrote stays where it is
            self.assertIsNone(gsc.to_store(t.replace('    bw_a_pt("5', hand), 3, 'zm_x', 'x'))


class Menu(unittest.TestCase):
    def test_row(self):
        for eol in ('\n', '\r\n'):
            m = MENU.replace('\n', eol)
            a = menu.add_row(m, 'zm_test', 'A "test"', 'BO1', TOOLS)
            self.assertEqual(menu.rows(a, TOOLS), {'zm_theater': 0, 'zm_test': 1})
            self.assertEqual(menu.drop_row(a, 'zm_test', TOOLS), m)
            self.assertEqual(a.count('\n'), a.count(eol))
            self.assertEqual(menu.add_row(a, 'zm_test', 'x', 'BO1', TOOLS), a)

    def test_cursed_numbers(self):
        self.assertEqual(menu.cursed_clash(MENU, TOOLS), (2, 7, []))            # fixed rows at 2320: room for seven
        self.assertEqual(menu.cursed_clash(MENU, TOOLS, 5), (7, 7, []))
        self.assertTrue(menu.cursed_clash(MENU, TOOLS, 6)[2])
        self.assertRaises(env.Stop, menu.add_row, MENU.replace('2320', '2310'), 'zm_test', 'T', 'BO1', TOOLS)

    def test_switches_keep_the_style(self):
        for eol, end in (('\n', '\n'), ('\r\n', '\r\n'), ('\n', '')):
            s = json.dumps({'enabled': {'a': True, 'b': False}}, indent=4).replace('\n', eol) + end
            self.assertEqual(menu.switch(s, {}), s)
            self.assertEqual(menu.switch(menu.switch(s, {'b': True}), {'b': False}), s)


class Room(unittest.TestCase):
    P = staticmethod(lambda n, pts=10, off=(): {'folder': 'p%d' % n, 'points': pts, 'bytes': 1, 'tiles_off': list(off), 'counted': True})

    def test_limits(self):
        self.assertEqual(Z.room([self.P(i) for i in range(14)])['bad'], [])
        self.assertTrue(Z.room([self.P(i) for i in range(15)])['warn'])
        self.assertTrue(Z.room([self.P(i) for i in range(24)])['bad'])
        self.assertTrue(Z.room([self.P(1, 8_200_000)])['warn'])                 # between what worked and what did not
        self.assertEqual(Z.room([self.P(1, 8_200_000)])['bad'], [])
        self.assertTrue(Z.room([self.P(1, 8_580_000)])['bad'])
        self.assertTrue(Z.room([self.P(1, off='a'), self.P(2, off='a')])['bad'])


class Tour(unittest.TestCase):
    def test_finds_what_is_wrong(self):
        r = {'start': [0, 0, 0], 'start_floor': 0, 'doors': [{'id': 'd', 'at': [[50, 0, 30]], 'openings': [{'along': 'x', 'pos': [0, 50], 'z': 0}]}],
             'props': [{'kind': 'window', 'pos': [0, 100, 0], 'floor': 0}, {'kind': 'window', 'pos': [5000, 0, 0], 'floor': 0}, {'kind': 'perk', 'pos': [0, 0, 0], 'floor': None}]}
        s = {'points': [[0, 0, 0], [0, 100, 0], [900, 0, 0]], 'links': [[1], [0], []]}
        rows, n = gate.tour(r, s)
        self.assertFalse(gate.passed(rows))                                     # one walk point of three can not be reached
        self.assertEqual(n['reached'], 2)
        self.assertEqual(len(n['out_of_reach']), 2)
        self.assertEqual(n['one_sided_doors'], [])
        s['links'][0].append(2)
        self.assertTrue(gate.passed(gate.tour(r, s)[0]))
        self.assertFalse(gate.passed(gate.tour(r, {})[0]))

    def test_frame(self):
        t = gsc.map_text('zm_test', 4, DATA, {}, None)
        self.assertTrue(gate.passed(gate.frame(t, [90, -45, 4496])))
        self.assertFalse(gate.passed(gate.frame(t, [90, -45, 4400])))
        self.assertFalse(gate.passed(gate.frame(t, None)))
        self.assertFalse(gate.passed([]))
        t = t.replace('(100, ', '(level.bw_x_dx + 20, ').replace('    level.bw_kib_o', '    level.bw_x_dy = 80;\n    level.bw_x_dx = level.bw_x_dy;\n    level.bw_kib_o')
        self.assertEqual(gate.vec(t, 'bw_kib_o'), [100, -50, 4500])
        self.assertIsNone(gate.vec(t.replace('bw_x_dy = 80', 'bw_x_dy = f()'), 'bw_kib_o'))

    MAP = '''bw_m7_set()
{
    level.bw_kib_o = (100, level.bw_kia_z, 4500);
    level.bw_m_start = (level.bw_kia_z, level.bw_kia_z, 14);
}

bw_m7_pts1()
{
    bw_a_pt("2000,0,0,1,3|3000,0,0,2");
}

bw_m7_pts0()
{
    bw_a_pt("0,0,0,1|1000,0,0,0,2");
}

bw_m7_build()
{
    bw_kib_door("d1", 750, level.bw_kia_z, 100, level.bw_kia_z, 3, 96, "1");
    bw_kib_door("d2", 0, level.bw_kia_z, 1900, level.bw_kia_z, 3, 96, "3");
    level.bw_kib_e.bw_kib_el = 1;
}
'''

    def test_walk_door_by_door(self):
        E = env.Env(tools=TOOLS)
        rows, n = gate.walk(E, self.MAP)
        self.assertTrue(all(r['ok'] for r in rows), rows)
        self.assertEqual((n['bought'], n['reached'], n['points']), (['d1', 'd2'], 4, 4))          # the second table comes first in the file
        rows, n = gate.walk(E, self.MAP.replace('_z, 100, ', '_z, 900, '))       # the first door stands where nobody can get to it
        self.assertEqual((n['never'], n['reached']), (['d1', 'd2'], 1))
        self.assertFalse(gate.passed(rows))
        rows, n = gate.walk(E, self.MAP.replace('    level.bw_kib_e.bw_kib_el = 1;\n', ''))
        self.assertIn('d2', next(r['text'] for r in rows if 'price' in r['text']))

    def test_start_behind_a_shut_door_goes(self):
        row = '    level.bw_m_starts[level.bw_m_starts.size] = (%s);\n'
        P = gate._points(env.Env(tools=TOOLS), self.MAP)
        st = gate.vec(self.MAP, 'bw_m_start')
        far = max((p for p, _l in P), key=lambda p: abs(p[0] - st[0]) + abs(p[1] - st[1]))
        both = [row % ', '.join('level.bw_kia_z - %g' % -v if v < 0 else 'level.bw_kia_z' if not v else '%g' % v for v in q) for q in (st, far)]
        t, n = gate.open_starts(env.Env(tools=TOOLS), self.MAP + both[0] + both[1])
        self.assertEqual((t, n), (self.MAP + both[0], 1))

    def test_zombies_walk_at_their_speed(self):
        t = gsc.map_text('zm_asylum', 4, DATA, {}, 'bw_own_asylum_coll', [1], 6)
        body = t[t.index('bw_m4_set()'):]
        self.assertIn('level.bw_zmv = 1;', body[:body.index('\n}')])
        self.assertEqual(t.count('level.bw_zmv = 1;'), 1)
        self.assertNotRegex(t, r'bw_zmv_\w = 0;')                                # Kronos' scripts take no plain 0

    def test_helper_surfaces(self):
        """black pillars on Nacht, live 12-22: BO3's invisible material was built as a black surface"""
        import bo3_map_room_to_ff as R
        self.assertEqual(R.undrawn({}, 'global_invisible'), 'helper')
        self.assertEqual(R.undrawn(None, 'caulk'), 'helper')
        self.assertEqual(R.undrawn({'techset': 'wc/shadowcaster#882572b8'}, 'any'), 'shadow')
        self.assertEqual(R.undrawn({'albedo': {'path': 'images/$identitynormalmap.png'}}, 't7_puddle'), 'helper')
        for m, n in (({'albedo': {'path': 'x/$black_color.png'}, 'techset': 'wc/lit_plus'}, 'infinite_blackness'), ({'albedo': None}, 'x'), ({}, 'wall_invisible_ink')):
            self.assertIsNone(R.undrawn(m, n))

    def test_door_models_stand_in_their_doorway(self):
        import numpy as np, bo3_own_map_things as H
        d = new('doors')
        env.write(os.path.join(d, 'm.map_ents'), '{\n"classname" "script_brushmodel"\n"model" "*7"\n"origin" "100 200 30"\n"angles" "0 90 0"\n}\n{\n"classname" "script_brushmodel"\n"model" "*8"\n}\n')
        p = H.brush_places(os.path.join(d, 'm.glb'))
        self.assertEqual(sorted(p), ['7'])
        self.assertTrue(np.allclose(p['7'] @ [10, 0, 0, 1], [100, 210, 30, 1]))

    def test_shown_name(self):
        t = gsc.insert(SCRIPT, 'zm_asylum', gsc.map_text('zm_asylum', 4, DATA, {}, None))
        self.assertIn('level.bw_sc_t = "Verruckt";', t)
        self.assertEqual(gsc.remove(t, 'zm_asylum'), SCRIPT)
        self.assertEqual(gsc.remove(t.replace('"Verruckt"', '"asylum"'), 'zm_asylum'), SCRIPT)      # put in before 12-22

    def test_start_order(self):
        import bo3_own_map as M
        e = lambda c, *p: {'classname': c, 'origin': '%d %d %d' % p}
        S, I = 'script_struct', 'info_player_start'
        at = lambda sp: [M.vec(q['origin'])[0] for q in M.start_order(sp)]
        self.assertEqual(at([e(I, 0, 0, 0), e(S, 100, 0, 0), e(S, 2100, 0, 0), e(S, 200, 0, 0), e(S, 2200, 0, 0)]), [0, 100, 200, 2100, 2200])
        self.assertEqual(at([e(I, 1, 0, 4000), e(S, 100, 0, 0), e(S, 200, 0, 0)]), [100, 200, 1])                  # a placeholder in the sky
        self.assertEqual(at([e(I, 0, 0, 0), e(S, 100, 0, 0), e(S, 100, 0, 0)]), [0, 100])                          # one spot for both teams
        self.assertEqual(at([e(I, 7, 0, 0)]), [7])

    def test_standing_needs_a_floor_file(self):
        rows, _n = gate.stands(env.Env(tools=TOOLS), self.MAP, r'F:\nothing\mod.ff', .98)
        self.assertFalse(gate.passed(rows))

    def test_starts_elsewhere_are_left_out(self):
        r = {'start': [0, 0, 91], 'start_floor': 60, 'floor_box': [0] * 6, 'starts': [[0, 0, 91], [50, 0, 91], [60, 0, 264], [5000, 0, 91]],
             'bw_script': {'starts': [[0, 0, 0], [50, 0, 0], [60, 0, 0], [5000, 0, 0]]}}
        self.assertEqual(gsc.lift_starts(r)['starts'], [[0, 0, 14], [50, 0, 14]])


class Kronos(unittest.TestCase):
    """install and undo on a made-up game folder"""
    packs = ['bw_own_test_00']

    def setUp(self):
        self.d = new('game')
        self.busy = []
        self.E = env.Env(game=self.d, work=os.path.join(self.d, 'work'), tools=TOOLS, receipts=os.path.join(self.d, 'receipts'), busy=lambda: self.busy)
        env.write(self.E.script, SCRIPT)
        env.write(self.E.gscc, 'compiled old')
        env.write(self.E.menu, MENU)
        env.write(self.E.mods_json, json.dumps({'enabled': {'blackwing_menu': True, 'bw_own_old_00': True}}, indent=4) + '\n')
        self.zone = os.path.join(self.d, 'built', 'bw_own_test_00')
        env.write(os.path.join(self.zone, 'mod.ff'), 'zone')
        env.write(os.path.join(self.zone, 'mod.json'), '{}')
        env.write(os.path.join(self.d, 'new.gscc'), 'compiled new')
        self.new = gsc.insert(SCRIPT, 'zm_test', gsc.map_text('zm_test', 4, DATA, {}, None))
        self.pack = os.path.join(self.d, 'package')
        self.ok = [{'group': 'x', 'ok': True, 'must': True, 'text': 'fine'}]
        self.make(self.pack, self.ok)
        self.before = self.state()

    def make(self, where, checks):
        I.make(self.E, 'zm_test', 'Test', where, {I.SCRIPT: self.new, I.MENU: menu.add_row(MENU, 'zm_test', 'Test', 'BO1', TOOLS)},
               {'bw_own_test_00': self.zone}, {}, {'bw_own_test_00': True, 'bw_own_old_00': False}, checks, os.path.join(self.d, 'new.gscc'), packs=self.packs)

    def state(self):
        out = {}
        for dp, _dn, fn in os.walk(self.E.kronos):
            for f in fn:
                p = os.path.join(dp, f)
                out[os.path.relpath(p, self.E.kronos)] = env.sha(p)
        return out

    def put(self, yes=True):
        return I.install(self.E, self.pack, lambda q: yes, lambda *a: None)

    def out(self, yes=True):
        return I.undo(self.E, 'zm_test', lambda q: yes, lambda *a: None)

    def test_compiled_script_without_a_name(self):
        """BO7 links nothing after such a file: say so and change nothing. Undo stays possible."""
        blind = bytes([26]) + b'GSC' + bytes([13, 10]) + bytes(10) + b'rest'
        self.assertEqual(I.script_fault(self.E), '')
        self.put()
        good = env.sha(self.E.gscc)
        with open(self.E.gscc, 'r+b') as f:
            keep = f.read()
            f.seek(0)
            f.write(blind)
            f.truncate()
        t = os.path.getmtime(self.E.script) + 2
        os.utime(self.E.gscc, (t, t))
        now = self.state()
        self.assertIn('without its name', I.script_fault(self.E))
        for go in (self.put, lambda: I.choose(self.E, 'zm_test', ['bw_own_test_00'], lambda q: True, lambda *a: None)):
            with self.assertRaises(env.Stop):
                go()
        self.assertEqual(self.state(), now)
        os.utime(self.E.gscc, (t - 9, t - 9))                                   # older than the script: Kronos compiles it again
        self.assertEqual(I.script_fault(self.E), '')
        os.utime(self.E.gscc, (t, t))
        with open(self.E.gscc, 'r+b') as f:
            f.write(blind[:8] + bytes([1]) * 8)
        self.assertEqual(I.script_fault(self.E), '')
        with open(self.E.gscc, 'wb') as f:
            f.write(keep)
        self.assertEqual(env.sha(self.E.gscc), good)
        self.out()

    def meant(self):
        """like state(), but a switch that is off counts the same as no switch"""
        out = self.state()
        for f in out:
            if f.endswith('.json') and 'mod.json' not in f:
                d = json.loads(env.read(os.path.join(self.E.kronos, f)))
                out[f] = {k: v for g in ('enabled', 'values') for k, v in d.get(g, {}).items() if v}
        return {k: v for k, v in out.items() if v != {}}

    def killed(self, after):
        """the program ends right after this many files; None = after everything, before the receipt says so"""
        put, write, n = I._put, env.jwrite, []

        def _put(a, b):
            if after is not None and len(n) == after:
                raise SystemError('killed')
            n.append(b)
            put(a, b)

        def jwrite(p, d):
            if d.get('state') not in (None, 'started'):
                raise SystemError('killed')
            write(p, d)
        back = I._back
        I._put, env.jwrite, I._back = _put, jwrite, lambda *a: []
        try:
            self.assertRaises(SystemError, self.put)
        finally:
            I._put, env.jwrite, I._back = put, write, back

    def test_out_of_a_map_that_was_there_before(self):
        """an install of a known map only repairs shared lines. When the script changed since, both files stay and only the switches go back"""
        if not self.packs:
            return
        self.new = SCRIPT.replace('// head', '// head repaired')
        pack = os.path.join(self.d, 'package_known')
        self.make(pack, self.ok)
        I.install(self.E, pack, lambda t: True, log=lambda *a: None)
        env.write(self.E.script, gsc.insert(env.read(self.E.script), 'zm_two', gsc.map_text('zm_two', 5, DATA, {}, None)))
        env.write(self.E.gscc, 'compiled by the next install')
        now = env.read(self.E.script)
        self.out()
        self.assertEqual(env.read(self.E.script), now)
        self.assertEqual(env.read(self.E.gscc), 'compiled by the next install')
        self.assertFalse(json.loads(env.read(self.E.mods_json))['enabled']['bw_own_test_00'])

    def test_install_that_was_cut_off(self):
        for after in (1, 2, None):
            self.setUp()                                                        # a new Kronos folder each time
            was = self.meant()
            self.killed(after)
            self.assertEqual(I.cut_off(self.E)['map'], 'zm_test')
            half = self.state()
            with self.assertRaises(env.Stop):                                   # no without a yes
                self.put(yes=False)
            self.assertEqual(self.state(), half)
            self.out()                                                          # taking the map out takes the half install back
            self.assertIsNone(I.cut_off(self.E))
            self.assertEqual(self.meant(), was)
            self.killed(after)
            self.assertEqual(self.put()['state'], 'installed')                  # and so does the next install
            self.out()
            self.assertEqual({k: v for k, v in self.meant().items() if k in was}, was)
            self.assertIsNone(I.last(self.E, 'zm_test'))

    def test_cut_off_and_changed_since(self):
        self.killed(None)
        with open(os.path.join(self.E.mods, I.cut_off(self.E)['files'][0]['path']), 'ab') as f:
            f.write(b'// by hand')
        now = self.state()
        self.assertRaises(env.Stop, self.put)
        self.assertEqual(self.state(), now)

    def test_a_script_of_another_mod_without_a_name(self):
        """it stops ours only when it loads before ours, and only when its mod is on"""
        blind = bytes([26]) + b'GSC' + bytes([13, 10]) + bytes(10)
        for mod, stops in (('aaa_mod', True), ('zzz_mod', False)):
            p = os.path.join(self.E.mods, mod, 'scripts', 'x.gscc')
            os.makedirs(os.path.dirname(p))
            with open(p, 'wb') as f:
                f.write(blind)
            self.assertEqual('aaa_mod' in I.script_fault(self.E), stops, mod)
            on = env.read(self.E.mods_json)
            env.write(self.E.mods_json, menu.switch(on, {mod: False}))
            self.assertEqual(I.script_fault(self.E), '')
            env.write(self.E.mods_json, on)
            os.remove(p)

    def other(self, on=True):
        """another map comes into Kronos"""
        env.write(os.path.join(self.E.mods, 'bw_own_later_00', 'mod.ff'), 'zone')
        env.write(os.path.join(self.E.mods, 'bw_own_later_00', 'mod.json'), '{}')
        env.write(self.E.mods_json, menu.switch(env.read(self.E.mods_json), {'bw_own_later_00': on}))

    def on(self):
        return {k for k, v in json.loads(env.read(self.E.mods_json))['enabled'].items() if v}

    def test_a_map_that_came_after_the_package_goes_off(self):
        if not self.packs:
            self.skipTest('a map of BO7 props has no zone packs')
        self.other()
        self.put()
        self.assertEqual(self.on() & {'bw_own_later_00', 'bw_own_old_00', 'bw_own_test_00'}, {'bw_own_test_00'})

    def test_undo_brings_no_second_map(self):
        if not self.packs:
            self.skipTest('a map of BO7 props has no zone packs')
        env.write(os.path.join(self.E.mods, 'bw_own_old_00', 'mod.ff'), 'zone')
        self.put()
        self.other()
        env.write(self.E.mods_json, menu.switch(env.read(self.E.mods_json), {'bw_own_test_00': False}))
        self.out()
        self.assertEqual(self.on() & {'bw_own_later_00', 'bw_own_old_00', 'bw_own_test_00'}, {'bw_own_later_00'})

    def test_a_package_is_counted_again_before_it_goes_in(self):
        """staged first, then somebody switches on other packs or a big script: the old checks do not count any more"""
        if not self.packs:
            self.skipTest('a look-alike package has no packs')
        on = os.path.join(self.E.mods, 'bw_guns_big')
        env.write(os.path.join(on, 'mod.ff'), 'zone')
        env.write(os.path.join(on, 'mod.json'), json.dumps({'zone_maps': [env.HOST]}))
        env.write(os.path.join(on, 'bw_models.json'), json.dumps({'models': [{'name': 'x', 'verts': 9000000}]}))
        now = self.state()
        with self.assertRaisesRegex(env.Stop, 'model points'):
            self.put()
        self.assertEqual(self.state(), now)
        env.write(os.path.join(on, 'bw_models.json'), json.dumps({'models': [{'name': 'x', 'verts': 9}]}))
        import gsc_pool_check as Q
        real, Q.simulate = Q.simulate, lambda rows, sizes: real(rows, sizes, 5)
        try:
            with self.assertRaisesRegex(env.Stop, 'no room'):
                self.put()
        finally:
            Q.simulate = real
        h = {'files': [{'path': 'bw_guns_off/scripts/compiled/x.gscc', 'bytes': 9 << 20}, ], 'packs': []}
        with self.assertRaisesRegex(env.Stop, 'no room'):
            I.limits(self.E, self.pack, h, {})
        I.limits(self.E, self.pack, h, {'bw_guns_off': False})          # a script of a mod that is off takes no room
        p = os.path.join(self.d, 'package_source_only')                 # a look-alike map brings its scripts as source: their size is written down
        k = I.make(self.E, 'zm_look', 'Look', p, {'bw_look/scripts/walls.gsc': 'x'}, {}, {}, {}, self.ok, sizes={('bw_look', 'walls.gsc'): 9 << 20})
        with self.assertRaisesRegex(env.Stop, 'no room'):
            I.limits(self.E, p, I.verify(p), {})
        self.assertEqual(k['script_bytes'], {'bw_look/scripts/walls.gsc': 9 << 20})
        self.assertEqual(self.put()['state'], 'installed')

    def test_a_package_without_packs_is_counted_again(self):
        """a package that brings no packs of its own: what is on in Kronos still has to fit, its switches can turn big packs on"""
        on = os.path.join(self.E.mods, 'bw_guns_big')
        env.write(os.path.join(on, 'mod.ff'), 'zone')
        env.write(os.path.join(on, 'mod.json'), json.dumps({'zone_maps': [env.HOST]}))
        env.write(os.path.join(on, 'bw_models.json'), json.dumps({'models': [{'name': 'x', 'verts': 9000000}]}))
        h = {'files': [], 'packs': []}
        with self.assertRaisesRegex(env.Stop, 'model points'):
            I.limits(self.E, self.pack, h, {'bw_guns_big': True})
        I.limits(self.E, self.pack, h, {'bw_guns_big': False})          # switched off it takes no room

    def test_a_package_without_scripts_is_counted_again(self):
        """and the script memory of what is on counts too, even when the package brings no compiled file of its own"""
        import gsc_pool_check as Q
        real, Q.simulate = Q.simulate, lambda rows, sizes: real(rows, sizes, 5)
        try:
            with self.assertRaisesRegex(env.Stop, 'no room'):
                I.limits(self.E, self.pack, {'files': [], 'packs': []}, {})
        finally:
            Q.simulate = real

    def test_a_compiled_file_alone_does_not_make_an_edited_script_look_current(self):
        """script and compiled file written together: the compiled one counts as current. A package with only the compiled
        file must not do that to a script a hand changed after its compile: Kronos has to compile it again. The copied
        compiled file keeps the time of the file it was made from, so when that file was made after the hand change,
        its time alone would make the change look compiled already — the install has to put it behind the script"""
        self.put()
        self.assertGreater(os.path.getmtime(self.E.gscc), os.path.getmtime(self.E.script))
        env.write(self.E.script, self.new + '\n// a hand change after the compile\n')   # an ordinary change, at its own time
        made = os.path.join(self.d, 'newer.gscc')
        env.write(made, 'compiled newer')
        t = os.path.getmtime(self.E.script) + 3600
        os.utime(made, (t, t))                                   # the compiled file of the package was made after the change
        p2 = os.path.join(self.d, 'package_gscc_only')
        I.make(self.E, 'zm_test', 'Test', p2, {}, {}, {}, {}, self.ok, made)
        I.install(self.E, p2, lambda q: True, lambda *a: None)
        self.assertEqual(env.read(self.E.gscc), 'compiled newer')
        self.assertLess(os.path.getmtime(self.E.gscc), os.path.getmtime(self.E.script))

    def test_switches_changed_while_asked(self):
        if not self.packs:
            self.skipTest('a look-alike package has no switches')
        def yes(_q):
            self.other()
            return True
        self.assertRaises(env.Stop, I.install, self.E, self.pack, yes, lambda *a: None)
        self.assertEqual(env.read(self.E.script), SCRIPT)

    def test_in_and_out(self):
        r = self.put()
        self.assertEqual(r['state'], 'installed')
        self.assertEqual(env.read(self.E.script), self.new)
        self.assertGreater(os.path.getmtime(self.E.gscc), os.path.getmtime(self.E.script))
        self.assertEqual(json.loads(env.read(self.E.mods_json))['enabled'], {'blackwing_menu': True, 'bw_own_old_00': False, 'bw_own_test_00': True})
        self.assertIsNone(self.put())                                           # a second time: nothing to do
        self.out()
        now = self.state()
        for k, v in self.before.items():
            if k != 'mods.json':
                self.assertEqual(now[k], v, k)
        self.assertEqual(json.loads(env.read(self.E.mods_json))['enabled'], {'blackwing_menu': True, 'bw_own_old_00': True, 'bw_own_test_00': False})
        self.assertTrue(os.path.isfile(os.path.join(self.E.mods, 'bw_own_test_00', 'mod.ff')))    # never deleted, only off
        self.assertRaises(env.Stop, self.out)

    def test_a_package_without_a_script_hides_no_change_of_it(self):
        """somebody wrote into the script and Kronos has not compiled it yet: it must still see that afterwards"""
        p = os.path.join(self.d, 'package_menu_only')
        I.make(self.E, 'zm_test', 'Test', p, {I.MENU: menu.add_row(MENU, 'zm_test', 'Test', 'BO1', TOOLS)}, {}, {}, {}, self.ok, None, packs=[])
        t = os.path.getmtime(self.E.gscc)
        os.utime(self.E.script, (t + 9, t + 9))
        self.assertEqual(I.install(self.E, p, lambda q: True, lambda *a: None)['state'], 'installed')
        self.assertLess(os.path.getmtime(self.E.gscc), os.path.getmtime(self.E.script))

    def test_only_with_a_yes(self):
        for answer in (False, None, 'yes'):
            self.assertRaises(env.Stop, self.put, answer)
            self.assertEqual(self.state(), self.before)
        self.put()
        a = self.state()
        self.assertRaises(env.Stop, self.out, False)
        self.assertEqual(self.state(), a)

    def test_not_while_the_game_runs(self):
        self.busy = ['Black Ops 7']
        self.assertRaises(env.Stop, self.put)
        self.assertEqual(self.state(), self.before)

    def test_somebody_else_changed_the_script(self):
        env.write(self.E.script, SCRIPT + '// new work\n')
        b = self.state()
        self.assertRaises(env.Stop, self.put)
        self.assertEqual(self.state(), b)

    def test_undo_keeps_later_work(self):
        self.put()
        env.write(self.E.script, env.read(self.E.script).replace('// head', '// head 2'))
        self.out()
        self.assertEqual(env.read(self.E.script), SCRIPT.replace('// head', '// head 2'))
        self.assertFalse(os.path.isfile(self.E.gscc))                           # compiled file of a script that is gone: moved away, Kronos makes it new

    def test_damaged_or_failed_package(self):
        env.write(os.path.join(self.pack, 'mods', *I.MENU.split('/')), 'broken')
        self.assertRaises(env.Stop, self.put)
        p2 = os.path.join(self.d, 'package2')
        self.make(p2, [{'group': 'x', 'ok': False, 'must': True, 'text': 'no'}])
        self.assertRaises(env.Stop, I.install, self.E, p2, lambda q: True)
        p3 = os.path.join(self.d, 'package3')
        self.make(p3, [])
        self.assertRaises(env.Stop, I.install, self.E, p3, lambda q: True)
        self.assertEqual(self.state(), self.before)

    def test_goes_back_when_it_fails_half_way(self):
        put, n = I._put, []

        def broken(src, dst):
            n.append(dst)
            put(src, dst)
            if len(n) == 3:
                raise OSError('disk full')
        I._put = broken
        try:
            self.assertRaises(env.Stop, self.put)
        finally:
            I._put = put
        now = self.state()
        self.assertEqual({k: now.get(k) for k in self.before}, self.before)
        self.assertEqual(I.receipts(self.E)[0]['state'], 'went back')

    def test_path_outside(self):
        for rel in ('../mods.json', 'C:/Windows/x', 'F:/x', '/x', 'a//b', 'a\\..\\..\\b', 'a/./b', ''):
            self.assertRaises(env.Stop, I._at, self.E.mods, rel)
        self.assertTrue(I._at(self.E.mods, 'a/b.txt').startswith(self.E.mods))

    def test_the_second_name_of_a_zone_file_stays_the_same_file(self):
        z = os.path.join(self.E.mods, 'bw_own_test_00', 'mod.ff')
        env.write(z, 'old zone, longer than the new one')
        k = os.path.join(self.d, 'cod25', 'kmod_bw_own_test_00.ff')
        os.link(z, k)
        p = os.path.join(self.d, 'package4')
        self.make(p, self.ok)
        I.install(self.E, p, lambda q: True, lambda *a: None)
        self.assertEqual(env.read(k), 'zone')
        self.assertEqual(env.read(os.path.join(self.zone, 'mod.ff')), 'zone')
        self.out()
        self.assertEqual(env.read(k), 'old zone, longer than the new one')
        self.assertEqual(env.read(os.path.join(self.zone, 'mod.ff')), 'zone')   # the built file is never changed


class LookAlike(Kronos):
    """a map made of BO7 props: one script mod and two switch files, over the same install and undo"""
    packs = []
    SHARED = {'dvars': {}, 'values': {'imp_old_run': 1, 'imp_test_run': 0, 'spots': ' 1 2;'}, 'version': 1}

    def setUp(self):
        super().setUp()
        self.shared = os.path.join(self.E.kronos, 'geo_imp_cfg', 'settings.json')
        env.write(self.shared, json.dumps(self.SHARED, indent=4))
        env.write(os.path.join(self.E.kronos, 'geo_imp_old_cfg', 'settings.json'), json.dumps({'dvars': {}, 'values': {'run': 1}, 'version': 1}, indent=4))
        self.lookfile = os.path.join(self.E.kronos, 'geo_look_cfg', 'settings.json')
        env.write(self.lookfile, json.dumps({'dvars': {}, 'values': {'run': 0, 'old_run': 1, 'room_run': 1}, 'version': 1}, indent=4))
        env.write(os.path.join(self.E.mods, 'blackwing_lookalike_room', 'scripts', 'a.gsc'), 'if (getdvar(@"bw_startroom_key", "") == "x")')
        env.write(os.path.join(self.E.mods, 'blackwing_lookalike_old', 'scripts', 'a.gsc'), 'x()')
        env.write(os.path.join(self.E.mods, 'blackwing_import_old', 'scripts', 'a.gsc'), 'x()')
        self.pack = os.path.join(self.d, 'package_look')
        I.make(self.E, 'zm_test', 'Test', self.pack, {'blackwing_import_test/scripts/a.gsc': 'x()', 'blackwing_import_test/mod.json': '{}'}, {}, {},
               {'blackwing_import_test': True}, self.ok, host='zm_sat_mantis', stores=L.stores(self.E, 'imp_test', 'test'))
        self.before = self.state()

    def values(self, rel='geo_imp_cfg/settings.json'):
        return json.loads(env.read(os.path.join(self.E.kronos, *rel.split('/'))))['values']

    def test_in_and_out(self):
        self.put()
        self.assertEqual(self.values(), {'imp_old_run': 0, 'imp_test_run': 1, 'imp_test_selftest': 0, 'spots': ' 1 2;'})
        self.assertEqual(self.values('geo_imp_test_cfg/settings.json'), {'run': 1, 'selftest': 0})
        self.assertEqual(self.values('geo_imp_old_cfg/settings.json'), {'run': 0})
        self.assertEqual(self.values(L.LOOK), {'run': 1, 'old_run': 0, 'room_run': 1, 'test_run': 1})      # a Starting Room minds itself
        self.assertEqual(L.others(self.E, ('blackwing_import_test', 'blackwing_lookalike_test')), ['blackwing_import_old', 'blackwing_lookalike_old'])
        self.assertTrue(json.loads(env.read(self.E.mods_json))['enabled']['blackwing_import_test'])
        self.assertIsNone(self.put())
        self.out()
        self.assertEqual(self.values(), {'imp_old_run': 1, 'imp_test_run': 0, 'imp_test_selftest': 0, 'spots': ' 1 2;'})
        self.assertEqual(self.values('geo_imp_test_cfg/settings.json')['run'], 0)
        self.assertEqual(self.values('geo_imp_old_cfg/settings.json'), {'run': 1})
        self.assertEqual(self.values(L.LOOK), {'run': 0, 'old_run': 1, 'room_run': 1, 'test_run': 0})
        self.assertFalse(json.loads(env.read(self.E.mods_json))['enabled']['blackwing_import_test'])

    def test_undo_keeps_later_work(self):
        self.put()
        d = json.loads(env.read(self.shared))
        d['values'].update(imp_old_run=2, spots=' 9 9;')
        env.write(self.shared, json.dumps(d))
        self.out()
        self.assertEqual((self.values()['imp_old_run'], self.values()['spots'], self.values()['imp_test_run']), (2, ' 9 9;', 0))

    def test_goes_back_when_it_fails_half_way(self):
        w, n = I._set_values, []

        def broken(E, rel, values):
            n.append(rel)
            if len(n) == 2:
                raise OSError('disk full')
            w(E, rel, values)
        I._set_values = broken
        try:
            self.assertRaises(env.Stop, self.put)
        finally:
            I._set_values = w
        self.assertEqual(self.values(), self.SHARED['values'])
        self.assertEqual(self.state()['mods.json'], self.before['mods.json'])

    def test_only_our_switch_files(self):
        for rel in ('geo_imp_cfg/../../x.json', 'mods.json', 'geo_other_cfg/settings.json', 'geo_imp_A_cfg/settings.json'):
            self.assertRaises(env.Stop, I._values, self.E, rel)
        env.write(self.shared, '{broken')
        self.assertRaises(env.Stop, self.put)
        self.assertNotIn('blackwing_import_test', json.loads(env.read(self.E.mods_json))['enabled'])

    def test_damaged_or_failed_package(self):
        env.write(os.path.join(self.pack, 'mods', 'blackwing_import_test', 'mod.json'), 'broken')
        self.assertRaises(env.Stop, self.put)
        self.assertEqual(self.state(), self.before)

    def test_memory(self):
        env.write(os.path.join(self.E.mods, 'blackwing_menu', 'scripts', 'm.gscc'), 'x' * 1000)
        n = gate.memory(self.E, {}, {})[1]
        rows, m = gate.memory(self.E, {'blackwing_import_old': False}, {('blackwing_import_test', 'a.gsc'): 5000})
        self.assertTrue(gate.passed(rows))
        self.assertEqual(m['scripts'], n['scripts'])                            # one out, one in
        self.assertGreater(m['bytes'], n['bytes'])
        self.assertFalse(gate.passed(gate.memory(self.E, {}, {('blackwing_import_test', 'a.gsc'): 4 * 2 ** 20})[0]))
        self.assertFalse(gate.passed(gate.memory(self.E, {}, {('m%d' % i, 'a.gsc'): 8 for i in range(64)})[0]))

    def test_a_guess_never_says_no(self):
        """12-25: "about 15 KB too big" for The Giant, and 44 KB were free: a script without a compiled copy was only guessed"""
        import gsc_pool_check as Q
        env.write(os.path.join(self.E.mods, 'blackwing_menu', 'scripts', 'guess.gsc'), 'x' * 3000000)
        size, asked, old = Q.compiled_size, [], gate.measure
        gate.measure = lambda E, paths: asked.extend(paths)
        Q.compiled_size = lambda p, c=False: (1000, 'db') if asked and p in asked else size(p, c)
        ours = {('blackwing_import_test', 'a.gsc'): 2 * 2 ** 20}
        try:
            self.assertTrue(gate.passed(gate.memory(self.E, {}, ours)[0]))
            self.assertIn('guess.gsc', [os.path.basename(p) for p in asked])
            del asked[:]
            self.assertFalse(gate.passed(gate.memory(self.E, {}, {('blackwing_import_test', 'a.gsc'): 5 * 2 ** 20})[0]))      # hopeless: nothing is compiled for it
            self.assertEqual(asked, [])
        finally:
            gate.measure, Q.compiled_size = old, size

    def test_a_big_map_rests_the_real_maps(self):
        """Tantive 12-22: 712,769 bytes of script, 317,576 free. The real maps come back with undo."""
        own = I.OWN_MOD
        env.write(self.E.gscc, 'x' * (1 << 20))
        j = json.loads(env.read(self.E.mods_json))
        j['enabled'][own] = True
        env.write(self.E.mods_json, json.dumps(j, indent=4))
        on = menu.switches(env.read(self.E.mods_json))['enabled']
        base = {'blackwing_import_test': True}
        small, big, huge = ({('blackwing_import_test', 'a.gsc'): n} for n in (5000, 4194304 - (1 << 19), 4 * 2 ** 20))
        from unittest import mock
        import gsc_pool_check as Q
        with mock.patch.object(Q, 'compiled_size', lambda p, *a, **k: (1 << 20 if own in p else 100, 'gscc')):
            self.assertEqual(L.fit(self.E, base, small, on, 'zm_sat_mantis')[2], base)
            rows, _m, sw = L.fit(self.E, base, big, on, 'zm_sat_mantis')
            self.assertTrue(gate.passed(rows))
            self.assertEqual(sw, {'blackwing_import_test': True, own: False})
            for sizes, host in ((huge, 'zm_sat_mantis'), (big, env.HOST)):       # hopeless, or the real maps' own host
                rows, _m, sw = L.fit(self.E, base, sizes, on, host)
                self.assertFalse(gate.passed(rows))
                self.assertEqual(sw, base)
        pack, asked = os.path.join(self.d, 'package_big'), []
        I.make(self.E, 'zm_big', 'Big', pack, {'blackwing_import_test/scripts/a.gsc': 'x()'}, {}, {}, {'blackwing_import_test': True, own: False}, self.ok, host='zm_sat_mantis')
        I.install(self.E, pack, lambda q: asked.append(q) or True, lambda *a: None)
        self.assertIn('off: ' + own, asked[0])
        self.assertIs(json.loads(env.read(self.E.mods_json))['enabled'][own], False)
        with mock.patch.object(gate, 'memory', lambda *a: ([{'group': 'room', 'ok': False, 'must': True, 'text': 'full'}], {})):
            self.assertRaises(env.Stop, I.choose, self.E, 'zm_old', ['bw_own_old_00'], lambda q: True, lambda *a: None)
        self.assertIs(json.loads(env.read(self.E.mods_json))['enabled'][own], False)
        I.undo(self.E, 'zm_big', lambda q: True, lambda *a: None)
        self.assertIs(json.loads(env.read(self.E.mods_json))['enabled'][own], True)

    test_somebody_else_changed_the_script = test_the_second_name_of_a_zone_file_stays_the_same_file = None

    def test_walls(self):
        data = 'a = "78x78x198|1 2 3";  // 10x10x10\nm clonebrushmodeltoscriptmodel(b);\n'
        self.assertTrue(L.walls(data)[0])
        bad = data + 'if (level.k_thin < 4 || level.k_thin > 24 || level.k_long < 24 || level.k_long > 200 || level.k_ht > 200) {}\nif (level.k_valid == 0) return;'
        ok, words = L.walls(bad)
        self.assertFalse(ok)
        self.assertIn('78x78x198', words)
        self.assertTrue(L.walls(bad.replace('78x78x198', '40x78x198'))[0])
        self.assertFalse(L.walls('x()')[0])

    def test_checks_and_dead_rooms(self):
        lines = [('bad', "Rooms you can't reach (doors open): r9"), ('bad', 'Doorways: BLOCKED d1 by w2'), ('info', 'x'), ('ok', 'Spawns: 4 zombie'),
                 ('bad', "Host navmesh under the rooms (surveyed part only): 2 rooms mostly on navmesh; mostly NO navmesh (zombies can't walk there): r1, r2; not surveyed: r3")]
        rows = L.rules(lines)
        self.assertEqual([(r['ok'], r['must']) for r in rows], [(False, True), (False, True), (True, False), (False, False)])
        self.assertEqual(L.dead_rooms({'zombie_spawns': [{'room': 'r2'}, {'room': 'r5'}]}, lines), (['r2'], ['r1', 'r2']))


def box(middle, size, yaw=0):
    import math
    import numpy as np
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    m, h = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.]]), np.array(size, float) / 2
    return np.array(middle, float), m, h, np.abs(m) @ h


class Floor(unittest.TestCase):
    """a player falls through where nothing is under any part of him"""
    CELLS = [(16 + 32 * x, 16 + 32 * y, 0) for x in range(8) for y in range(8)]

    def bad(self, boxes, cells=None):
        sys.path[:0] = [os.path.join(TOOLS, 're')]
        from map_port import floor
        return floor.falls(cells or self.CELLS, boxes)

    def test_whole(self):
        self.assertFalse(self.bad([box((128, 128, -8), (256, 256, 16))]))
        self.assertFalse(self.bad([box((128, 128, -8), (380, 380, 16), 30)]))

    def test_gap(self):
        two = lambda g: [box((64 - g / 2, 128, -8), (128, 256, 16)), box((192 + g / 2, 128, -8), (128, 256, 16))]
        self.assertFalse(self.bad(two(16)))                                     # he does not fit
        n = self.bad(two(48))
        self.assertTrue(n)
        self.assertTrue(all(100 < x < 156 for v in n.values() for x, _y in v))

    def test_nothing_and_lower_floor(self):
        self.assertEqual(len(self.bad([])), 64)
        self.assertFalse(self.bad([box((128, 128, -308), (256, 256, 16))]))     # a drop inside the map is no hole
        self.assertTrue(self.bad([box((128, 128, 300), (256, 256, 16))]))       # a ceiling is no floor
        self.assertTrue(self.bad([box((64, 128, -8), (128, 256, 16))]))

    def test_two_levels(self):
        up = [(x, y, 400) for x, y, _z in self.CELLS]
        self.assertTrue(set(self.bad([box((128, 128, 392), (256, 100, 16))], up)))
        self.assertFalse(self.bad([box((128, 128, -8), (256, 256, 16)), box((128, 128, 392), (256, 256, 16))], self.CELLS + up))


class Brushes(unittest.TestCase):
    """the exporter leaves every door slab at 0 0 0; its place and turn are in the entity"""

    def test_place(self):
        import numpy as np
        import bo3_own_map as M
        import bo3_own_map_things as T
        ents = [{'model': '*1', 'origin': '10 20 30', 'angles': '15 40 -25'}, {'model': '*2', 'origin': '500 0 0'}, {'model': '*3', 'origin': '1 1 1'}, {'model': '*4'}]
        nodes = [{'name': 'brushmodel_%d' % i, 'mesh': 0} for i in (1, 2, 3, 4)] + [{'name': 'world_0', 'mesh': 0}]
        mp = type('Map', (), {'j': {'nodes': nodes}})()
        old, M.W.entities = M.W.entities, lambda p: ents
        try:
            M.place_brushes(mp, 'x.glb', {'doors': [{'brushes': ['*3']}]}, lambda nd: np.eye(4))
        finally:
            M.W.entities = old
        a = np.array(nodes[0]['matrix']).reshape(4, 4).T
        self.assertTrue(np.allclose(a[:3, 3], (10, 20, 30)) and np.allclose(a[:3, :3], T.turn((15, 40, -25))))
        self.assertEqual(nodes[1]['matrix'][12:15], [500, 0, 0])
        self.assertNotIn('mesh', nodes[2])                                      # a door one buys has a model of its own
        self.assertTrue('mesh' in nodes[3] and 'matrix' not in nodes[3] and 'matrix' not in nodes[4])


class Rooms(unittest.TestCase):
    """rooms that stand where an older cut of the map had them (Shangri-La 12-22)"""

    def make(self, at, names=('bw_own_t_01_a',), rows=('bw_own_t_01_a',)):
        w = new('rooms')
        env.jwrite(convert.own(w, 'zm_t', 'recipe.json'), {'floor_box': [0, 0, 0, 200, 200, 10], 'start_floor': 5,
                                                          'pieces': [{'folder': 'bw_own_t_01', 'box': [100, 100, 0, 300, 200, 50]}]})
        o = os.path.join(w, 'out', 'bw_own_t_01')
        env.jwrite(os.path.join(o, 'place.json'), [[n, at, 900] for n in rows])
        env.jwrite(os.path.join(o, 'bw_models.json'), {'models': [{'name': n, 'radius': 900} for n in names]})
        return w

    def test_right(self):
        self.assertEqual(convert.places('zm_t', self.make([100, 50, 0])), [])

    def test_broken_rooms(self):
        def build(points, tris, radius, more={}, pieces=()):
            w = self.make([100, 50, 0])
            env.jwrite(convert.own(w, 'zm_t', 'recipe.json'), {'box': [0, 0, 0, 4000, 4000, 100], 'floor_box': [0, 0, 0, 200, 200, 10], 'start_floor': 5, 'pieces': [
                {'folder': 'bw_own_t_01', 'box': [3000, 0, 0, 4000, 1000, 100], 'tris': 1000, 'in_map': 5000, **more}, *pieces]})
            env.jwrite(convert.own(w, 'zm_t', 'solid.json'), {'points': points})
            env.jwrite(os.path.join(w, 'out', 'bw_own_t_01', 'bw_models.json'), {'models': [{'name': 'bw_own_t_01_a', 'radius': radius, 'tris': tris}]})
            return convert.room_faults('zm_t', w)
        good = [[3500, 500, 50]] * 60
        self.assertEqual(build(good, 900, 700), [])
        self.assertIn('in no room', build(good + [[100, 100, 50]] * 2, 900, 700)[0])
        self.assertIn('triangles', build(good, 300, 700)[0])
        strip = {'ring': 1, 'in_map': 1400, 'tris': 1400}                       # a strip round the map without its palms, which are a piece of their own
        plants = [{'folder': 'bw_own_t_09', 'box': [0, 0, 0, 1, 1, 1], 'plants': True}]
        self.assertEqual(build(good, 280, 700, strip, plants), [])
        self.assertIn('triangles', build(good, 280, 700, strip)[0])             # no plants of their own: really missing
        self.assertIn('triangles', build(good, 280, 700, {}, plants)[0])        # a room
        self.assertIn('heap', build(good, 280, 3536, strip, plants)[0])
        self.assertIn('heap', build(good, 900, 3536)[0])                        # as far as the piece is from the zero point: shrunk
        self.assertEqual(convert.room_faults('zm_t', new('nothing')), [])

    def filtered_piece(self, built=300, ring=1, radius=700, merged=False):
        import numpy as np
        w = self.make([100, 50, 0])
        fo = 'bw_own_t_01'
        zone = 'bw_own_t_out' if merged else fo
        piece = {'folder': fo, 'box': [3000, 0, 0, 4000, 1000, 100], 'tris': 1000, 'in_map': 1200, 'ring': ring}
        env.jwrite(convert.own(w, 'zm_t', 'recipe.json'), {'box': [0, 0, 0, 4000, 4000, 100],
                   'pieces': [piece], 'merged': {fo: zone} if merged else {}})
        models = [{'name': fo + '_01', 'radius': radius, 'tris': built - 50}, {'name': fo + '_02', 'radius': radius, 'tris': 50}]
        if merged:
            models.append({'name': 'bw_own_t_02_01', 'radius': 1000, 'tris': 999})
        env.jwrite(os.path.join(w, 'out', zone, 'bw_models.json'), {'models': models})
        path = os.path.join(w, 'out', '_light', fo + '.npz')
        os.makedirs(os.path.dirname(path))
        at = np.linspace([3000, 0, 50], [4000, 1000, 50], 300, dtype='f4')
        return w, path, at, np.ones((300, 6), dtype='f4')

    def test_ring_kept_all_eligible_faces(self):
        import numpy as np
        for merged in (False, True):
            w, path, at, e = self.filtered_piece(merged=merged)
            self.assertIn('triangles', convert.room_faults('zm_t', w)[0])  # no independent record
            np.savez_compressed(path, at=at, e=e)
            self.assertEqual(convert.room_faults('zm_t', w), [])

    def test_ring_lost_faces(self):
        import numpy as np
        w, path, at, e = self.filtered_piece(built=299)
        np.savez(path, at=at, e=e)
        self.assertIn('triangles', convert.room_faults('zm_t', w)[0])

    def test_light_does_not_excuse_wrong_or_shrunk_rooms(self):
        import numpy as np
        w, path, at, e = self.filtered_piece(radius=3536)
        for positions, light in ((at - 5000, e), (at * .0254, e), (at[:, :2], e), (at, e[:-1]), (at, e * np.nan)):
            np.savez(path, at=positions, e=light)
            self.assertIn('triangles', convert.room_faults('zm_t', w)[0])
        np.savez(path, at=at * .0254, e=e)
        self.assertIn('heap', ' '.join(convert.room_faults('zm_t', w)))
        with open(path, 'wb') as f:
            f.write(b'PK\x03\x04broken')
        self.assertIn('triangles', convert.room_faults('zm_t', w)[0])
        w, path, at, e = self.filtered_piece(ring=0)
        np.savez(path, at=at, e=e)
        self.assertIn('triangles', convert.room_faults('zm_t', w)[0])

    def test_set_aside_deletes_nothing(self):
        w = new('aside')
        work = os.path.join(w, 'zm_t')
        env.write(os.path.join(work, 'a'), 'old')
        E = env.Env(work=w, tools=TOOLS, busy=list)
        self.assertEqual(convert.set_aside(E, 'zm_t', work, ['x'], lambda *a: None), work)
        self.assertFalse(os.path.exists(work))
        old = [d for d in os.listdir(w) if d.startswith('zm_t.broken_')]
        self.assertEqual(env.read(os.path.join(w, old[0], 'a')), 'old')

    def test_builder_with_the_fault(self):
        E = env.Env(work=new('work'), tools=new('tools'), busy=list, approval=lambda n: (True, ''))
        p = os.path.join(E.tools, 'bo3_map_room_to_ff.py')
        env.write(p, 'me, M = x, GT.world_matrix(mp.j, ni, parents)')
        self.assertTrue(convert.builder_fault(E))
        with self.assertRaises(env.Stop) as c:
            convert.rooms(E, 'zm_t', os.path.join(E.work, 'zm_t'), print, ['look'])
        self.assertIn('39 times', str(c.exception))
        env.write(p, 'me, M = x, cod_matrix(mp.j, ni, parents)')
        self.assertFalse(convert.builder_fault(E))

    def test_repair(self):
        w = self.make([10, 50, 0], ('bw_own_t_01_a', 'bw_own_t_01_b'))
        self.assertEqual(convert.places('zm_t', w), [('bw_own_t_01', 'wrong')])
        self.assertTrue(any(not r['ok'] for r in gate.places('zm_t', w)))
        self.assertEqual(convert.places('zm_t', w, repair=True), [('bw_own_t_01', 'repaired')])
        self.assertEqual(convert.places('zm_t', w), [])
        rows = env.jread(os.path.join(w, 'out', 'bw_own_t_01', 'place.json'))
        self.assertEqual(rows, [['bw_own_t_01_a', [100.0, 50.0, 0.0], 900], ['bw_own_t_01_b', [100.0, 50.0, 0.0], 900]])


class Parked(unittest.TestCase):
    """the older on/off switches of the Map Maker family: same settings as before, but nothing is ever lost"""
    def setUp(self):
        import map_import
        import map_maker_core
        from map_port import parked
        self.PK, self.MI, self.root = parked, map_import, tempfile.mkdtemp(dir=TMP)
        self.old = parked.SAVED, parked.closed, map_maker_core.KRONOS, map_import.STAGING
        parked.SAVED, parked.closed = os.path.join(self.root, 'saved'), lambda: None
        map_maker_core.KRONOS, map_import.STAGING = os.path.join(self.root, 'kronos'), os.path.join(self.root, 'staging')
        self.P = {'map': 'imp_x', 'bo7map': 'zm_sat_firefly'}
        self.stage, self.live = map_import.mod_dir(self.P), map_import.live_dir(self.P)
        self.put(self.stage, 'new')
        self.shared = os.path.join(self.root, 'kronos', 'geo_imp_cfg', 'settings.json')
        os.makedirs(os.path.dirname(self.shared))
        json.dump({'dvars': {}, 'values': {'other_run': 1}, 'version': 1}, open(self.shared, 'w'))

    def tearDown(self):
        import map_maker_core
        self.PK.SAVED, self.PK.closed, map_maker_core.KRONOS, self.MI.STAGING = self.old

    def put(self, d, text):
        os.makedirs(os.path.join(d, 'scripts'), exist_ok=True)
        open(os.path.join(d, 'scripts', 'a.gsc'), 'w').write(text)

    def text(self, d):
        return open(os.path.join(d, 'scripts', 'a.gsc')).read()

    def test_on_and_off_lose_nothing(self):
        self.put(self.live, 'what a person changed by hand')
        self.assertEqual(self.MI.switch(self.P, 'on', True), 0)
        self.assertEqual(self.text(self.live), 'new')
        saved = os.listdir(self.PK.SAVED)
        self.assertEqual([self.text(os.path.join(self.PK.SAVED, s)) for s in saved], ['what a person changed by hand'])
        v = json.load(open(self.shared))['values']
        self.assertEqual(v, {'other_run': 1, 'imp_x_run': 1, 'imp_x_selftest': 1})
        self.assertEqual(self.MI.switch(self.P, 'off'), 0)
        self.assertFalse(os.path.exists(self.live))
        self.assertEqual(len(os.listdir(self.PK.SAVED)), 2)
        self.assertEqual(json.load(open(self.shared))['values'], {'other_run': 1, 'imp_x_run': 0, 'imp_x_selftest': 0})

    def test_a_damaged_settings_file_stops(self):
        self.put(self.live, 'old')
        open(self.shared, 'w').write('{"values": {"other_run": 1')
        self.assertEqual(self.MI.switch(self.P, 'on'), 1)
        self.assertEqual((self.text(self.live), open(self.shared).read()), ('old', '{"values": {"other_run": 1'))

    def test_not_while_the_game_runs(self):
        def no():
            raise env.Stop('BO7 is running')
        self.PK.closed = no
        self.put(self.live, 'old')
        self.assertEqual(self.MI.switch(self.P, 'off'), 1)
        self.assertEqual(self.text(self.live), 'old')


class Exe(unittest.TestCase):
    """in an EXE this code sits in a temporary folder that is deleted afterwards; the work belongs in the real tools folder"""
    def setUp(self):
        self.d = new('exe')
        self.mei, self.bench = os.path.join(self.d, '_MEI1'), os.path.join(self.d, 'bench')
        self.out = os.path.join(self.d, 'started.json')
        os.makedirs(self.mei)
        self.window('import json, os, sys, numpy, lupa\njson.dump([sys.argv, sys.executable, bool(getattr(sys, "frozen", 0)), [k for k in os.environ if k.startswith("_PYI")]], open(%r, "w"))\n' % self.out)
        env.write(os.path.join(self.bench, 'tools', 'map_port', 'pipeline.py'), '')

    def window(self, text):
        env.write(os.path.join(self.bench, 'tools', 'bw_one_click.pyw'), text)

    def packed(self, code, bench=None):
        """runs code the way an EXE does: sys.frozen, a temporary unpack folder that holds map_port, the EXE as sys.executable"""
        import shutil
        import subprocess
        if not os.path.isdir(os.path.join(self.mei, 'map_port')):
            shutil.copytree(os.path.dirname(env.__file__), os.path.join(self.mei, 'map_port'), ignore=shutil.ignore_patterns('__pycache__'))
            for f in ('bw_paths.py', 'bw1_proclist.py'):
                shutil.copy2(next(p for p in (os.path.join(HERE, f), os.path.join(TOOLS, f)) if os.path.isfile(p)), self.mei)
            shutil.copy2(os.path.join(HERE, 'bw_one_click.pyw'), self.mei)
        cfg = os.path.join(self.d, 'config.json')
        env.write(cfg, json.dumps({'workbench': bench or self.bench, 'kronos_root': self.d}))
        real = sys.executable
        head = 'import sys, os\nsys.frozen, sys._MEIPASS = True, %r\nsys.executable = %r\nsys.path.insert(0, %r)\n' % (self.mei, os.path.join(self.d, 'Blackwing.exe'), self.mei)
        e = {k: v for k, v in os.environ.items() if k not in ('BW_TOOLS', 'BW_WORKBENCH', 'BW_KRONOS_ROOT', 'BW_ONE_CLICK_HANDED_OVER')}
        e.update(BW_TOOLS_SETTINGS=cfg, _PYI_TEST='1', PYTHONDONTWRITEBYTECODE='1')
        r = subprocess.run([real, '-B', '-c', head + code], capture_output=True, text=True, env=e, cwd=self.d, timeout=120)
        return r.stdout.strip(), r.stderr

    def test_nothing_is_kept_in_the_temporary_folder(self):
        out, err = self.packed('from map_port import env\nE = env.Env()\nprint(E.tools); print(E.receipts)')
        self.assertEqual(out.splitlines(), [os.path.join(self.bench, 'tools'), os.path.join(self.bench, 'data', 'one_click_receipts')], err)

    def test_the_real_tool_is_started(self):
        out, err = self.packed('import runpy\nsys.argv = ["x", "imp_test"]\ntry:\n    runpy.run_path(os.path.join(sys._MEIPASS, "bw_one_click.pyw"), run_name="__main__")\nexcept SystemExit as e:\n    print("code", e.code)')
        self.assertEqual(out, 'code 0', err)
        argv, exe, frozen, left = json.load(open(self.out))
        self.assertEqual(argv, [os.path.join(self.bench, 'tools', 'bw_one_click.pyw'), 'imp_test'])
        self.assertNotIn('Blackwing.exe', exe)
        self.assertEqual((frozen, left), (False, []))

    def test_says_what_is_missing(self):
        code = 'from map_port import env, packed\ntry:\n    packed.hand_over([])\nexcept env.Stop as e:\n    print(e)'
        self.assertIn('needs the Blackwing tools folder', self.packed(code, os.path.join(self.d, 'nowhere'))[0])
        self.window('raise SystemExit("no window today")')
        self.assertIn('no window today', self.packed(code)[0])
        self.assertIn('Python 3.12 with numpy', self.packed('import bw_paths\nbw_paths.python312_candidates = lambda *a, **k: [["no_such_python"]]\n' + code)[0])

    def test_a_running_window_is_left_alone(self):
        self.window('import time\ntime.sleep(4)\n')
        self.assertEqual(self.packed('from map_port import packed\nprint(packed.hand_over([], seconds=1))')[0], '0')

    def test_a_python_without_numpy_hands_over_once(self):
        from unittest import mock
        from map_port import packed
        with mock.patch.dict(os.environ):
            os.environ.pop(packed.MARK, None)
            self.assertFalse(packed.needed())
            with mock.patch.object(packed.importlib.util, 'find_spec', lambda n: None):
                self.assertTrue(packed.needed())
                os.environ[packed.MARK] = '1'
                self.assertFalse(packed.needed())


class Packs(unittest.TestCase):
    def test_a_merged_pack_replaces_its_parts(self):
        root = tempfile.mkdtemp(dir=TMP)
        for f, ms in (('bw_own_a_00', ['a1', 'a2']), ('bw_own_a_04', ['b1']), ('bw_own_a_05', ['b2']), ('bw_own_a_out', ['b1', 'b2', 's']), ('bw_nacht_tex', ['t'])):
            p = os.path.join(root, 'mods', f)
            os.makedirs(p)
            open(os.path.join(p, 'mod.ff'), 'wb').write(b'x')
            json.dump({'zone_maps': [Z.HOST]}, open(os.path.join(p, 'mod.json'), 'w'))
            json.dump({'zone': 'kmod_' + f, 'models': [{'name': m, 'verts': 5} for m in ms]}, open(os.path.join(p, 'bw_models.json'), 'w'))
        E = env.Env(game=root, work=os.path.join(root, 'w'), tools=TOOLS)
        E.mods = os.path.join(root, 'mods')
        out, miss = convert.find_packs(E, ['a1', 'a2', 'b1', 'b2', 's', 'nobody'])
        self.assertEqual((sorted(out), miss), (['bw_own_a_00', 'bw_own_a_out'], ['nobody']))
        self.assertIs(Z.switch_plan(E.mods, {}, 'zm_prototype', [])['bw_nacht_tex'], True)
        self.assertIs(Z.switch_plan(E.mods, {}, 'zm_asylum', [])['bw_nacht_tex'], False)


class CheckedOnce(unittest.TestCase):
    def test_only_the_same_script(self):
        w = new('compile')
        src, out = os.path.join(w, 'a.gsc'), os.path.join(w, 'a.gscc')
        env.write(src, 'x()')
        env.write(out, 'made')
        rec = {'ok': True, 'detail': 'fine', 'gscc': out, 'gscc_sha256': env.sha(out), 'source_sha256': env.sha(src), 'checker': gsc._checker(TOOLS)}
        run, n = gsc.subprocess.run, []

        class Answer:
            stdout = stderr = 'asked again'

        gsc.subprocess.run = lambda *a, **k: n.append(1) or Answer
        try:
            env.jwrite(os.path.join(w, 'compile.json'), rec)
            self.assertTrue(gsc.compile_script(src, w, TOOLS)['ok'])
            self.assertEqual(n, [])
            for bad in (dict(rec, checker='old'), dict(rec, gscc_sha256='0'), dict(rec, source_sha256='0'), dict(rec, ok=False)):
                env.jwrite(os.path.join(w, 'compile.json'), bad)
                self.assertFalse(gsc.compile_script(src, w, TOOLS)['ok'])
            self.assertEqual(len(n), 4)
        finally:
            gsc.subprocess.run = run


class Waiting(unittest.TestCase):
    def test_waits_for_a_linker_but_not_for_the_game(self):
        said, turns = [], [['the BO7 linker/compiler (acts)'], ['the BO7 linker/compiler (acts)'], [], []]
        E = env.Env(tools=TOOLS, busy=lambda: turns.pop(0) if len(turns) > 1 else [])
        nap, env.time.sleep = env.time.sleep, lambda s: None
        try:
            E.wait_linker(said.append)
            self.assertEqual(len(said), 1)
            self.assertRaises(env.Stop, env.Env(tools=TOOLS, busy=lambda: ['Black Ops 7']).wait_linker)
            self.assertRaises(env.Stop, env.Env(tools=TOOLS, busy=lambda: ['acts']).wait_linker, print, 90, lambda: True)
        finally:
            env.time.sleep = nap


class Limits(unittest.TestCase):
    def test_approval(self):
        for why, says in (('expired at 2026-12-31', 'run out'), ("asset 'zm_test' is not in the approved maps ['zm_a']", 'once for each new map'), ('authorized is not true', 'authorized is not true')):
            E = env.Env(work=new('work'), tools=TOOLS, busy=list, approval=lambda n, w=why: (False, w))
            with self.assertRaises(env.Stop) as c:
                convert.rooms(E, 'zm_test', os.path.join(E.work, 'zm_test'), print, ['things'])
            self.assertIn(says, str(c.exception))

    def test_not_out_of_bo3(self):
        E = env.Env(work=new('work'), tools=TOOLS, busy=list, exports=new('ex'))
        self.assertRaises(env.Stop, convert.source, E, 'zm_nothing')

    def test_no_child_can_say_yes(self):
        import bw_one_click as B
        old, sys.stdin = sys.stdin, open(os.devnull)
        try:
            self.assertRaises(env.Stop, B.ask, 'x')
        finally:
            sys.stdin.close()
            sys.stdin = old


if __name__ == '__main__':
    unittest.main()
