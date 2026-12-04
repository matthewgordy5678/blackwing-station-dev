"""Tests for validate_stale.py — stdlib only, no Tk, no Map Maker import.

Run:  python3 test_validate_stale.py
Exit 0 when every check passes; prints an exact PASS / FAIL count.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import validate_stale as VS

PASSES = []
FAILURES = []


def check(name, cond, detail=""):
    (PASSES if cond else FAILURES).append(name)
    print("%s %s%s" % ("PASS" if cond else "FAIL", name,
                       (" — " + detail) if detail and not cond else ""))


def rows(*texts):
    return [{"level": "warn", "kind": "wall pieces", "text": t,
             "layer": None, "id": None} for t in texts]


# --- 1. fresh rows are unmarked -------------------------------------------
fresh = VS.stamp_rows(rows("wall A missing", "wall B missing"), 3)
marked = VS.mark_stale(fresh, VS.computed_rev(fresh), 3, rerun="Check ALL")
check("fresh rows unmarked: no stale flag",
      all(r.get("stale") is False for r in marked))
check("fresh rows unmarked: text untouched",
      [r["text"] for r in marked] == ["wall A missing", "wall B missing"])
check("fresh rows unmarked: stamp does not mutate input",
      all("computed_rev" not in r for r in rows("x")) and
      all("computed_rev" not in r for r in
          [dict(r) for r in rows("wall A missing")]))

# --- 2. stale rows marked exactly once ------------------------------------
cached = VS.stamp_rows(rows("wall A missing", "wall B missing"), 2)
once = VS.mark_stale(cached, VS.computed_rev(cached), 3, rerun="Check ALL")
check("stale rows marked: stale flag set",
      all(r.get("stale") is True for r in once))
check("stale rows marked: suffix present once",
      all(r["text"] == t + " (stale — re-run Check ALL)"
          for r, t in zip(once, ["wall A missing", "wall B missing"])))
twice_on_result = VS.mark_stale(once, VS.computed_rev(cached), 3,
                                rerun="Check ALL")
check("stale rows marked exactly once: re-marking the result adds nothing",
      [r["text"] for r in twice_on_result] == [r["text"] for r in once])
twice_on_cache = VS.mark_stale(cached, VS.computed_rev(cached), 3,
                               rerun="Check ALL")
check("stale rows marked exactly once: re-marking the cache adds nothing",
      [r["text"] for r in twice_on_cache] == [r["text"] for r in once])
check("stale rows marked exactly once: cached lists never mutated",
      [r["text"] for r in cached] == ["wall A missing", "wall B missing"]
      and all(r.get("stale") is False for r in cached))
# a row that is already stale but somehow lost its suffix gets it back, once
bare_stale = [{"level": "warn", "kind": "look", "text": "look score 41.0",
               "layer": None, "id": None, "stale": True}]
repaired = VS.mark_stale(bare_stale, 1, 5, rerun="Check 3D")
check("stale rows marked exactly once: bare stale row gains suffix once",
      repaired[0]["text"] == "look score 41.0 (stale — re-run Check 3D)"
      and repaired[0]["stale"] is True)
check("mark_stale: empty rows -> empty list", VS.mark_stale([], 1, 2) == [])
check("mark_stale: unstamped rows (unknown age) treated as stale",
      VS.mark_stale(rows("old row"), None, 4, rerun="Check 3D")[0].get("stale") is True
      and VS.mark_stale(rows("old row"), None, 4, rerun="Check 3D")[0]["text"].endswith(
          "(stale — re-run Check 3D)"))
check("mark_stale: rev 0 stamped set is fresh at rev 0",
      VS.mark_stale(VS.stamp_rows(rows("a"), 0), 0, 0)[0].get("stale") is False)

# --- 3. summary covers all four cached sets -------------------------------
all_four = [
    ("3D health", "Check 3D", VS.stamp_rows(rows("room r01: dropped tris"), 1)),
    ("look + live walls", "Look + live walls",
     VS.stamp_rows(rows("live wall fail: e0_b37"), 1)),
    ("wall pieces + look score", "Check ALL",
     VS.stamp_rows(rows("wall A missing", "look score 41.0"), 1)),
    ("build preview", "Check ALL",
     VS.stamp_rows(rows("build changed: door price"), 1)),
]
summary = VS.stale_summary(all_four, 2)
check("summary: one row per stale set (all four)",
      len(summary) == 4, "got %d" % len(summary))
check("summary: each row names its check and its re-run button",
      all(s["level"] == "info" and s["kind"] == "stale"
          and name in s["text"] and btn in s["text"]
          for s, (name, btn, _r) in zip(summary, all_four)))
check("summary: row counts are right",
      summary[2]["text"].startswith("2 cached wall pieces + look score rows are stale")
      and summary[0]["text"].startswith("1 cached 3D health row is stale"))

# --- 4. empty / fresh sets produce no summary row -------------------------
check("summary: empty cached sets produce no row",
      VS.stale_summary([("3D health", "Check 3D", []),
                        ("look + live walls", "Look + live walls", None),
                        ("wall pieces + look score", "Check ALL", []),
                        ("build preview", "Check ALL", [])], 2) == [])
check("summary: fresh sets produce no row",
      VS.stale_summary([("3D health", "Check 3D",
                         VS.stamp_rows(rows("room r01 ok"), 2))], 2) == [])
check("summary: mixed fresh + stale reports only the stale set",
      len(VS.stale_summary(
          [("3D health", "Check 3D", VS.stamp_rows(rows("room r01 ok"), 2)),
           ("look + live walls", "Look + live walls",
            VS.stamp_rows(rows("live wall fail"), 1))], 2)) == 1)
check("summary: dict-form entries work",
      len(VS.stale_summary(
          [{"name": "3D health", "rerun": "Check 3D",
            "rows": VS.stamp_rows(rows("x"), 0)}], 1)) == 1)
check("computed_rev: empty / unstamped -> None",
      VS.computed_rev([]) is None and VS.computed_rev(rows("x")) is None
      and VS.computed_rev(VS.stamp_rows(rows("x"), 7)) == 7)

# --- 5. simulated edit -> validate flow with a fake app -------------------
class FakeApp:
    """Mimics the patched map_maker.pyw behaviour, using only validate_stale."""

    def __init__(self):
        self._edit_rev = 0
        self.problems_3d = []
        self.problems_lw = []
        self.problems_all = []
        self.problems_build = []
        self.problems = []

    def edit(self, note):  # patched edit(): bump rev, clear build preview only
        self._edit_rev += 1
        self.problems_build = []

    def check_all_done(self):  # patched check_all done(): stamp at current rev
        self.problems_all = VS.stamp_rows(
            rows("wall A missing", "look score 41.0"), self._edit_rev)
        self.problems_build = VS.stamp_rows(
            rows("build changed: door price"), self._edit_rev)

    def refresh_3d(self):
        self.problems_3d = VS.stamp_rows(
            [{"level": "warn", "kind": "3d bundle",
              "text": "room r01: dropped tris", "layer": None, "id": None}],
            self._edit_rev)

    def refresh_lw(self):
        self.problems_lw = VS.stamp_rows(
            rows("live wall fail: e0_b37"), self._edit_rev)

    def run_validate(self):  # patched run_validate(): fresh rows + marked caches
        cached = [
            ("3D health", "Check 3D", self.problems_3d),
            ("look + live walls", "Look + live walls", self.problems_lw),
            ("wall pieces + look score", "Check ALL", self.problems_all),
            ("build preview", "Check ALL", self.problems_build),
        ]
        self.problems = ([{"level": "ok", "kind": "core",
                           "text": "core checks ok", "layer": None, "id": None}]
                         + VS.stale_summary(cached, self._edit_rev))
        for _name, rerun, rows_ in cached:
            self.problems += VS.mark_stale(
                rows_, VS.computed_rev(rows_), self._edit_rev, rerun=rerun)


app = FakeApp()
app.check_all_done()
app.refresh_3d()
app.refresh_lw()
app.run_validate()
check("flow: no edit -> no summary row, no stale flags",
      not any(p.get("kind") == "stale" for p in app.problems)
      and not any(p.get("stale") for p in app.problems))

app.edit("move wall A")  # the bug case: edit clears problems_build ONLY
check("flow: edit clears problems_build only",
      app.problems_build == [] and len(app.problems_all) == 2
      and len(app.problems_3d) == 1 and len(app.problems_lw) == 1)
app.run_validate()
stale_rows = [p for p in app.problems if p.get("stale")]
summary_rows = [p for p in app.problems if p.get("kind") == "stale"]
check("flow: after one edit, cached rows survive but are marked stale",
      len(stale_rows) == 4, "got %d stale" % len(stale_rows))
check("flow: after one edit, summary names the three surviving stale sets",
      len(summary_rows) == 3
      and "Check 3D" in summary_rows[0]["text"]
      and "Look + live walls" in summary_rows[1]["text"]
      and "Check ALL" in summary_rows[2]["text"],
      "got %d summary rows" % len(summary_rows))
check("flow: build preview set is gone (cleared), not reported stale",
      not any("build preview" in p["text"] for p in summary_rows))
check("flow: cached lists keep clean text after Validate (no baked suffix)",
      all("(stale" not in r["text"] for r in
          app.problems_all + app.problems_3d + app.problems_lw))
app.run_validate()  # second Validate, no further edit
check("flow: second Validate without an edit adds no second suffix",
      sum(p["text"].count("(stale") for p in app.problems) == 4)
app.refresh_3d()  # re-running Check 3D refreshes only that set
app.run_validate()
check("flow: re-running Check 3D clears stale only for the 3D set",
      not any(p.get("stale") and p["kind"] == "3d bundle"
              for p in app.problems)
      and any(p.get("stale") for p in app.problems)
      and len([p for p in app.problems if p.get("kind") == "stale"]) == 2)

print("\n%d PASS, %d FAIL" % (len(PASSES), len(FAILURES)))
import unittest


class ValidateStaleRegression(unittest.TestCase):
    def test_checklist(self):
        self.assertFalse(FAILURES, "Regression checklist failures: " + ", ".join(FAILURES))


if __name__ == "__main__":
    if FAILURES:
        print("Failures: %s" % ", ".join(FAILURES))
    sys.exit(1 if FAILURES else 0)
