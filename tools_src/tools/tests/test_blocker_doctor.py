import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import blocker_doctor as BD


def make_game(root: Path, enabled=None, mods=(), proxy=False):
    (root / "cod25" / "kronos" / "mods").mkdir(parents=True)
    (root / "cod25" / "cod25-cod.exe").write_bytes(b"MZ")
    (root / "KronosLauncher.exe").write_bytes(b"MZ")
    for m in mods:
        (root / "cod25" / "kronos" / "mods" / m / "scripts" / "compiled").mkdir(parents=True)
    (root / "cod25" / "kronos" / "mods.json").write_text(json.dumps({"enabled": enabled or {}}), encoding="utf-8")
    if proxy:
        (root / "cod25" / "d3dcompiler_47.dll").write_bytes(b"MZ")
    return root


class BlockerDoctorTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name) / "game"
        self.root.mkdir()
        p = mock.patch.object(BD, "BACKUP_ROOT", Path(self._td.name) / "backups")
        p.start()
        self.addCleanup(p.stop)
        w = mock.patch.object(BD, "_owner_window", return_value={"active": False, "until": 0, "smz": False})
        w.start()   # never read the real owner authorization file in tests
        self.addCleanup(w.stop)

    def by_id(self, findings, fid):
        return next(f for f in findings if f.id == fid)

    def test_clean_supported_config_is_ok(self):
        make_game(self.root, {"stock_mod_zones": False}, mods=["stock_mod_zones", "blackwing_kino"])
        f = BD.check_unsigned_loader(self.root) + BD.check_conflicts(self.root)
        self.assertTrue(all(x.kind == "OK" for x in f), f)

    def test_smz_enabled_is_internal_red_and_repair_is_verified(self):
        make_game(self.root, {"stock_mod_zones": True}, mods=["stock_mod_zones"])
        f = self.by_id(BD.check_unsigned_loader(self.root), "cfg.smz")
        self.assertEqual((f.kind, f.severity, f.repair), ("INTERNAL", "RED", "smz_off"))
        r = BD.repair(self.root, f, running=lambda: False)
        self.assertTrue(r["ok"], r)
        self.assertTrue(Path(r["backup"], "mods.json").is_file())          # backed up before the change
        self.assertFalse(BD._enabled_map(self.root)["stock_mod_zones"])

    def test_smz_folder_without_entry_counts_as_enabled(self):
        make_game(self.root, {}, mods=["stock_mod_zones"])                   # Kronos loads folders unless disabled
        self.assertEqual(self.by_id(BD.check_unsigned_loader(self.root), "cfg.smz").kind, "INTERNAL")

    def test_proxy_dll_quarantined_not_deleted(self):
        make_game(self.root, proxy=True)
        f = self.by_id(BD.check_unsigned_loader(self.root), "cfg.proxy")
        r = BD.repair(self.root, f, running=lambda: False)
        self.assertTrue(r["ok"], r)
        self.assertTrue(Path(r["backup"], "quarantined_d3dcompiler_47.dll").is_file())

    def test_no_repair_while_bo7_runs(self):
        make_game(self.root, {"stock_mod_zones": True}, mods=["stock_mod_zones"])
        f = self.by_id(BD.check_unsigned_loader(self.root), "cfg.smz")
        r = BD.repair(self.root, f, running=lambda: True)
        self.assertFalse(r["ok"])
        self.assertTrue(BD._enabled_map(self.root)["stock_mod_zones"])     # untouched

    def test_conflict_detected_and_repaired(self):
        make_game(self.root, {}, mods=["blackwater_lake", "blackwing_kino"])
        f = self.by_id(BD.check_conflicts(self.root), "cfg.conflict.blackwater_lake")
        self.assertEqual(f.kind, "INTERNAL")
        self.assertTrue(BD.repair(self.root, f, running=lambda: False)["ok"])
        self.assertTrue(BD._mod_on(self.root, "blackwing_kino"))

    def test_external_findings_are_never_repaired_or_green(self):
        f = BD.check_independent_loading()[0]
        self.assertEqual((f.kind, f.severity), ("EXTERNAL", "RED"))
        self.assertFalse(BD.repair(self.root, f, running=lambda: False)["ok"])
        f.repair = "smz_off"                                                 # even if someone attaches one
        self.assertFalse(BD.repair(self.root, f, running=lambda: False)["ok"])

    def test_bad_gscc_header_flagged(self):
        make_game(self.root, {}, mods=["m"])
        c = self.root / "cod25/kronos/mods/m/scripts/compiled"
        (c / "good.gscc").write_bytes(b"\x1aGSC\r\n\0\0" + b"\xaa\x52" * 4)
        (c / "old.gscc").write_bytes(b"\x19GSC" + b"\0" * 12)
        f = BD.check_gscc(self.root)[0]
        self.assertEqual(f.kind, "INTERNAL")
        self.assertEqual(len(f.evidence), 1)
        self.assertIn("old.gscc", f.evidence[0])

    def test_unnamed_gscc_flagged(self):
        """12-06 live: a .gscc built without --name has a zero name hash; Kronos logs link failed (-2) and stops
        linking every later mod (no status log, no start room). Must read RED before it is installed again."""
        make_game(self.root, {}, mods=["m"])
        c = self.root / "cod25/kronos/mods/m/scripts/compiled"
        (c / "noname.gscc").write_bytes(b"\x1aGSC\r\n\0\0" + b"\0" * 8)
        f = BD.check_gscc(self.root)[0]
        self.assertEqual((f.kind, f.severity), ("INTERNAL", "RED"))
        self.assertIn("script-name hash is zero", f.evidence[0])
        self.assertIn("--name custom_scripts", f.fix)

    def test_disabled_mod_scripts_are_ignored(self):
        make_game(self.root, {"m": False}, mods=["m"])
        (self.root / "cod25/kronos/mods/m/scripts/compiled/old.gscc").write_bytes(b"\x19GSC")
        self.assertEqual(BD.check_gscc(self.root)[0].kind, "OK")

    def test_mapname_without_fallback(self):
        make_game(self.root, {}, mods=["a", "b"])
        (self.root / "cod25/kronos/mods/a/scripts/x.gsc").write_text('if (getdvar(@"mapname") == "zm_x") {}')
        (self.root / "cod25/kronos/mods/b/scripts/y.gsc").write_text(
            'mn = getdvar(@"mapname", ""); if (mn == "") mn = level.script;')
        f = BD.check_mapname(self.root)[0]
        self.assertEqual(len(f.evidence), 1)
        self.assertIn("x.gsc", f.evidence[0])

    def test_default_package_dir_picks_newest_real_package(self):
        r = Path(self._td.name) / "staging"
        for n in ("old", "new"):
            (r / n / "_compiled").mkdir(parents=True)
            (r / n / "_compiled" / "asset-package.json").write_text("{}")
        import os, time
        os.utime(r / "old/_compiled/asset-package.json", (time.time() - 100, time.time() - 100))
        with mock.patch.object(BD, "LEGACY_PACKAGE_DEFAULT", r / "missing"):
            self.assertEqual(BD.default_package_dir([r]), r / "new" / "_compiled")
            self.assertEqual(BD.default_package_dir([r / "nothing"]), r / "missing")

    def pkg(self, folder, script, text, gscc=b"\x1aGSC" + b"\0" * 12):
        m = Path(self._td.name) / "pkg" / "files" / "mods" / folder
        (m / "scripts" / "compiled").mkdir(parents=True)
        (m / "mod.json").write_text(json.dumps({"name": folder, "type": "script"}), encoding="utf-8")
        (m / "scripts" / (script + ".gsc")).write_text(text, encoding="utf-8")
        if gscc is not None:
            (m / "scripts" / "compiled" / (script + ".gscc")).write_bytes(gscc)
        return Path(self._td.name) / "pkg"

    GOOD = ('autoexec bw_x_init() { mn = getdvar(@"mapname", ""); if (mn == "") mn = level.script;\n'
            ' if (mn != "zm_sat_firefly") return; }\n')

    def test_package_like_kino_passes(self):
        fs = BD.check_hybrid_package(self.pkg("blackwing_giant", "zm_blackwing_giant", self.GOOD))
        self.assertEqual([f.kind for f in fs], ["OK"])
        self.assertIn("needs a live test", fs[0].detail)        # static pass never claims gameplay

    def test_package_overwriting_another_maps_folder_is_red(self):
        fs = BD.check_hybrid_package(self.pkg("blackwing_kino", "zm_blackwing_giant", self.GOOD))
        self.assertTrue(any(f.id.startswith("pkg.folder") and f.severity == "RED" for f in fs))

    def test_package_without_autoexec_or_bo7_host_is_red(self):
        fs = BD.check_hybrid_package(self.pkg("blackwing_giant", "zm_blackwing_giant",
                                              'universal_gameplay_main() { x = "zm_factory"; p.zombie_score = 1; }'))
        ids = {f.id.split(":")[0] for f in fs if f.kind == "INTERNAL"}
        self.assertTrue({"pkg.entry", "pkg.host", "pkg.api"} <= ids, ids)

    def test_package_missing_or_old_gscc_is_red(self):
        fs = BD.check_hybrid_package(self.pkg("blackwing_giant", "zm_blackwing_giant", self.GOOD, gscc=None))
        self.assertTrue(any(f.id.startswith("pkg.gscc") for f in fs))
        fs = BD.check_hybrid_package(Path(self._td.name) / "x")       # nothing there: never a false OK
        self.assertEqual((fs[0].id, fs[0].severity), ("pkg.empty", "RED"))

    def test_package_own_map_nested_layout_is_checked_not_skipped(self):
        # own_map packages nest scripts at scripts/mp/zm/maps/<map>/<map>.gsc: the doctor must FIND
        # them (not pkg.empty), must not demand a script-mod folder name or a shipped .gscc, and
        # must still enforce autoexec + host gating (own map name counts for own_map).
        m = Path(self._td.name) / "pkg2" / "files" / "mods" / "zm_nacht"
        (m / "scripts" / "mp" / "zm" / "maps" / "zm_nacht").mkdir(parents=True)
        (m / "mod.json").write_text(json.dumps(
            {"name": "zm_nacht", "type": "map", "map": {"collisiontile": "map/collisiontile_15_15.bin"}}),
            encoding="utf-8")
        good = ('autoexec bw_nacht_init() { if (getdvar(@"mapname") != "zm_nacht" '
                '&& level.script != "zm_nacht") return; }\n')
        (m / "scripts" / "mp" / "zm" / "maps" / "zm_nacht" / "zm_nacht.gsc").write_text(good, encoding="utf-8")
        fs = BD.check_hybrid_package(Path(self._td.name) / "pkg2")
        self.assertEqual([f.kind for f in fs], ["OK"], [(f.id, f.detail) for f in fs])
        # ...but a nested script without autoexec/host is still RED, not silently skipped
        (m / "scripts" / "mp" / "zm" / "maps" / "zm_nacht" / "zm_nacht.gsc").write_text(
            'helper() { p.zombie_score = 1; }\n', encoding="utf-8")
        fs = BD.check_hybrid_package(Path(self._td.name) / "pkg2")
        ids = {f.id.split(":")[0] for f in fs if f.kind == "INTERNAL"}
        self.assertTrue({"pkg.entry", "pkg.host", "pkg.api"} <= ids, ids)

    def test_support_bundle_in_one_folder_is_not_a_map_package(self):
        """blackwing_menu holds several zm_bwb_* helper bundles: they are not map scripts, so the
        map-only folder-identity and host-gating rules must not flag them."""
        m = Path(self._td.name) / "pkg3" / "files" / "mods" / "blackwing_menu"
        (m / "scripts" / "compiled").mkdir(parents=True)
        (m / "mod.json").write_text(json.dumps({"name": "Blackwing menu", "type": "ui"}), encoding="utf-8")
        for stem in ("zm_bwb_alpha", "zm_bwb_beta"):
            (m / "scripts" / (stem + ".gsc")).write_text(
                "autoexec bw_%s_init() { level thread bw_%s_main(); }\n" % (stem, stem), encoding="utf-8")
            (m / "scripts" / "compiled" / (stem + ".gscc")).write_bytes(b"\x1aGSC\r\n\0\0" + b"\xaa\x52" * 4)
        fs = BD.check_hybrid_package(Path(self._td.name) / "pkg3")
        self.assertFalse([f for f in fs if f.id.startswith(("pkg.folder", "pkg.host"))],
                         [(f.id, f.detail) for f in fs])

    def test_page_renders_every_finding(self):
        make_game(self.root, {"stock_mod_zones": False})
        fs = BD.check_game(self.root) + BD.check_independent_loading()
        page = BD.render_page(fs)
        self.assertIn("Independent BO7 loading", page)
        self.assertIn("not changed by this tool", page)

    def _log(self, text):
        (self.root / "cod25").mkdir(exist_ok=True)
        (self.root / "cod25" / "poi_reg.log").write_text(text, encoding="utf-8")

    def test_kronos_map_refusal_is_red_with_row_and_supported_route(self):
        self._log("k1 mod: native modes: start row 1000000560 (section / The Giant (Hybrid)) -> launch 1000000001 "
                  "on zm_sat_mantis\nk1 popup RequestErrorPopup: 0 | Local Zombies | The selected map was not "
                  "accepted by the native configuration.  stack traceback: [string \"x\"]\n")
        f = self.by_id(BD.check_last_start(self.root), "run.last_start")
        self.assertEqual((f.kind, f.severity), ("INTERNAL", "RED"))
        self.assertIn("row 1000000560 (The Giant (Hybrid)) -> launch 1000000001 on zm_sat_mantis", f.detail)
        self.assertIn("MAP SELECTION", f.fix)
        self.assertIn("Do not edit Kronos files", f.fix)

    def test_later_successful_match_clears_the_refusal(self):
        self._log("k1 popup RequestErrorPopup: 0 | Local Zombies | The selected map was not accepted by the native "
                  "configuration.\nsave init ok=1 slot=zm_sat_mantis load=0:1\n")
        self.assertEqual(self.by_id(BD.check_last_start(self.root), "run.last_start").kind, "OK")

    def test_no_log_gives_no_finding(self):
        self.assertEqual(BD.check_last_start(self.root), [])


    PREV = "save init ok=1 slot=zm_sat_firefly load=0:1\n"

    def test_two_maps_in_one_match_is_red(self):
        """The real 12-06 07:20 log shape: a leftover Giant arm used by the Mustafar start-room row."""
        self._log(self.PREV + "k1 mod: native modes: hybrid: handoff bwgiant=1 (read back ok)\n"
                  "k1 mod: native modes: start row 1000000550 (section / MUSTAFAR) -> launch 1000000000 on zm_sat_mantis\n"
                  "save init ok=1 slot=zm_sat_mantis load=0:2\n"
                  "k1 mod: blackwing status: bw_startroom_st = on imp_mustafar_start_zm_sat_mantis (map row bwsr=mustafar)\n")
        f = self.by_id(BD.check_match_identity(self.root), "run.match_identity")
        self.assertEqual((f.kind, f.severity), ("INTERNAL", "RED"))
        self.assertIn("The Giant (Hybrid) + Mustafar start room", f.detail)
        self.assertIn("Paradox Junction (zm_sat_mantis)", f.detail)

    def test_one_hybrid_names_its_stock_host_and_claims_no_gameplay(self):
        self._log(self.PREV + "k1 mod: native modes: hybrid: handoff bwgiant=1 (read back ok)\n"
                  "save init ok=1 slot=zm_sat_mantis load=0:2\n")
        f = self.by_id(BD.check_match_identity(self.root), "run.match_identity")
        self.assertEqual(f.severity, "GREEN")
        self.assertIn("picked BO7's own map list; BO7 host map Paradox Junction", f.detail)
        self.assertIn("not a native custom map", f.detail)
        self.assertIn("gameplay is checked separately", f.detail)

    def test_previous_match_handoffs_do_not_count(self):
        self._log("k1 mod: native modes: hybrid: handoff bwgiant=1 (read back ok)\n" + self.PREV +
                  "save init ok=1 slot=zm_sat_locust load=0:2\n")
        f = self.by_id(BD.check_match_identity(self.root), "run.match_identity")
        self.assertEqual(f.title, "Last match: stock BO7 map")
        self.assertIn("Totenreich", f.detail)

    def test_broken_enabled_lua_is_flagged_red_and_disabled_ignored(self):
        make_game(self.root, {"good_ui": True, "bad_enabled": True, "bad_disabled": False})
        mods = self.root / "cod25" / "kronos" / "mods"
        for name in ("good_ui", "bad_enabled", "bad_disabled"):
            (mods / name / "lua").mkdir(parents=True, exist_ok=True)
        (mods / "good_ui" / "lua" / "ok_post.lua").write_text("do local x = 1 end\n", encoding="utf-8")
        (mods / "bad_disabled" / "lua" / "broken_post.lua").write_text("function f()\n", encoding="utf-8")
        # Initially only good_ui + empty bad_enabled -> GREEN
        f_ok = self.by_id(BD.check_lua_syntax(self.root), "mods.lua_syntax")
        self.assertEqual((f_ok.kind, f_ok.severity), ("OK", "GREEN"))
        # Reproduce the Survival line-265 missing-end bug in bad_enabled -> INTERNAL RED
        (mods / "bad_enabled" / "lua" / "survival_post.lua").write_text(
            "local ok = pcall(function()\n  for _, x in ipairs(t) do\n    f(x)\n  end)\n",
            encoding="utf-8",
        )
        f_bad = self.by_id(BD.check_lua_syntax(self.root), "mods.lua_syntax")
        self.assertEqual((f_bad.kind, f_bad.severity), ("INTERNAL", "RED"))
        self.assertTrue(any("survival_post.lua:4" in e for e in f_bad.evidence), f_bad.evidence)

    def test_unlisted_wip_mod_flagged_and_repaired(self):
        make_game(self.root, {"blackwing_kino": True})
        wip = self.root / "cod25" / "kronos" / "mods" / "_wip_blackwing_survival_compile_tests" / "scripts"
        wip.mkdir(parents=True, exist_ok=True)
        (wip / "dummy_test.gsc").write_text("autoexec main() {}\n", encoding="utf-8")
        # Unlisted _wip_* folder defaults to enabled in Kronos -> INTERNAL RED with disable_wip repair
        f_bad = self.by_id(BD.check_unlisted_wip(self.root), "mods.unlisted_wip")
        self.assertEqual((f_bad.kind, f_bad.severity, f_bad.repair), ("INTERNAL", "RED", "disable_wip"))
        res = BD.repair(self.root, f_bad, running=lambda: False)
        self.assertTrue(res["ok"], res)
        f_ok = self.by_id(BD.check_unlisted_wip(self.root), "mods.unlisted_wip")
        self.assertEqual((f_ok.kind, f_ok.severity), ("OK", "GREEN"))


class SessionEvidenceTests(unittest.TestCase):
    RAID = "blackwing mp_zombies: direct-launching ZM: Raid (Cursed) (mp_sat_rm_raid) via Engine.ExecNow\n"
    SAVE = "save init ok=1 slot=zm_sat_firefly load=0:1\n"
    REFUSAL = ("gsc: demo.gsc unknown builtin abc\n"
               "gsc: demo.gsc not linked (unresolved imports)\n")

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.log = self.root / "cod25/poi_reg.log"
        self.log.parent.mkdir()

    def write(self, text):
        self.log.write_text(text, encoding="utf-8")

    def test_mismatched_request_names_both_maps(self):
        self.write(self.SAVE + self.RAID + self.SAVE)
        f, = BD.check_match_identity(self.root)
        self.assertEqual(f.severity, "RED")
        self.assertIsNone(f.repair)
        self.assertIn("mp_sat_rm_raid", f.detail)
        self.assertIn("zm_sat_firefly", f.detail)

    def test_most_recent_request_wins_and_publication_is_not_a_request(self):
        self.write(self.RAID + "native modes: start row 12 (section / Arena) -> launch 3 on zm_sat_firefly\n"
                   + self.SAVE)
        self.assertEqual(BD.check_match_identity(self.root)[0].kind, "OK")
        self.write(self.RAID + self.SAVE.replace("zm_sat_firefly", "mp_sat_rm_raid"))
        self.assertIn("MP Zombies mp_sat_rm_raid", BD.check_match_identity(self.root)[0].detail)
        self.write(self.RAID.replace("direct-launching", "published"))
        self.assertEqual(BD.check_last_start(self.root), [])

    def test_pending_request_does_not_change_last_recorded_match(self):
        self.write(self.SAVE + self.RAID)
        self.assertEqual(BD.check_last_start(self.root)[0].severity, "YELLOW")
        self.assertNotIn("mp_sat_rm_raid", BD.check_match_identity(self.root)[0].detail)

    def test_new_pid_and_new_match_reset_old_evidence(self):
        self.write(self.RAID + self.REFUSAL + "---- pid 234\n" + self.SAVE)
        self.assertEqual(BD.check_script_links(self.root), [])
        self.assertEqual(BD.check_match_identity(self.root)[0].kind, "OK")
        self.write(self.RAID + self.SAVE + self.SAVE)
        self.assertEqual(BD.check_match_identity(self.root)[0].kind, "OK")

    def test_verbose_hud_does_not_hide_startup_failures(self):
        self.write(self.REFUSAL + self.RAID + self.SAVE + "unrelated HUD message\n" * 40000)
        self.assertEqual(BD.check_script_links(self.root)[0].severity, "RED")
        self.assertEqual(BD.check_match_identity(self.root)[0].severity, "RED")

    def test_refused_direct_launch_is_not_cleared_by_empty_slot(self):
        self.write("native modes: start row 12 (section / Arena) -> launch 3 on zm_sat_firefly\n"
                   + self.SAVE + self.RAID + "RequestErrorPopup: 0 | Local Zombies | map was not accepted\n"
                   + "save init ok=1 slot=zmsave_none_slot load=zmsave_none_load\n")
        f, = BD.check_last_start(self.root)
        self.assertEqual(f.severity, "RED")
        self.assertIn("mp_sat_rm_raid", f.detail)
        self.assertNotIn("Arena", f.detail)

    def test_none_slot_is_not_a_host(self):
        self.write(self.RAID + "save init ok=1 slot=zmsave_none_slot load=zmsave_none_load\n")
        self.assertEqual(BD.check_match_identity(self.root), [])
        self.assertEqual(BD.check_last_start(self.root)[0].severity, "YELLOW")

    def test_script_refusal_dedup_and_recovery(self):
        self.write(self.REFUSAL * 2 + "gsc: link good.gscc -> 0\ngsc: link bad.gscc -> -2\n")
        f, = BD.check_script_links(self.root)
        self.assertEqual((f.severity, len(f.evidence), f.repair), ("RED", 2, None))
        self.assertIn("unknown builtin abc", f.detail)
        self.assertIn("bad.gscc", f.detail)
        self.assertNotIn("good.gscc", f.detail)
        self.write(self.REFUSAL + "gsc: link demo.gsc -> 0\n")
        self.assertEqual(BD.check_script_links(self.root), [])


class FrameEvidenceTests(unittest.TestCase):
    def setUp(self):
        import hashlib
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = make_game(Path(td.name), mods=("blackwing_own_maps", "tile"))
        mods = self.root / "cod25/kronos/mods"
        self.script = mods / "blackwing_own_maps/scripts/zm_blackwing_own_maps.gsc"
        self.content = ('bw_m2_set()\n{\n    level.bw_nt_dz = 4300;\n'
                        '    level.bw_kib_o = (110, 220, 796);\n'
                        '    level.bw_m_c = (10, 20, 6);\n    level.bw_m_tiles = "tile";\n}\n')
        self.script.write_text(self.content)
        self.collision = mods / "tile/mod.ff"
        self.collision.write_bytes(b"synthetic")
        (mods / "tile/build_report.json").write_text(json.dumps({
            "at": [100, 200, 5090], "sha256": hashlib.sha256(b"synthetic").hexdigest()}))

    def test_unraised_and_raised(self):
        f, = BD.check_collision_frames(self.root)
        self.assertEqual((f.severity, f.repair), ("RED", None))
        self.assertIn("4300.0", f.detail)
        self.script.write_text(self.content.replace("796", "796 + level.bw_nt_dz"))
        self.assertEqual(BD.check_collision_frames(self.root), [])

    def test_disabled_package_ignored(self):
        (self.root / "cod25/kronos/mods.json").write_text('{"enabled":{"tile":false}}')
        self.assertEqual(BD.check_collision_frames(self.root), [])

    def test_unknown_expression_or_stale_report_is_inconclusive(self):
        self.script.write_text(self.content.replace("796", "height()"))
        self.assertEqual(BD.check_collision_frames(self.root)[0].severity, "YELLOW")
        self.script.write_text(self.content)
        self.collision.write_bytes(b"changed")
        self.assertEqual(BD.check_collision_frames(self.root)[0].severity, "YELLOW")


class OwnerApprovedWindowTests(BlockerDoctorTests):
    """Claude 4 12-06: an owner-approved SMZ window must not be auto-repaired; outside it the RED + repair remain."""

    def _win(self, active):
        import time
        return {"active": active, "until": time.time() + 600, "smz": True}

    def test_provenance_reports_hash_and_no_cert_table(self):
        g = make_game(self.root, proxy=True)
        q = BD.dll_provenance(g / "cod25" / "d3dcompiler_47.dll", backup_globs=())
        self.assertEqual(len(q["sha256"]), 64)
        self.assertEqual(q["backup_matches"], [])
        self.assertFalse(q["smz_loader_strings"])

    def test_unapproved_proxy_stays_red_with_repair(self):
        g = make_game(self.root, proxy=True)
        with mock.patch.object(BD, "_owner_window", return_value=self._win(False)):
            f = self.by_id(BD.check_unsigned_loader(g), "cfg.proxy")
        self.assertEqual((f.severity, f.repair), ("RED", "proxy_quarantine"))

    def test_approved_smz_is_yellow_and_has_no_repair(self):
        g = make_game(self.root, enabled={"stock_mod_zones": True})
        with mock.patch.object(BD, "_owner_window", return_value=self._win(True)):
            f = self.by_id(BD.check_unsigned_loader(g), "cfg.smz")
        self.assertEqual((f.severity, f.repair), ("YELLOW", None))

    def test_the_loader_is_never_repaired_away_under_maps_that_need_it(self):
        g = make_game(self.root, enabled={"stock_mod_zones": True, "bw_own_map": True}, mods=["stock_mod_zones", "bw_own_map"], proxy=True)
        with mock.patch.object(BD, "_owner_window", return_value=self._win(False)):
            old = BD.check_unsigned_loader(g)                                 # made before the pack was there
            (g / "cod25/kronos/mods/bw_own_map/mod.ff").write_bytes(b"x")
            for fid in ("cfg.smz", "cfg.proxy"):
                f = self.by_id(BD.check_unsigned_loader(g), fid)
                self.assertEqual((f.severity, f.repair), ("RED", None))       # still said, nothing to press
                self.assertIn("bw_own_map", f.detail)
                self.assertFalse(BD.repair(g, self.by_id(old, fid), running=lambda: False)["ok"])
            self.assertTrue(BD._enabled_map(g)["stock_mod_zones"])
            self.assertTrue((g / "cod25" / "d3dcompiler_47.dll").is_file())
            BD._set_enabled(g, "bw_own_map", False)                           # pack off: the repair is offered again
            self.assertEqual(self.by_id(BD.check_unsigned_loader(g), "cfg.proxy").repair, "proxy_quarantine")

    def test_unapproved_smz_stays_red(self):
        g = make_game(self.root, enabled={"stock_mod_zones": True})
        with mock.patch.object(BD, "_owner_window", return_value=self._win(False)):
            f = self.by_id(BD.check_unsigned_loader(g), "cfg.smz")
        self.assertEqual((f.severity, f.repair), ("RED", "smz_off"))


if __name__ == "__main__":
    unittest.main()
