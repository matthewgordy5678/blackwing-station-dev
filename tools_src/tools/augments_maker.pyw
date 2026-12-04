"""Blackwing Perk / Augment Maker - the same window as perk_maker.pyw (perks, ammo mods, field upgrades). Kept as a second name."""
import os
import runpy

runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "perk_maker.pyw"), run_name="__main__")
