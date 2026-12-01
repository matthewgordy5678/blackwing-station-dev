"""Pick Imported Map - double-click window for tools/map_pick.py (lobby map picker, 12-01). No console."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import map_pick  # noqa: E402

if __name__ == "__main__":
    map_pick.open_window(None)
