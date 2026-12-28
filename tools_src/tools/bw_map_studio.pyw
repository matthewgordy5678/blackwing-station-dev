"""Blackwing Map Studio: every map tool in one window.

The first page shows all of them, in the order you need them: make a map, bring one over, check it, play it. A click opens a tool as a
page of this window; it stays open while you use the next one (bw_studio_host.py)."""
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
        bw_ui.install("Map Studio")
    except Exception:  # noqa: BLE001 - said in main()
        pass
import bw_studio_host as H  # noqa: E402

# key = the file in tools/ (without .pyw), name, one line, sign (Segoe MDL2 Assets), more words for the search
GROUPS = [
    ("Make a map", "from an empty floor to rooms, doors and traps", [
        ("map_maker", "Map Maker", "Rooms, walls, doors, buys, spawns: top view", 0xE707, "new wizard import build"),
        ("studio_2d3d", "2D / 3D Studio", "Draw a map from above, see it in 3D", 0xF158, "designer editor"),
        ("door_debris_maker", "Doors & Debris", "Every door and pile: price, rooms, order", 0xE785, "price"),
        ("trap_maker", "Traps", "Electric, fire and spinning traps", 0xE945, "electric fire"),
        ("fx_lighting_maker", "FX & Lighting", "Mood, lamps, effects and room sound", 0xE706, "light mood fog sound"),
        ("minimap_maker", "Minimap Maker", "BO7 tactical & Star Wars holo minimaps for every map", 0xE707, "minimap radar hud starwars bo7"),
        ("ee_maker", "Easter Eggs", "Quest steps and boss fights without code", 0xE8D7, "quest boss"),
        ("texture_tool", "Textures", "Turn pictures into game textures", 0xE8B9, "picture image"),
        ("model_viewer", "Model Viewer", "Look at a converted model from all sides", 0xE7B3, "3d mesh"),
    ]),
    ("Bring a map over", "from Black Ops III and other games into BO7", [
        ("bw_take_all", "Take Everything", "Copies maps, guns, characters and sounds out of your games", 0xE896, "extract export all"),
        ("bw_one_click", "One-Click Map", "Convert maps, check props and upgrade lighting, textures and color", 0xE8B0, "port install convert undo"),
        ("map_copier", "Map Copier", "Add a map from your BO3, share with a friend", 0xE8C8, "friend share custom"),
        ("bw_universal_port", "Universal Port", "A map, gun or character of any game into one BO7 folder", 0xE898,
         "unreal unity source blender gltf fbx obj ghosts extinction husky greyhound"),
        ("bo3_asset_port", "BO3 Asset Port", "Find the BO7 way for a BO3 asset", 0xE8AB, "model texture stand-in"),
        ("cod_clipboard", "Copy & Paste", "Copy in one COD, paste in another", 0xE77F, "clipboard"),
        ("bw_universal_converter", "Universal Converter", "Convert whole maps and see the proof", 0xE8AF, "verify preset"),
        ("bo3_to_bo7_offline_converter", "Offline Converter", "A checked bundle of BO3 world assets", 0xE74E, "bundle"),
        ("asset_hub", "Asset Import Hub", "Bring in models you already exported", 0xE896, "frosty greyhound import"),
    ]),
    ("Check it", "find what is wrong before you play", [
        ("map_port_readiness", "Port Readiness", "What a map still needs, step by step", 0xE9D5, "missing ready"),
        ("bo3_map_checker", "BO3 Map Checker", "Reads a BO3 project and lists its faults", 0xE721, "errors gdt zone"),
        ("map_budget", "Map Budget", "How much still fits into the game", 0xE9D9, "limit script entities"),
        ("bw_visual_fidelity", "Side by Side", "Compare pictures of BO3 and BO7", 0xE7C5, "visual screenshot"),
        ("match_report", "Match Report", "After a match: video frames and what failed", 0xE9D9, "video evidence report"),
        ("bw_fidelity_report", "Fidelity Report", "How close each map is to the real one", 0xE9F9, "report"),
    ]),
    ("Play it", "", [
        ("bw_put_into_bo7", "Put Into BO7", "Install or undo finished map updates", 0xE898, "install undo update"),
        ("bw_map_picker", "Map Picker", "Choose which imported map the lobby starts", 0xE768, "lobby choose pick"),
        ("map_pick", "Quick Map Pick", "Quick lobby picker (legacy companion to Map Picker)", 0xE768, "lobby choose legacy"),
        ("map_test_tools", "Map Tests", "Test a map in BO7 and read the result", 0xE9A1, "test run nav"),
    ]),
    ("Workshop", "single steps and test pieces, for experts", [
        ("custom_ff_maker", "Custom FF Maker", "Checks a game file package", 0xE7B8, "fastfile zone"),
        ("native_asset_bridge", "Asset Bridge", "Which game functions are there (looks only)", 0xE71B, "native"),
        ("bo7_model_loader_bridge", "Model Loader Check", "Dry run for one model", 0xE943, "loader"),
        ("bo7_world_compiler", "World Compiler", "Builds the world part", 0xE909, "compile"),
        ("bo7_gameplay_compiler", "Gameplay Compiler", "Builds doors, spawns and buys", 0xE7FC, "compile"),
        ("barrel_writer_studio", "Barrel: Writer", "Test piece: writes the Harvest barrel", 0xE70F, "harvest prop"),
        ("barrel_validate_studio", "Barrel: Checker", "Test piece: checks the package", 0xE73E, "harvest prop"),
        ("prop_preview", "Barrel: Preview", "Test piece: opens in the browser", 0xE774, "harvest prop browser"),
    ]),
]
# these show a page in the web browser or a short box and close again: they are started beside the window
BESIDE = {"bw_fidelity_report", "prop_preview", "barrel_writer_studio", "barrel_validate_studio"}


class App(H.Host):
    def __init__(self, root, pick=""):
        super().__init__(root, "Map Studio", GROUPS, "All map tools in one window. Go from top to bottom: make a map or bring one over, "
                         "check it, play it.", pick, BESIDE, gold=("bw_one_click", "map_maker"), all_name="All map tools")


if __name__ == "__main__":
    H.main("Map Studio", App)
