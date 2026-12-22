"""Blackwing BO7 (Kronos) CONTROL PANEL - double-click. tkinter only.
Since 11-29 the Control Panel IS Blackwing Studio (blackwing_studio.pyw), opened on its Switches page:
every test switch with ON / OFF, release check, last test results, game log folder, plus the tool sidebar.
Switch scripts are still run as  py -3 -I <script> on|off|status ; nothing here touches a running game."""
if __name__ == "__main__":  # the shared Blackwing look (tools/bw_ui.py); off with --classic or BW_UI=0
    try:
        import bw_paths
        __file__ = bw_paths.real_file(__file__)     # in an EXE: the project's folder, not the temporary one
        import bw_ui
        bw_ui.install()
    except Exception:  # noqa: BLE001 - the tool also works without it
        pass
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if __name__ == "__main__":
    sys.argv = [os.path.join(HERE, "blackwing_studio.pyw")] + (sys.argv[1:] or ["--page", "switches"])
    runpy.run_path(sys.argv[0], run_name="__main__")
