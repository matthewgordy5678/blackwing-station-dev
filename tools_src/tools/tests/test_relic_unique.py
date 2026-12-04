"""test_relic_unique.py - every hunt relic has its OWN effect, and the script really does it. Writes nothing."""
import copy
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import relic_hunt_core as RH  # noqa: E402
import relic_maker_core as RM  # noqa: E402

USED = re.compile(r'bw_rmk_(?:v|due)\("([a-z0-9_]+)"\)')


class T(unittest.TestCase):
    def setUp(self):
        self.H = RH.load()
        self.rows = [r for _m, r in RH.rows(self.H)]

    def test_no_two_relics_share_an_effect(self):
        seen = {}
        for r in self.rows:
            self.assertNotIn(r["effect"], seen, "%s and %s both use %s" % (r["id"], seen.get(r["effect"]), r["effect"]))
            seen[r["effect"]] = r["id"]
        self.assertEqual(len(seen), 66)

    def test_no_headshot_relic(self):
        for r in self.rows:
            self.assertNotEqual(r["effect"], "headshot_only", r["id"])
            self.assertNotIn("head", r["description"].lower(), r["id"])

    def test_not_what_bo7_or_the_holocrons_do(self):
        taken = set(RH.BO7_HAS) | {t for t, _v in RM.HOLO_EFFECT.values()}
        self.assertEqual([r["id"] for r in self.rows if r["effect"] in taken], [])

    def test_the_same_text_with_another_number_is_the_same_effect(self):
        texts = [re.sub(r"\d+", "#", r["description"]) for r in self.rows]
        self.assertEqual(len(set(texts)), len(texts))

    def test_order_and_ids_are_the_saved_bits(self):
        self.assertEqual(len(self.rows), 66)
        self.assertEqual([m["id"] for m in self.H["maps"]], OLD_MAPS)
        self.assertEqual([r["id"] for r in self.rows], OLD_IDS)

    def test_card_text_is_the_effect_text_and_fits(self):
        for r in self.rows:
            self.assertEqual(r["description"], RM.card_text(r["effect"], r["value"]), r["id"])
            self.assertLessEqual(len(RM.card_lines(r["description"])), 2, r["id"])

    def test_the_script_does_every_effect(self):
        code = RM.GSC_TEMPLATE
        used = set(USED.findall(code))
        for r in self.rows:
            self.assertIn(r["effect"], used, r["id"] + ": no code reads this effect")
        new = {k for k, e in RM.EFFECTS.items() if e.get("bo7_only")}
        self.assertEqual(used, new)

    def test_the_numbers_are_allowed(self):
        for r in self.rows:
            e = RM.EFFECTS[r["effect"]]
            lo, hi = {"flag": (1, 1), "pct": (1, 90)}.get(e["value"], (e.get("lo"), e.get("hi")))
            self.assertTrue(lo <= r["value"] <= hi, r["id"])
            self.assertTrue(lo <= e["default"] <= hi, r["id"])

    def test_every_function_that_is_called_is_there(self):
        code = re.sub(r"//[^\n]*", "", RM.GSC_TEMPLATE)
        defs = re.findall(r"(?m)^(?:autoexec )?(bw_rmk?_[a-z0-9_]+)\(", code)
        self.assertEqual(len(defs), len(set(defs)), "a function is there twice")
        called = set(re.findall(r"(?<![.\w])(bw_rmk?_[a-z0-9_]+)\(", code)) | set(re.findall(r"&(bw_rmk?_\w+)", code))
        self.assertEqual(called - set(defs), set())

    def test_kronos_rules(self):
        code = re.sub(r"//[^\n]*", "", RM.GSC_TEMPLATE)
        for w in ("getdvarstring", "physicstrace", "vectortoangles", "false"):
            self.assertNotRegex(code, r"\b%s\b" % w)
        self.assertNotRegex(code, r"=\s*\[[^\]\s]")           # no array literals
        # parameters die across a wait: a function that waits reads its parameters only before it
        for m in re.finditer(r"(?ms)^(?:autoexec )?(bw_rmk_\w+)\(([^)]*)\)\n\{(.*?)^\}", code):
            if re.search(r"\bwait\b|waittill|waitframe", m.group(3)):
                self.assertEqual(m.group(2).strip(), "", m.group(1))

    def test_validate_refuses(self):
        def errs(change):
            H = copy.deepcopy(self.H)
            change(H["maps"])
            return " ".join(RH.validate(H))
        self.assertEqual(RH.validate(self.H), [])
        self.assertIn("already used", errs(lambda m: m[5]["relics"][0].update(effect=m[0]["relics"][0]["effect"], value=1)))
        self.assertIn("BO7 already has", errs(lambda m: m[0]["relics"][0].update(effect="headshot_only")))
        self.assertIn("does not fit", errs(lambda m: m[0]["relics"][0].update(description="word " * 20)))

    def test_no_star_wars_names(self):
        t = " ".join(r["name"] + " " + r["description"] for r in self.rows).lower()
        for w in ("sith", "jedi", "saber", "kyber", "droid", "vader", "holocron", "beskar", "empire", "jawa", "hutt"):
            self.assertNotIn(w, t)


OLD_MAPS = ["zm_sat_firefly", "zm_sat_ruby", "zm_sat_mantis", "zm_sat_locust", "zm_sat_hornet", "zm_sat_scarab"]
OLD_IDS = ("ash_1 ash_2 ash_3 ash_4 ash_5 ash_6 ash_7 ash_8 ash_9 ash_10 ash_11 "
           "astra_1 astra_2 astra_3 astra_4 astra_5 astra_6 astra_7 astra_8 astra_9 astra_10 astra_11 "
           "paradox_1 paradox_2 paradox_3 paradox_4 paradox_5 paradox_6 paradox_7 paradox_8 paradox_9 paradox_10 paradox_11 "
           "toten_1 toten_2 toten_3 toten_4 toten_5 toten_6 toten_7 toten_8 toten_9 toten_10 toten_11 "
           "kowa_1 kowa_2 kowa_3 kowa_4 kowa_5 kowa_6 kowa_7 kowa_8 kowa_9 kowa_10 kowa_11 "
           "rex_1 rex_2 rex_3 rex_4 rex_5 rex_6 rex_7 rex_8 rex_9 rex_10 rex_11 ").split()

if __name__ == "__main__":
    unittest.main()
