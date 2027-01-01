r"""build_all_exes.py - repeatable Windows .exe build for every Blackwing tool (Tools v2, 12-01).

    py -3.12 tools\build_all_exes.py --list                 what would be built (registry entries with exe_name)
    py -3.12 tools\build_all_exes.py --check                read-only build readiness and space by volume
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
Build records: <out>\build_records\<id>.json = the exe's SHA-256 + the SHA-256 of every source it was built from (script,
spec, helpers, data and the project modules they import), taken just before PyInstaller runs. tools\release_platform.py
audit reads them to mark an exe OUTDATED.
Exit code 0 = success, 1 = failed / skipped, 3 = PyInstaller missing, 75 = deferred.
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
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
import storage_manager as sm
import bw_exe_build as guard
REGISTRY = os.path.join(TOOLS, "registry")
DEFAULT_OUT = os.environ.get("BW_BUILD_ALL_EXES_OUT", r"D:\zm_bo7_publish\tools_v2\exe")
LOCK_OWNER = "build_all_exes"
# tools without a registry file that still ship as an exe
EXTRA = [{"id": "blackwing_studio", "script": "tools\\blackwing_studio.pyw", "exe_name": "Blackwing Studio",
          "icon": "tools\\blackwing_studio.ico", "helpers": ["bw_paths.py", "change_guard.py", "edit_lock.py", "shared_asset_review.py", "asset_readiness.py", "runtime_plan.py", "loader_contract.py", "asset_inventory.py", "model_bundle_deep_check.py", "prepare_handoff.py", "skeleton_compat.py"]}]
EXCLUDES = ["matplotlib", "scipy", "pandas", "pytest", "IPython", "cv2", "numba", "llvmlite"]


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
            d["_registry_files"] = [f]
            out.append(d)
    out += [dict(e) for e in EXTRA]
    seen, uniq = {}, []
    for d in out:  # two entries may share a tool (auto_tester / overnight_tester): build it once
        key = d["exe_name"].lower()
        if key in seen:
            primary = seen[key]
            primary.setdefault("_also", []).append(d["id"])
            if os.path.normcase(rel_to_abs(primary["script"])) != os.path.normcase(rel_to_abs(d["script"])):
                primary.setdefault("_conflicts", []).append("different scripts for " + d["exe_name"])
                continue
            # A second menu item can have a separate worker and data even with the same .pyw.
            for field in ("helpers", "data_files", "package_files", "python_paths", "_registry_files"):
                values = list(primary.get(field) or [])
                for value in d.get(field) or []:
                    if value not in values:
                        values.append(value)
                primary[field] = values
            for item in (primary, d):
                core = item.get("core")
                if isinstance(core, str) and core and core not in primary["helpers"]:
                    primary["helpers"].append(core)
            if d.get("smoke_args"):
                if primary.get("smoke_args") and d["smoke_args"] != primary["smoke_args"]:
                    primary.setdefault("_conflicts", []).append("different smoke tests for " + d["exe_name"])
                else:
                    primary["smoke_args"] = d["smoke_args"]
            continue
        seen[key] = d
        uniq.append(d)
    return uniq


def matches(entry, wanted):
    aliases = [entry["id"], entry["exe_name"], *entry.get("_also", [])]
    return not wanted or any(value.casefold() in wanted for value in aliases)


def select_entries(entries, wanted):
    """Resolve every requested name before doing any work. An alias selects its EXE once."""
    unknown = sorted(w for w in wanted if not any(matches(e, {w}) for e in entries))
    if unknown:
        raise ValueError("Unknown --only selection: " + ", ".join(unknown))
    return [e for e in entries if matches(e, wanted)]


def preflight(output=DEFAULT_OUT):
    report = guard.preflight(output)
    if not has_module("PyInstaller"):
        report["reasons"].append("PyInstaller is unavailable in this Python environment.")
        report["ok"] = False
    return report


def rel_to_abs(p):
    p = p.replace("/", "\\")
    return os.path.normpath(os.path.join(ROOT, p))


def helper_path(h):
    """Match the desktop lookup for helper names. Keep explicit workbench paths intact."""
    h = h.replace("/", "\\")
    in_tools = os.path.normpath(os.path.join(TOOLS, h))
    in_root = rel_to_abs(h)
    if not os.path.dirname(h):
        return in_tools if os.path.exists(in_tools) or not os.path.exists(in_root) else in_root
    return in_tools if os.path.exists(in_tools) and not os.path.exists(in_root) else in_root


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
    missing = list(entry.get("_conflicts", []))
    if not os.path.isfile(script):
        missing.append(script)
    if icon and not os.path.isfile(icon):
        icon = None  # no .ico yet: PyInstaller's default icon, Studio shows its own
    datas, hidden, python_paths = [], [], []
    files = [helper_path(h) for h in entry.get("helpers") or []]
    data_files = [rel_to_abs(f) for f in entry.get("data_files") or []]
    files += data_files
    if "bw_paths.py" not in [os.path.basename(f) for f in files]:
        files.append(os.path.join(TOOLS, "bw_paths.py"))
    for look in ("bw_ui.py", "bw_ui_art.py"):   # 12-22: the shared look goes into every EXE (bw_paths.boot switches it on)
        if look not in [os.path.basename(f) for f in files]:
            files.append(os.path.join(TOOLS, look))
    for f in dict.fromkeys(files):
        if os.path.isdir(f):
            # directory helper (e.g. song_engine, movie_engine): bundle every file inside it,
            # preserving the sub-folder from tools\; do not block the build on a folder.
            for dirpath, dirs, filenames in os.walk(f):
                dirs[:] = sorted(d for d in dirs if d != "__pycache__")
                for fn in sorted(filenames):
                    if fn.lower().endswith((".pyc", ".pyo")):
                        continue
                    fp = os.path.join(dirpath, fn)
                    datas.append((fp, bundle_dest(fp)))
            continue
        if not os.path.isfile(f):
            # data files are owner-edited JSON the tool creates on first save (e.g. box_lists.json):
            # absent = tool falls back to defaults, so don't block the build. Missing code still blocks.
            if f not in data_files:
                missing.append(f)
            continue
        datas.append((f, bundle_dest(f)))
        if f.lower().endswith(".py") and os.path.dirname(f) in (TOOLS, ROOT):
            hidden.append(os.path.splitext(os.path.basename(f))[0])
            if os.path.dirname(f) == ROOT and ROOT not in python_paths:
                python_paths.append(ROOT)
    if os.path.isfile(script) and script not in files:      # 12-22: some tools start their own file again for the work (HUD Maker: Write to mod)
        datas.append((script, bundle_dest(script)))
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
    for value in entry.get("python_paths") or []:
        path = rel_to_abs(str(value))
        if not os.path.isdir(path):
            missing.append(path)
        elif path not in python_paths:
            python_paths.append(path)
    datas = list(dict.fromkeys(datas))
    return {"script": script, "spec": spec if os.path.isfile(spec) else None, "icon": icon, "datas": datas,
            "hidden": hidden, "missing": missing, "python_paths": python_paths,
            "lock_paths": list(dict.fromkeys([script] + entry.get("_registry_files", []) + [s for s, _d in datas] +
                                             [p for p in (spec, icon) if p and os.path.isfile(p)]))}


def lock_busy(paths):
    import edit_lock
    busy = []
    for p in paths:
        info = edit_lock.who_has(p)
        if info and not info.get("stale") and info.get("owner") != LOCK_OWNER:
            busy.append("%s (%s)" % (os.path.basename(p), info.get("owner")))
    return busy


def has_module(name):
    return importlib.util.find_spec(name) is not None


def command(entry, pl, work, dist, *, preview=False):
    py = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", dist, "--workpath",
          os.path.join(work, "build")]
    if pl["spec"]:
        return py + [pl["spec"]]
    hook = os.path.join(work, "bw_boot_hook.py")
    if not preview:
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
    for x in entry.get("_excludes", EXCLUDES):
        cmd += ["--exclude-module", x]
    return cmd + [pl["script"]]


def smoke(exe, args=None, *, work=None):
    """Run a registry-defined feature self-test or the standard bundled-Python smoke check."""
    env = dict(os.environ, BW_TOOLS_NO_PROMPT="1")
    if work:
        env.update(TEMP=work, TMP=work, TMPDIR=work)
    marker = None
    if args:
        fd, marker = tempfile.mkstemp(prefix="bw_exe_feature_smoke_", dir=work)
        os.close(fd)
        os.unlink(marker)
        env["BLACKWING_SELF_TEST_MARKER"] = marker
    try:
        command = [exe] + list(args) if args else [exe, "--bw-run", "-c", "print('BW_EXE_OK')"]
        runner = guard.run if work else subprocess.run
        r = runner(command, capture_output=True, text=True, timeout=180 if args else 120,
                   env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if args:
            marker_ok = False
            if os.path.isfile(marker):
                with open(marker, encoding="ascii") as result_file:
                    marker_ok = result_file.read().strip() == "BW_CLIENT_PACKAGE_OK"
            return r.returncode == 0 and marker_ok, "exit=%s marker=%s %s" % (r.returncode, marker_ok, (r.stdout + r.stderr)[-400:])
        return r.returncode == 0 and "BW_EXE_OK" in (r.stdout or "").splitlines(), (r.stdout + r.stderr)[-400:]
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    finally:
        if marker:
            try:
                os.unlink(marker)
            except OSError:
                pass


_HASH_LOCK = threading.Lock()
_HASH_CACHE = {}


def _sha256(path, use_cache=False):
    key = None
    if use_cache:
        try:
            st = os.stat(path)
            key = (os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns)
            with _HASH_LOCK:
                hit = _HASH_CACHE.get(key)
            if hit is not None:
                return hit
        except OSError:
            key = None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest()
    if key is not None:
        with _HASH_LOCK:
            _HASH_CACHE[key] = digest
    return digest


# ---------------------------------------------------------------- build records (release_platform.py reads them)
# <out>\build_records\<id>.json = the exe's SHA-256 + the SHA-256 of every source file it was built from, taken
# just before PyInstaller ran. An exe is OUTDATED when any of those sources differs today. Without a record the
# audit falls back to mtimes (any source newer than the exe).
RECORDS_DIRNAME = "build_records"
_IMPORT_LOCK = threading.Lock()
_IMPORT_CACHE = {}
_PRINT_LOCK = threading.Lock()


def _log(msg):
    with _PRINT_LOCK:
        print(msg, flush=True)


def worker_env(work, parallel=False, base_env=None):
    """Build subprocess environment; isolate PYINSTALLER_CONFIG_DIR when running workers in parallel."""
    env = dict(os.environ if base_env is None else base_env)
    if parallel:
        cfg_dir = os.path.join(work, "pyi_config")
        os.makedirs(cfg_dir, exist_ok=True)
        env["PYINSTALLER_CONFIG_DIR"] = cfg_dir
    return env


def _module_file(parts, bases):
    for base in bases:
        stem = os.path.join(base, *parts)
        for cand in (stem + ".py", os.path.join(stem, "__init__.py")):
            if os.path.isfile(cand):
                return os.path.normpath(cand)
    return None


def local_imports(path, bases):
    """project .py files imported by `path` (absolute and relative imports; stdlib/site-packages are ignored)"""
    import ast
    try:
        st = os.stat(path)
    except OSError:
        return []
    key = (os.path.normcase(path), st.st_mtime_ns, st.st_size, tuple(bases))
    with _IMPORT_LOCK:
        hit = _IMPORT_CACHE.get(key)
    if hit is not None:
        return hit
    found = []
    try:
        with open(path, "rb") as fh:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(fh.read(), filename=path)
    except (OSError, SyntaxError, ValueError):
        with _IMPORT_LOCK:
            _IMPORT_CACHE[key] = found
        return found

    def add(parts, search):
        for i in range(1, len(parts) + 1):  # a.b.c -> a/__init__.py, a/b/__init__.py, a/b/c.py
            f = _module_file(parts[:i], search)
            if f and f not in found:
                found.append(f)

    here = os.path.dirname(path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                add(a.name.split("."), bases)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = here
                for _ in range(node.level - 1):
                    base = os.path.dirname(base)
                search = [base]
            else:
                search = bases
            mod = (node.module or "").split(".") if node.module else []
            if mod:
                add(mod, search)
            for a in node.names:
                if a.name != "*":
                    f = _module_file(mod + [a.name], search)
                    if f and f not in found:
                        found.append(f)
    with _IMPORT_LOCK:
        _IMPORT_CACHE[key] = found
    return found


def spec_inputs(spec, bases):
    """project files named by a .spec's Analysis(): scripts, hiddenimports (project modules only), datas sources"""
    import ast
    out = []
    try:
        with open(spec, "rb") as fh:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(fh.read(), filename=spec)
    except (OSError, SyntaxError, ValueError):
        return out
    here = os.path.dirname(spec)

    def strings(node):
        try:
            v = ast.literal_eval(node)
        except ValueError:
            return []
        return v if isinstance(v, (list, tuple)) else []

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "Analysis"):
            continue
        for s in strings(node.args[0]) if node.args else []:
            if isinstance(s, str):
                out.append(os.path.normpath(os.path.join(here, s)))
        for kw in node.keywords:
            if kw.arg == "hiddenimports":
                for m in strings(kw.value):
                    f = _module_file(str(m).split("."), bases) if isinstance(m, str) else None
                    if f:
                        out.append(f)
            elif kw.arg == "datas":
                for row in strings(kw.value):
                    if isinstance(row, (list, tuple)) and row and isinstance(row[0], str):
                        p = os.path.normpath(os.path.join(here, row[0]))
                        if os.path.isfile(p):
                            out.append(p)
    return out


def source_files(entry, pl=None):
    """every project file an exe is built from: script, its .spec, registry helpers/data/package files and the
    project modules they import (transitively). Sorted absolute paths."""
    pl = pl or plan(entry)
    bases = [TOOLS] + list(pl.get("python_paths") or [])
    if pl.get("spec"):  # a hand-written spec decides what goes in; the registry helpers are not used
        files = [pl["script"], pl["spec"]] + spec_inputs(pl["spec"], bases)
    else:
        files = [pl["script"]] + [s for s, _d in pl["datas"]]
    files.extend(entry.get("_registry_files", []))
    if pl.get("icon"):
        files.append(pl["icon"])
    seen, queue = set(), [f for f in files if os.path.isfile(f)]
    while queue:
        f = os.path.normpath(queue.pop())
        k = os.path.normcase(f)
        if k in seen:
            continue
        seen.add(k)
        files.append(f)
        if f.lower().endswith((".py", ".pyw")):
            queue.extend(local_imports(f, bases))
    out, keys = [], set()
    for f in files:
        f = os.path.normpath(f)
        if os.path.isfile(f) and os.path.normcase(f) not in keys:
            keys.add(os.path.normcase(f))
            out.append(f)
    return sorted(out, key=os.path.normcase)


def source_key(path):
    """record key: path relative to the workbench (absolute when outside it)"""
    try:
        rel = os.path.relpath(path, ROOT)
    except ValueError:
        return path
    return path if rel.startswith("..") else rel


def snapshot_sources(paths, *, strict=False):
    snap = {}
    for p in paths:
        try:
            snap[source_key(p)] = {"sha256": _sha256(p, use_cache=not strict), "size": os.path.getsize(p), "mtime": os.path.getmtime(p)}
        except OSError:
            if strict:
                raise
            continue
    return snap


def is_unchanged(out, entry, sources):
    """True when build_records/<id>.json exists, target EXE hash matches, and every source hash matches."""
    rec = read_build_record(out, entry["id"])
    if not rec:
        return False
    dst = os.path.join(out, entry["exe_name"] + ".exe")
    if not os.path.isfile(dst) or not rec.get("exe_sha256"):
        return False
    old_src = rec.get("sources") or {}
    if set(old_src.keys()) != set(sources.keys()):
        return False
    for k, meta in sources.items():
        if (old_src.get(k) or {}).get("sha256") != meta.get("sha256"):
            return False
    try:
        return bool(sources) and _sha256(dst) == rec["exe_sha256"]
    except OSError:
        return False


def records_dir(out):
    return os.path.join(out, RECORDS_DIRNAME)


def read_build_record(out, tool_id):
    try:
        with open(os.path.join(records_dir(out), tool_id + ".json"), encoding="utf-8") as fh:
            rec = json.load(fh)
        return rec if isinstance(rec, dict) else None
    except (OSError, ValueError):
        return None


def write_build_record(out, entry, exe, exe_sha, sources, started, finished, extra=None):
    os.makedirs(records_dir(out), exist_ok=True)
    rec = {"schema": 1, "id": entry["id"], "exe_name": entry["exe_name"], "exe": exe, "exe_sha256": exe_sha,
           "exe_size": os.path.getsize(exe), "build_started": started, "built_at": finished,
           "python": sys.version.split()[0], "sources": sources}
    rec.update(extra or {})
    path = os.path.join(records_dir(out), entry["id"] + ".json")
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)
    return path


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
    staged = "%s.%d.%d.promoting" % (destination, os.getpid(), threading.get_ident())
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
                restore_tmp = "%s.%d.%d.rollback" % (destination, os.getpid(), threading.get_ident())
                shutil.copy2(backup_path, restore_tmp)
                os.replace(restore_tmp, destination)
        except OSError:
            pass
        return {"ok": False, "error": str(exc), "previous_exe_preserved": bool(backup_path or os.path.isfile(destination)),
                "backup": backup_path, "smoke": "ok" if run_smoke else "skipped"}
    return {"ok": True, "path": destination, "sha256": candidate_hash, "backup": backup_path,
            "previous_exe_preserved": bool(backup_path), "smoke": "ok" if run_smoke else "skipped"}


def _invoke(cmd, work, parallel):
    if len(subprocess.list2cmdline(cmd)) > 30000:
        # The Windows limit is 32767 characters. Keep the arguments in this job's private directory.
        args_file = os.path.join(work, "args.json")
        with open(args_file, "w", encoding="utf-8") as fh:
            json.dump(cmd[3:], fh)
        cmd = [sys.executable, "-c", "import json,sys; from PyInstaller.__main__ import run; "
               "run(json.load(open(sys.argv[1], encoding='utf-8')))", args_file]
    env = worker_env(work, parallel=parallel)
    env.update(TEMP=work, TMP=work, TMPDIR=work)
    return guard.run(cmd, cwd=TOOLS, env=env, capture_output=True, text=True)


def _assert_inputs(entry, pl, ignore_locks):
    if pl["missing"]:
        raise ValueError("missing or incompatible inputs: " + ", ".join(pl["missing"]))
    busy = [] if ignore_locks else lock_busy(pl["lock_paths"])
    if busy:
        raise guard.Deferred("edit-locked: " + ", ".join(busy))
    sources = snapshot_sources(source_files(entry, pl), strict=True)
    if not sources:
        raise ValueError("No source files to verify")
    return sources


def _build_one(entry, row, args, work_base, parallel):
    name = entry["exe_name"]
    dst = os.path.join(args.out, name + ".exe")
    with guard.job(args.out, work_base, name):
        pl = plan(entry)
        sources = _assert_inputs(entry, pl, args.ignore_locks)
        smoke_args = entry.get("smoke_args") or []
        should_smoke = not args.no_smoke and (not pl["spec"] or bool(smoke_args))
        if args.skip_unchanged and is_unchanged(args.out, entry, sources):
            record = read_build_record(args.out, entry["id"]) or {}
            if not should_smoke or record.get("smoke") == "ok":
                row.update(status="unchanged", exe=dst, size=os.path.getsize(dst), sha256=record["exe_sha256"],
                           smoke=record.get("smoke", "not_recorded"))
                _log("SAME " + name + " (matching build record)")
                return

        _log("BUILD " + name + " ...")
        started = datetime.datetime.now().isoformat(timespec="seconds")
        t0 = time.monotonic()
        os.makedirs(work_base, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="bw_exe_", dir=work_base) as work:
            dist = os.path.join(work, "dist")
            result = _invoke(command(entry, pl, work, dist), work, parallel)
            candidates = glob.glob(os.path.join(dist, "*.exe"))
            if result.returncode or len(candidates) != 1:
                raise RuntimeError("PyInstaller exit %s, %d candidates\n%s" %
                                   (result.returncode, len(candidates), (result.stdout + result.stderr)[-1500:]))
            candidate = candidates[0]
            guard.require_idle()
            if should_smoke:
                ok, detail = smoke(candidate, smoke_args, work=work)
                row["smoke"] = "ok" if ok else "failed"
                if not ok:
                    raise RuntimeError("smoke test failed: " + str(detail))
            # An edit during packaging must not turn a mixed build into a current one. Rehash
            # from disk even if a writer kept the original timestamp and file size.
            fresh = _assert_inputs(entry, plan(entry), args.ignore_locks)
            if {p: v["sha256"] for p, v in sources.items()} != {p: v["sha256"] for p, v in fresh.items()}:
                raise RuntimeError("Source files changed during packaging. Retry after editing finishes.")
            guard.require_idle()
            promoted = promote_exe(candidate, dst, run_smoke=False)
            if not promoted["ok"]:
                row.update(previous_exe_preserved=promoted.get("previous_exe_preserved"), backup=promoted.get("backup"))
                raise RuntimeError(promoted["error"])
            row.update(status="built", exe=dst, size=os.path.getsize(dst), seconds=round(time.monotonic() - t0, 1),
                       sha256=promoted["sha256"], backup=promoted.get("backup"),
                       previous_exe_preserved=promoted.get("previous_exe_preserved"))
            try:
                row["build_record"] = write_build_record(
                    args.out, entry, dst, promoted["sha256"], sources, started,
                    datetime.datetime.now().isoformat(timespec="seconds"),
                    {"smoke": row.get("smoke", "skipped"), "spec": bool(pl["spec"])})
            except OSError as exc:
                row["build_record_error"] = str(exc)
                _log("WARN %s build record not saved: %s" % (name, exc))
            _log("OK   %-36s %5.1f MB  %4.0fs  smoke %s" %
                 (name, row["size"] / 1048576.0, row["seconds"], row.get("smoke", "skipped")))


def _save_report(path, report):
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    os.replace(tmp, path)


def main(argv=None, *, entries=None, report_name="build_report.json", check=None):
    ap = argparse.ArgumentParser(description="Build Blackwing Windows tools from the registry.")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--only", help="comma list of registry ids, aliases or exe names")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--check", action="store_true", help="Explain build holds without writing anything.")
    ap.add_argument("--ignore-locks", action="store_true", help="Ignore source edit locks only.")
    ap.add_argument("--no-smoke", action="store_true")
    ap.add_argument("--skip-unchanged", action="store_true", help="Verify source and EXE hashes before skipping.")
    ap.add_argument("--jobs", type=int, default=1, help="Plan 1-4 tools at once. Heavy packaging uses one shared slot.")
    ap.add_argument("--request-id", default=None, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    check = check or preflight
    entries = load_registry() if entries is None else entries
    if a.only is not None:
        want = {w.strip().casefold() for w in a.only.split(",") if w.strip()}
        if not want:
            print("Empty --only selection.")
            return 1
        try:
            entries = select_entries(entries, want)
        except ValueError as exc:
            print(exc)
            return 1
    if not entries:
        print("No EXE targets.")
        return 1
    if a.check:
        readiness = check(a.out)
        if a.only:
            for e in entries:
                pl = plan(e)
                busy = lock_busy(pl["lock_paths"])
                if busy:
                    readiness["reasons"].append("%s is being edited. %s" % (e["exe_name"], ", ".join(busy)))
                if pl["missing"]:
                    readiness["reasons"].append("%s needs %s" % (e["exe_name"], ", ".join(pl["missing"])))
            readiness["ok"] = not readiness["reasons"]
        print(guard.describe(readiness))
        return 0 if readiness["ok"] else guard.DEFERRED
    if not a.list and not a.dry_run:
        readiness = check(a.out)
        if not readiness["ok"]:
            print(guard.describe(readiness))
            return guard.DEFERRED if has_module("PyInstaller") else 3
        work_base = readiness["work"]
        try:
            sm.check_space_before_build("EXE release", dest_dir=work_base)
            sm.require_space(a.out, guard.OUTPUT_GIB, "EXE output")
        except sm.StorageError as exc:
            print("STOP: %s" % exc)
            return guard.DEFERRED
    jobs = max(1, min(a.jobs, 4, len(entries)))
    if jobs > 1:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            plans = list(pool.map(plan, entries))
    else:
        plans = [plan(e) for e in entries]
    if a.list:
        for e, pl in zip(entries, plans):
            labels = [e["id"], *e.get("_also", [])]
            print("%-28s %-36s %s%s%s" % (", ".join(labels), e["exe_name"], "spec " if pl["spec"] else "",
                                         "icon " if pl["icon"] else "no-icon ",
                                         ("MISSING " + ", ".join(pl["missing"])) if pl["missing"] else ""))
        print("%d exe(s)" % len(entries))
        return 0

    report = {"started": datetime.datetime.now().isoformat(timespec="seconds"), "python": sys.version.split()[0],
              "out": a.out, "request_id": a.request_id, "tools": []}
    hold = None
    for e, pl in zip(entries, plans):
        row = {"id": e["id"], "exe_name": e["exe_name"], "spec": bool(pl["spec"]), "icon": pl["icon"]}
        report["tools"].append(row)
        if hold:
            row.update(status="deferred", why=hold)
            continue
        busy = [] if a.ignore_locks else lock_busy(pl["lock_paths"])
        if pl["missing"] or (busy and not a.dry_run):
            why = "missing: " + ", ".join(pl["missing"]) if pl["missing"] else "edit-locked: " + ", ".join(busy)
            row.update(status="skipped", why=why)
            print("SKIP %-36s %s" % (e["exe_name"], why))
            continue
        if a.dry_run:
            if busy:
                print("HOLD %s is being edited. Preview only. %s" % (e["exe_name"], ", ".join(busy)))
            work = os.path.join(sm.effective_build_root(), "<job>")
            cmd = command(e, pl, work, os.path.join(work, "dist"), preview=True)
            print("DRY  %s\n     %s" % (e["exe_name"], subprocess.list2cmdline(cmd)))
            row["status"] = "preview"
            continue
        try:
            _build_one(e, row, a, work_base, jobs > 1)
        except guard.Deferred as exc:
            reason = str(exc)
            row.update(status="deferred", why=reason)
            if not reason.startswith("edit-locked:"):
                hold = reason
            _log("HOLD %s: %s" % (e["exe_name"], reason))
        except Exception as exc:  # isolate one tool's failure and retain the rest of the batch report
            row.update(status="failed", why="%s: %s" % (type(exc).__name__, exc))
            _log("FAIL %s: %s" % (e["exe_name"], row["why"][-600:]))
    report["finished"] = datetime.datetime.now().isoformat(timespec="seconds")
    problems = [r for r in report["tools"] if r["status"] not in ("built", "unchanged", "preview")]
    path = os.path.join(a.out, report_name)
    if not a.dry_run:
        os.makedirs(a.out, exist_ok=True)
        _save_report(path, report)
    print("%d tool(s), %d problem(s)%s" % (len(entries), len(problems), "" if a.dry_run else " - report: " + path))
    if problems and all(r["status"] == "deferred" for r in problems):
        return guard.DEFERRED
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
