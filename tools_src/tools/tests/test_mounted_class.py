"""Mounted class selection, map identity and offline handoff. Only synthetic folders are written."""
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import bw_class_to_game as game
import bw_game_mounts as mounts
import bw_mount_catalog as catalog

# The public tools_src mirror can run the library tests without a full Station checkout.
launcher = None
if ROOT.name != "tools_src" or (ROOT / "tools/bw_launcher_updates.py").is_file():
    loader = importlib.machinery.SourceFileLoader("mounted_class_launcher", str(ROOT / "blackwing_launcher.pyw"))
    launcher = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(launcher)


def pick(source, key):
    return {"source_game": source, "id": key}


def entry(source, key, name="Same title"):
    return {"source_game": source, "host_map_id": key, "display_name": name}


def card(key, source=None, status="source"):
    source = source or launcher.B3
    return {"key": "g:" + key, "title": "Same title", "game": source, "name": "Same title  (" + source + ")",
            "word": status, "package": "", "buttons": [{"id": "send"}], "sub": ""}


def weapon(source, key, name, state="in_game"):
    return catalog.row("weapon", source, key, name, "weapon:" + key, state)


class Library(unittest.TestCase):
    def setUp(self):
        self.manifest = {"mounts": [{"game_id": "bo2", "catalog": {"weapons": ["arc", "ARC", "blaster", "name_only"]}}],
                         "asset_bindings": [weapon("bo3", "arc", "Arc gun"), weapon("bo2", "blaster", "Beam rifle"),
                                            weapon("bo4", "other", "Other"), weapon("waw", "old", "Old"),
                                            weapon("bo2", "off", "Disabled", "pack_off")]}
        self.enabled = {g: {"weapons": g != "waw", "maps": True} for g in ("waw", "bo2", "bo3")}
        self.lib = mounts.class_library(self.manifest, self.enabled)

    def test_search_is_by_source_and_id_and_excludes_inactive_categories(self):
        rows = mounts.search_library(self.lib, "primary_weapon", "BO3 arc GUN")
        self.assertEqual([(r["game"], r["id"]) for r in rows], [("bo3", "arc")])
        self.assertEqual(len(mounts.search_library(self.lib, "secondary_weapon", "arc")), 2)
        self.assertEqual(len(mounts.search_library(self.lib, "secondary_weapon", game="bo2", include_scanned=False)), 2)
        self.assertEqual(len(mounts.search_library(self.lib, "primary_weapon")), 5)
        self.assertFalse(mounts.search_library(self.lib, "primary_weapon", "other"))
        self.assertFalse(mounts.search_library(self.lib, "primary_weapon", game="waw"))
        self.assertFalse(mounts.search_library(self.lib, "hud_theme"))

    def test_disabled_binding_or_scanned_name_cannot_resolve_to_another_games_gun(self):
        for key in ("arc", "off", "name_only"):
            lo = {"primary_weapon": pick("bo2", key), "secondary_weapon": pick("bo3", "arc"),
                  "map": pick("bo3", "zm_bw_a")}
            menu, skipped = mounts.menu_loadout(lo, self.lib)
            self.assertEqual(menu, {"secondary_weapon": pick("bo3", "arc")})
            self.assertEqual(len(skipped), 1)
            self.assertIn("primary_weapon", lo)
            self.assertIn("map", lo)

    def test_mistyped_source_and_legacy_manual_id(self):
        lo = {"primary_weapon": pick("bo3", "blaster"), "secondary_weapon": pick("bo3", "custom_gun")}
        menu, skipped = mounts.menu_loadout(lo, self.lib)
        self.assertIn("another game", skipped[0])
        self.assertEqual(menu, {"secondary_weapon": pick("bo3", "custom_gun")})

    def test_disabled_source_does_not_turn_a_known_gun_into_a_manual_id(self):
        lo = {"primary_weapon": pick("bo3", "other")}
        menu, skipped = mounts.menu_loadout(lo, self.lib, self.manifest["asset_bindings"])
        self.assertEqual(menu, {})
        self.assertIn("another game", skipped[0])

    def test_waw_catalog_and_manual_overrides(self):
        guns, omitted = catalog.guns([dict(key="t4_sample", name="Sample gun", state="in", about="Converted by you."),
                                      dict(key="t4_other", name="Other", state="in", about="Original Black Ops 3 model")])
        self.assertEqual(([r["source_game"] for r in guns], omitted), (["waw", "bo3"], 0))
        rows, left = catalog.maps([entry("waw", "zm_bw_castle"), entry("unknown", "b"), {}, None], None)
        self.assertEqual((left, rows[0]["source_game"]), (3, "waw"))
        hand = {"kind": "map", "target_slot": "  MAP:ZM_BW_CASTLE ", "source_game": "waw", "asset_id": "mine"}
        self.assertEqual(catalog.merge([hand], rows), [hand])

    def test_bad_manifest_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "mount_manifest.json"
            for bindings in ("bad", [None], [{"kind": "map"}]):
                raw = json.dumps({"asset_bindings": bindings}).encode()
                f.write_bytes(raw)
                with self.assertRaises(ValueError):
                    catalog.write(tmp, [])
                self.assertEqual(f.read_bytes(), raw)

    def test_cli_discloses_map_is_outside_picks(self):
        self.assertIn("Map", game.manual_items({"map": pick("bo3", "zm_bw_a")})[0])
        bad, data = game.plan({"loadout": {"map": "not a pick"}}, "missing")
        self.assertFalse(bad["ok"])
        self.assertIsNone(data)


@unittest.skipUnless(launcher, "Requires the complete Station launcher workbench")
class MapIdentity(unittest.TestCase):
    def test_maps_page_does_not_attach_a_different_games_folder(self):
        entries = [entry("waw", "zm_bw_sumpf")]
        rows = [{"map": "zm_sumpf", "game": launcher.B3, "title": "Shi No Numa", "state": "not converted"}]
        folder = Mock(return_value="wrong-folder")
        cards, slots = launcher.map_cards(rows, entries, folder)
        self.assertFalse(slots)
        self.assertNotIn("folder", [b["id"] for b in cards[0]["buttons"]])
        folder.assert_not_called()

    def test_duplicate_card_key_fails_closed(self):
        cards = [card("zm_collision"), card("zm_collision", "World at War")]
        self.assertEqual(launcher.class_maps([], cards), ([], {}))

    def test_two_editions_never_cross_link(self):
        entries = [entry("waw", "zm_bw_sumpf"), entry("waw", "zm_bw_nazi_zombie_sumpf")]
        cards = [card("zm_sumpf"), card("zm_nazi_zombie_sumpf", "World at War", "stopped")]
        rows, targets = launcher.class_maps(entries, cards)
        self.assertEqual(len(rows), 3)
        self.assertNotIn(("waw", "zm_bw_sumpf"), targets)
        self.assertEqual(targets["bo3", "one_click:zm_sumpf"], "zm_sumpf")
        self.assertEqual(targets["waw", "zm_bw_nazi_zombie_sumpf"], "zm_nazi_zombie_sumpf")
        self.assertEqual(rows[0]["state"], "registered_only")
        self.assertEqual(rows[1]["state"], "map_stopped")

    def test_ambiguous_mode_slots_and_unknown_game(self):
        entries = [entry("iw6", "zm_bw_mp_alien_town"), entry("iw6", "zm_bw_mp_alien_town_zm")]
        rows, targets = launcher.class_maps(entries, [card("zm_mp_alien_town", "Ghosts"), card("zm_other", "Unknown")])
        self.assertEqual([r["state"] for r in rows], ["registered_only", "registered_only", "map_source"])
        self.assertEqual(targets, {("ghosts", "one_click:zm_mp_alien_town"): "zm_mp_alien_town"})

    def test_direct_pick_continues_to_work_after_registration(self):
        rows, targets = launcher.class_maps([entry("bo3", "zm_bw_kino")], [card("zm_theater")])
        self.assertEqual(len(rows), 1)
        self.assertEqual(targets["bo3", "one_click:zm_theater"], targets["bo3", "zm_bw_kino"])
        self.assertNotIn(("bo2", "zm_bw_kino"), targets)

    def test_untrusted_target_cannot_become_an_argument(self):
        for key in ("../foreign", "--go", "zm_x --go", "x/y", ""):
            self.assertEqual(launcher.class_maps([], [card(key)]), ([], {}))


@unittest.skipUnless(launcher, "Requires the complete Station launcher workbench")
class MountedClass(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.config = mounts.merge_defaults({})
        for g in ("bo2", "bo3"):
            folder = self.base / g
            folder.mkdir()
            (folder / mounts.GAMES[g][2][0]).write_bytes(b"x")
            self.config["game_mounts"][g].update(enabled=True, install_path=str(folder))
        self.lo = {"map": pick("bo3", "zm_bw_kino"), "primary_weapon": pick("bo2", "test_gun")}
        self.preset = mounts.make_preset("Mixed", self.lo)
        a = self.app = launcher.Launcher.__new__(launcher.Launcher)
        a.root = None
        a.data = SimpleNamespace(entries=[entry("bo3", "zm_bw_kino")], config=self.config, path=lambda _: self.base)
        a.shell = SimpleNamespace(key="cac")
        a.map_card_list = [card("zm_theater"), card("zm_unrelated")]
        a.map_pick, a.mode_pick, a.entry = "zm_unrelated", None, None
        a.cac_library = mounts.class_library({}, mounts.active(self.config))
        a.cac_warn = Mock()
        a.cac_refresh, a.cac_save, a.game_told, a.say = Mock(), Mock(return_value=True), Mock(), Mock()
        a.cac_current = lambda: self.preset
        a.send_picked_map = Mock()

    def test_old_and_new_files_are_portable(self):
        path = mounts.save_preset(self.base, self.preset, self.config)
        self.assertNotIn(str(self.base).replace("\\", "\\\\"), path.read_text())
        self.assertEqual(mounts.load_preset(self.base, "Mixed"), self.preset)
        self.assertEqual(self.preset["source_mounts"], ["bo2", "bo3"])
        old = mounts.make_preset("Old", {"primary_weapon": self.lo["primary_weapon"]})
        self.assertNotIn("map", old["loadout"])
        self.assertFalse(mounts.check_preset(old, self.config))

    def test_map_toggle_rechecked_for_unnamed_class(self):
        self.preset["preset_name"] = ""
        self.config["game_mounts"]["bo3"]["asset_toggles"]["maps"] = False
        with patch.object(game, "check") as check:
            self.app.game_send()
            check.assert_not_called()
        self.assertIn("maps switched off", self.app.cac_warn.configure.call_args.kwargs["text"])
        self.app.send_picked_map.assert_not_called()

    def test_new_install_does_not_inherit_the_old_scan(self):
        manifest = mounts.build_manifest(self.config)
        old = next(m for m in manifest["mounts"] if m["game_id"] == "bo3")
        old["catalog"] = {"weapons": ["old_gun"]}
        self.assertEqual(mounts.catalog(mounts.build_manifest(self.config, manifest), "bo3"), old["catalog"])
        fresh = self.base / "new"
        fresh.mkdir()
        (fresh / "BlackOps3.exe").write_bytes(b"")
        self.config["game_mounts"]["bo3"]["install_path"] = str(fresh)
        self.assertFalse(mounts.catalog(mounts.build_manifest(self.config, manifest), "bo3"))
        self.assertTrue(mounts.catalog(manifest, "bo3"))

    def test_background_results_for_replaced_install_are_discarded(self):
        a = self.app
        a.catalog_run = object()
        a.catalog_sources = {"bo3": "previous"}
        a.mount_catalogs, a.mount_export, a.shell.console, a.fill_mounts = Mock(), Mock(), Mock(), Mock()
        with patch("asset_catalog_scanner.save") as save:
            a.catalogs_done(a.catalog_run, {"bo3": {"complete": True}}, "")
            save.assert_not_called()
        self.assertIn("folder changed", a.say.call_args.args[0])

    def test_malformed_picks_are_rejected_before_opening_the_editor(self):
        for broken in ({"map": {"id": ["x"]}}, {"operator": {"source_game": {}}},
                       {"perks": "a"}, {"perks": [3]}, {"tactical": {}}, []):
            self.assertTrue(mounts.loadout_errors(broken))

    def test_review_and_cancel_never_write(self):
        result = {"ok": True, "says": ["Primary gun: Test"], "left_out": [], "problems": []}
        with patch.object(game, "check", return_value=result) as check, patch.object(game, "send") as send, \
                patch.object(launcher.messagebox, "showinfo") as show, patch.object(launcher.messagebox, "askokcancel", return_value=False) as ask:
            self.app.game_send(review=True)
            text = show.call_args.args[1]
            self.assertIn("Primary gun: Test", text)
            self.assertIn("zm_theater", text)
            self.assertNotIn("zm_unrelated", text)
            self.assertNotIn("map", check.call_args.args[1]["loadout"])
            ask.assert_not_called()
            self.app.game_send()
            ask.assert_called_once()
            send.assert_not_called()
        self.app.cac_save.assert_not_called()
        self.app.send_picked_map.assert_not_called()
        self.assertEqual(self.app.map_pick, "zm_unrelated")

    def test_map_only_handoff_and_deferred_mode_are_bound_to_reviewed_target(self):
        self.preset = mounts.make_preset("", {"map": self.lo["map"]})
        self.app.gun, self.app.op = "hidden", {"id": 9}
        self.app.mode_pick = "hunt"
        self.app.mode_title = lambda _: "Hunt"
        self.app.send_modes = Mock()
        with patch.object(game, "check") as check, patch.object(game, "send") as send, \
                patch.object(launcher.messagebox, "askokcancel", return_value=True):
            self.app.game_send()
            check.assert_not_called()
            send.assert_not_called()
        self.app.map_pick = "another_map"
        self.app.send_modes.call_args.kwargs["then"]()
        self.app.send_picked_map.assert_called_once_with("zm_theater")

    def test_missing_map_and_failed_scan_never_send_the_old_map(self):
        self.preset = mounts.make_preset("", {"map": self.lo["map"]})
        for flag in ("game_maps_problem", "game_maps_busy"):
            setattr(self.app, flag, True)
            self.app.game_send()
            setattr(self.app, flag, False)
        self.app.map_card_list = []
        self.app.game_send()
        self.app.send_picked_map.assert_not_called()
        self.assertEqual(self.app.game_told.call_count, 3)

    def test_simple_view_review_omits_hidden_picks_without_mutating_them(self):
        self.app.easy = SimpleNamespace(simple=True)
        self.app.mode_pick = "unrelated"
        self.preset = mounts.make_preset("", {"lethal": "item"})
        with patch.object(launcher.messagebox, "showinfo") as show:
            self.app.game_send(review=True)
        self.assertIn("Lethal", show.call_args.args[1])
        self.assertNotIn("unrelated", show.call_args.args[1])
        self.assertEqual((self.app.map_pick, self.app.mode_pick), ("zm_unrelated", "unrelated"))

    def test_desktop_picker_review_export_reload_and_disable(self):
        """Exercise the actual Tk controls with isolated settings and no game process."""
        try:
            root = launcher.tk.Tk()
        except launcher.tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        root.withdraw()
        self.addCleanup(root.destroy)
        errors = []
        root.report_callback_exception = lambda _t, error, _tb: errors.append(error)
        a = self.app
        a.root, a.keep = root, Mock()
        del a.cac_current, a.cac_refresh, a.cac_save
        a.game_maps = [{"map": "zm_theater", "game": launcher.B3, "title": "Example map"}]
        cfg = self.config["game_mounts"]
        cfg["bo2"]["asset_toggles"]["hud"] = True
        manifest = mounts.build_manifest(self.config)
        manifest["asset_bindings"] = [weapon("bo2", "test_gun", "Beam Rifle"), weapon("bo3", "arc", "Arc Gun")]
        manifest["mounts"][0]["catalog"] = {"huds": ["test_hud"]}
        f = self.base / "mount_manifest.json"
        f.write_text(json.dumps(manifest))
        with patch.object(launcher, "BASE_DIR", self.base):
            a.cac_page(root).pack(fill="both", expand=True)
            root.update_idletasks()
            win = a.cac_browse("primary_weapon")
            win.results.selection_set("1")
            a.cac_refresh()
            self.assertEqual(win.results.selection(), ("1",))
            win.destroy()
            a.cac_vars["map"][0].set("bo3")
            a.cac_vars["map"][1].set("one_click:zm_theater")
            a.cac_refresh()
            self.assertEqual(a.cac_current()["loadout"]["map"], pick("bo3", "zm_bw_kino"))
            self.assertNotEqual(a.cac_states["map"].cget("text"), "Unavailable")
            for slot, query, source, key in (("map", "bo3 kino", "bo3", "zm_bw_kino"),
                                             ("primary_weapon", "beam", "bo2", "test_gun"),
                                             ("secondary_weapon", "arc", "bo3", "arc"),
                                             ("hud_theme", "test_h", "bo2", "test_hud")):
                win = a.cac_browse(slot)
                win.query.set("no matches here")
                self.assertTrue(win.pick.instate(["disabled"]))
                win.query.set(query)
                self.assertEqual(len(win.rows), 1)
                win.pick.invoke()
                self.assertEqual(a.cac_current()["loadout"][slot], pick(source, key))
            a.cac_name.set("Example")
            before = a.cac_current()
            result = dict(ok=True, says=["Primary gun: Beam"], left_out=["Secondary", "HUD"], problems=[])
            with patch.object(game, "check", return_value=result), patch.object(game, "send") as send, \
                    patch.object(launcher.messagebox, "showinfo") as info:
                a.cac_review.invoke()
                self.assertIn("Example map", info.call_args.args[1])
                send.assert_not_called()
            a.keep.assert_not_called()
            a.send_picked_map.assert_not_called()
            self.assertFalse(mounts.list_presets(self.base))
            a.cac_export.invoke()
            a.cac_change_source("primary_weapon")
            self.assertEqual(a.cac_current()["loadout"]["primary_weapon"], pick("bo2", "test_gun"))
            a.cac_vars["primary_weapon"][0].set("bo3")
            a.cac_change_source("primary_weapon")
            self.assertFalse(a.cac_vars["primary_weapon"][1].get())
            a.cac_load()
            self.assertEqual(a.cac_current()["loadout"], before["loadout"])
            cfg["bo3"]["asset_toggles"]["maps"] = False
            a.cac_refresh()
            a.cac_load()
            self.assertIn("maps switched off", a.cac_warn.cget("text"))
            self.assertEqual(a.cac_states["map"].cget("text"), "Source off")
            self.assertFalse(errors)


if __name__ == "__main__":
    unittest.main()
