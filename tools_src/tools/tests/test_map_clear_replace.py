"""Tests for map_clear_replace.py (Muse 12-01 zip, hardened by Claude on merge).

Offline only, synthetic data only. Checks the owner's rules: planner / validator,
script entities only, anything stock scripts can reference is refused, the in-game
clear is default OFF (dvar bw_clear_replace), synthetic rows never become GSC,
host dumps default to the local-only data/bo7_dump folder.
Run: python test_map_clear_replace.py
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import map_clear_replace as CR  # noqa: E402


def ent(eid, classname="script_model", kind="prop", origin=(1000, 2000, 0), model="p9_rock_pile_02",
        source="dump", targetname=None, noteworthy=None):
    return CR.normalise_entity({"id": eid, "classname": classname, "model": model, "targetname": targetname,
                                "noteworthy": noteworthy, "origin": list(origin), "kind": kind,
                                "radius": 64.0, "source": source})


def wj(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


def plan_of(ents, reps=()):
    return {"host": "zm_sat_firefly", "key": "t", "mode": "standard", "erase": list(ents), "replace": list(reps)}


class Protected(unittest.TestCase):
    def test_plain_script_model_ok(self):
        self.assertIsNone(CR.protected_reason(ent("a")))
        errs, _w, _b = CR.validate_plan(plan_of([ent("a")]))
        self.assertEqual(errs, [])

    def test_refusals(self):
        cases = {
            "brush": ent("b", classname="worldspawn", kind="brush"),
            "targetname": ent("t", targetname="vending_jugg"),
            "noteworthy": ent("n", noteworthy="quest_part"),
            "kind machine": ent("m", kind="machine"),
            "kind spawn": ent("s", kind="spawn"),
            "no model": ent("x", model=None),
            "perk model": ent("p", model="zm_perk_machine_jugg"),
            "spawner model": ent("q", model="zombie_spawner_marker"),
        }
        for name, e in cases.items():
            self.assertTrue(CR.protected_reason(e), name)
            errs, _w, _b = CR.validate_plan(plan_of([e]))
            self.assertTrue(errs, name)
            with self.assertRaises(CR.ClearReplaceError, msg=name):
                CR.gsc_block("t", plan_of([e]))


class Gsc(unittest.TestCase):
    def test_default_off_gate(self):
        call = CR.clear_gate_call("t")
        self.assertIn('getdvar("bw_clear_replace") == "1"', call)

    def test_block_guards(self):
        g = CR.gsc_block("t", plan_of([ent("a")], [{"erase_id": "a", "model": "electrical_distribution_box_02"}]))
        self.assertIn('"script_model"', g)
        self.assertIn("isdefined(level.gp_t_ip_clr_e.targetname) || isdefined(level.gp_t_ip_clr_e.script_noteworthy)", g)
        self.assertIn('level.gp_t_ip_clr_e.model != "p9_rock_pile_02"', g)   # exact model required
        self.assertIn("level.gp_t_ip_props[level.gp_t_ip_clr_j] == level.gp_t_ip_clr_e", g)   # never our props
        self.assertIn("delete()", g)
        for line in g.splitlines():   # no literal 0 in generated GSC
            if not line.strip().startswith("//"):
                self.assertNotRegex(line, r"(?<![\w.\"])0(?![\w.\"])", line)

    def test_synthetic_refused(self):
        with self.assertRaises(CR.ClearReplaceError):
            CR.gsc_block("t", plan_of([ent("a", source="synthetic")]))
        CR.gsc_block("t", plan_of([ent("a", source="synthetic")]), allow_synthetic=True)


class Dump(unittest.TestCase):
    def test_parse_both_formats_unique_ids(self):
        log = ("bw_host_dump script_model - rock_a 1000 2000 0\n"
               "bw_host_dump2 script_model vend - zm_perk_x 10 20 0\n"
               "bw_host_dump2 script_model - - rock_a 1000 2000 0\n"
               "bw_host_dump2 DONE 3 entities\n")
        d = CR.parse_dump_log(log, "zm_sat_firefly")
        ids = [e["id"] for e in d["entities"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 2)                     # duplicate row collapsed
        self.assertTrue(any(e["targetname"] == "vend" for e in d["entities"]))

    def test_dump_gsc_reads_only(self):
        g = CR.dump_gsc("zm_sat_firefly")
        self.assertNotIn("delete()", g)
        self.assertIn("script_noteworthy", g)

    def test_dump_dir_is_local_only(self):
        wb = os.path.dirname(CR.TOOLS_DIR)        # never inside the (published) workbench, unless in a bo7_dump folder
        inside = os.path.abspath(CR.DUMP_DIR).lower().startswith(os.path.abspath(wb).lower())
        self.assertTrue(not inside or "bo7_dump" in CR.DUMP_DIR, CR.DUMP_DIR)
        try:
            import publish_safety as PS
            self.assertIn("bo7_dump", PS.BAD_DIR_PARTS)
        except ImportError:
            pass


class Project(unittest.TestCase):
    def test_reference_in_real_layers(self):
        proj = {"zombie_spawns": [{"id": "zs1", "pos": [1010, 2010, 0]}], "doors": [], "pads": []}
        errs, _w, _b = CR.validate_plan(plan_of([ent("a")]), proj)
        self.assertTrue(any("zombie spawn" in e for e in errs), errs)

    def test_apply_refuses_original_and_synthetic(self):
        d = tempfile.mkdtemp(prefix="bw_clr_")
        pj, pl = os.path.join(d, "p.json"), os.path.join(d, "plan.json")
        wj(pj, {"map": "t", "rooms": [], "doors": []})
        wj(pl, plan_of([ent("a", source="synthetic")]))
        with self.assertRaises(SystemExit):
            CR.main(["apply-to-project", "--plan", pl, "--project", pj, "--out", pj])
        self.assertEqual(CR.main(["apply-to-project", "--plan", pl, "--project", pj,
                                  "--out", os.path.join(d, "c.json")]), 1)
        wj(pl, plan_of([ent("a")]))
        self.assertEqual(CR.main(["apply-to-project", "--plan", pl, "--project", pj,
                                  "--out", os.path.join(d, "c.json")]), 0)
        with open(os.path.join(d, "c.json"), encoding="utf-8") as fh:
            sec = json.load(fh)["import"]["clear_replace"]
        self.assertIn("OFF", sec["default"])


if __name__ == "__main__":
    unittest.main()
