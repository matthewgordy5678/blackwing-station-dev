"""Reusable source inventory adapter for ordered Easter egg steps."""
from ._base import ModuleSpec

SPEC = ModuleSpec("easter_egg_step", frozenset({
    "outbreak_ee_ww_steps", "outbreak_ee_credit", "outbreak_free_perk_ee", "zm_blackwing_quest",
}))
