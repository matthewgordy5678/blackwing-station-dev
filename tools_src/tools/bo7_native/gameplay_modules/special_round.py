"""Reusable source inventory adapter for special rounds."""
from ._base import ModuleSpec

SPEC = ModuleSpec("special_round", frozenset({
    "_zm_round", "outbreak_droid_round", "outbreak_roundmods", "outbreak_boss_waves",
}))
