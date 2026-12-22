#!/usr/bin/env python3
"""bw_build_infra.py - build-efficiency layer that sits ON TOP of existing Blackwing build tooling.

Owner: Claude (build infrastructure task, 2026-12-14). Standard library only. Offline. Never launches
BO7, never touches the game install, never deletes anything (the duplicate report only PROPOSES).

It does not replace: map_build_cache.py (content-addressed pack/room cache), bw_acts_lock.py (FIFO
linker/acts queue), bw_build_runner.py (guarded runner), bw_storage_guard.py (space reservations).
It fills the gaps they leave:

  hashmemo   stat-keyed SHA-256 memo: (path,size,mtime_ns) -> sha256. A file is re-read only when its
             size or mtime changed. Full hashes everywhere, no sampling, so correctness is unchanged.
  plan       given a build name + input files + params + tool files, say BUILD or SKIP (why), using the
             last successful manifest. Detects: inputs changed, params changed, tool changed,
             output missing/altered, previous run interrupted.
  begin/end  journal a build. `begin` writes an in-progress record (pid, start); `end` writes the
             manifest (input/output hashes, versions, duration, peak commit) atomically.
  recover    list builds whose journal says in-progress but whose pid is gone (interrupted). Reports
             their partial output; never deletes it.
  run        wrapper: plan -> (skip | begin -> run command -> end) with telemetry, via bw_build_runner
             when the command is guarded work.
  telemetry  summarise runs.jsonl (counts, skips, mean/p95 seconds, hit rate) -> JSON for Studio.
  dupes      READ-ONLY duplicate-file report for given roots (size bucket, then partial hash, then
             full hash). Writes a proposal; deletes nothing.
  memory     commit/RAM snapshot + heaviest processes by commit, and a go/no-go for a conversion that
             declares its expected commit need.

State lives in data/build_infra/ (manifests/, journal/, runs.jsonl, hashmemo.json).
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("BW_BUILD_INFRA_DIR", ROOT / "data" / "build_infra"))
SCHEMA = 1
CHUNK = 4 * 1024 * 1024


# ---------------------------------------------------------------- helpers
def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)          # our own just-created temp file
        except OSError:
            pass
        raise


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _safe_name(name: str) -> str:
    """Filesystem-safe, COLLISION-FREE file stem. Plain names ([A-Za-z0-9-_.], <=100 chars) are unchanged
    (existing state keeps working); anything sanitised or truncated gets a hash of the original name, so
    'map/giant' and 'map_giant' (or two names equal in their first N chars) never share state."""
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
    if safe == name and len(name) <= 100:
        return safe
    return safe[:100] + "-" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:10]


def pid_alive(pid: int) -> bool:
    if not pid:
        return False
    if os.name == "nt":
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))      # QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259           # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _stream_sha256(p: str) -> str:
    """Streamed SHA-256 that survives commit exhaustion: on MemoryError restart with a 16x smaller
    chunk (4 MiB -> 256 KiB -> 16 KiB), pausing briefly. Raises only if even 16 KiB cannot be allocated."""
    last = None
    for chunk in (CHUNK, CHUNK // 16, CHUNK // 256):
        try:
            h = hashlib.sha256()
            with open(p, "rb") as f:
                while True:
                    b = f.read(chunk)
                    if not b:
                        break
                    h.update(b)
            return h.hexdigest()
        except MemoryError as e:
            last = e
            time.sleep(1.0)
    raise last


# ---------------------------------------------------------------- hash memo
class HashMemo:
    """(abs path,size,mtime_ns) -> sha256. Re-reads a file only when its stat changed."""

    def __init__(self, path: Path | None = None):
        self.path = path or (STATE / "hashmemo.json")
        self.data = _read_json(self.path, {})
        if not isinstance(self.data, dict):
            self.data = {}
        self.hits = self.misses = 0
        self.bytes_read = 0
        self._dirty = False

    def sha256(self, p) -> str:
        p = os.path.abspath(str(p))
        st = os.stat(p)
        key = [st.st_size, st.st_mtime_ns]
        ent = self.data.get(p)
        if ent and ent[:2] == key:
            self.hits += 1
            return ent[2]
        h = _stream_sha256(p)
        self.misses += 1
        self.bytes_read += st.st_size
        # re-stat: if the file changed while hashing, do not memoise a torn read
        st2 = os.stat(p)
        digest = h
        if (st2.st_size, st2.st_mtime_ns) == (st.st_size, st.st_mtime_ns):
            self.data[p] = [st.st_size, st.st_mtime_ns, digest]
            self._dirty = True
        return digest

    def save(self) -> None:
        if self._dirty:
            _atomic_write(self.path, json.dumps(self.data, separators=(",", ":")))
            self._dirty = False


def hash_tree(paths, memo: HashMemo) -> dict:
    """{path: sha256} for files; directories are walked (sorted, deterministic)."""
    out = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for f in sorted(x for x in p.rglob("*") if x.is_file()):
                out[str(f)] = memo.sha256(f)
        elif p.is_file():
            out[str(p)] = memo.sha256(p)
        else:
            out[str(p)] = "MISSING"
    return out


def _digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# ---------------------------------------------------------------- memory
class _MEM(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def memory_snapshot() -> dict:
    gb = lambda v: round(v / 2 ** 30, 2)
    if os.name != "nt":
        return {"ok": False, "reason": "windows only"}
    m = _MEM()
    m.dwLength = ctypes.sizeof(m)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return {"ok": False, "reason": "GlobalMemoryStatusEx failed"}
    return {"ok": True, "ram_free_gb": gb(m.ullAvailPhys), "ram_total_gb": gb(m.ullTotalPhys),
            "commit_limit_gb": gb(m.ullTotalPageFile), "commit_free_gb": gb(m.ullAvailPageFile),
            "commit_used_pct": round(100 * (1 - m.ullAvailPageFile / m.ullTotalPageFile), 1)}


def top_commit(n: int = 8) -> list:
    """Heaviest processes by private commit (read-only, via tasklist-free PowerShell CIM)."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-Process | Sort-Object PrivateMemorySize64 -Descending | Select-Object -First %d "
             "Name,Id,@{n='commit_gb';e={[math]::Round($_.PrivateMemorySize64/1GB,2)}} | ConvertTo-Json" % n],
            capture_output=True, text=True, timeout=30).stdout
        data = json.loads(out)
        return data if isinstance(data, list) else [data]
    except Exception:
        return []


def memory_gate(need_commit_gb: float, safety_gb: float = 2.0) -> dict:
    """Go/no-go for a conversion that declares its expected commit need. Unknown -> go (never blocks
    on an unreadable counter), matching bw_build_runner.decide()."""
    s = memory_snapshot()
    if not s.get("ok"):
        return {"go": True, "why": "memory unreadable; not blocking", "snapshot": s}
    free = s["commit_free_gb"]
    go = free >= need_commit_gb + safety_gb
    why = ("commit headroom %.1f GB >= need %.1f + safety %.1f" % (free, need_commit_gb, safety_gb)
           if go else
           "commit headroom %.1f GB < need %.1f + safety %.1f: lower workers (use --workers 1), "
           "close heavy processes, or grow the page file" % (free, need_commit_gb, safety_gb))
    return {"go": go, "why": why, "snapshot": s}


def resource_budget(per_worker_gb: float = 4.0, max_workers: int = 4, safety_gb: float = 2.0,
                    snap: dict | None = None) -> dict:
    """Advisory budget for the Autopilot/scheduler: how many heavy workers fit in measured COMMIT
    headroom (the limit that actually raises MemoryError). workers=0 means defer. Unknown -> 1 worker,
    flagged unmeasured (never claims headroom it did not measure). Written to resource_state.json."""
    snap = snap if snap is not None else memory_snapshot()
    g = policy_gate()
    if not snap.get("ok"):
        b = {"workers": 1 if g["ok"] else 0, "measured": False, "reason": "memory unreadable"}
    else:
        n = int(max(0.0, snap["commit_free_gb"] - safety_gb) // per_worker_gb)
        b = {"workers": min(max_workers, n) if g["ok"] else 0, "measured": True,
             "reason": ("policy: " + g["why"]) if not g["ok"] else
                       "commit free %.1f GB - safety %.1f / %.1f GB per worker" % (snap["commit_free_gb"], safety_gb, per_worker_gb)}
    b.update({"per_worker_gb": per_worker_gb, "policy_ok": g["ok"], "snapshot": snap, "t": time.time(),
              "note": "advisory; Gaming Mode / BO7 holds and the acts lock still apply"})
    return b


def safe_workers(requested: int, per_worker_gb: float = 4.0, safety_gb: float = 2.0, snap: dict | None = None,
                 respect_policy: bool = True) -> dict:
    """How many converter workers to actually start. Never more than `requested`. Commit headroom (what
    raises MemoryError) decides: floor((commit_free - safety)/per_worker). 0 = defer the batch. When the
    policy gate defers (BO7 running / state unknown) the answer is 0 too, unless respect_policy=False
    (for offline unit tests only). Unmeasurable memory -> min(requested, 1), flagged unmeasured."""
    snap = snap if snap is not None else memory_snapshot()
    if respect_policy:
        g = policy_gate()
        if not g["ok"]:
            return {"workers": 0, "requested": requested, "why": "policy: " + g["why"], "measured": snap.get("ok", False)}
    if not snap.get("ok"):
        return {"workers": min(requested, 1), "requested": requested, "measured": False,
                "why": "memory unreadable; one worker"}
    n = int(max(0.0, snap["commit_free_gb"] - safety_gb) // per_worker_gb)
    w = min(requested, n)
    return {"workers": w, "requested": requested, "measured": True, "commit_free_gb": snap["commit_free_gb"],
            "why": ("commit %.1f GB free: %d worker(s) of %.1f GB fit" % (snap["commit_free_gb"], n, per_worker_gb))
                   if w else "commit headroom %.1f GB too low for even one %.1f GB worker (+%.1f safety)"
                             % (snap["commit_free_gb"], per_worker_gb, safety_gb)}


def peak_commit_of_self() -> float | None:
    if os.name != "nt":
        return None

    class PMC(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    p = PMC()
    p.cb = ctypes.sizeof(p)
    h = ctypes.windll.kernel32.GetCurrentProcess()
    if ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(p), p.cb):
        return round(p.PeakPagefileUsage / 2 ** 30, 3)
    return None


# ---------------------------------------------------------------- manifests / journal
def manifest_path(name: str) -> Path:
    return STATE / "manifests" / (_safe_name(name) + ".json")


def journal_path(name: str) -> Path:
    return STATE / "journal" / (_safe_name(name) + ".json")


GATE_CACHE_S = 120


def gate_cached(max_age_s: float = GATE_CACHE_S) -> dict:
    """Never computes (the live gate has measured 31 s under commit pressure). Returns the last gate result
    with its age, or {"ok": None, "stale": True} when there is none / it is too old. For GUIs."""
    c = _read_json(STATE / "policy_gate_cache.json", None)
    if isinstance(c, dict) and "ok" in c and "t" in c:
        age = time.time() - c["t"]
        c["age_s"] = round(age, 1)
        c["stale"] = age > max_age_s
        return c
    return {"ok": None, "why": "no cached gate result; run: bw_build_infra.py gate", "stale": True}


def policy_gate() -> dict:
    r = _policy_gate_uncached()
    try:
        _atomic_write(STATE / "policy_gate_cache.json", json.dumps(dict(r, t=time.time())))
    except OSError:
        pass
    return r


def _policy_gate_uncached() -> dict:
    """Fail-closed gate: bw_approval_policy.evaluate('build_app', heavy) must say auto_approved.
    Deferred (BO7 running / state unknown), requires_owner, a missing or broken policy module: all WAIT."""
    try:
        import bw_approval_policy as ap
        v = ap.evaluate("build_app", {"heavy": True})
        verdict = v.get("verdict")
        if verdict == "auto_approved":
            return {"ok": True, "why": "auto_approved"}
        return {"ok": False, "why": "%s (%s)" % (verdict, ",".join(v.get("reasons", [])))}
    except Exception as e:                      # noqa: BLE001 - any failure to ask means do not build
        return {"ok": False, "why": "policy unavailable (%s: %s); failing closed" % (type(e).__name__, e)}


# ---------------------------------------------------------------- last-known-good + rollback
LKG_CAP_BYTES = int(os.environ.get("BW_LKG_CAP_MB", "512")) * 2 ** 20


LKG_NAME_CAP_BYTES = int(os.environ.get("BW_LKG_NAME_CAP_MB", "2048")) * 2 ** 20


def lkg_root() -> Path:
    """Where restore copies live. BW_LKG_DIR wins; else, when the state dir is on the default (C:) tree
    and E: exists, E:/Blackwing_Temp/build_infra_lkg (C: is the tight drive); else beside the state."""
    env = os.environ.get("BW_LKG_DIR")
    if env:
        return Path(env)
    if STATE == ROOT / "data" / "build_infra" and os.path.isdir("E:/Blackwing_Temp"):
        return Path("E:/Blackwing_Temp/build_infra_lkg")
    return STATE / "lkg"


def lkg_dir(name: str) -> Path:
    return lkg_root() / _safe_name(name)


def snapshot_lkg(name: str, outputs, memo: HashMemo) -> dict:
    """Keep last-known-good copies of outputs before a rebuild overwrites them.

    Only an output whose CURRENT hash equals the hash recorded by the last successful manifest is
    snapshotted: a file left half-written by a crashed build never becomes 'good'. Anything else keeps
    its existing lkg entry untouched (and with no manifest there is nothing proven good, so nothing new
    is recorded). Files over the cap are recorded by hash only and flagged not-restorable."""
    import shutil
    d = lkg_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    rec = _read_json(d / "lkg.json", {})
    man = _read_json(manifest_path(name), None)
    good = (man or {}).get("outputs", {})
    for o in outputs:
        o = os.path.abspath(str(o))
        if not os.path.isfile(o):
            continue
        h = memo.sha256(o)
        if good.get(o) != h:
            continue                                   # unproven (crash leftover / hand edit): keep prior lkg
        size = os.path.getsize(o)
        ent = {"sha256": h, "bytes": size, "restorable": False}
        if size <= LKG_CAP_BYTES:
            dst = d / (h[:16] + "_" + _safe_name(os.path.basename(o)))
            try:
                if not dst.is_file():
                    used = sum(f.stat().st_size for f in d.glob("*") if f.is_file() and f.name != "lkg.json")
                    if used + size > LKG_NAME_CAP_BYTES:
                        ent["why_not"] = "per-build lkg cap (%d MB) reached" % (LKG_NAME_CAP_BYTES // 2 ** 20)
                        rec[o] = ent
                        continue
                    shutil.copy2(o, dst)
                ent.update(restorable=True, copy=str(dst))
            except OSError as e:                       # full disk etc.: a failed snapshot must not fail the build
                ent["why_not"] = "snapshot failed: %s" % e
                if dst.is_file() and dst.stat().st_size != size:
                    os.replace(dst, str(dst) + ".partial")   # evidence, never deleted
        rec[o] = ent
    _atomic_write(d / "lkg.json", json.dumps(rec, indent=1))
    return rec


def rollback(name: str, memo: HashMemo | None = None) -> dict:
    """Restore outputs from the last-known-good snapshot (atomic replace, hash-verified)."""
    import shutil
    memo = memo or HashMemo()
    rec = _read_json(lkg_dir(name) / "lkg.json", {})
    res = {"restored": [], "not_restorable": [], "failed": []}
    for o, ent in rec.items():
        if not ent.get("restorable") or not os.path.isfile(ent.get("copy", "")):
            res["not_restorable"].append(o)
            continue
        try:
            if os.path.isfile(o) and os.stat(o).st_nlink > 1:
                # hard-linked (mod.ff <-> cod25/kmod_*.ff): replacing would break the link, so overwrite
                # IN PLACE from the verified lkg copy, then re-hash. The lkg copy is kept, so a torn
                # in-place write can be redone.
                if memo.sha256(ent["copy"]) != ent["sha256"]:
                    res["failed"].append("%s (lkg copy corrupt)" % o)
                    continue
                with open(ent["copy"], "rb") as src, open(o, "r+b") as dst:
                    while True:
                        b = src.read(CHUNK)
                        if not b:
                            break
                        dst.write(b)
                    dst.truncate()
                    dst.flush()
                    os.fsync(dst.fileno())
                if _stream_sha256(o) != ent["sha256"]:
                    res["failed"].append("%s (in-place restore hash mismatch; lkg copy kept)" % o)
                    continue
                res["restored"].append(o)
                res.setdefault("in_place", []).append(o)
                continue
            tmp = o + ".bwrb.tmp"
            shutil.copy2(ent["copy"], tmp)
            if memo.sha256(tmp) != ent["sha256"]:
                os.replace(tmp, tmp + ".bad")      # keep evidence, never delete
                res["failed"].append(o)
                continue
            os.replace(tmp, o)
            res["restored"].append(o)
        except OSError as e:
            res["failed"].append("%s (%s)" % (o, e))
            tmp = o + ".bwrb.tmp"
            if os.path.exists(tmp):                    # e.g. ENOSPC mid-copy: report it, do not delete
                res.setdefault("leftover_temp", []).append(tmp)
    return res


def classify_failure(stderr_text: str = "") -> str:
    """RESOURCE (retry later, same inputs) vs DEFECT (do not retry). Evidence: error text or low commit."""
    t = (stderr_text or "").lower()
    if any(k in t for k in ("memoryerror", "bad_alloc", "out of memory", "not enough memory",
                            "no space left", "enospc", "paging file")):
        return "RESOURCE"
    s = memory_snapshot()
    if s.get("ok") and s["commit_free_gb"] < 1.0:
        return "RESOURCE"
    return "DEFECT"


def fingerprint(inputs, params, tools, memo: HashMemo) -> dict:
    ih = hash_tree(inputs, memo)
    th = hash_tree(tools, memo)
    return {"inputs": ih, "tools": th, "params": params,
            "key": _digest({"i": ih, "t": th, "p": params})}


def plan(name: str, inputs=(), params=None, tools=(), outputs=(), memo: HashMemo | None = None,
         gate: bool = True) -> dict:
    """BUILD or SKIP, with the reason. SKIP only when a prior manifest matches on every axis, every
    declared output still exists with the recorded hash, and no interrupted journal is pending."""
    memo = memo or HashMemo()
    fp = fingerprint(inputs, params or {}, tools, memo)
    memo.save()
    gate = policy_gate() if gate else {"ok": True, "why": "gate disabled by caller"}
    if not gate["ok"]:
        return {"action": "WAIT", "reason": "approval policy: " + gate["why"], "key": fp["key"], "gated": True}
    jr = _read_json(journal_path(name), None)
    if jr and jr.get("state") == "in_progress":
        if pid_alive(jr.get("pid", 0)):
            return {"action": "WAIT", "reason": "same build is running (pid %s)" % jr["pid"], "key": fp["key"]}
        return {"action": "BUILD", "reason": "previous run interrupted (pid %s gone)" % jr.get("pid"),
                "key": fp["key"], "interrupted": True}
    man = _read_json(manifest_path(name), None)
    if not man or man.get("schema") != SCHEMA:
        return {"action": "BUILD", "reason": "no prior successful manifest", "key": fp["key"]}
    if man["key"] != fp["key"]:
        why = []
        if man["inputs"] != fp["inputs"]:
            ch = sorted(k for k in set(man["inputs"]) | set(fp["inputs"])
                        if man["inputs"].get(k) != fp["inputs"].get(k))
            why.append("inputs changed (%d: %s)" % (len(ch), ", ".join(os.path.basename(c) for c in ch[:3])))
        if man["tools"] != fp["tools"]:
            why.append("tool changed")
        if man["params"] != fp["params"]:
            why.append("params changed")
        return {"action": "BUILD", "reason": "; ".join(why), "key": fp["key"]}
    for o, h in man.get("outputs", {}).items():
        if not os.path.isfile(o):
            return {"action": "BUILD", "reason": "output missing: %s" % o, "key": fp["key"]}
        if memo.sha256(o) != h:
            memo.save()
            return {"action": "BUILD", "reason": "output altered since build: %s" % o, "key": fp["key"]}
    for o in outputs:
        if not os.path.exists(o):
            return {"action": "BUILD", "reason": "declared output missing: %s" % o, "key": fp["key"]}
    memo.save()
    return {"action": "SKIP", "reason": "inputs, params, tools and outputs unchanged", "key": fp["key"]}


def begin(name: str, inputs=(), params=None, tools=(), memo: HashMemo | None = None, outputs=()) -> dict:
    memo = memo or HashMemo()
    fp = fingerprint(inputs, params or {}, tools, memo)
    memo.save()
    rec = {"schema": SCHEMA, "state": "in_progress", "pid": os.getpid(), "started": time.time(),
           "key": fp["key"], "fp": fp, "mem_at_start": memory_snapshot(),
           "args": {"params": params or {}, "tools": [str(t) for t in tools]}}
    if outputs:
        rec["lkg"] = snapshot_lkg(name, outputs, memo)
        memo.save()
    _atomic_write(journal_path(name), json.dumps(rec, indent=1))
    return rec


def end(name: str, outputs=(), ok: bool = True, memo: HashMemo | None = None, extra=None, inputs=None) -> dict:
    memo = memo or HashMemo()
    jr = _read_json(journal_path(name), None)
    if not jr:
        raise RuntimeError("end() without begin() for %r" % name)
    if inputs is not None and ok:                 # learned inputs: re-fingerprint over declared + learned files, now
        a = jr.get("args", {})
        jr["fp"] = fingerprint(inputs, a.get("params", {}), a.get("tools", []), memo)
        jr["key"] = jr["fp"]["key"]
    dur = round(time.time() - jr["started"], 3)
    run = {"name": name, "ok": ok, "seconds": dur, "action": "BUILD", "key": jr["key"],
           "peak_commit_gb": peak_commit_of_self(), "t": time.time()}
    if extra:
        run.update(extra)
    missing = [str(o) for o in outputs if not os.path.isfile(o)]
    if ok and missing:
        ok = False
        run["ok"] = False
        run["missing_outputs"] = missing[:10]
    if ok:
        outs = {str(o): memo.sha256(o) for o in outputs if os.path.isfile(o)}
        man = {"schema": SCHEMA, "name": name, "key": jr["key"], "inputs": jr["fp"]["inputs"], "tools": jr["fp"]["tools"],
               "params": jr["fp"]["params"], "outputs": outs, "built": time.time(), "seconds": dur}
        _atomic_write(manifest_path(name), json.dumps(man, indent=1))   # manifest first, then clear journal
        memo.save()
    jr["state"] = "done" if ok else "failed"
    jr["ended"] = time.time()
    _atomic_write(journal_path(name), json.dumps(jr, indent=1))
    log_run(run)
    return run


def log_run(rec: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / "runs.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, separators=(",", ":")) + "\n")


def recover() -> list:
    """Interrupted builds: journal in_progress, owner pid gone. Reports; never deletes partial output."""
    out = []
    d = STATE / "journal"
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        jr = _read_json(f, None)
        if jr and jr.get("state") == "in_progress" and not pid_alive(jr.get("pid", 0)):
            out.append({"name": f.stem, "pid": jr.get("pid"),
                        "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(jr["started"])),
                        "action": "rerun the build; it plans as BUILD (interrupted). Partial outputs are "
                                  "untouched - inspect, do not assume valid."})
    return out


def doctor_findings(commit_warn_gb: float = 4.0, commit_red_gb: float = 1.5) -> list:
    """Read-only adapter for Blocker Doctor: plain dicts with Finding's fields (id,title,kind,severity,
    detail,fix,evidence). No repairs. Doctor imports this; this module imports nothing from Doctor."""
    out = []
    for r in recover():
        out.append({"id": "build.interrupted.%s" % r["name"], "title": "Interrupted build: %s" % r["name"],
                    "kind": "INTERNAL", "severity": "YELLOW",
                    "detail": "journal in_progress since %s, owner pid %s is gone" % (r["started"], r["pid"]),
                    "fix": "rerun with bw_build_infra run (plans as BUILD); partial output is untouched",
                    "evidence": [str(journal_path(r["name"]))]})
    m = memory_snapshot()
    if m.get("ok"):
        f = m["commit_free_gb"]
        sev = "RED" if f < commit_red_gb else "YELLOW" if f < commit_warn_gb else "GREEN"
        out.append({"id": "build.commit_headroom", "title": "Commit headroom for large conversions",
                    "kind": "OK" if sev == "GREEN" else "EXTERNAL", "severity": sev,
                    "detail": "%.1f GB commit free of %.1f (RAM free %.1f GB)" % (f, m["commit_limit_gb"], m["ram_free_gb"]),
                    "fix": "close heavy processes, use --workers 1, or owner raises the page file",
                    "evidence": ["bw_build_infra.py memory"]})
    g = policy_gate()
    out.append({"id": "build.policy_gate", "title": "Approval policy for heavy builds",
                "kind": "OK" if g["ok"] else "EXTERNAL", "severity": "GREEN" if g["ok"] else "YELLOW",
                "detail": g["why"], "fix": "" if g["ok"] else "wait for BO7 to close / owner approval", "evidence": []})
    return out


def dependency_graph() -> dict:
    """{build_name: {"reads": set(paths), "writes": set(paths)}} from successful manifests."""
    g = {}
    d = STATE / "manifests"
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        m = _read_json(f, None)
        if not m or m.get("schema") != SCHEMA:
            continue
        g[m.get("name", f.stem)] = {"reads": set(m.get("inputs", {})) | set(m.get("tools", {})),
                     "writes": set(m.get("outputs", {}))}
    return g


def affected_by(changed, graph: dict | None = None) -> dict:
    """Builds that must re-run if `changed` paths change: direct readers, then (transitively) builds that
    read anything those builds write. Returns {name: depth}; depth 1 = direct. Cycle-safe (BFS)."""
    graph = graph if graph is not None else dependency_graph()
    norm = lambda p: os.path.abspath(str(p))
    frontier = {norm(c) for c in changed}
    seen, depth = {}, 0
    while frontier:
        depth += 1
        nxt = set()
        for name, g in graph.items():
            if name in seen:
                continue
            if {norm(x) for x in g["reads"]} & frontier:
                seen[name] = depth
                nxt |= {norm(x) for x in g["writes"]}
        frontier = nxt
    return seen


def telemetry() -> dict:
    runs = []
    p = STATE / "runs.jsonl"
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue                    # torn last line from a crash: skip, never fail
            if isinstance(rec, dict):       # valid JSON that is not an object (7, [1]) is also skipped
                runs.append(rec)
    by = {}
    for r in runs:
        by.setdefault(r.get("name", "?"), []).append(r)
    summary = {}
    for n, rs in by.items():
        built = sorted(x["seconds"] for x in rs if x.get("action") == "BUILD" and x.get("ok"))
        skips = sum(1 for x in rs if x.get("action") == "SKIP")
        summary[n] = {"runs": len(rs), "built": len(built), "skipped": skips,
                      "failed": sum(1 for x in rs if not x.get("ok", True)),
                      "hit_rate": round(skips / len(rs), 3) if rs else 0,
                      "mean_build_s": round(sum(built) / len(built), 2) if built else None,
                      "p95_build_s": built[min(len(built) - 1, int(0.95 * len(built)))] if built else None,
                      "seconds_saved_est": round(skips * (sum(built) / len(built)), 1) if built else 0,
                      "max_peak_commit_gb": max([x.get("peak_commit_gb") or 0 for x in rs] or [0])}
    return {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "schema": SCHEMA,
            "total_runs": len(runs), "builds": summary, "interrupted": recover(),
            "memory": memory_snapshot()}


# ---------------------------------------------------------------- duplicates (read-only)
def dupes(roots, min_mb: float = 8.0, limit: int = 200) -> dict:
    """Size bucket -> first/last-64K hash -> full hash. READ-ONLY. Returns a PROPOSAL only."""
    minb = int(min_mb * 2 ** 20)
    buckets = {}
    scanned = 0
    hardlinked = 0
    seen_ids = set()
    for r in roots:
        for dp, dn, fn in os.walk(r):
            for n in fn:
                p = os.path.join(dp, n)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if st.st_size >= minb:
                    ident = (st.st_dev, st.st_ino)
                    if st.st_ino and ident in seen_ids:     # hard link of a file already counted: no space to reclaim
                        hardlinked += 1
                        continue
                    seen_ids.add(ident)
                    scanned += 1
                    buckets.setdefault(st.st_size, []).append(p)
    memo = HashMemo(STATE / "hashmemo_dupes.json")

    def edge(p):
        with open(p, "rb") as f:
            a = f.read(65536)
            f.seek(max(0, os.path.getsize(p) - 65536))
            return hashlib.sha256(a + f.read(65536)).hexdigest()
    groups = []
    errors = []
    for size, ps in buckets.items():
        if len(ps) < 2:
            continue
        by_edge = {}
        for p in ps:
            try:
                by_edge.setdefault(edge(p), []).append(p)
            except OSError:
                continue
        for eps in by_edge.values():
            if len(eps) < 2:
                continue
            by_full = {}
            for p in eps:
                try:
                    by_full.setdefault(memo.sha256(p), []).append(p)
                except (OSError, MemoryError) as e:
                    errors.append({"path": p, "error": type(e).__name__})
            for h, fps in by_full.items():
                if len(fps) > 1:
                    groups.append({"sha256": h, "bytes": size, "copies": len(fps),
                                   "reclaimable_gb": round(size * (len(fps) - 1) / 2 ** 30, 3),
                                   "paths": sorted(fps)})
    memo.save()
    groups.sort(key=lambda g: -g["reclaimable_gb"])
    return {"scanned_files_ge_min": scanned, "min_mb": min_mb, "hardlink_aliases_ignored": hardlinked, "duplicate_groups": len(groups),
            "reclaimable_gb_total": round(sum(g["reclaimable_gb"] for g in groups), 2),
            "groups": groups[:limit], "unreadable_skipped": errors[:50], "unreadable_count": len(errors),
            "policy": "PROPOSAL ONLY. Nothing deleted. Owner approval is required before any removal; "
                      "move (never rm) to F:/Blackwing_Backups/holding. Hard-linked kmod_*.ff pairs are "
                      "intentional and must not be 'deduplicated'."}


def dir_sizes(root: str, budget_s: float = 30.0, top: int = 15) -> dict:
    """Bounded read-only size scan of each immediate child of `root`. Every child gets budget_s seconds;
    one that runs out is reported as partial (lower bound), never as complete. Hard links counted once."""
    rows, seen = [], set()
    for ent in sorted(os.scandir(root), key=lambda e: e.name):
        t0, total, files, partial = time.time(), 0, 0, False
        stack = [ent.path] if ent.is_dir(follow_symlinks=False) else []
        if not stack:
            try:
                total, files = ent.stat().st_size, 1
            except OSError:
                pass
        while stack:
            if time.time() - t0 > budget_s:
                partial = True
                break
            try:
                with os.scandir(stack.pop()) as it:
                    for e in it:
                        try:
                            if e.is_dir(follow_symlinks=False):
                                stack.append(e.path)
                            elif e.is_file(follow_symlinks=False):
                                st = e.stat()
                                if st.st_ino and (st.st_dev, st.st_ino) in seen:
                                    continue
                                seen.add((st.st_dev, st.st_ino))
                                total += st.st_size
                                files += 1
                        except OSError:
                            continue
            except OSError:
                continue
        rows.append({"name": ent.name, "gb": round(total / 2 ** 30, 3), "files": files,
                     "complete": not partial, "stale_lock": ent.name.startswith("acts.lock.stale.")})
    rows.sort(key=lambda r: -r["gb"])
    return {"root": root, "budget_s_per_child": budget_s,
            "total_gb_lower_bound": round(sum(r["gb"] for r in rows), 2),
            "incomplete_children": [r["name"] for r in rows if not r["complete"]],
            "top": rows[:top], "policy": "PROPOSAL ONLY; nothing deleted; move to F:/Blackwing_Backups/holding after owner OK"}


# ---------------------------------------------------------------- learned inputs (file-read tracing)
# Hand-listing a build's inputs is how a false SKIP happens. `run --learn` runs a Python child with an audit hook that
# records every file it opens for READING (also in its non-isolated Python children), and the next plan() treats those
# files as inputs. Limits: only Python children, only files read in the last successful run, `python -I` children are
# not traced (they ignore PYTHONPATH). A SKIP says "nothing the last run read has changed", not "the code is correct".
_TRACE_SITECUSTOMIZE = chr(10).join([
    "import atexit, json, os, sys",
    "_out = os.environ.get('BW_TRACE_OUT')",
    "_seen = set()",
    "def _hook(ev, args):",
    "    if ev == 'open' and args:",
    "        p, mode = args[0], (args[1] if len(args) > 1 else None)",
    "        if isinstance(p, (str, bytes, os.PathLike)) and (mode is None or not any(c in str(mode) for c in 'wax+')):",
    "            try: _seen.add(os.fsdecode(p))",
    "            except Exception: pass",
    "def _dump():",
    "    try:",
    "        with open(_out + '.' + str(os.getpid()), 'w', encoding='utf-8') as f: json.dump(sorted(_seen), f)",
    "    except Exception: pass",
    "if _out:",
    "    sys.addaudithook(_hook)",
    "    atexit.register(_dump)",
    "# chain to the sitecustomize we shadowed (a project's own must keep working)",
    "try:",
    "    import importlib.machinery as _m, importlib.util as _u",
    "    _here = os.path.normcase(os.path.dirname(os.path.abspath(__file__)))",
    "    _rest = [x for x in sys.path if os.path.normcase(os.path.abspath(x or '.')) != _here]",
    "    _spec = _m.PathFinder.find_spec('sitecustomize', _rest)",
    "    if _spec and _spec.loader:",
    "        _mod = _u.module_from_spec(_spec)",
    "        _spec.loader.exec_module(_mod)",
    "except Exception:",
    "    pass",
])


TRACE_SKIP_TEMP = True      # real builds: files under %TEMP% are tool scratch, not inputs (tests turn this off)


def _learned_path(name: str) -> Path:
    return STATE / "learned" / (_safe_name(name) + ".json")


def learned_inputs(name: str) -> list:
    d = _read_json(_learned_path(name), [])
    return [p for p in d if isinstance(p, str)] if isinstance(d, list) else []


def _filter_trace(paths, extra_exclude=()) -> list:
    """Keep real project/data files; drop interpreter, site-packages, bytecode, temp, devices and our own state."""
    import sysconfig
    skip = [os.path.normcase(os.path.abspath(x)) for x in
            {sys.prefix, sys.base_prefix, sysconfig.get_paths().get("stdlib", ""), sysconfig.get_paths().get("purelib", ""),
             tempfile.gettempdir() if TRACE_SKIP_TEMP else "", str(STATE), *extra_exclude} if x]
    device = chr(92) * 2 + "."
    keep = set()
    for p in paths:
        try:
            a = os.path.abspath(p)
        except (OSError, ValueError):
            continue
        n = os.path.normcase(a)
        if n.startswith(os.path.normcase(device)) or n.endswith((".pyc", ".pyd")) or "__pycache__" in n or not os.path.isfile(a):
            continue
        if any(n == x or n.startswith(x + os.sep) for x in skip):
            continue
        keep.add(a)
    return sorted(keep)


def run_traced(cmd, **kw):
    """subprocess.run(cmd) with file-read tracing. Returns (CompletedProcess, learned_paths). Only meaningful when
    cmd starts a Python interpreter; for anything else the list is simply empty."""
    td = Path(tempfile.mkdtemp(prefix="bwtrace_"))
    (td / "sitecustomize.py").write_text(_TRACE_SITECUSTOMIZE, encoding="utf-8")
    env = dict(kw.pop("env", None) or os.environ)
    env["PYTHONPATH"] = str(td) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["BW_TRACE_OUT"] = str(td / "trace")
    pr = subprocess.run(cmd, env=env, **kw)
    raw = set()
    for f in td.glob("trace.*"):
        d = _read_json(f, [])
        if isinstance(d, list):
            raw.update(x for x in d if isinstance(x, str))
    return pr, _filter_trace(raw, extra_exclude=(str(td),))


def run_build(name, cmd, inputs=(), params=None, tools=(), outputs=(), retries=0, backoff=60,
              gate=policy_gate, sleep=time.sleep, out=print, learn=False) -> int:
    """plan -> (SKIP | begin -> run -> end). A failed run rolls its outputs back to last-known-good. Only
    RESOURCE failures are retried (up to `retries`, after `backoff` s and a fresh gate check); DEFECT never.
    Exit: the command's rc; 0 on SKIP; 4 when waiting (same build running / gate says no)."""
    params = params or {}
    declared = [str(x) for x in inputs]
    learned = learned_inputs(name)
    inputs = declared + [x for x in learned if x not in declared]
    if learned:
        out("learned inputs: %d file(s) read by the last successful run are tracked" % len(learned))
    pl = plan(name, inputs, params, tools, outputs, gate=False)
    g = gate()
    if not g["ok"]:
        out("plan: WAIT - approval policy: " + g["why"])
        return 4
    out("plan: %s - %s" % (pl["action"], pl["reason"]))
    if pl["action"] == "SKIP":
        log_run({"name": name, "ok": True, "seconds": 0, "action": "SKIP", "key": pl["key"], "t": time.time()})
        return 0
    if pl["action"] == "WAIT":
        return 4
    rc = 1
    for attempt in range(retries + 1):
        begin(name, inputs, params, tools, outputs=outputs)
        seen = None
        if learn:
            pr, seen = run_traced(cmd, stderr=subprocess.PIPE, text=True)
        else:
            pr = subprocess.run(cmd, stderr=subprocess.PIPE, text=True)
        sys.stderr.write(pr.stderr or "")
        rc = pr.returncode
        kind = "OK" if rc == 0 else classify_failure(pr.stderr)
        new_inputs = None
        if rc == 0 and seen is not None:
            outs = {os.path.normcase(os.path.abspath(str(o))) for o in outputs}
            seen = [x for x in seen if os.path.normcase(x) not in outs]          # a build's own outputs are not inputs
            _atomic_write(_learned_path(name), json.dumps(seen, indent=0))
            new_inputs = declared + [x for x in seen if x not in declared]
            out("learned %d input file(s) from this run" % len(seen))
        end(name, outputs, ok=(rc == 0), extra={"rc": rc, "class": kind, "attempt": attempt}, inputs=new_inputs)
        if rc == 0:
            return 0
        out("failed rc=%s class=%s; rollback: %s" % (rc, kind, json.dumps(rollback(name))))
        if kind != "RESOURCE" or attempt >= retries:
            return rc
        out("resource failure: waiting %ds then retrying (%d/%d)" % (backoff, attempt + 1, retries))
        sleep(backoff)
        if not gate()["ok"]:
            return 4
    return rc


# ---------------------------------------------------------------- CLI
def _cli(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    for c in ("plan", "run"):
        s = sp.add_parser(c)
        s.add_argument("--name", required=True)
        s.add_argument("--input", action="append", default=[])
        s.add_argument("--tool", action="append", default=[])
        s.add_argument("--output", action="append", default=[])
        s.add_argument("--param", action="append", default=[], help="key=value")
        if c == "run":
            s.add_argument("--learn", action="store_true", help="trace the Python child's file reads and track them as inputs next time")
            s.add_argument("--retries", type=int, default=0, help="retries for RESOURCE failures only")
            s.add_argument("--backoff", type=int, default=60)
            s.add_argument("cmd_", nargs=argparse.REMAINDER)
    sp.add_parser("recover")
    s = sp.add_parser("affected")
    s.add_argument("changed", nargs="+")
    s = sp.add_parser("rollback")
    s.add_argument("--name", required=True)
    s = sp.add_parser("gate")
    sp.add_parser("telemetry")
    s = sp.add_parser("dupes")
    s.add_argument("roots", nargs="+")
    s.add_argument("--min-mb", type=float, default=8.0)
    s.add_argument("--out")
    s = sp.add_parser("sizes")
    s.add_argument("root")
    s.add_argument("--budget-s", type=float, default=30.0)
    s.add_argument("--out")
    s = sp.add_parser("workers")
    s.add_argument("--requested", type=int, default=2)
    s.add_argument("--per-worker-gb", type=float, default=4.0)
    s = sp.add_parser("budget")
    s.add_argument("--per-worker-gb", type=float, default=4.0)
    s.add_argument("--max-workers", type=int, default=4)
    s = sp.add_parser("memory")
    s.add_argument("--need-gb", type=float, default=0)
    a = ap.parse_args(argv)
    params = dict(p.split("=", 1) for p in getattr(a, "param", []))
    if a.cmd == "plan":
        print(json.dumps(plan(a.name, a.input, params, a.tool, a.output), indent=1))
    elif a.cmd == "run":
        cmd = [c for c in a.cmd_ if c != "--"]
        return run_build(a.name, cmd, a.input, params, a.tool, a.output, a.retries, a.backoff, learn=a.learn)
    elif a.cmd == "affected":
        print(json.dumps(affected_by(a.changed), indent=1))
    elif a.cmd == "rollback":
        print(json.dumps(rollback(a.name), indent=1))
    elif a.cmd == "gate":
        print(json.dumps(policy_gate()))
    elif a.cmd == "sizes":
        r = dir_sizes(a.root, a.budget_s)
        if a.out:
            _atomic_write(Path(a.out), json.dumps(r, indent=1))
        print(json.dumps(r, indent=1))
    elif a.cmd == "workers":
        print(json.dumps(safe_workers(a.requested, a.per_worker_gb)))
    elif a.cmd == "budget":
        b = resource_budget(a.per_worker_gb, a.max_workers)
        _atomic_write(STATE / "resource_state.json", json.dumps(b, indent=1))
        print(json.dumps(b, indent=1))
    elif a.cmd == "recover":
        print(json.dumps(recover(), indent=1))
    elif a.cmd == "telemetry":
        t = telemetry()
        _atomic_write(STATE / "telemetry.json", json.dumps(t, indent=1))
        print(json.dumps(t, indent=1))
    elif a.cmd == "dupes":
        r = dupes(a.roots, a.min_mb)
        if a.out:
            _atomic_write(Path(a.out), json.dumps(r, indent=1))
        print(json.dumps({k: v for k, v in r.items() if k != "groups"}, indent=1))
        for g in r["groups"][:10]:
            print("%.2f GB x%d  %s" % (g["reclaimable_gb"], g["copies"], g["paths"][0]))
    elif a.cmd == "memory":
        out = {"snapshot": memory_snapshot(), "top_commit": top_commit()}
        if a.need_gb:
            out["gate"] = memory_gate(a.need_gb)
        print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
