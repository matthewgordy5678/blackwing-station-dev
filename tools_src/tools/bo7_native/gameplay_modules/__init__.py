"""Category adapters for reusable, evidence-gated Zombies gameplay inventories.

These adapters reuse the existing BO3-to-BO7 script compatibility analyzer.
They are an offline compatibility layer, not a claim that a category is live in
BO7. A function is translated only when the shared catalog carries evidence and
a regression fixture.
"""
from pathlib import Path
from typing import Iterable

from ._base import analyze_module
from .trap import SPEC as TRAP
from .special_round import SPEC as SPECIAL_ROUND
from .boss import SPEC as BOSS
from .song import SPEC as SONG
from .easter_egg_step import SPEC as EASTER_EGG_STEP

MODULES = (TRAP, SPECIAL_ROUND, BOSS, SONG, EASTER_EGG_STEP)


def analyze_gameplay_modules(source_paths: Iterable[Path], catalog_path=None, api_db_path=None) -> dict:
    """Build category reports from explicitly supplied, editable GSC sources."""
    paths = [Path(p) for p in source_paths]
    return {
        "schema": "blackwing_gameplay_module_audit/1",
        "runtime_verified": False,
        "modules": [analyze_module(spec, paths, catalog_path, api_db_path) for spec in MODULES],
    }


__all__ = ["MODULES", "analyze_gameplay_modules"]
