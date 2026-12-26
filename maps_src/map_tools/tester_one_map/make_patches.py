"""make_patches.py - regenerate the .patch files in patches/ from the
patched/ copies and fresh pristine copies of the repo files.

Usage (from the tools_src checkout on the PC, or from this folder with
--repo-tools pointing at a tools_src/tools checkout):
  py -3.12 make_patches.py [--repo-tools DIR] [--out DIR]

It fetches the pristine files (default: the scratch copies next to this
script are NOT used -- pass --repo-tools with a fresh checkout, or let it
use git to show HEAD versions), diffs them against patched/, and writes
unified diffs with a/ b/ labels so `patch -p1` applies them at the repo
root. It never edits the repo itself.
"""
import argparse
import os
import subprocess
import sys

FILES = [
    ("tools_src/tools/overnight_tester.py", "patched/overnight_tester.py",
     "overnight_tester.one_map.patch"),
    ("tools_src/tools/bo7_test_runner.py", "patched/bo7_test_runner.py",
     "bo7_test_runner.one_map.patch"),
    ("tools_src/tools/map_test_tools.pyw", "patched/map_test_tools.pyw",
     "map_test_tools.one_map.patch"),
    ("tools_src/data/autotest/overnight_all_maps.json", "patched/overnight_all_maps.json",
     "overnight_all_maps.one_map.patch"),
]


def _diff(a_text, b_text, a_label, b_label):
    import difflib
    return "".join(difflib.unified_diff(a_text.splitlines(keepends=True),
                                        b_text.splitlines(keepends=True),
                                        fromfile=a_label, tofile=b_label))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo-tools", default=None,
                    help="tools_src/tools dir of a fresh checkout (pristine files)")
    ap.add_argument("--repo-root", default=None,
                    help="repo root (pristine files under tools_src/...)")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                  "patches"))
    a = ap.parse_args(argv)
    here = os.path.dirname(os.path.abspath(__file__))
    root = a.repo_root
    if root is None and a.repo_tools:
        root = os.path.dirname(os.path.dirname(a.repo_tools))
    if root is None:
        root = os.path.join(here, "scratch", "repo")
    os.makedirs(a.out, exist_ok=True)
    for rel, patched_rel, patch_name in FILES:
        pristine = os.path.join(root, rel)
        patched = os.path.join(here, patched_rel)
        with open(pristine, encoding="utf-8") as f:
            a_text = f.read()
        with open(patched, encoding="utf-8") as f:
            b_text = f.read()
        diff = _diff(a_text, b_text, "a/" + rel, "b/" + rel)
        with open(os.path.join(a.out, patch_name), "w", encoding="utf-8", newline="\n") as f:
            f.write(diff)
        print("wrote %s (%d lines)" % (patch_name, diff.count("\n")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
