"""Blackwing All Tools: every tool with a window, in one window (12-27, owner: "put the rest of my tools inside this launcher").
Each opens as a page and stays its own program (bw_studio_host.py). The lists of the Map Studio and the Character Studio are read from them, the other tools are named
here, and a tool nobody named yet is found by itself and stands under "More tools": nothing can be forgotten."""
import os
import sys

if __name__ == "__main__":
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
    except Exception:  # noqa: BLE001 - it also works without it
        pass
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if __name__ == "__main__":
    import bw_real_python
    bw_real_python.ensure(__file__)
    try:
        import bw_ui
        bw_ui.install("All Tools")
    except Exception:  # noqa: BLE001 - said in main()
        pass
import bw_tool_catalog as catalog
import bw_studio_host as H  # noqa: E402

FIRST = [
    ("Start here", "the big ones", [
        ("bw_take_all", "Take Everything", "Copies maps, guns, characters and sounds out of your games", 0xE896, "extract export"),
        ("bw_one_click", "One-Click Map", "Convert maps, check props and upgrade lighting, textures and color", 0xE8B0, "port install"),
        ("bw_put_into_bo7", "Put Into BO7", "Finished updates: put them in or take them out again", 0xE898, "install undo"),
        ("bw_map_picker", "Map Picker", "Which map the lobby starts", 0xE768, "choose lobby"),
        ("kronos_merge", "Kronos Merge", "Adds a mod that somebody sent you", 0xE8F4, "friend mod"),
        ("weapon_maker", "Weapon Tool", "Every gun: look at it, put it in, take it out", 0xE8D7, "gun weapon box camo"),
        ("bw_character_studio", "Character Studio", "Your operators, zombies and their movement", 0xE77B, "hero operator"),
        ("bw_map_studio", "Map Studio", "All map tools in one window", 0xE707, "map"),
    ]),
]
OTHERS = [
    ("Perks, points and rounds", "", [
        ("perk_maker", "Perk Maker", "Perks, ammo mods and field upgrades", 0xE945, "augment"),
        ("perk_machine_maker", "Perk Machines", "The machines: place, look and price", 0xE7F4, "machine"),
        ("powerup_maker", "Power-Ups", "Max Ammo, Nuke and your own ones", 0xE945, "drop"),
        ("gum_maker", "GobbleGums", "Gums and what they do", 0xE734, "gum"),
        ("economy_maker", "Points and Prices", "What everything costs and pays", 0xE8D0, "economy"),
        ("workbench_maker", "Workbench", "What can be built at the bench", 0xE90F, "craft"),
        ("relic_maker", "Relics", "Relics and their rules", 0xE734, "relic"),
        ("battlepass_maker", "Battle Pass (legacy)", "Tiers and rewards (legacy — Pass removed from BO7 menu 12-28)", 0xE8D7, "tier legacy"),
    ]),
    ("Modes, screen and sound", "", [
        ("mode_maker", "Mode Maker", "Make and change game modes", 0xE7FC, "mode"),
        ("hud_maker", "HUD Maker", "Move and change the pieces on your screen", 0xE7F4, "hud"),
        ("menu_maker", "Menu Maker", "Change the mod menu in the game", 0xE700, "menu"),
        ("sound_maker", "Music & Sound", "Music and sounds of the game", 0xE8D6, "music audio"),
        ("text_maker", "Text Maker", "Every name and text the player reads", 0xE8D2, "words"),
    ]),
    ("Test and repair", "", [
        ("match_report", "Match Report", "After a match: pictures of your video and what did not work", 0xE9D9, "video evidence report"),
        ("playtest_center", "Playtest Center", "Test packages: put in, play, take out", 0xE768, "test"),
        ("playtest_helper", "Play Test Helper", "What to try next in a match", 0xE897, "test"),
        ("playtest_datacenter", "Play Test Data", "What the tests so far have shown", 0xE9D9, "evidence"),
        ("test_ride", "Test Ride", "Record a map test after you approve the launch", 0xE823, "offline playtest"),
        ("auto_tester", "Overnight Test", "Tests all maps by itself. It starts BO7 when you say so", 0xE823, "auto"),
        ("test_everything", "Test Everything", "Checks every tool and every script", 0xE73E, "check"),
        ("log_doctor", "Log Doctor", "Says in plain words what went wrong", 0xE9D9, "log error"),
        ("studio_health", "Studio Health", "Is every tool all right?", 0xE95E, "health"),
        ("change_guard", "Change Guard", "What changed in the game's mods", 0xE72E, "safe"),
        ("backup_manager", "Backup Manager", "Every backup, and how to go back to it", 0xE777, "undo restore"),
    ]),
    ("Share and workshop", "for making releases, and for experts", [
        ("release_maker", "Release Maker", "One click to a zip for friends", 0xE8DE, "zip friends"),
        ("client_builder", "Client Builder", "Builds the package for another PC", 0xE977, "friends"),
        ("asset_browser", "Asset Browser", "Look through everything taken out of the games", 0xE721, "files"),
        ("bo7_asset_compiler", "Asset Compiler", "Turns models and pictures into BO7 files", 0xE909, "compile"),
        ("bo7_runtime_loader", "Runtime Loader", "What BO7 loads, and when", 0xE943, "loader"),
        ("gsc_bundler", "Script Bundler", "Packs the scripts the game loads", 0xE943, "gsc"),
        ("agent_board", "Agent Board", "Who of the helpers works on what", 0xE716, "ai agents"),
        ("blackwing_control_panel", "Control Panel", "The switches of the mod", 0xE713, "settings"),
        ("blackwing_studio", "Blackwing Studio", "The old list of tools", 0xE71D, "list"),
    ]),
]
# not a tool of their own: a second name of another window, a button of the Overnight Test
NOT = {"augments_maker", "box_maker", "bw_hand_button", "bw_all_tools"}
BESIDE = {"bw_character_studio", "bw_map_studio", "blackwing_studio", "auto_tester", "test_ride"}         # windows full of pages, and the one that asks Windows for more rights


def groups():
    sections, beside, errors = catalog.discover(H.tools_dir(), FIRST, OTHERS, hide=NOT)
    for error in errors:
        print(error)
    return sections, beside | BESIDE


class App(H.Host):
    def __init__(self, root, pick=""):
        g, beside = groups()
        super().__init__(root, "All Tools", g,
                         "Every tool in one window — Map Studio, Character Studio and single tools. Search or check External Tools.",
                         pick, beside, gold={t[0] for t in FIRST[0][2]})


if __name__ == "__main__":
    H.main("All Tools", App)
