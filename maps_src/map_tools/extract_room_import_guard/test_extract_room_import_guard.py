"""Tests for the extract_room_sources import guard. Synthetic inputs only; no BO7.

Run:  python3 test_extract_room_import_guard.py [--repo-tools <tools_src/tools dir>]

The delivered extract_room_sources.py copy is imported from a scratch tools
dir with stub map_to_radiant / bw_paths (the real ones need the shared Windows
paths config and real BO3 sources). With --repo-tools the patch is verified
with `git apply --check` and the OLD repo copy is shown to run its whole job
at import time. Without it those sections SKIP.
"""
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
PASS = []


def check(name, cond, extra=""):
    PASS.append((name, bool(cond), extra))
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


MAP_TO_RADIANT_STUB = '''
def split_worldspawn(text):
    return "// preamble\\n", "// worldspawn header\\n"


def parse_map_brushes(map_path):
    return [{"brush_id": 1, "raw": "// brush 1"}, {"brush_id": 2, "raw": "// brush 2"}]


def brush_in_room(brush, room):
    # brush 1 is in r1 only; r2 has no brushes (exercises the missing path)
    return room["id"] == "r1" and brush["brush_id"] == 1
'''

BW_PATHS_STUB = '''
import os
ROOT = r"{root}"
def bo3_project(): return os.path.join(ROOT, "bo3")
def workbench(): return os.path.join(ROOT, "workbench")
'''


def make_tools(tmp, root):
    tools = os.path.join(tmp, "tools")
    os.makedirs(tools, exist_ok=True)
    with open(os.path.join(tools, "map_to_radiant.py"), "w") as fh:
        fh.write(MAP_TO_RADIANT_STUB)
    with open(os.path.join(tools, "bw_paths.py"), "w") as fh:
        fh.write(BW_PATHS_STUB.format(root=root))
    shutil.copy(os.path.join(HERE, "extract_room_sources.py"),
                os.path.join(tools, "extract_room_sources.py"))
    return tools


def load_module(tools, name):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(tools, "extract_room_sources.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, tools)
    spec.loader.exec_module(mod)
    return mod


def make_inputs(root):
    """The three JOBS inputs (empty .map files + sheets/map_rooms.json)."""
    bo3 = os.path.join(root, "bo3")
    for rel_map, rel_sheets in (("map_source/zm/zm_battlefront_outbreak.map", "sheets"),
                                ("map_source/zm/zm_battlefront_mustafar.map", "map2/sheets"),
                                ("map_source/zm/zm_harvest_feast.map", "map3/sheets")):
        mp = os.path.join(bo3, *rel_map.split("/"))
        os.makedirs(os.path.dirname(mp), exist_ok=True)
        open(mp, "w").write("// fake map\n")
        sd = os.path.join(bo3, *rel_sheets.split("/"))
        os.makedirs(sd, exist_ok=True)
        with open(os.path.join(sd, "map_rooms.json"), "w") as fh:
            json.dump([{"id": "r1", "display_name": "Room 1"}, {"id": "r2", "display_name": "Room 2"}], fh)


def main():
    argv = sys.argv[1:]
    repo_tools = argv[argv.index("--repo-tools") + 1] if "--repo-tools" in argv else None
    tmp = tempfile.mkdtemp(prefix="ers_test_")
    root = os.path.join(tmp, "root")
    tools = make_tools(tmp, root)
    out_dir = os.path.join(root, "workbench", "data", "room_sources")

    # 1. importing does no work - even with ALL inputs missing (old code: SystemExit at import)
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            mod = load_module(tools, "ers_new")
        raised = None
    except BaseException as e:  # noqa: BLE001 - SystemExit is the old behaviour
        mod, raised = None, e
    check("import with missing inputs: no exception (old code raised SystemExit)",
          raised is None, repr(raised))
    check("import: nothing printed", buf.getvalue() == "", repr(buf.getvalue()))
    check("import: OUT dir not created", not os.path.exists(out_dir), "")
    check("import: JOBS / OUT / main are available without side effects",
          mod is not None and len(mod.JOBS) == 3 and callable(mod.main)
          and str(mod.OUT) == out_dir, "")

    # 2. main() runs the whole job on fake inputs
    make_inputs(root)
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = mod.main()
    check("main(): returns 0", rc == 0, rc)
    manifest = os.path.join(out_dir, "room_source_manifest.json")
    check("main(): manifest written", os.path.isfile(manifest), "")
    data = json.load(open(manifest, encoding="utf-8")) if os.path.isfile(manifest) else {}
    check("main(): 3 room files (one per map, r1 only - r2 has no brushes)",
          len(data.get("rooms", [])) == 3, data)
    r1_file = os.path.join(out_dir, "blackwing_station", "r1_room_source.map")
    check("main(): room file has preamble + worldspawn + brush + footer",
          os.path.isfile(r1_file) and "// preamble" in open(r1_file).read()
          and "// brush 1" in open(r1_file).read()
          and "Room slice: r1" in open(r1_file).read(), "")
    check("main(): missing-room warning printed",
          "WARNING blackwing_station: no brushes in 1/2 room boxes: r2" in buf.getvalue(),
          buf.getvalue())

    # 3. main() with a missing input still fails loudly (script behaviour kept)
    os.remove(os.path.join(root, "bo3", "map_source", "zm", "zm_battlefront_mustafar.map"))
    try:
        mod.main()
        raised = None
    except SystemExit as e:
        raised = e
    check("main(): missing input raises SystemExit naming the map",
          raised is not None and "Missing source input for mustafar" in str(raised), repr(raised))

    # 4. running as a script: missing inputs -> non-zero exit, no silent run
    proc = subprocess.run([sys.executable, "extract_room_sources.py"], cwd=tools,
                          capture_output=True, text=True)
    check("script run with missing inputs: non-zero exit + 'Missing source input'",
          proc.returncode != 0 and "Missing source input" in (proc.stdout + proc.stderr),
          "rc=%d out=%s err=%s" % (proc.returncode, proc.stdout[:200], proc.stderr[:200]))
    # ... and with inputs present -> exit 0
    make_inputs(root)
    proc = subprocess.run([sys.executable, "extract_room_sources.py"], cwd=tools,
                          capture_output=True, text=True)
    check("script run with inputs: exit 0, manifest mentioned",
          proc.returncode == 0 and "room_source_manifest.json" in proc.stdout,
          "rc=%d out=%s err=%s" % (proc.returncode, proc.stdout[:200], proc.stderr[:200]))

    # 5. repo-dependent: patch applies + the OLD copy really ran at import time
    patch = os.path.join(HERE, "extract_room_sources.patch")
    if repo_tools and os.path.isfile(os.path.join(repo_tools, "extract_room_sources.py")):
        work = tempfile.mkdtemp(prefix="ers_patch_")
        shutil.copy(os.path.join(repo_tools, "extract_room_sources.py"), work)
        r = subprocess.run(["git", "apply", "--check", patch], cwd=work,
                           capture_output=True, text=True)
        check("patch applies cleanly to repo checkout (--repo-tools)", r.returncode == 0, r.stderr.strip())
        old_tools = os.path.join(tmp, "old_tools")
        os.makedirs(old_tools, exist_ok=True)
        for f in ("map_to_radiant.py", "bw_paths.py"):
            shutil.copy(os.path.join(tools, f), os.path.join(old_tools, f))
        shutil.copy(os.path.join(repo_tools, "extract_room_sources.py"),
                    os.path.join(old_tools, "extract_room_sources.py"))
        # fresh state with NO inputs: the old module must raise at import
        # (test 4 re-created the inputs, so remove one map first)
        os.remove(os.path.join(root, "bo3", "map_source", "zm", "zm_battlefront_mustafar.map"))
        sys.path.insert(0, old_tools)
        spec = importlib.util.spec_from_file_location(
            "ers_old", os.path.join(old_tools, "extract_room_sources.py"))
        old_mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(old_mod)
            raised = None
        except SystemExit as e:
            raised = e
        check("old copy: importing with missing inputs raises SystemExit (the bug)",
              raised is not None and "Missing source input" in str(raised), repr(raised))
    else:
        print("SKIP patch-apply + old-behaviour checks: no --repo-tools dir with "
              "extract_room_sources.py (run with --repo-tools <tools_src/tools> to check them)")

    bad = [n for n, ok, _ in PASS if not ok]
    print("-" * 60)
    print("%d checks, %d passed, %d failed" % (len(PASS), len(PASS) - len(bad), len(bad)))
    print("ALL TESTS PASSED" if not bad else "FAILURES: " + ", ".join(bad))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
