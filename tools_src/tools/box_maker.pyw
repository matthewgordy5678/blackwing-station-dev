"""Blackwing Mystery Box Maker -> now the MYSTERY BOX tab of the Blackwing Gun Tool (12-01 owner: "put it under gun
tool"). This file only opens the Gun Tool (tools\\weapon_maker.pyw) on that tab. Engine: tools\\box_maker_core.py.
"""
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if __name__ == "__main__":
    sys.argv = [os.path.join(HERE, "weapon_maker.pyw"), "--tab", "box"]
    runpy.run_path(os.path.join(HERE, "weapon_maker.pyw"), run_name="__main__")
