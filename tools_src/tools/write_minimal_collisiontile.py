"""Fail-closed guard for the retired generic BO7 collisiontile sketch.

The previous 264-byte constant was not a collision writer. Its provenance and
runtime evidence are unavailable, and it only changed a name/hash field in a
static blob; it did not encode caller-supplied geometry. A separate, Claude-owned
``bo7_collision_boxes.py`` now has an offline-only writer for compound tiles
made entirely of boxes. That limited result does not validate this legacy blob,
other Havok shapes, or BO7 runtime loading.

Do not install or use a collisiontile generated from this module. Implement a
writer only after an authorized Havok 2024.2 schema, the BO7 wrapper/reference
contract, and byte-identical stock round-trip evidence are available.
"""

STATUS = "blocked_retired_generic_collisiontile_template"


def write_minimal_collisiontile(output_path, name_hash=None):
    """Refuse to emit the former placeholder as if it were custom collision."""
    raise NotImplementedError(
        "This legacy generic collisiontile writer is retired and emits no "
        "file. For the limited offline box-compound writer, see "
        "tools/bo7_collision_boxes.py; it has not been loaded by BO7. "
        "See docs/BO7_NEW_MAP_RESEARCH.md."
    )


def fnv32_hash(name: str) -> bytes:
    """Return the repository's existing 64-bit-padded FNV-1a name helper.

    This helper does not make a collision asset valid and is retained only so
    existing offline code can report the same candidate name hash.
    """
    h = 0x811C9DC5
    for c in name.encode():
        h = ((h ^ c) * 0x1000193) & 0xFFFFFFFF
    return h.to_bytes(8, "little")


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="Retired generic collisiontile stub (fail-closed)")
    ap.add_argument("output", help="Output path (no file will be written)")
    ap.add_argument("--name", help="Candidate map name (not used to emit an asset)")
    ap.parse_args()
    print("BLOCKED: this retired generic writer emits no collisiontile; the separate box-only writer is offline-only.", file=sys.stderr)
    sys.exit(2)
