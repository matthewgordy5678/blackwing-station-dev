"""Reusable source inventory adapter for bosses and boss phases."""
from ._base import ModuleSpec

SPEC = ModuleSpec("boss", frozenset({
    "outbreak_boss_waves", "outbreak_boss_attacks", "outbreak_boss_headbars", "outbreak_droideka",
}))
