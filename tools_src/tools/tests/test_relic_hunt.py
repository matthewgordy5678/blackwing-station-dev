"""test_relic_hunt.py - hunt.json, the page data Lua and the relic page itself (drawn with a pretend game). Writes nothing."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import relic_hunt_core as RH  # noqa: E402
import relic_maker_core as RM  # noqa: E402
import relic_page_preview as PV  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.H = RH.load()

    def page(self, start):
        L = PV.run(RM.read(os.path.join(RM.MOD, "lua", "blackwing_cursed_holocrons_post.lua")), RH.lua_text(self.H), start)
        PV.click(L, 364, 588)                                 # page 2 = the first three BO7 maps
        return L

    def texts(self, L):
        o = L.eval("MOCK_OUT()")
        return [o[i].s for i in range(1, len(o) + 1) if o[i].s]

    def test_data(self):
        self.assertEqual(RH.validate(self.H), [])
        self.assertIsNone(RH.lua_proof(RH.lua_text(self.H), len(RH.rows(self.H))))

    def test_relic_difficulty_colors(self):
        expected = {
            1: ("easy", "#4ade80"),
            2: ("medium", "#fbbf24"),
            3: ("hard", "#f87171"),
            4: ("hard", "#f87171"),
            5: ("hard", "#f87171"),
        }
        for relic_class, (band, color) in expected.items():
            self.assertEqual(RH.difficulty_band(relic_class), band)
            self.assertEqual(RH.difficulty_color(relic_class), color)
        import relic_maker_extra as extra
        self.assertEqual(extra.CLASS_RGB, {k: color for k, (_band, color) in expected.items()})
        merged = RH.merged(self.H, RM.load())
        imported = {r["id"]: r for r in merged["relics"] if r.get("source") == "hunt"}
        self.assertEqual(imported["ash_1"]["difficulty_band"], "easy")
        self.assertTrue(all(r.get("difficulty_band") in RH.DIFFICULTY_COLORS for r in imported.values()))
        for points, color in ((0, "#4ade80"), (1, "#fbbf24"), (2, "#fbbf24"), (3, "#f87171")):
            self.assertEqual(RM.tier_color(RM.seed(), {"points": points}), color)

    def test_merge_twice_is_the_same(self):
        a = RH.merged(self.H, RM.load())
        self.assertEqual(a, RH.merged(self.H, a))

    def test_unknown_relics_are_question_marks(self):
        L = self.page("bwrel=0.0.0.0;")
        self.assertEqual(self.texts(L).count("?"), 33)        # 3 maps x 11
        PV.click(L, 446, 660)
        self.assertIn("HUNT THIS RELIC", self.texts(L))

    def test_found_relic_can_be_equipped(self):
        L = self.page("bwrel=1.0.0.0;")
        PV.click(L, 446, 660)
        t = self.texts(L)
        self.assertIn("CINDER PLATE", t)
        self.assertIn("UN-EQUIP", t)

    def test_locked_until_the_trial_is_done(self):
        L = self.page("bwrel=0.0.1.0;")                       # a saved "show all" no longer opens anything
        self.assertNotIn("SHOW ALL", self.texts(L))
        self.assertEqual(self.texts(L).count("?"), 33)
        L.execute('Dvar.SetDvarString("bw_rt_test", "1")')    # only the owner's test dvar does
        PV.click(L, 364, 588)
        PV.click(L, 72, 588)
        self.assertEqual(self.texts(L).count("?"), 0)

    def test_card_says_what_and_how(self):
        for saved, known in (("bwrel=0.0.0.0;", False), ("bwrel=1.0.0.0;", True)):
            L = self.page(saved)
            PV.click(L, 446, 660)
            t = self.texts(L)
            self.assertIn("WHAT IT DOES", t)
            self.assertIn("CINDER PLATE", t)
            self.assertIn("HOW YOU GOT IT" if known else "HOW TO GET IT", t)
            self.assertTrue(any("Ashes Of The Damned" in x for x in t))

    def test_steps(self):
        """12-03: 2 to 4 steps before the green portal, all different, all known to the script, all fit the card"""
        gsc, seen = RH.gsc_text(self.H), set()
        for m, r in RH.rows(self.H):
            if r["class"] == 5:
                continue
            self.assertEqual(RH.step_errors(r), [])
            self.assertNotIn(str(r["steps"]), seen)
            seen.add(str(r["steps"]))
            self.assertIn("|".join(k + "," + str(n) for k, n, _t in r["steps"][:1]), gsc)
            line, rows = "", 1
            for w in RH.how(m, r).split():
                if line and len(line) + len(w) + 1 > 57:
                    line, rows = "", rows + 1
                line = (line + " " + w).strip()
            self.assertLessEqual(rows, 6, r["id"])
        for k in list(RH.STEP_TEXT) + [x for x in RH.STEP_KILLS if x != "cull"]:
            self.assertIn('level.bw_rt_skd == "%s"' % k, gsc)
        bad = dict(RH.rows(self.H)[0][1], steps=[["find", 99, "x"], ["fly", 1, ""]])
        self.assertEqual(len(RH.step_errors(bad)), 3)

    def body(self, name):
        """one function of the generated script"""
        g = RH.gsc_text(self.H).replace("\r\n", "\n")
        m = re.search(r"(?ms)^%s\([^)]*\)\n\{\n.*?^\}" % name, g)
        self.assertIsNotNone(m, name)
        return m.group(0)

    def test_rounds_and_waves_like_bo7(self):
        self.assertEqual(RH.ROUNDS, {1: 20, 2: 40, 3: 60, 4: 70})
        self.assertEqual([RH.WAVES[c][1:3] for c in (1, 2, 3)], [(4, (2, 4)), (5, (2, 5)), (6, (3, 6))])
        g = RH.gsc_text(self.H)
        for c, (rnd, waves, strong, secs) in RH.WAVES.items():
            for want in ("bw_rt_lvl[%d] = %d;" % (c, rnd), "bw_rt_wvn[%d] = %d;" % (c, waves), "bw_rt_wvs[%d] = %d;" % (c, secs),
                         'bw_rt_wst[%d] = ",%s,";' % (c, ",".join(map(str, strong)))):
                self.assertIn(want, g)
            self.assertLessEqual(max(strong), waves)
            self.assertTrue(all(r["need"] < secs - 60 for _m, r in RH.rows(self.H) if r["class"] == c))
        for word, c in (("after all Grim relics", 2), ("after all Sinister relics", 3), ("after all Wicked relics", 4)):
            for m, r in RH.rows(self.H):
                self.assertEqual(word in RH.how(m, r), r["class"] == c, r["id"])

    def test_every_relic_has_its_own_trial(self):
        rs = [(m, r) for m, r in RH.rows(self.H) if r["class"] < 5]
        self.assertEqual(len(rs), 60)
        self.assertEqual(len({(r["trial"], r["twist"]) for _m, r in rs}), 60)
        self.assertEqual({r["trial"] for _m, r in rs}, set(RH.RULES))          # no rule is only there on paper
        self.assertEqual({r["twist"] for _m, r in rs}, set(RH.TWISTS))
        for m in self.H["maps"]:                                               # never the same main rule twice on one map
            self.assertEqual(len({r["trial"] for r in m["relics"] if r["class"] < 5}), 10, m["id"])
        a = rs[0][1]
        for bad in (dict(trial="fly"), dict(twist="fly"), dict(need=99), dict(trial="hold", twist="fog")):
            self.assertEqual(len(RH.trial_errors(dict(a, **bad))), 1, bad)
        H = RH.load()
        x, y = H["maps"][0]["relics"][0], H["maps"][1]["relics"][4]
        y["trial"], y["twist"] = x["trial"], x["twist"]
        self.assertTrue(any("the same trial as" in e for e in RH.validate(H)))

    def test_every_rule_is_in_the_script(self):
        good, rest = self.body("bw_rt_good"), RH.gsc_text(self.H)
        for k in set(RH.RULES) - {"cull", "hold", "clean"}:
            self.assertIn('level.bw_rt_kk == "%s"' % k, good)
        for k in ("hold", "clean"):
            self.assertIn('level.bw_rt_kind == "%s"' % k, self.body("bw_rt_squad"))
        for t in set(RH.TWISTS) - {""}:
            self.assertIn('level.bw_rt_twist == "%s"' % t, rest)
            self.assertIn('bw_rt_ttx["%s"]' % t, rest)

    def test_the_trial_puts_everything_back(self):
        """what bw_rt_rules / bw_rt_join switch on is switched back in bw_rt_undo / bw_rt_leave, and every way out goes there"""
        on, off = self.body("bw_rt_rules") + self.body("bw_rt_join"), self.body("bw_rt_undo") + self.body("bw_rt_leave")
        fields = re.findall(r"(?m)^    +((?:level|self)\.(?!bw_)\w+) = 1;", on)
        self.assertGreaterEqual(len(fields), 11)
        for f in fields:
            self.assertRegex(on, r"\.bw_rt_l?o\d = %s;" % re.escape(f))
            self.assertRegex(off, r"%s = (?:self|level)\.bw_rt_l?o\d;" % re.escape(f))
        self.assertIn("takeweapon(self.bw_rt_gun)", off)
        self.assertIn("thread bw_rt_perkon()", off)
        self.assertIn("bw_rt_undo();", self.body("bw_rt_end"))
        self.assertIn("bw_rt_undo();", self.body("bw_rt_gameover"))
        self.assertIn('val::reset("bw_rt_test", "damage")', self.body("bw_rt_selftest"))

    def test_tester_list(self):
        """relictest_switch.py on = every rule and colour at least once; the script plays the list and never skips a rule"""
        import relictest_switch as SW
        d = dict(SW.relics())
        self.assertEqual(len(d), 60)
        nums = SW.default_list()
        seen = set().union(*(SW.facts(d[n]) for n in nums))
        self.assertEqual(len([f for f in seen if not f.startswith("colour")]), 22)
        self.assertEqual({f for f in seen if f.startswith("colour")}, {"colour green", "colour orange", "colour red"})
        self.assertLessEqual(len(nums), 15)
        self.assertEqual(SW.parse(["1,13", "25"]), [1, 13, 25])
        self.assertEqual(len(SW.parse(["all"])), 60)
        self.assertRaises(SystemExit, SW.parse, ["11"])         # an Eternal relic has no trial
        t = self.body("bw_rt_selftest")
        self.assertNotIn("bw_rt_strong = ", t)                  # no shortcut past the waves
        self.assertNotIn("bw_rt_cnt", t)
        self.assertIn("gettime() + 120000", t)
        hit = self.body("bw_rt_thit") + self.body("bw_rt_tdmg")
        self.assertIn("dodamage(", hit)
        self.assertNotRegex(hit, r"bw_rt_cnt = level\.bw_rt_cnt")
        for k in ("close", "far", "heads", "melee", "boom", "sniper", "aim", "hip", "hold", "clean"):
            self.assertIn('"%s"' % k, hit)

    def test_tester_hands_only_in_the_tester(self):
        """level.bw_rt_tin (crouch / aim / walk told by the tester) is only ever switched on by the tester's own hits"""
        g = RH.gsc_text(self.H)
        self.assertEqual(g.count("level.bw_rt_tin = 1;"), 1)
        self.assertIn("level.bw_rt_tin = 1;", self.body("bw_rt_thit"))

    def test_kronos_rules(self):
        """no literal 0 as a value, no array literals (Kronos reads those wrong)"""
        g = re.sub(r'"[^"\n]*"|//[^\n]*', '""', RH.gsc_text(self.H))
        g = re.sub(r"\(-?\d+, -?\d+, -?\d+\)", "V", g)
        self.assertEqual(re.findall(r"(?<![\w.])0(?![\w.])", g), [])
        self.assertEqual(re.findall(r"= \[[^\]\s]", g), [])
        self.assertNotIn("!==", g)                              # BO7 has === but no !==

    def test_every_relic_has_its_own_picture(self):
        import hashlib
        seen = set()
        for _m, r in RH.rows(self.H):
            with open(os.path.join(RM.IMAGES, r["art"] + ".png"), "rb") as fh:
                seen.add(hashlib.md5(fh.read()).hexdigest())
        self.assertEqual(len(seen), len(RH.rows(self.H)))

    def test_every_page_and_tier(self):
        L = self.page("bwrel=1.0.0.0;")
        for x in [364] * 12 + [1258] * 11:
            PV.click(L, x, 588)
        self.assertNotIn("could not", L.eval("MOCK_LOG()"))

    def test_reward_texts(self):
        t = PV.tables()
        t = t[t.index("REWARDS = {"):]
        t = t[:t.index("}")]
        self.assertEqual(t.count('",'), 30)
        for w in ("Beskar", "Kyber", "Mythosaur", "saber", "Emperor"):
            self.assertNotIn(w, t)


if __name__ == "__main__":
    unittest.main()
