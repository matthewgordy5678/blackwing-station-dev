"""validate_stale.py — stale cached Validate rows for Map Maker.

Problem
-------
Map Maker's Validate tab mixes two kinds of rows:

* fresh rows, computed from the project as it is right now
  (``M.validate`` and the wave-2 extra checks in ``run_validate``), and
* cached rows, computed earlier by a slow or on-demand check and kept in
  ``self.problems_3d`` (Check 3D), ``self.problems_lw`` (Look + live walls),
  ``self.problems_all`` (Check ALL: wall pieces + look score) and
  ``self.problems_build`` (build preview).

``edit()`` clears only ``problems_build``. The other three caches survive
every edit, and ``run_validate()`` appends them unconditionally, so after
any edit the tab shows wall-piece / look-score / 3D / live-wall rows from
before the edit as if they were current — with no marker and no age.

Fix (this module + a small patch to map_maker.pyw, merged by hand)
-------------------------------------------------------------------
* Every cached set is *stamped* with the edit revision it was computed at
  (``stamp_rows``), at the moment the check that produced it finishes.
* ``edit()`` bumps ``app._edit_rev`` on every edit (fixes go through
  ``edit()`` too, so they count). Cached sets are NOT cleared — the 3D
  check is slow by design and re-running it on every edit is wrong.
* ``run_validate()`` *marks* the cached rows stale instead of dropping
  them (``mark_stale``): copies get ``"stale": True`` and a
  ``"(stale — re-run <button>)"`` suffix on their text, added exactly
  once. The original cached lists are never mutated, so re-running
  Validate without an edit shows the rows fresh again and re-running it
  after an edit never doubles the suffix.
* ``run_validate()`` also prepends one info row per stale set
  (``stale_summary``) naming the check and the button that re-runs it.

This module is stdlib-only and has no Tk dependency, so it can be
imported and tested without a GUI. All functions return new lists /
new row dicts and never mutate their inputs.

Row shape (same dicts Map Maker already uses)::

    {"level": "bad" | "warn" | "info" | "ok",
     "kind": str, "text": str, "layer": ..., "id": ...,
     "fix": ... (optional)}

``stamp_rows`` adds ``"computed_rev": <int>`` and ``"stale": False`` to
each copy. Rows that were never stamped have no ``"computed_rev"`` key;
their age is unknown, so ``mark_stale`` / ``stale_summary`` treat them
as stale rather than pretending they are current.
"""

__all__ = ["stamp_rows", "computed_rev", "mark_stale", "stale_summary",
           "STALE_SUFFIX"]

#: Suffix appended (once) to the text of a stale cached row. ``%s`` is the
#: button that re-runs the check the row came from.
STALE_SUFFIX = " (stale — re-run %s)"


def stamp_rows(rows, rev):
    """Return copies of *rows* stamped as computed at revision *rev*.

    Each copy gains ``"computed_rev": rev`` and ``"stale": False``.
    The input rows are not mutated. ``rows`` may be ``None`` (treated
    as empty).
    """
    out = []
    for row in rows or []:
        stamped = dict(row)
        stamped["computed_rev"] = rev
        stamped["stale"] = False
        out.append(stamped)
    return out


def computed_rev(rows):
    """Revision a stamped row set was computed at, or ``None``.

    Returns the ``computed_rev`` of the first stamped row, or ``None``
    when the set is empty or was never stamped (age unknown).
    """
    for row in rows or []:
        rev = row.get("computed_rev")
        if rev is not None:
            return rev
    return None


def mark_stale(rows, set_rev, current_rev, rerun="Check ALL"):
    """Return copies of *rows*, marked stale when out of date.

    * ``set_rev`` is the revision the whole set was computed at (see
      ``computed_rev``); ``current_rev`` is the app's current edit
      revision. The set is fresh exactly when ``set_rev`` is not
      ``None`` and equals ``current_rev``.
    * Fresh rows come back as plain copies (``"stale": False``, text
      untouched).
    * Stale rows come back as copies with ``"stale": True`` and
      ``STALE_SUFFIX % rerun`` appended to their text — exactly once:
      a row whose text already ends with the suffix is returned as-is
      (a row that carries ``"stale": True`` but somehow lost its suffix
      gains it back, once). Calling this twice (on the original rows,
      or on the result) therefore never doubles the suffix.
    * Rows with no ``computed_rev`` (``set_rev is None``) are treated
      as stale: their age is unknown, and showing them as current
      would be the bug this module fixes.
    * The input rows are never mutated, so the app's cached lists keep
      their clean text and can be shown fresh again after a re-run.
    """
    if not rows:
        return []
    fresh = set_rev is not None and set_rev == current_rev
    suffix = STALE_SUFFIX % rerun
    out = []
    for row in rows:
        marked = dict(row)
        if fresh:
            marked["stale"] = False
            out.append(marked)
            continue
        if marked.get("stale") and marked.get("text", "").endswith(suffix):
            out.append(marked)  # already marked: suffix already present
            continue
        text = marked.get("text", "")
        if not text.endswith(suffix):
            marked["text"] = text + suffix
        marked["stale"] = True
        out.append(marked)
    return out


def stale_summary(cached, current_rev):
    """One info row per stale cached set, or ``[]`` when nothing is stale.

    *cached* is an iterable of cached sets, each either a 3-tuple
    ``(name, rerun_button, rows)`` or a dict with keys ``"name"``,
    ``"rerun"`` and ``"rows"``:

    * ``name`` — what the rows are, e.g. ``"3D health"``.
    * ``rerun_button`` — the button that re-runs the check, e.g.
      ``"Check 3D"``.
    * ``rows`` — the stamped cached rows (``None`` / empty is fine).

    A set contributes a row only when it is non-empty AND stale (its
    ``computed_rev`` differs from ``current_rev``, or it was never
    stamped). Empty sets and fresh sets contribute nothing, so a
    Validate run with no stale caches adds no summary row at all.

    Each summary row is a plain Validate row::

        {"level": "info", "kind": "stale", "layer": None, "id": None,
         "text": "<n> cached <name> row(s) are stale "
                 "(computed before the last edit) — re-run <button> to refresh"}
    """
    summary = []
    for entry in cached or []:
        if isinstance(entry, dict):
            name = entry.get("name")
            rerun = entry.get("rerun")
            rows = entry.get("rows")
        else:
            name, rerun, rows = entry
        rows = rows or []
        if not rows:
            continue
        set_rev = computed_rev(rows)
        if set_rev is not None and set_rev == current_rev:
            continue  # fresh set: nothing to say
        n = len(rows)
        summary.append({
            "level": "info",
            "kind": "stale",
            "layer": None,
            "id": None,
            "text": "%d cached %s row%s %s stale (computed before the last edit)"
                    " — re-run %s to refresh" % (
                        n, name, "" if n == 1 else "s",
                        "is" if n == 1 else "are", rerun),
        })
    return summary
