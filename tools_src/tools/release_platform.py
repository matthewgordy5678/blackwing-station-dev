r"""release_platform.py - EXE audit, versioned release candidates and transactional install/rollback (12-06).

    py -3.12 tools\release_platform.py audit [--only ids] [--json OUT]       every registry EXE: present / size / SHA-256 /
                                                                             build time / sources + hashes / OUTDATED /
                                                                             duplicates
    py -3.12 tools\release_platform.py rebuild-outdated [--dry-run] [--only ids]
                                                                             rebuild each OUTDATED exe with
                                                                             build_all_exes.py --only <id>.
                                                                             Open tools are left alone.
    py -3.12 tools\release_platform.py rc [--only ids] [--allow-outdated]    D:\zm_bo7_publish\releases\RC_<yyyymmdd_hhmm>\
                                                                             EXEs + MANIFEST.json + SHA256SUMS
    py -3.12 tools\release_platform.py verify <rc>
    py -3.12 tools\release_platform.py install <rc> --target <dir>           stage -> verify -> back up -> swap (journal)
    py -3.12 tools\release_platform.py recover --target <dir>                finish/undo an interrupted install/rollback
    py -3.12 tools\release_platform.py rollback --target <dir>               put the previous version back

It reuses build_all_exes.py (registry, plan, source_files, build records) - nothing is copied from it.

OUTDATED: with a build record (<exe dir>\build_records\<id>.json, written by build_all_exes.py) whose exe_sha256 matches
the exe on disk, an exe is OUTDATED when any recorded source hash differs, a recorded source is gone, or a new
project module is now imported. Without a (matching) record: OUTDATED when any source file is newer than the exe
(basis "mtime"). Sources = script, .spec, registry helpers/data and the project modules they import (not
site-packages).

Install transaction (target T, all renames on the same volume):
  1 staging    copy the RC into T.staging, SHA-256 of every file against MANIFEST.json (a bad file = refused, T untouched)
  2 staged
  3 backing_up rename T -> T.rollback_<ts>   (skipped when T does not exist yet)
  4 backed_up
  5 swapping   rename T.staging -> T
  6 swapped    verify T; append to T.releases.json; remove the journal
T.install_journal.json records the phase before and after each step. 'recover' reads it: before 'swapped' it puts the
previous state back (T restored from T.rollback_<ts>, staging removed); at 'swapped' it verifies T and finishes, or
puts the previous state back when T fails verification. 'rollback' moves T aside to T.rolledback_<ts> (kept, never
deleted) and renames the last T.rollback_<ts> back to T (or leaves no T when the last install was a clean one).

Safety: never launches BO7, refuses targets inside the game / Kronos folders, never closes cod25-cod, KronosLauncher
or bo7-linker, never deletes a backup.
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
import build_all_exes as bae  # noqa: E402

EXE_DIR = bae.DEFAULT_OUT
RELEASES_ROOT = r"D:\zm_bo7_publish\releases"
TRACKER = os.path.join(ROOT, "data", "tool_upgrade_tracking.json")
# other places where a second build of the same exe may sit (copies on Drive / in RCs are expected and not scanned)
COPY_ROOTS = [r"D:\zm_bo7_publish\tools_v2"]
COPY_SKIP_DIRS = {"build_backups", "build_records", "backups"}
PROTECTED_PROCESSES = {"cod25-cod.exe", "kronoslauncher.exe", "bo7-linker.exe", "kronos.exe"}
FORBIDDEN_TARGET_PARTS = ("\\cod25", "\\kronos\\mods", "\\call of duty")
MANIFEST = "MANIFEST.json"
SUMS = "SHA256SUMS"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ReleaseError(Exception):
    pass


class SimulatedCrash(BaseException):
    """test hook: stops an install/rollback like a power cut (BaseException, so no cleanup handler runs)"""


def now_iso():
    return datetime.datetime.now().isoformat(timespec="seconds")


def stamp():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def unique(prefix):
    """prefix + _<yyyymmdd_hhmmss>, with _2, _3 ... when that name is already taken (never reuse a folder)"""
    base, n = prefix + stamp(), 2
    out = base
    while os.path.exists(out):
        out, n = "%s_%d" % (base, n), n + 1
    return out


def sha256(path):
    return bae._sha256(path)


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


# ---------------------------------------------------------------- 1 audit
def tracker_versions():
    d = read_json(TRACKER, {}) or {}
    tools = d.get("tools") if isinstance(d, dict) else None
    out = {}
    if isinstance(tools, dict):
        for k, v in tools.items():
            if isinstance(v, dict) and v.get("current_version"):
                out[k] = str(v["current_version"])
    return out


def _iso_mtime(path):
    return datetime.datetime.fromtimestamp(os.path.getmtime(path)).isoformat(timespec="seconds")


def other_copies(exe_name, exe_dir, roots):
    """the same exe file name found in other folders (a second build), excluding backups"""
    found = []
    want = (exe_name + ".exe").lower()
    skip_dir = os.path.normcase(os.path.abspath(exe_dir))
    for root in roots or []:
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d.lower() not in COPY_SKIP_DIRS and not d.startswith("RC_")]
            if os.path.normcase(os.path.abspath(dirpath)) == skip_dir:
                continue
            for fn in filenames:
                if fn.lower() == want:
                    found.append(os.path.join(dirpath, fn))
    return found


def audit_entry(entry, exe_dir, versions=None, source_fn=None):
    pl = bae.plan(entry)
    exe = os.path.join(exe_dir, entry["exe_name"] + ".exe")
    row = {"id": entry["id"], "exe_name": entry["exe_name"], "exe": exe, "present": os.path.isfile(exe),
           "registry_aliases": list(entry.get("_also") or []),
           "version": (versions or {}).get(entry["id"])}
    srcs = (source_fn or bae.source_files)(entry, pl)
    current = bae.snapshot_sources(srcs)
    row["sources"] = {k: v["sha256"] for k, v in sorted(current.items())}
    row["source_count"] = len(current)
    if pl["missing"]:
        row["missing_sources"] = pl["missing"]
    if not row["present"]:
        row.update(status="MISSING", outdated=None, basis="none", changed=[])
        return row
    row["size"] = os.path.getsize(exe)
    row["sha256"] = sha256(exe)
    rec = bae.read_build_record(exe_dir, entry["id"])
    if rec and rec.get("exe_sha256") == row["sha256"]:
        row["basis"] = "record"
        row["built_at"] = rec.get("built_at")
        row["build_sources"] = {k: (v or {}).get("sha256") for k, v in (rec.get("sources") or {}).items()}
        changed = []
        for k, h in sorted(row["build_sources"].items()):
            if k not in current:
                changed.append("GONE " + k)
            elif current[k]["sha256"] != h:
                changed.append("CHANGED " + k)
        for k in sorted(set(current) - set(row["build_sources"])):
            changed.append("NEW " + k)
    else:
        row["basis"] = "mtime"
        if rec:
            row["record_note"] = "build record is for another exe (sha %s...)" % str(rec.get("exe_sha256"))[:12]
        row["built_at"] = _iso_mtime(exe)
        exe_m = os.path.getmtime(exe)
        changed = ["NEWER %s" % k for k, v in sorted(current.items()) if v["mtime"] > exe_m + 1.0]
    # Timestamps cannot establish a current build when a required helper disappeared.
    changed.extend("MISSING " + s for s in pl["missing"])
    row["changed"] = changed
    row["outdated"] = bool(changed)
    row["status"] = "OUTDATED" if changed else "CURRENT"
    if not row.get("version"):
        row["version"] = "build-" + str(row["built_at"]).replace("-", "").replace(":", "").replace("T", "_")[:13]
    return row


def audit(entries=None, exe_dir=EXE_DIR, copy_roots=None, source_fn=None, versions=None):
    entries = bae.load_registry() if entries is None else entries
    versions = tracker_versions() if versions is None else versions
    rows = [audit_entry(e, exe_dir, versions, source_fn) for e in entries]
    # duplicates 1: the same SHA-256 under different names in the exe folder (registry or not)
    by_sha = {}
    if os.path.isdir(exe_dir):
        for fn in sorted(os.listdir(exe_dir)):
            p = os.path.join(exe_dir, fn)
            if fn.lower().endswith(".exe") and os.path.isfile(p):
                known = next((r for r in rows if r.get("present") and os.path.basename(r["exe"]).lower() == fn.lower()), None)
                h = known["sha256"] if known else sha256(p)
                by_sha.setdefault(h, []).append(fn)
    dup_groups = [names for names in by_sha.values() if len(names) > 1]
    for r in rows:
        r["duplicate_of"] = []
        if r.get("present"):
            names = by_sha.get(r["sha256"], [])
            r["duplicate_of"] = [n for n in names if n.lower() != os.path.basename(r["exe"]).lower()]
    # duplicates 2: the same tool built again in another folder
    roots = COPY_ROOTS if copy_roots is None else copy_roots
    for r in rows:
        copies = []
        for p in other_copies(r["exe_name"], exe_dir, roots):
            try:
                h = sha256(p)
            except OSError:
                continue
            copies.append({"path": p, "sha256": h, "same_as_published": h == r.get("sha256"),
                           "mtime": _iso_mtime(p)})
        r["other_copies"] = copies
        r["duplicate"] = bool(r["duplicate_of"] or copies or r["registry_aliases"])
    return {"audited_at": now_iso(), "exe_dir": exe_dir, "count": len(rows),
            "present": sum(1 for r in rows if r.get("present")),
            "outdated": [r["id"] for r in rows if r.get("outdated")],
            "missing": [r["id"] for r in rows if not r.get("present")],
            "duplicate_sha_groups": dup_groups,
            "rows": rows}


def print_audit(rep):
    print("%-30s %-8s %-8s %9s %-12s %-19s %-6s %s" % ("id", "status", "basis", "MB", "sha256", "built", "srcs",
                                                     "duplicate / changed"))
    for r in rep["rows"]:
        dup = []
        if r.get("duplicate_of"):
            dup.append("same SHA as " + ", ".join(r["duplicate_of"]))
        if r.get("other_copies"):
            dup.append("%d other build(s): %s" % (len(r["other_copies"]),
                                                  "; ".join("%s (%s)" % (c["path"], "same" if c["same_as_published"]
                                                                         else "different") for c in r["other_copies"])))
        if r.get("registry_aliases"):
            dup.append("registry aliases " + ",".join(r["registry_aliases"]))
        ch = r.get("changed") or []
        print("%-30s %-8s %-8s %9s %-12s %-19s %-6s %s%s" % (
            r["id"], r["status"], r.get("basis", ""), "%.1f" % (r["size"] / 1048576.0) if r.get("size") else "-",
            (r.get("sha256") or "-")[:12], r.get("built_at") or "-", r.get("source_count", 0),
            ("DUP: " + " | ".join(dup) + "  ") if dup else "",
            ("%d changed: %s%s" % (len(ch), ", ".join(ch[:3]), " ..." if len(ch) > 3 else "")) if ch else ""))
    print("%d exe(s): %d present, %d OUTDATED, %d missing, %d same-SHA group(s)" % (
        rep["count"], rep["present"], len(rep["outdated"]), len(rep["missing"]), len(rep["duplicate_sha_groups"])))


# ---------------------------------------------------------------- 5 rebuild
def running_pids(image):
    """Read-only Windows check. None means the process list was unavailable."""
    if image.lower() in PROTECTED_PROCESSES:
        raise ReleaseError("refusing to look at protected process %s" % image)
    try:
        import bw1_proclist
        snapshot = bw1_proclist.snapshot()
    except (ImportError, OSError, RuntimeError, AttributeError):
        snapshot = None
    if snapshot is not None:
        return [pid for pid, name in snapshot if name.casefold() == image.casefold()]
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq %s" % image, "/FO", "CSV", "/NH"], capture_output=True,
                           text=True, timeout=30, creationflags=NOWIN)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    if r.returncode or not (r.stdout or "").strip():
        return None
    pids = []
    for line in (r.stdout or "").splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == image.lower() and parts[1].strip('"').isdigit():
            pids.append(int(parts[1].strip('"')))
    return pids


def close_running(exe_name):
    """Compatibility check for older callers. Never stop another application."""
    image = exe_name + ".exe"
    pids = running_pids(image)
    if pids is None:
        raise ReleaseError("Cannot verify running processes.")
    if pids:
        raise ReleaseError("Save and close " + image + " before retrying.")
    return pids


def _build_evidence(exe_dir, entry, request_id):
    """A successful child alone is insufficient. Bind its row to this request and these bytes."""
    report = read_json(os.path.join(exe_dir, "build_report.json"))
    if not isinstance(report, dict) or report.get("request_id") != request_id:
        raise ReleaseError("No build report for the current request.")
    rows = report.get("tools")
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise ReleaseError("Expected one result in the build report.")
    row = rows[0]
    if (row.get("id") != entry["id"] or row.get("exe_name") != entry["exe_name"]
            or row.get("status") != "built" or row.get("smoke") not in (None, "ok")):
        raise ReleaseError("Builder did not confirm this tool.")
    path = os.path.join(exe_dir, entry["exe_name"] + ".exe")
    if not os.path.isfile(path) or row.get("sha256") != sha256(path):
        raise ReleaseError("Published EXE is missing or its SHA-256 differs from the build report.")
    return row


def _selected(entries, wanted):
    try:
        return bae.select_entries(entries, wanted)
    except ValueError as exc:
        raise ReleaseError(str(exc)) from exc


def rebuild_outdated(only=None, dry_run=False, exe_dir=EXE_DIR, evidence_dir=None):
    if not dry_run:
        ready = bae.preflight(exe_dir)
        if not ready["ok"]:
            print(bae.guard.describe(ready))
            return [{"id": None, "status": "deferred", "exit": bae.guard.DEFERRED,
                     "why": ready["reasons"], "closed_pids": []}]
    selected = {x.casefold() for x in only or ()}
    entries = _selected(bae.load_registry(), selected)
    rep = audit(entries=entries, exe_dir=exe_dir)
    todo = [r for r in rep["rows"] if r.get("outdated")]
    evidence_dir = evidence_dir or os.path.join(RELEASES_ROOT, "rebuild_logs", stamp())
    results = []
    for r in todo:
        request_id = uuid.uuid4().hex
        cmd = [sys.executable, "-B", os.path.join(TOOLS, "build_all_exes.py"), "--only", r["id"],
               "--out", exe_dir, "--request-id", request_id]
        if dry_run:
            print("DRY  %s  (%d changed)  %s" % (r["id"], len(r["changed"]), subprocess.list2cmdline(cmd)))
            continue
        os.makedirs(evidence_dir, exist_ok=True)
        res = {"id": r["id"], "request_id": request_id, "closed_pids": [], "status": "failed", "exit": 1,
               "sha256": None, "size": None, "smoke": None, "old_sha256": r.get("sha256"),
               "changed_before": r["changed"]}
        ready = bae.preflight(exe_dir)
        if not ready["ok"]:
            res.update(status="deferred", exit=bae.guard.DEFERRED, why=ready["reasons"])
        elif (running := running_pids(r["exe_name"] + ".exe")) != []:
            why = "Cannot verify running processes." if running is None else "Tool is open. Save and close it before retrying."
            res.update(status="deferred", exit=bae.guard.DEFERRED, why=[why])
        else:
            print("BUILD %s" % r["id"], flush=True)
            try:
                p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, errors="replace")
                res.update(exit=p.returncode, child_exit=p.returncode, tail=(p.stdout + p.stderr)[-800:])
                if p.returncode == bae.guard.DEFERRED:
                    res["status"] = "deferred"
                elif p.returncode == 0:
                    row = _build_evidence(exe_dir, r, request_id)
                    res.update(status="built", sha256=row["sha256"], size=row.get("size"), smoke=row.get("smoke"))
            except (OSError, ReleaseError, subprocess.SubprocessError) as exc:
                res.update(why=[str(exc)], status="failed", exit=1)
        results.append(res)
        write_json(os.path.join(evidence_dir, r["id"] + ".json"), res)
        print("     -> exit %s status %s %s" % (res["exit"], res["status"],
                                               res["sha256"] or " ".join(res.get("why", [])) or res.get("tail", "")),
              flush=True)
    if not dry_run and todo:
        write_json(os.path.join(evidence_dir, "summary.json"), {"finished": now_iso(), "results": results})
    return results


# ---------------------------------------------------------------- 2 release candidates
def make_rc(only=None, allow_outdated=False, exe_dir=EXE_DIR, releases_root=RELEASES_ROOT, entries=None,
            source_fn=None, copy_roots=None, name=None):
    rep = audit(entries=entries, exe_dir=exe_dir, source_fn=source_fn, copy_roots=copy_roots)
    wanted = {x.casefold() for x in only or ()}
    selected = _selected([dict(r, _also=r["registry_aliases"]) for r in rep["rows"]], wanted)
    missing = [r["id"] for r in selected if not r.get("present")]
    if wanted and missing:
        raise ReleaseError("Missing requested EXE(s): " + ", ".join(missing))
    rows = [r for r in selected if r.get("present")]
    if not rows:
        raise ReleaseError("no EXE to put in the release candidate")
    outdated = [r["id"] for r in rows if r.get("outdated")]
    if outdated and not allow_outdated:
        raise ReleaseError("OUTDATED exe(s), rebuild first or pass --allow-outdated: " + ", ".join(outdated))
    os.makedirs(releases_root, exist_ok=True)
    base = name or "RC_" + datetime.datetime.now().strftime("%Y%m%d_%H%M")
    rc, n = os.path.join(releases_root, base), 2
    while os.path.exists(rc) or os.path.exists(rc + ".partial"):
        rc, n = os.path.join(releases_root, "%s_%d" % (base, n)), n + 1
    part = rc + ".partial"
    os.makedirs(part)
    files = []
    try:
        for r in rows:
            fn = os.path.basename(r["exe"])
            dst = os.path.join(part, fn)
            shutil.copy2(r["exe"], dst)
            h = sha256(dst)
            if h != r["sha256"]:
                raise ReleaseError("copy of %s does not match its SHA-256" % fn)
            files.append({"name": fn, "id": r["id"], "version": r.get("version"), "sha256": h,
                          "size": os.path.getsize(dst), "built_at": r.get("built_at"), "build_basis": r.get("basis"),
                          "outdated": bool(r.get("outdated")), "sources": r.get("build_sources") or r.get("sources")})
        man = {"schema": 1, "rc": os.path.basename(rc), "created": now_iso(), "tool": "tools/release_platform.py",
               "source_exe_dir": exe_dir, "file_count": len(files), "outdated_included": outdated,
               "audit": {"count": rep["count"], "present": rep["present"], "outdated": rep["outdated"],
                         "missing": rep["missing"]},
               "files": files}
        write_json(os.path.join(part, MANIFEST), man)
        write_sums(part, [f["name"] for f in files] + [MANIFEST])
        os.replace(part, rc)
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise
    return rc


def write_sums(folder, names):
    lines = ["%s *%s" % (sha256(os.path.join(folder, n)), n) for n in sorted(names, key=str.lower)]
    with open(os.path.join(folder, SUMS), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def read_sums(folder):
    out = {}
    with open(os.path.join(folder, SUMS), encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\r\n")
            if line:
                h, _sp, n = line.partition(" ")
                out[n.lstrip("*")] = h.lower()
    return out


def verify(folder):
    """-> (ok, problems). Checks MANIFEST.json, SHA256SUMS and every file; extra EXEs are problems."""
    probs = []
    man = read_json(os.path.join(folder, MANIFEST))
    if not isinstance(man, dict) or not isinstance(man.get("files"), list):
        return False, ["MANIFEST.json missing or unreadable"]
    try:
        sums = read_sums(folder)
    except OSError:
        return False, ["SHA256SUMS missing"]
    names = set()
    for f in man["files"]:
        n = f.get("name")
        names.add(n)
        p = os.path.join(folder, n)
        if not os.path.isfile(p):
            probs.append("missing " + n)
            continue
        if os.path.getsize(p) != f.get("size"):
            probs.append("size mismatch " + n)
        h = sha256(p)
        if h != f.get("sha256"):
            probs.append("SHA-256 mismatch (manifest) " + n)
        if sums.get(n) != h:
            probs.append("SHA-256 mismatch (SHA256SUMS) " + n)
    if MANIFEST not in sums or sums[MANIFEST] != sha256(os.path.join(folder, MANIFEST)):
        probs.append("SHA256SUMS does not match MANIFEST.json")
    for n in sorted(set(sums) - names - {MANIFEST}):
        probs.append("SHA256SUMS lists a file not in the manifest: " + n)
    for fn in sorted(os.listdir(folder)):
        if fn.lower().endswith(".exe") and fn not in names:
            probs.append("extra exe not in manifest: " + fn)
    return not probs, probs


# ---------------------------------------------------------------- 3 transactional install / rollback
def _paths(target):
    t = os.path.abspath(target).rstrip("\\/")
    return {"target": t, "staging": t + ".staging", "journal": t + ".install_journal.json",
            "history": t + ".releases.json"}


def check_target(target):
    low = os.path.normcase(os.path.abspath(target)) + "\\"
    for part in FORBIDDEN_TARGET_PARTS:
        if part in low:
            raise ReleaseError("refusing to install into a game / Kronos folder: %s" % target)
    if os.path.dirname(os.path.abspath(target)) == os.path.abspath(target):
        raise ReleaseError("refusing a drive root as target")


def _journal(P, j, phase, crash_at=None):
    j["phase"] = phase
    j.setdefault("phases", []).append([phase, now_iso()])
    write_json(P["journal"], j)
    if crash_at == phase:
        raise SimulatedCrash(phase)


def install(rc, target, crash_at=None, after_copy=None):
    """transactional install. crash_at / after_copy are test hooks (simulate an interruption / corrupt a staged file)."""
    check_target(target)
    P = _paths(target)
    if os.path.exists(P["journal"]):
        raise ReleaseError("an unfinished install/rollback is recorded in %s - run 'recover' first" % P["journal"])
    ok, probs = verify(rc)
    if not ok:
        raise ReleaseError("release candidate failed verification, nothing installed: " + "; ".join(probs[:5]))
    man = read_json(os.path.join(rc, MANIFEST))
    if os.path.exists(P["staging"]):
        raise ReleaseError("leftover staging folder %s - run 'recover' first" % P["staging"])
    rb = unique(P["target"] + ".rollback_")
    j = {"op": "install", "rc": os.path.abspath(rc), "rc_name": man.get("rc"), "target": P["target"],
         "staging": P["staging"], "rollback": rb if os.path.isdir(P["target"]) else None, "started": now_iso()}
    _journal(P, j, "staging", crash_at)
    try:
        os.makedirs(P["staging"])
        for f in man["files"]:
            shutil.copy2(os.path.join(rc, f["name"]), os.path.join(P["staging"], f["name"]))
        for n in (MANIFEST, SUMS):
            shutil.copy2(os.path.join(rc, n), os.path.join(P["staging"], n))
        if after_copy:
            after_copy(P["staging"])
        ok, probs = verify(P["staging"])
        if not ok:
            raise ReleaseError("staged files failed SHA-256 verification, install refused: " + "; ".join(probs[:5]))
    except Exception:
        shutil.rmtree(P["staging"], ignore_errors=True)
        os.remove(P["journal"])
        raise
    _journal(P, j, "staged", crash_at)
    if j["rollback"]:
        _journal(P, j, "backing_up", crash_at)
        os.rename(P["target"], j["rollback"])
        _journal(P, j, "backed_up", crash_at)
    _journal(P, j, "swapping", crash_at)
    os.rename(P["staging"], P["target"])
    _journal(P, j, "swapped", crash_at)
    return _finish_install(P, j)


def _finish_install(P, j):
    ok, probs = verify(P["target"])
    if not ok:
        _restore_previous(P, j)
        raise ReleaseError("installed folder failed verification; previous state restored: " + "; ".join(probs[:5]))
    hist = read_json(P["history"], {"installs": []}) or {"installs": []}
    hist["installs"].append({"rc": j["rc"], "rc_name": j.get("rc_name"), "installed": now_iso(),
                             "rollback": j.get("rollback"), "phases": j.get("phases")})
    write_json(P["history"], hist)
    os.remove(P["journal"])
    return {"ok": True, "target": P["target"], "rc": j.get("rc_name"), "rollback": j.get("rollback")}


def _restore_previous(P, j):
    """put the folder back as it was before the install"""
    t, rb = P["target"], j.get("rollback")
    if rb and os.path.isdir(rb):
        if os.path.isdir(t):  # the new version already went in: keep it aside, never delete it
            os.rename(t, unique(t + ".failed_"))
        os.rename(rb, t)
    elif not rb and os.path.isdir(t) and j.get("phase") in ("swapping", "swapped"):
        os.rename(t, unique(t + ".failed_"))  # clean install: the previous state was 'no folder'
    if os.path.isdir(P["staging"]):
        shutil.rmtree(P["staging"], ignore_errors=True)
    if os.path.exists(P["journal"]):
        os.remove(P["journal"])


def recover(target):
    P = _paths(target)
    j = read_json(P["journal"])
    if not j:
        if os.path.isdir(P["staging"]):
            shutil.rmtree(P["staging"], ignore_errors=True)
            return {"action": "removed leftover staging", "target": P["target"]}
        return {"action": "nothing to recover", "target": P["target"]}
    phase = j.get("phase")
    if j.get("op") == "rollback":
        return _recover_rollback(P, j)
    if phase == "swapped" or (phase == "swapping" and not os.path.isdir(P["staging"]) and os.path.isdir(P["target"])):
        try:
            res = _finish_install(P, j)
            return {"action": "install completed", "phase": phase, **res}
        except ReleaseError as e:
            return {"action": "previous state restored", "phase": phase, "why": str(e)}
    _restore_previous(P, j)
    return {"action": "previous state restored", "phase": phase, "target": P["target"]}


def rollback(target, crash_at=None):
    check_target(target)
    P = _paths(target)
    if os.path.exists(P["journal"]):
        raise ReleaseError("an unfinished install/rollback is recorded - run 'recover' first")
    hist = read_json(P["history"], {"installs": []}) or {"installs": []}
    live = [h for h in hist.get("installs", []) if not h.get("rolled_back")]
    if not live:
        raise ReleaseError("no install recorded for %s - nothing to roll back" % P["target"])
    last = live[-1]
    rb = last.get("rollback")
    if rb and not os.path.isdir(rb):
        raise ReleaseError("the previous version %s is gone - cannot roll back" % rb)
    aside = unique(P["target"] + ".rolledback_")
    j = {"op": "rollback", "target": P["target"], "restore_from": rb, "aside": aside, "rc": last.get("rc")}
    _journal(P, j, "rb_start", crash_at)
    if os.path.isdir(P["target"]):
        os.rename(P["target"], aside)
    _journal(P, j, "rb_moved_current", crash_at)
    if rb:
        os.rename(rb, P["target"])
    _journal(P, j, "rb_restored", crash_at)
    return _finish_rollback(P, j)


def _finish_rollback(P, j):
    hist = read_json(P["history"], {"installs": []}) or {"installs": []}
    for h in reversed(hist.get("installs", [])):
        if not h.get("rolled_back"):
            h.update(rolled_back=now_iso(), rolled_back_to=j.get("aside"))
            break
    write_json(P["history"], hist)
    os.remove(P["journal"])
    restored = j.get("restore_from")
    if restored:
        ok, probs = verify(P["target"]) if os.path.isfile(os.path.join(P["target"], MANIFEST)) else (True, [])
    else:
        ok, probs = (not os.path.exists(P["target"])), []
    return {"ok": ok, "problems": probs, "target": P["target"], "restored_previous": bool(restored),
            "removed_version_kept_at": j.get("aside")}


def _recover_rollback(P, j):
    t, rb, aside = P["target"], j.get("restore_from"), j.get("aside")
    if j["phase"] == "rb_start" and os.path.isdir(t):  # nothing moved yet: just drop the journal
        os.remove(P["journal"])
        return {"action": "rollback not started; nothing changed", "target": t}
    if not os.path.isdir(t) and rb and os.path.isdir(rb):
        os.rename(rb, t)
    res = _finish_rollback(P, j)
    return {"action": "rollback completed", "phase": j["phase"], **res}


# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("audit")
    a1.add_argument("--only")
    a1.add_argument("--json", default="")
    a1.add_argument("--exe-dir", default=EXE_DIR)
    a5 = sub.add_parser("rebuild-outdated")
    a5.add_argument("--only")
    a5.add_argument("--dry-run", action="store_true")
    a5.add_argument("--exe-dir", default=EXE_DIR)
    a2 = sub.add_parser("rc")
    a2.add_argument("--only")
    a2.add_argument("--allow-outdated", action="store_true")
    a2.add_argument("--exe-dir", default=EXE_DIR)
    a2.add_argument("--releases-root", default=RELEASES_ROOT)
    a3 = sub.add_parser("verify")
    a3.add_argument("rc")
    a4 = sub.add_parser("install")
    a4.add_argument("rc")
    a4.add_argument("--target", required=True)
    for n in ("recover", "rollback"):
        s = sub.add_parser(n)
        s.add_argument("--target", required=True)
    a = ap.parse_args(argv)
    selection = getattr(a, "only", None)
    only = {x.strip().casefold() for x in (selection or "").split(",") if x.strip()}
    try:
        if selection is not None and not only:
            raise ReleaseError("Empty --only selection.")
        if a.cmd == "audit":
            entries = _selected(bae.load_registry(), only)
            rep = audit(entries=entries, exe_dir=a.exe_dir)
            print_audit(rep)
            if a.json:
                write_json(a.json, rep)
                print("report: " + a.json)
            return 1 if rep["outdated"] or rep["missing"] else 0
        if a.cmd == "rebuild-outdated":
            res = rebuild_outdated(only=only or None, dry_run=a.dry_run, exe_dir=a.exe_dir)
            if any(r.get("status") == "deferred" for r in res) and not any(r.get("status") == "failed" for r in res):
                return bae.guard.DEFERRED
            return 1 if any(r.get("status") != "built" for r in res) else 0
        if a.cmd == "rc":
            rc = make_rc(only=only or None, allow_outdated=a.allow_outdated, exe_dir=a.exe_dir,
                         releases_root=a.releases_root)
            ok, probs = verify(rc)
            print("RC %s  verify: %s" % (rc, "OK" if ok else "FAIL " + "; ".join(probs)))
            return 0 if ok else 1
        if a.cmd == "verify":
            ok, probs = verify(a.rc)
            man = read_json(os.path.join(a.rc, MANIFEST), {}) or {}
            print("%s: %s (%d file(s))" % (a.rc, "OK" if ok else "FAIL", len(man.get("files") or [])))
            for p in probs:
                print("  " + p)
            return 0 if ok else 1
        if a.cmd == "install":
            print(json.dumps(install(a.rc, a.target), indent=1))
            return 0
        if a.cmd == "recover":
            print(json.dumps(recover(a.target), indent=1))
            return 0
        if a.cmd == "rollback":
            res = rollback(a.target)
            print(json.dumps(res, indent=1))
            return 0 if res.get("ok") else 1
    except ReleaseError as e:
        print("REFUSED: %s" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
