"""Reusable source inventory adapter for traps and environmental hazards."""
from ._base import ModuleSpec

SPEC = ModuleSpec("trap", frozenset({
    "_zm_traps", "_zm_trap_electric", "_zm_trap_fire",
    "outbreak_traps", "outbreak_trapmaster", "outbreak_trapmaster_ours",
}))
