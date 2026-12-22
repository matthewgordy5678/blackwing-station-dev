"""Pick Imported Map - double-click window for tools/map_pick.py (lobby map picker, 12-01). No console."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import map_pick  # noqa: E402

if __name__ == "__main__":
    map_pick.open_window(None)
