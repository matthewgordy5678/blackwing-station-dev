"""bw_target.py - shared build-target abstraction for Blackwing dual-target tools.

Every dual-target Blackwing tool takes ``--target bo7|bo3`` with default ``bo7``,
so existing behaviour is byte-identical unless the flag is passed.

Targets
-------
bo7  Blackwing today: the Kronos launcher loads GSC scripts (at most 64 custom
     scripts per match), UI Lua, new UI pictures and sounds. Kronos CANNOT load
     new models, materials or world textures (repo fact, MEMORY.md / 2026-12-01).
bo3  Blackwing under BO3 Mod Tools, which OFFICIALLY allow custom models.
     BO3 needs BO3 GSC/CSC + Lua built with the Mod Tools linker, Radiant
     map/prefab files, GDT entries, xmodels, images and sound aliases.

Grounding rules (do not weaken them)
------------------------------------
* A rule is only stated as proven when the dev repo (HEAD 4f62359) or the
  recorded project memory proves it. Anything else is labelled UNKNOWN /
  PROPOSED-NOT-VERIFIED in the spec's ``notes`` and in ``provenance``.
* The BO7 64-script cap is proven (Kronos links at most 64 custom GSC
  scripts/match; script 65+ is dropped silently). No equivalent cap for BO3
  is proven anywhere in the repo: ``script_cap`` is None for bo3 and the
  note says so. Do NOT invent a BO3 cap.
* BO3 GSC dialect details beyond "GSC/CSC + Lua via the Mod Tools linker"
  are NOT proven in the repo and are labelled unknown, not guessed.

Usage (for tool authors)::

    import bw_target
    parser = argparse.ArgumentParser(...)
    bw_target.add_target_arg(parser)          # --target bo7|bo3, default bo7
    args = parser.parse_args()
    spec = bw_target.validate_target(args.target)   # raises ValueError if unknown
    if spec.name == "bo3":
        ...  # BO3-only path
    # bo7 path runs exactly as before the flag existed

Stdlib only, Python 3.12. Offline. No game, launcher or binary interaction.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field

__all__ = [
    "DEFAULT_TARGET",
    "TARGETS",
    "TargetSpec",
    "UnknownTargetError",
    "validate_target",
    "add_target_arg",
    "parse_target_args",
    "target_names",
    "describe",
]

DEFAULT_TARGET = "bo7"

# Provenance strings point at the evidence for each rule so a later reader can
# re-check instead of trusting this file. "repo:<path>@4f62359" = the dev repo
# at HEAD commit 4f62359; "memory:2026-12-01" = the recorded project memory.
_REPO = "repo:tools_src/tools/{}@4f62359"


@dataclass(frozen=True)
class TargetSpec:
    """One build target and what the repo actually proves about it."""

    name: str
    # Max custom scripts per match. None = no cap is proven for this target.
    script_cap: int | None
    script_cap_proven: bool
    script_cap_note: str
    gsc_dialect: str
    gsc_dialect_proven: bool
    # Output formats a tool for this target produces.
    output_formats: tuple[str, ...]
    # What the target's loader can load. False = proven CANNOT.
    can_load_models: bool
    can_load_materials: bool
    can_load_world_textures: bool
    can_load_scripts: bool
    can_load_sounds: bool
    can_load_ui_pictures: bool
    notes: tuple[str, ...] = ()
    provenance: tuple[str, ...] = ()


TARGETS: dict[str, TargetSpec] = {
    "bo7": TargetSpec(
        name="bo7",
        script_cap=64,
        script_cap_proven=True,
        script_cap_note=(
            "Kronos links at most 64 custom GSC scripts per match; script 65+ "
            "is dropped without any log line (tester_one_map fix, 2026-12-01)."
        ),
        gsc_dialect="Kronos GSC (BO7 Zombies, loaded from kronos\\mods)",
        gsc_dialect_proven=True,
        output_formats=("gsc", "lua-ui", "png-picture", "sound"),
        can_load_models=False,
        can_load_materials=False,
        can_load_world_textures=False,
        can_load_scripts=True,
        can_load_sounds=True,
        can_load_ui_pictures=True,
        notes=(
            "BO7 cannot load new models, materials or world textures; BO3 maps "
            "come over as layout + gameplay only, with look-alike pieces.",
            "Sound memory is FULL (~2 s free); new sounds must fit that budget.",
            "Model loading in BO7 needs a loader built into Kronos (or official "
            "BO7 mod tools) - not a third-party injector; see the Kronos "
            "model-loading request (kronos_model_loading_request.md).",
        ),
        provenance=(
            "memory:2026-12-01",
            _REPO.format("bo7_test_runner.py"),
            _REPO.format("model_convert.py"),
        ),
    ),
    "bo3": TargetSpec(
        name="bo3",
        script_cap=None,
        script_cap_proven=False,
        script_cap_note=(
            "UNKNOWN: no script cap for BO3 is proven anywhere in the repo. "
            "BO3 has no Kronos, so the 64-script Kronos cap does not apply; "
            "whether the BO3 Mod Tools / linker impose their own cap is "
            "unproven - do not assume 64, do not assume unlimited."
        ),
        gsc_dialect="BO3 GSC/CSC + Lua, built with the BO3 Mod Tools linker",
        gsc_dialect_proven=False,
        output_formats=("gsc-bo3", "csc-bo3", "lua-bo3", "gdt", "xmodel-ref",
                        "radiant-map", "radiant-prefab", "image", "sound-alias"),
        can_load_models=True,
        can_load_materials=True,
        can_load_world_textures=True,
        can_load_scripts=True,
        can_load_sounds=True,
        can_load_ui_pictures=True,
        notes=(
            "BO3 Mod Tools OFFICIALLY allow custom models - the key difference "
            "from BO7. This is the reason a BO3 target exists at all.",
            "BO3 output formats are PROPOSED-NOT-VERIFIED except where a repo "
            "tool proves a field: only GDT colorMap (material) and baseImage "
            "(image) are confirmed, by bo3_gdt_textures.py. Every other BO3 "
            "format detail (xmodel file layout, GDT normal/specular/emissive "
            "field names, sound-alias syntax, Radiant file syntax) is "
            "unproven and must be labelled so, never guessed.",
            "BO3 GSC dialect details beyond 'GSC/CSC + Lua via the linker' "
            "are unproven; BO7 Kronos GSC must NOT be assumed to run as-is "
            "under BO3.",
        ),
        provenance=(
            "memory:2026-12-01",
            _REPO.format("bo3_gdt_textures.py"),
        ),
    ),
}


class UnknownTargetError(ValueError):
    """Raised by validate_target() for any target name that is not bo7|bo3."""


def target_names() -> tuple[str, ...]:
    """Valid target names, in canonical order (default first)."""
    return ("bo7", "bo3")


def validate_target(name) -> TargetSpec:
    """Return the TargetSpec for ``name``; refuse anything else, strictly.

    Accepts the canonical lower-case names and case-insensitive spellings
    (``BO7`` -> ``bo7``); surrounding whitespace is stripped. Anything else
    - including empty strings, None, ``bo8``, ``xbox``, ``bo7+`` - raises
    UnknownTargetError naming the value received and the valid set. Never
    silently falls back to a default: a typo must fail loudly, not build
    for the wrong game.
    """
    if not isinstance(name, str):
        raise UnknownTargetError(
            "target must be a string, got %s; valid targets: %s"
            % (type(name).__name__, ", ".join(target_names()))
        )
    key = name.strip().lower()
    spec = TARGETS.get(key)
    if spec is None:
        raise UnknownTargetError(
            "unknown target %r; valid targets: %s (default: %s)"
            % (name, ", ".join(target_names()), DEFAULT_TARGET)
        )
    return spec


def add_target_arg(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Add ``--target bo7|bo3`` (default bo7) to an existing parser.

    Default is bo7 so a tool that gains this flag behaves byte-identically
    to before unless the flag is passed. The flag is deliberately NOT
    restricted by argparse ``choices=``: validate_target() is the single
    strict gate, so every tool reports unknown targets the same way.
    Returns the parser for chaining.
    """
    parser.add_argument(
        "--target",
        default=DEFAULT_TARGET,
        metavar="TARGET",
        help="build target: bo7 (default) or bo3. "
             "bo7 behaviour is unchanged unless --target bo3 is passed.",
    )
    return parser


def parse_target_args(argv=None) -> TargetSpec:
    """Parse just ``--target`` from argv and return its validated spec."""
    parser = argparse.ArgumentParser(add_help=False)
    add_target_arg(parser)
    args, _unknown = parser.parse_known_args(argv)
    return validate_target(args.target)


def describe(spec: TargetSpec) -> str:
    """One human-readable summary block for a target spec."""
    lines = [
        "target: %s" % spec.name,
        "script cap: %s%s"
        % (
            spec.script_cap if spec.script_cap is not None else "unknown (no cap proven)",
            "" if spec.script_cap_proven else " [UNPROVEN]",
        ),
        "gsc dialect: %s%s"
        % (spec.gsc_dialect, "" if spec.gsc_dialect_proven else " [UNPROVEN]"),
        "outputs: %s" % ", ".join(spec.output_formats),
        "can load: models=%s materials=%s world_textures=%s scripts=%s sounds=%s ui_pictures=%s"
        % (
            spec.can_load_models,
            spec.can_load_materials,
            spec.can_load_world_textures,
            spec.can_load_scripts,
            spec.can_load_sounds,
            spec.can_load_ui_pictures,
        ),
    ]
    for note in spec.notes:
        lines.append("note: %s" % note)
    return "\n".join(lines)


if __name__ == "__main__":
    _parser = argparse.ArgumentParser(description="Show a Blackwing build target's rules.")
    add_target_arg(_parser)
    _args = _parser.parse_args()
    try:
        print(describe(validate_target(_args.target)))
    except UnknownTargetError as exc:
        print("error: %s" % exc)
        raise SystemExit(2)
