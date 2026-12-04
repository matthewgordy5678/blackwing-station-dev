r"""build_all_exes.py - repeatable Windows .exe build for every Blackwing tool (Tools v2, 12-01).

    py -3.12 tools\build_all_exes.py --list                 what would be built (registry entries with exe_name)
    py -3.12 tools\build_all_exes.py --dry-run              print the PyInstaller command per tool, build nothing
    py -3.12 tools\build_all_exes.py                        build all into D:\zm_bo7_publish\tools_v2\exe
    py -3.12 tools\build_all_exes.py --only perk_maker,weapon_maker [--out DIR] [--ignore-locks] [--no-smoke]

What it builds: every tools\registry\*.json with an "exe_name" (+ Blackwing Studio, which has no registry file) as a
PyInstaller ONE-FILE, WINDOWED exe named "<exe_name>.exe" with the entry's "icon" (.ico) when it has one.
  - a tool with its own hand-written spec (tools\<script stem>.spec, e.g. model_viewer.spec) is built from that spec
  - every other tool: generated command line, same recipe as the Nov 30 'Blackwing Tools v1' exes:
      runtime hook  -> bw_paths.boot("<exe_name>")  (Tk paths, first-run folder prompt, the subprocess shim that runs
                       'py helper.py ...' inside the exe via --bw-run, PathMissing message boxes)
      helpers       -> bundled next to the script in the exe (the tools run them as files: HERE\helper.py) and, for .py,
                       also as hidden imports
      data_files    -> bundled (tools\x -> exe root, data\x -> data\x)
      lupa          -> all submodules collected when lupa is installed (it picks lua51..lua55/luajit at run time)
Safety: never installs anything (no PyInstaller = stops with the pip command for the owner), never touches the game or
kronos\mods, skips a tool whose script/helpers are edit-locked by another agent (tools\edit_lock.py) unless
--ignore-locks, builds in %TEMP% and only copies the finished exe to --out. Smoke test after each build: the exe is
started as '<exe> --bw-run -c print(...)' (no window) and must answer. Results: <out>\build_report.json.
Exit code 0 = all built, 1 = some failed / skipped, 3 = PyInstaller missing.
"""
import argparse
import datetime
import glob
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
REGISTRY = os.path.join(TOOLS, "registry")
DEFAULT_OUT = r"D:\zm_bo7_publish\tools_v2\exe"
LOCK_OWNER = "build_all_exes"
# tools without a registry file that still ship as an exe
EXTRA = [{"id": "blackwing_studio", "script": "tools\\blackwing_studio.pyw", "exe_name": "Blackwing Studio",
          "icon": "tools\\blackwing_studio.ico", "helpers": ["bw_paths.py", "change_guard.py", "edit_lock.py", "shared_asset_review.py", "asset_readiness.py", "runtime_plan.py", "loader_contract.py", "asset_inventory.py", "model_bundle_deep_check.py", "prepare_handoff.py", "skeleton_compat.py"]}]
EXCLUDES = ["matplotlib", "scipy", "pandas", "pytest", "IPython"]


def load_registry():
    out = []
    for f in sorted(glob.glob(os.path.join(REGISTRY, "*.json"))):
        try:
            with open(f, encoding="utf-8-sig") as fh:
                txt = fh.read()
            try:
                d = json.loads(txt)
            except ValueError:  # hand-written: single backslashes allowed (same rule as Blackwing Studio)
                d = json.loads(re.sub(r'\\(?![\\"/bfnrtu])', r"\\\\", txt))
        except (OSError, ValueError) as e:
            print("WARN registry %s unreadable: %s" % (os.path.basename(f), e))
            continue
        if d.get("exe_name"):
            d.setdefault("id", os.path.splitext(os.path.basename(f))[0])
            out.append(d)
    out += EXTRA
    seen, uniq = {}, []
    for d in out:  # two entries may share a tool (auto_tester / overnight_tester): build it once
        key = d["exe_name"].lower()
        if key in seen:
            seen[key].setdefault("_also", []).append(d["id"])
            continue
        seen[key] = d
        uniq.append(d)
    return uniq


def rel_to_abs(p):
    p = p.replace("/", "\\")
    return os.path.normpath(os.path.join(ROOT, p))


def helper_path(h):
    r"""helpers are written either 'x.py' (in tools\) or 'tools\x.py' / 'data\x.json' (from the workbench)"""
    h = h.replace("/", "\\")
    in_tools = os.path.normpath(os.path.join(TOOLS, h))
    if not os.path.dirname(h) or (os.path.isfile(in_tools) and not os.path.isfile(rel_to_abs(h))):
        return in_tools  # 'x.py' or a tools sub-folder path like 'startroom\make_startroom.py'
    return rel_to_abs(h)


def bundle_dest(abs_path):
    r"""where a bundled file lands inside the exe: files under tools\ keep their sub-folder from tools\, others theirs
    from the workbench (data\x\y.json -> data\x)"""
    base = TOOLS if os.path.normcase(abs_path).startswith(os.path.normcase(TOOLS + os.sep)) else ROOT
    d = os.path.dirname(os.path.relpath(abs_path, base))
    return d or "."


def plan(entry):
    """-> dict with script, spec (or None), icon, datas [(src, dest)], hidden [mods], missing [paths], lock_paths"""
    script = rel_to_abs(entry["script"])
    stem = os.path.splitext(os.path.basename(script))[0]
    spec = os.path.join(TOOLS, stem + ".spec")
    icon = rel_to_abs(entry["icon"]) if entry.get("icon") else None
    missing = [] if os.path.isfile(script) else [script]
    if icon and not os.path.isfile(icon):
        icon = None  # no .ico yet: PyInstaller's default icon, Studio shows its own
    datas, hidden = [], []
    files = [helper_path(h) for h in entry.get("helpers") or []]
    data_files = [rel_to_abs(f) for f in entry.get("data_files") or []]
    files += data_files
    if "bw_paths.py" not in [os.path.basename(f) for f in files]:
        files.append(os.path.join(TOOLS, "bw_paths.py"))
    for f in files:
        if not os.path.isfile(f):
            # data files are owner-edited JSON the tool creates on first save (e.g. box_lists.json):
            # absent = tool falls back to defaults, so don't block the build. Missing code still blocks.
            if f not in data_files:
                missing.append(f)
            continue
        datas.append((f, bundle_dest(f)))
        if f.lower().endswith(".py") and os.path.dirname(f) == TOOLS:
            hidden.append(os.path.splitext(os.path.basename(f))[0])
    package_files = entry.get("package_files") or []
    for row in package_files:
        if not isinstance(row, dict) or not row.get("path") or not row.get("destination"):
            missing.append("invalid package_files entry: %r" % (row,))
            continue
        src = rel_to_abs(str(row["path"]))
        if not os.path.isfile(src):
            missing.append(src)
            continue
        dest = os.path.normpath(str(row["destination"]).replace("/", os.sep))
        if dest.startswith("..") or os.path.isabs(dest):
            missing.append("unsafe package destination: " + dest)
            continue
        datas.append((src, dest))
        files.append(src)
    python_paths = []
    for value in entry.get("python_paths") or []:
        path = rel_to_abs(str(value))
        if not os.path.isdir(path):
            missing.append(path)
        else:
            python_paths.append(path)
    return {"script": script, "spec": spec if os.path.isfile(spec) else None, "icon": icon, "datas": datas,
            "hidden": hidden, "missing": missing, "python_paths": python_paths,
            "lock_paths": [script] + [s for s, _d in datas]}


def lock_busy(paths):
    try:
        sys.path.insert(0, TOOLS)
        import edit_lock
    except ImportError:
        return []
    busy = []
    for p in paths:
        info = edit_lock.who_has(p)
        if info and not info.get("stale") and info.get("owner") != LOCK_OWNER:
            busy.append("%s (%s)" % (os.path.basename(p), info.get("owner")))
    return busy


def has_module(name):
    return importlib.util.find_spec(name) is not None


def command(entry, pl, work, dist):
    py = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", dist, "--workpath",
          os.path.join(work, "build")]
    if pl["spec"]:
        return py + [pl["spec"]]
    hook = os.path.join(work, "bw_boot_hook.py")
    with open(hook, "w", encoding="utf-8") as fh:
        fh.write("# generated by build_all_exes.py: Blackwing packaged-exe start-up (bw_paths.boot)\n"
                 "import bw_paths\nbw_paths.boot(%r)\n" % entry["exe_name"])
    cmd = py + ["--onefile", "--windowed", "--name", entry["exe_name"], "--specpath", work, "--paths", TOOLS,
                "--runtime-hook", hook, "--hidden-import", "bw_paths"]
    for path in pl.get("python_paths", []):
        cmd += ["--paths", path]
    if pl["icon"]:
        cmd += ["--icon", pl["icon"]]
    for src, dest in pl["datas"]:
        cmd += ["--add-data", "%s%s%s" % (src, os.pathsep, dest)]
    for h in pl["hidden"]:
        cmd += ["--hidden-import", h]
    if has_module("lupa"):
        cmd += ["--collect-submodules", "lupa"]
    for x in EXCLUDES:
        cmd += ["--exclude-module", x]
    return cmd + [pl["script"]]


def smoke(exe, args=None):
    """Run a registry-defined feature self-test or the standard bundled-Python smoke check."""
    env = dict(os.environ, BW_TOOLS_NO_PROMPT="1")
    marker = None
    if args:
        fd, marker = tempfile.mkstemp(prefix="bw_exe_feature_smoke_")
        os.close(fd)
        os.unlink(marker)
        env["BLACKWING_SELF_TEST_MARKER"] = marker
    try:
        command = [exe] + list(args) if args else [exe, "--bw-run", "-c", "print('BW_EXE_OK')"]
        r = subprocess.run(command, capture_output=True, text=True, timeout=180 if args else 120,
                           env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if args:
            marker_ok = False
            if os.path.isfile(marker):
                with open(marker, encoding="ascii") as result_file:
                    marker_ok = result_file.read().strip() == "BW_CLIENT_PACKAGE_OK"
            return r.returncode == 0 and marker_ok, "exit=%s marker=%s %s" % (r.returncode, marker_ok, (r.stdout + r.stderr)[-400:])
        return "BW_EXE_OK" in (r.stdout or ""), (r.stdout + r.stderr)[-400:]
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    finally:
        if marker:
            try:
                os.unlink(marker)
            except OSError:
                pass


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def promote_exe(candidate, destination, backup_dir=None, run_smoke=True, smoke_fn=None):
    """Atomically promote a candidate only after smoke validation, preserving the old executable.

    The candidate is built in a temporary PyInstaller directory. A failed smoke test never touches the
    published executable. Existing bytes are copied into a dated backup and hash-verified before replacement.
    """
    candidate, destination = os.path.abspath(candidate), os.path.abspath(destination)
    if not os.path.isfile(candidate):
        return {"ok": False, "error": "candidate executable is missing", "previous_exe_preserved": os.path.isfile(destination)}
    if run_smoke:
        ok, detail = (smoke_fn or smoke)(candidate)
        if not ok:
            return {"ok": False, "error": "smoke test failed: " + str(detail),
                    "previous_exe_preserved": os.path.isfile(destination), "smoke": "failed"}
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_path = None
    if os.path.isfile(destination):
        backup_dir = backup_dir or os.path.join(os.path.dirname(destination), "build_backups", stamp)
        os.makedirs(backup_dir, exist_ok=True)
        backup_path = os.path.join(backup_dir, os.path.basename(destination))
        shutil.copy2(destination, backup_path)
        if _sha256(backup_path) != _sha256(destination):
            os.unlink(backup_path)
            return {"ok": False, "error": "previous executable backup failed SHA-256 verification",
                    "previous_exe_preserved": True, "smoke": "ok" if run_smoke else "skipped"}
    staged = destination + ".%d.promoting" % os.getpid()
    try:
        shutil.copy2(candidate, staged)
        candidate_hash = _sha256(candidate)
        if _sha256(staged) != candidate_hash:
            raise OSError("staged executable SHA-256 mismatch")
        os.replace(staged, destination)
        if _sha256(destination) != candidate_hash:
            raise OSError("promoted executable SHA-256 mismatch")
    except Exception as exc:  # noqa: BLE001
        try:
            if os.path.exists(staged):
                os.unlink(staged)
            if backup_path and os.path.isfile(backup_path):
                restore_tmp = destination + ".%d.rollback" % os.getpid()
                shutil.copy2(backup_path, restore_tmp)
                os.replace(restore_tmp, destination)
        except OSError:
            pass
        return {"ok": False, "error": str(exc), "previous_exe_preserved": bool(backup_path or os.path.isfile(destination)),
                "backup": backup_path, "smoke": "ok" if run_smoke else "skipped"}
    return {"ok": True, "path": destination, "sha256": candidate_hash, "backup": backup_path,
            "previous_exe_preserved": bool(backup_path), "smoke": "ok" if run_smoke else "skipped"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build every Blackwing tool exe (PyInstaller one-file, windowed).")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--only", default="", help="comma list of registry ids or exe names")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--ignore-locks", action="store_true")
    ap.add_argument("--no-smoke", action="store_true")
    a = ap.parse_args(argv)

    entries = load_registry()
    if a.only:
        want = {w.strip().lower() for w in a.only.split(",") if w.strip()}
        entries = [e for e in entries if e["id"].lower() in want or e["exe_name"].lower() in want]
        if not entries:
            print("nothing matches --only %s" % a.only)
            return 1
    if a.list:
        for e in entries:
            pl = plan(e)
            print("%-28s %-36s %s%s%s" % (e["id"], e["exe_name"], "spec " if pl["spec"] else "",
                                         "icon " if pl["icon"] else "no-icon ",
                                         ("MISSING " + ", ".join(pl["missing"])) if pl["missing"] else ""))
        print("%d exe(s)" % len(entries))
        return 0
    if not a.dry_run and not has_module("PyInstaller"):
        print("STOP: PyInstaller is not installed for %s.\nIt is not in any project requirements file, so it is not "
              "installed automatically. With the owner's OK:  py -3.12 -m pip install pyinstaller" % sys.executable)
        return 3

    os.makedirs(a.out, exist_ok=True)
    report = {"started": datetime.datetime.now().isoformat(timespec="seconds"), "python": sys.version.split()[0],
              "out": a.out, "tools": []}
    bad = 0
    for e in entries:
        pl = plan(e)
        row = {"id": e["id"], "exe_name": e["exe_name"], "spec": bool(pl["spec"]), "icon": pl["icon"]}
        report["tools"].append(row)
        if pl["missing"]:
            row.update(status="skipped", why="missing: " + ", ".join(pl["missing"]))
        elif not a.ignore_locks and lock_busy(pl["lock_paths"]):
            row.update(status="skipped", why="edit-locked: " + ", ".join(lock_busy(pl["lock_paths"])))
        if row.get("status"):
            print("SKIP %-36s %s" % (e["exe_name"], row["why"]))
            bad += 1
            continue
        work = tempfile.mkdtemp(prefix="bw_exe_")
        dist = os.path.join(work, "dist")
        cmd = command(e, pl, work, dist)
        if a.dry_run:
            print("DRY  %s\n     %s" % (e["exe_name"], subprocess.list2cmdline(cmd)))
            shutil.rmtree(work, ignore_errors=True)
            continue
        print("BUILD %s ..." % e["exe_name"], flush=True)
        t0 = time.time()
        r = subprocess.run(cmd, cwd=TOOLS, capture_output=True, text=True)
        built = [p for p in glob.glob(os.path.join(dist, "*.exe"))]
        if r.returncode != 0 or not built:
            row.update(status="failed", why=(r.stdout + r.stderr)[-1500:])
            print("FAIL %s (PyInstaller exit %s)\n%s" % (e["exe_name"], r.returncode, row["why"][-600:]))
            bad += 1
            shutil.rmtree(work, ignore_errors=True)
            continue
        src = built[0]
        dst = os.path.join(a.out, e["exe_name"] + ".exe")
        smoke_args = list(e.get("smoke_args") or [])
        should_smoke = not a.no_smoke and (not pl["spec"] or bool(smoke_args))
        smoke_fn = (lambda candidate, args=smoke_args: smoke(candidate, args)) if smoke_args else None
        promoted = promote_exe(src, dst, run_smoke=should_smoke, smoke_fn=smoke_fn)
        shutil.rmtree(work, ignore_errors=True)
        if not promoted.get("ok"):
            row.update(status="failed", why=promoted.get("error"), smoke=promoted.get("smoke"),
                       previous_exe_preserved=promoted.get("previous_exe_preserved", False),
                       backup=promoted.get("backup"))
            print("FAIL %s: %s (previous executable preserved=%s)" %
                  (e["exe_name"], row["why"], row["previous_exe_preserved"]))
            bad += 1
            continue
        row.update(status="built", exe=dst, size=os.path.getsize(dst), seconds=round(time.time() - t0, 1),
                   sha256=promoted["sha256"], backup=promoted.get("backup"),
                   previous_exe_preserved=promoted.get("previous_exe_preserved"))
        if should_smoke:
            row["smoke"] = "ok"
        print("OK   %-36s %5.1f MB  %4.0fs  smoke %s" % (e["exe_name"], row["size"] / 1048576.0, row["seconds"],
                                                       row.get("smoke", "n/a (spec build)")))
    report["finished"] = datetime.datetime.now().isoformat(timespec="seconds")
    if not a.dry_run:
        with open(os.path.join(a.out, "build_report.json"), "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1)
    print("%d tool(s), %d problem(s)%s" % (len(entries), bad, "" if a.dry_run else " - report: " +
                                           os.path.join(a.out, "build_report.json")))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
