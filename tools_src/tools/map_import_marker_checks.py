"""map_import_marker_checks.py - crash hardening helpers for tools/map_import.py.

Offline only. Part of Blackwing Station (BO7 / Kronos). This module does NOT
make BO7 load BO3 models, characters or weapons in-game, and it never touches
BO7, Kronos, or any game file: it only validates the markers JSON that
map_import.py already reads, and caps / reports the connection rows that
map_import.py already builds.

What it fixes (see README.md / INTEGRATION.md for the patch that wires it in):

1. Marker doors / props / zombie spawns with a missing or malformed ``pos``
   crashed ``import_mesh`` with a raw KeyError / TypeError / IndexError from
   the unguarded ``mconv(...)`` calls, while ``player_start`` already failed
   with a clear ``SystemExit``. :func:`marker_pos` / :func:`spawn_pos` fail
   the same way player_start does: ``SystemExit("Invalid markers ...")``
   naming the marker (kind + number + name) and the exact problem.
2. Door-mesh detection used ``re.search(r"door", name)``, which also matched
   "outdoor" / "indoor" ground groups and pulled them out of the structure as
   door slabs. :func:`is_door_group` skips outdoor / indoor name segments
   (every other "door" name matches as before).
3. ``connection_rows()`` silently returned after ``max_gaps`` open
   connections, so a map with more than 300 open connections lost the rest
   without a word. :func:`cap_connection_gaps` counts every gap, keeps the
   first ``max_gaps`` rows for the generated-GSC tour table, and reports the
   rest (count + full room-pair list) instead of dropping them silently.

Drop this file next to map_import.py (tools/) and apply
map_import_crash_hardening.patch; map_import.py imports it as ``MIC``.
"""

import math
import os
import re

__all__ = [
    "MarkerPosError",
    "parse_pos",
    "marker_pos",
    "spawn_pos",
    "marker_label",
    "is_door_group",
    "cap_connection_gaps",
    "overflow_log_line",
]


# ---------------------------------------------------------------------------------- marker positions


class MarkerPosError(ValueError):
    """A marker ``pos`` is missing or malformed. ``reason`` is the human-readable
    detail; the label (which marker) is added by the caller / SystemExit site."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _short(value, limit=80):
    """Short repr for an error message (a bad pos value could be a huge blob)."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "..."


def parse_pos(value):
    """Validate a marker pos value -> [x, y, z] floats (the first three).

    Accepts a list / tuple of at least three finite numbers; anything else
    raises MarkerPosError with a specific reason:
    - not a list/tuple (string, number, dict, None, ...) -> "pos must be ..."
    - fewer than three values -> "pos has only N value(s) ..."
    - a value that is not a number (or a bool) -> "pos[i] is not a number ..."
    - a non-finite value (nan / inf) -> "pos[i] is not finite ..."
    Extra values past the third are ignored, matching how player_start uses
    the first three coordinates.
    """
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise MarkerPosError(
            "pos must be a list of three numbers [x, y, z], got %s" % _short(value))
    if len(value) < 3:
        raise MarkerPosError(
            "pos has only %d value(s) (need 3: [x, y, z])" % len(value))
    out = []
    for i, v in enumerate(value[:3]):
        if isinstance(v, bool):
            raise MarkerPosError("pos[%d] is not a number (%r)" % (i, v))
        try:
            f = float(v)
        except (TypeError, ValueError):
            raise MarkerPosError("pos[%d] is not a number (%r)" % (i, v))
        if not math.isfinite(f):
            raise MarkerPosError("pos[%d] is not finite (%r)" % (i, v))
        out.append(f)
    return out


def _convert(mconv, pos, label):
    """Run map_import's mconv (units conversion) on a validated pos. A failure
    here is still a marker error, never a raw traceback."""
    try:
        return mconv(pos)
    except (KeyError, TypeError, ValueError, IndexError) as e:
        raise SystemExit(
            "Invalid markers %s: could not convert pos %r (%s)" % (label, pos, e))


def marker_pos(mconv, marker, label):
    """Validated + converted pos of a markers-JSON object (a door / prop entry).

    ``marker`` is the dict from ``mk["doors"]`` / ``mk["props"]``; ``label``
    names it, e.g. ``"door #3 'front'"`` (see :func:`marker_label`).
    Returns ``mconv([x, y, z])``. Raises ``SystemExit`` with a clear message
    naming the marker when ``pos`` is missing or malformed -- the same shape
    as map_import.py's player_start error.
    """
    if not isinstance(marker, dict):
        raise SystemExit(
            "Invalid markers %s: marker is not an object (got %s)" % (label, _short(marker)))
    if "pos" not in marker:
        raise SystemExit("Invalid markers %s: missing 'pos'" % label)
    try:
        pos = parse_pos(marker["pos"])
    except MarkerPosError as e:
        raise SystemExit("Invalid markers %s: %s" % (label, e.reason))
    return _convert(mconv, pos, label)


def spawn_pos(mconv, value, label):
    """Validated + converted pos of a bare zombie_spawns entry.

    ``zombie_spawns`` entries are bare ``[x, y, z]`` lists, not objects; a
    dict with a ``pos`` field gets an error that says so (use a bare list).
    """
    if isinstance(value, dict) and "pos" in value:
        raise SystemExit(
            "Invalid markers %s: zombie_spawns entries must be bare [x, y, z] lists, "
            "not objects with a 'pos' field" % label)
    try:
        pos = parse_pos(value)
    except MarkerPosError as e:
        raise SystemExit("Invalid markers %s: %s" % (label, e.reason))
    return _convert(mconv, pos, label)


def marker_label(marker, kind, index):
    """Human label for a marker: ``"door #3 'front'"``, ``"prop #2 (mesh
    'barrel.obj')"``, ``"prop #1"``. ``index`` is 0-based; the label is
    1-based, matching how the markers file lists them."""
    base = "%s #%d" % (kind, index + 1)
    if not isinstance(marker, dict):
        return base
    if marker.get("name"):
        return "%s '%s'" % (base, marker["name"])
    if marker.get("model"):
        return "%s '%s'" % (base, marker["model"])
    if marker.get("mesh"):
        return "%s (mesh '%s')" % (base, os.path.basename(str(marker["mesh"])))
    return base


# ---------------------------------------------------------------------------------- door groups


# A name segment (split on non-alphanumerics) that is just outdoor / indoor(s), in any casing ("outDoor"
# included): never a door. Merge note (claude-muse-b1, 12-01): Muse's version matched "door" as a camelCase
# token only, which also stopped "metaldoor" / "backdoor" / "doorframe" / "doorway" groups from being door
# candidates - a silent change for imports that worked before. Kept narrow: only outdoor / indoor segments
# are excluded; every other name containing "door" is a candidate exactly as before (the thin-upright-slab
# shape check in map_import.py still decides).
_OUTDOOR_SEG_RE = re.compile(r"^(out|in)doors?$", re.I)


def is_door_group(name):
    """True when a mesh group name may mark a door mesh: some name segment (split on non-alphanumerics)
    contains "door" and is not just "outdoor" / "indoor(s)". So "outdoor", "indoor", "outdoor_ground",
    "indoor_floor" are NOT doors; "door_01", "BP_Door", "FrontDoor", "metaldoor", "outdoor_door" are."""
    if not isinstance(name, str):
        return False
    for seg in re.split(r"[^A-Za-z0-9]+", name):
        if seg and not _OUTDOOR_SEG_RE.match(seg) and "door" in seg.lower():
            return True
    return False


# ---------------------------------------------------------------------------------- connection rows


def cap_connection_gaps(gaps, max_gaps=300):
    """Cap the open-connection (gap) rows for the generated-GSC tour table.

    ``gaps`` is the full list of ``(room_a, room_b, row_str)`` in scan order.
    Returns ``(kept_rows, report)`` where ``kept_rows`` holds the first
    ``max_gaps`` row strings and ``report`` is::

        {"total": N, "kept": k, "dropped": d, "max_gaps": max_gaps,
         "dropped_pairs": [[room_a, room_b], ...]}   # every gap past the cap

    Nothing is silently dropped: when ``dropped`` is 0 the report says so
    and ``dropped_pairs`` is empty.
    """
    total = len(gaps)
    kept = [row for _a, _b, row in gaps[:max_gaps]]
    dropped = gaps[max_gaps:]
    report = {
        "total": total,
        "kept": len(kept),
        "dropped": len(dropped),
        "max_gaps": max_gaps,
        "dropped_pairs": [[a, b] for a, b, _row in dropped],
    }
    return kept, report


def overflow_log_line(report, limit=10):
    """One build-log line for a connection overflow report: count + the first
    ``limit`` dropped room pairs (``(+N more)`` when there are more). The
    full list lives in the report's ``dropped_pairs``."""
    pairs = report["dropped_pairs"]
    shown = ", ".join("%s-%s" % (a, b) for a, b in pairs[:limit])
    more = " (+%d more)" % (len(pairs) - limit) if len(pairs) > limit else ""
    return (
        "connection_rows: %d open connections, %d in the tour table, "
        "%d beyond max_gaps=%d not in the table%s%s"
        % (report["total"], report["kept"], report["dropped"],
           report["max_gaps"], (": " + shown) if shown else "", more))
