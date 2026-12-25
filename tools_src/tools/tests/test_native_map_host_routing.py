import re
import unittest
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[2]
LUA_SOURCE = PROJECT / "lua" / "blackwing_native_modes_post.lua"


def table_block(source, start, end):
    left = source.index(start)
    right = source.index(end, left)
    return source[left:right]


def custom_maps(block):
    pattern = re.compile(
        r'\{\s*key\s*=\s*"(?P<key>[^"]+)"\s*,\s*'
        r'title\s*=\s*"(?P<title>[^"]+)"\s*,\s*'
        r'map\s*=\s*"(?P<map>[^"]+)"(?P<fields>.*?)\}\s*,',
        re.DOTALL,
    )
    return {m.group("key"): m.groupdict() for m in pattern.finditer(block)}


class NativeMapHostRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = LUA_SOURCE.read_text(encoding="utf-8")

    def test_every_registered_map_keeps_its_configured_host(self):
        block = table_block(self.source, "local CUSTOM = {", "local SR_CUSTOM = {")
        maps = custom_maps(block)
        self.assertEqual(
            {key: row["title"] for key, row in maps.items()},
            {
                "blackwing": "Blackwing Station",
                "mustafar": "Battlefront: Mustafar",
                "harvest_feast": "Harvest Feast",
                "kino": "Kino der Toten (Hybrid)",
                "kino_real": "Kino der Toten",
                "giant": "The Giant",       # 12-06 hybrid rows (arm route)
                "origins": "Origins",
            },
        )
        self.assertEqual(
            {key: row["map"] for key, row in maps.items()},
            {
                "blackwing": "zm_sat_ruby",       # Astra Malorum
                "mustafar": "zm_sat_hornet",      # Kowakujo
                "harvest_feast": "zm_sat_firefly",  # Ashes of the Damned
                "kino": "zm_sat_firefly",          # explicitly labeled BO7 host-map hybrid
                "kino_real": "zm_sat_firefly",     # original BO3 models on BO7 host (hybrid)
                "giant": "zm_sat_mantis",          # Paradox Junction (live 12-06 07:12)
                "origins": "zm_sat_locust",        # Totenreich
            },
        )
        self.assertEqual(
            {key: re.search(r'active\s*=\s*"([^"]+)"', row["fields"]).group(1)
             for key, row in maps.items() if re.search(r'active\s*=\s*"([^"]+)"', row["fields"])},
            {
                "blackwing": "bw_station_active",
                "mustafar": "bw_mustafar_active",
                "harvest_feast": "bw_harvest_active",
            },
        )
        kino = maps["kino"]
        self.assertIn('kino = "1"', kino["fields"])
        self.assertIn('sat_zm_category_classic = true', kino["fields"])
        self.assertIn('image = "blackwing_kino_card"', kino["fields"])

    def test_station_title_and_original_artwork_are_registered(self):
        block = table_block(self.source, "local CUSTOM = {", "local SR_CUSTOM = {")
        station = custom_maps(block)["blackwing"]
        self.assertEqual(station["title"], "Blackwing Station")
        self.assertIn('image = "blackwing_station_card"', station["fields"])
        self.assertIn('image_needs = "BLACKWING_STATION_MOD"', station["fields"])
        self.assertNotIn('image = "blackwing_menu_banner"', station["fields"])

        mustafar = custom_maps(block)["mustafar"]
        self.assertEqual(mustafar["title"], "Battlefront: Mustafar")
        self.assertIn('image = "mustafar_survival_card"', mustafar["fields"])
        self.assertIn('image_needs = "MUSTAFAR_SURVIVAL_MOD"', mustafar["fields"])

    def test_start_room_mustafar_keeps_its_separate_host_and_pick(self):
        block = table_block(self.source, "local SR_CUSTOM = {", "local OLD_ROWS = {")
        maps = custom_maps(block)
        self.assertEqual(set(maps), {"sr_mustafar"})
        self.assertEqual(maps["sr_mustafar"]["map"], "zm_sat_mantis")
        self.assertIn('pick = "mustafar"', maps["sr_mustafar"]["fields"])
        self.assertIn('launch_ref = "sat_zm_category_classic"', maps["sr_mustafar"]["fields"])

    def test_modern_custom_rows_do_not_inherit_legacy_import_redirects(self):
        start = self.source.index("local fam = OLD_FAMILY[id]")
        end = self.source.index("for _, k in ipairs(IMPORT_KEYS)", start)
        route = self.source[start:end]
        self.assertNotIn("r0.custom.key", route)
        self.assertIn("local fam = OLD_FAMILY[id]", route)
        self.assertIn("if use == \"\" and fam and IMPORT_OF[fam]", route)

    def test_explicit_import_picks_and_legacy_rows_keep_their_routes(self):
        imports = table_block(self.source, "local IMPORT_OF = {", "local IMPORT_KEYS = {")
        self.assertIn('blackwing = { "imp_blackwing_ashes_v2", 1000000602 }', imports)
        self.assertIn('mustafar = { "imp_mustafar_m_lf_v2", 1000000604 }', imports)
        self.assertIn('harvest_feast = { "imp_harvest_lf_v2", 1000000608 }', imports)

        hosts = table_block(self.source, "local IMPORT_HOST = {", "local OUR_SECTION_LO")
        self.assertIn('imp_blackwing_ashes_v2 = "zm_sat_firefly"', hosts)
        self.assertIn('imp_mustafar_m_lf_v2 = "zm_sat_mantis"', hosts)
        self.assertIn('imp_harvest_lf_v2 = "zm_sat_hornet"', hosts)

        old_rows = table_block(self.source, "local OLD_ROWS = {", "local OLD_FAMILY = {")
        for map_key in ("blackwing", "mustafar", "harvest_feast"):
            self.assertIn(f'"{map_key}"', old_rows)
        self.assertIn("IMPORT_HOST[pick] == rowmap", self.source)

    def test_registered_row_ids_do_not_duplicate_each_other_or_legacy_rows(self):
        modes = table_block(self.source, "local MODES = {", "local MODE_TEMPLATE =")
        mode_bases = [int(v) for v in re.findall(r'\{\s*index\s*=\s*\d+\s*,\s*ref\s*=\s*"[^"]+"\s*,\s*base\s*=\s*(\d+)', modes)]
        self.assertTrue(mode_bases)
        sections = table_block(self.source, "local SECTIONS = {", "-- MODE MAKER BEGIN")
        section_bases = [int(v) for v in re.findall(r'\{\s*ref\s*=\s*"[^"]+"\s*,\s*base\s*=\s*(\d+)', sections)]
        maps = custom_maps(table_block(self.source, "local CUSTOM = {", "local SR_CUSTOM = {"))
        sr_maps = custom_maps(table_block(self.source, "local SR_CUSTOM = {", "local OLD_ROWS = {"))

        # Mirrors the Lua (12-06): mode lists take the six official hosts plus every CUSTOM row WITHOUT `only`, at
        # slot 6 + s - 1; a section takes a row when it has no `only` or its `only` names that section, at
        # `row_base` when set (Giant 560 / Origins 562) or base + (s - 1) * 2. Starting Room gets SR_CUSTOM only.
        section_refs = re.findall(r'\{\s*ref\s*=\s*"([^"]+)"\s*,\s*base\s*=\s*\d+', sections)
        generated_rows = []
        keys = list(maps)
        for base in mode_bases:
            slots = list(range(6)) + [6 + s for s, k in enumerate(keys) if "only" not in maps[k]["fields"]]
            self.assertLess(max(slots) * 2 + 1, 24, "mode rows must stay inside the 24-id block")
            for slot in slots:
                generated_rows.extend((base + slot * 2, base + slot * 2 + 1))
        for i, (ref, base) in enumerate(zip(section_refs, section_bases)):
            if i == len(section_bases) - 1:
                pool = list(sr_maps.values())
            else:
                pool = list(maps.values())
            for s, row in enumerate(pool):
                only = re.search(r'only\s*=\s*\{([^}]*)', row["fields"])  # custom_maps cuts at the first '},'
                if only and ref not in only.group(1):
                    continue
                # 12-20: the two Cursed modes have numbers of their own (cursed_base / cursed_surv_base)
                kind = {'sat_zm_category_r_mod': 'cursed_base', 'sat_zm_category_r_mod_survival': 'cursed_surv_base'}.get(ref, 'row_base')
                rb = re.search(kind + r'\s*=\s*(\d+)', row["fields"]) or re.search(r'row_base\s*=\s*(\d+)', row["fields"])
                first = int(rb.group(1)) if rb else base + s * 2
                generated_rows.extend((first, first + 1))
        dupes = sorted({r for r in generated_rows if generated_rows.count(r) > 1})
        self.assertEqual(dupes, [], "row ids used twice: %s" % dupes)

        old_rows = table_block(self.source, "local OLD_ROWS = {", "local OLD_FAMILY = {")
        legacy_ids = [int(v) for v in re.findall(r'\{\s*(\d+)\s*,\s*\d+\s*,\s*"[^"]+"\s*\}', old_rows)]
        self.assertEqual(len(legacy_ids), len(set(legacy_ids)))
        self.assertFalse(set(legacy_ids) & set(generated_rows))


if __name__ == "__main__":
    unittest.main()
