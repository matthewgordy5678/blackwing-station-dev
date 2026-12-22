"""Blackwing Mystery Box Maker -> now the MYSTERY BOX tab of the Blackwing Weapon Tool (12-01 owner: "put it under gun
tool"). This file only opens the Weapon Tool (tools\\weapon_maker.pyw) on that tab. Engine: tools\\box_maker_core.py.
"""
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
    sys.argv = [os.path.join(HERE, "weapon_maker.pyw"), "--tab", "box"]
    runpy.run_path(os.path.join(HERE, "weapon_maker.pyw"), run_name="__main__")
