"""ownart_switch.py on | off | status - the OWN ART test for the next BO7 start (BO7 must be closed).

on  = 1. our model pictures (data/ownart/bw_oa_*.png) go into the mod's images folder,
      2. the test textures of bo3_asset_port.py (own pattern on a BO7 object) are installed,
      3. zm_blackwing_ownart.gsc pins two pictures of our model in front of the host.
off = takes all of it out again. The pictures show game art: they are never part of a release.
"""
import glob
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bw_paths  # noqa: E402

STORE = os.path.join(bw_paths.kronos(), "blackwing_ownart", "settings.json")
PICS = os.path.join(bw_paths.workbench(), "data", "ownart")
IMAGES = os.path.join(bw_paths.kronos(), "mods", "blackwing_menu", "images")


def main(argv):
    if not argv or argv[0] not in ("on", "off", "status"):
        print(__doc__)
        return 2
    import bo3_asset_port as P
    if argv[0] != "status":
        import auto_tester_core as C
        if C.game_pids():
            print("BO7 is running: close it first, nothing was changed")
            return 1
    if argv[0] == "on":
        pics = glob.glob(os.path.join(PICS, "bw_oa_*.png"))
        if not pics:
            print("no pictures in %s (make them with own_art_pictures.py)" % PICS)
            return 1
        for p in pics:
            shutil.copy2(p, IMAGES)
        try:
            P.texture_test_install("prop")
        except RuntimeError as e:
            print("test textures: %s" % e)
        os.makedirs(os.path.dirname(STORE), exist_ok=True)
        with open(STORE, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"dvars": {}, "values": {"run": 1}, "version": 1}, fh, indent=4)
    elif argv[0] == "off":
        for p in glob.glob(os.path.join(IMAGES, "bw_oa_*.png")):
            os.remove(p)
        P.texture_test_uninstall()
        if os.path.isfile(STORE):
            os.remove(STORE)
    n = len(glob.glob(os.path.join(IMAGES, "bw_oa_*.png")))
    print("own art test: %s, %d pictures in the mod" % ("ON for the next BO7 start" if os.path.isfile(STORE) else "off", n))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
