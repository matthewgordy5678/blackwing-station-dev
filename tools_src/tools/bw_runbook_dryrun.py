r"""bw_runbook_dryrun.py (Claude 2, 2026-12-07, task CHAIN-DRYRUN-030): replay the install steps of
docs/OWNER_SESSION_RUNBOOK_NEXT.md on a SCRATCH copy of the installed files, so the owner's session cannot get stuck halfway.

What it does (read only toward the game: files under the Kronos root are only READ, to seed the scratch copy):
  - takes every "## 2<x>." step from --first to --last in runbook order;
  - reads the install code block of each step (not the Rollback block) and replays a small PowerShell subset:
      $v = "..."                                  variables, "$v\..." interpolation
      if ((Get-FileHash <path> ...).Hash -ne "H") hash guard (installed or staged file)
      Copy-Item <src>[, <src2>] <dst>             backup copy (dst outside the Kronos root) or install copy (dst inside)
      (Get-FileHash <p>[,<p2>] ...).Hash  # expect H [and H2]   end check (full hashes or 8+ hex prefixes with "...")
      (Get-Item <p>).LastWriteTime = Get-Date     mtime touch (12-07, RUNBOOK-CHAIN-047): the file must exist; done on the scratch copy
      Get-Process / New-Item / Out-Null           ignored (BO7 check, folders)
    Paths under the Kronos root are mapped into the scratch folder; relative paths are the repo (staged\..., data\...).
  - keeps going after a failure (each step runs on what the previous steps left) and reports, per step: guards, copies,
    end hashes, and the first step where the owner would stop.

    py -3.12 tools/bw_runbook_dryrun.py [--first 2b] [--last 2q] [--json out.json] [--scratch DIR]

Continue mode (DRYRUN-CONT-168, Claude 4, 12-07): split a long range into parts that each fit the 30-minute limit.
    part 1: ... --first 2b --last 2m --json p1.json
    part 2: ... --first 2n --last 2z --continue-from p1.json [--json p2.json]
  Part 2 runs in part 1's scratch folder and starts from part 1's output there, NOT from the game files: every path
  part 1 already looked at (seeded) is never re-read from Kronos. It fails closed (exit 2, nothing replayed) if the
  previous json is not a dry-run result, its scratch folder or any of its final files is missing, a file's SHA-256
  differs, or --first is not after the previous part's --last. Without --continue-from nothing changes.
Exit code: 0 = the whole range replays cleanly, 1 = at least one step would stop, 2 = usage / parse error.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNBOOK = os.path.join(REPO, "docs", "OWNER_SESSION_RUNBOOK_NEXT.md")
KRONOS = r"C:\BO7 Kronos\cod25\kronos"
HEX = re.compile(r"\b([0-9A-Fa-f]{64}|[0-9A-Fa-f]{8,63}(?=\.\.\.))")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest().upper()


def norm(p):
    return p.replace("/", "\\").rstrip("\\")


def order(k):
    """step key order: 2b < 2y < 2y2 < 2z < 2aa < 2ab (letters, then a digit suffix; 12-07 fix for '2y2')"""
    m = re.match(r"2([a-z]+)(\d*)$", k)
    if not m:
        raise SystemExit("not a step key: %r (use e.g. 2b, 2y2, 2ab)" % k)
    return (len(m.group(1)), m.group(1), int(m.group(2) or 0))


def steps_of(text, first, last):
    """[(key, title, install_block_lines or None)] for the '## 2x.' steps from first to last (runbook order)"""
    text = text.replace("\r", "")
    out = []
    for sec in re.split(r"\n(?=## )", text):
        m = re.match(r"## (2[a-z]+\d*)\. ?(.*)", sec)
        if not m:
            continue
        key = m.group(1)
        if not order(first) <= order(key) <= order(last):
            continue
        if re.match(r"SKIP\b", m.group(2)):
            out.append((key, m.group(2).strip(), "SKIP"))
            continue
        block = None
        pos = 0
        for fm in re.finditer(r"```[a-zA-Z]*\n(.*?)```", sec, re.S):
            before = sec[pos:fm.start()]
            pos = fm.end()
            last_para = before.strip().split("\n")[-1] if before.strip() else ""
            if re.search(r"rollback", last_para, re.I):
                continue
            if re.search(r"Copy-Item|Get-FileHash", fm.group(1)):
                block = fm.group(1).split("\n")
                break
        out.append((key, m.group(2).strip(), block))
    return sorted(out, key=lambda x: order(x[0]))


class Replay:
    def __init__(self, scratch, kronos=KRONOS, repo=REPO):
        self.scratch, self.kronos, self.repo = scratch, norm(kronos), repo
        self.seeded = {}
        self.repo_writes = set()

    def map(self, p, write=False):
        """runbook path -> real path we may READ (seed) and the scratch path we use"""
        p = norm(p)
        rel = not re.match(r"^[A-Za-z]:\\", p) and not p.lower().startswith("data\\backups\\")
        if rel and (write or p.lower() in self.repo_writes):   # 12-07: a repo file as copy TARGET goes to scratch, never the repo
            self.repo_writes.add(p.lower())
            return os.path.join(self.scratch, "repo_writes", p), False
        if p.lower().startswith(self.kronos.lower() + "\\"):
            rel = p[len(self.kronos) + 1:]
            s = os.path.join(self.scratch, "kronos", rel)
            if s not in self.seeded:              # first touch: copy the real installed file in (read only)
                self.seeded[s] = os.path.isfile(p)
                if os.path.isfile(p):
                    os.makedirs(os.path.dirname(s), exist_ok=True)
                    shutil.copyfile(p, s)
            return s, True
        if re.match(r"^[A-Za-z]:\\", p):               # other absolute paths (F: backups): into scratch, never the real place
            return os.path.join(self.scratch, "other", p[0], p[3:]), False
        if p.lower().startswith("data\\backups\\"):      # repo backups go to scratch too
            return os.path.join(self.scratch, "repo_backups", p[len("data\\backups\\"):]), False
        return os.path.join(self.repo, p), False         # staged\... read from the repo


def expand(s, env):
    return re.sub(r"\$(\w+)", lambda m: env.get(m.group(1), m.group(0)), s)


def args_of(s, env):
    """quoted or bare PowerShell args, comma lists kept together as lists"""
    toks = re.findall(r'"([^"]*)"|\'([^\']*)\'|(,)|(\$\w+)|(\S+)', s)
    out, cur = [], None
    for q1, q2, comma, var, bare in toks:
        if comma:
            cur = out.pop() if out else []
            cur = cur if isinstance(cur, list) else [cur]
            out.append(cur)
            continue
        v = q1 or q2 or (env.get(var[1:], var) if var else bare)
        v = expand(v, env)
        if cur is not None:
            out[-1].append(v)
            cur = None
        else:
            out.append(v)
    return out


def run_step(key, title, block, rp, env):
    r = {"step": key, "title": title[:120], "guards": [], "copies": [], "expect": [], "problems": []}
    if block is None:
        r["status"] = "no install block (PREPARED / manual step) - skipped"
        return r
    if block == "SKIP":
        r["status"] = "SKIP (marked SKIP in the runbook) - not replayed"
        return r
    pending = []
    for raw in block:
        line = raw.strip()
        if not line or line.startswith("#") and "expect" not in line:
            continue
        m = re.match(r'\$(\w+)\s*=\s*"([^"]*)"\s*$', line)
        if m:
            env[m.group(1)] = expand(m.group(2), env)
            continue
        if line.startswith("if (Get-Process"):
            continue
        if "Get-FileHash" in line:
            alg = re.findall(r"-Algorithm\s+(\w+)", line)
            if any(a.upper() != "SHA256" for a in alg):
                r["problems"].append("hash line with another algorithm (not checked): " + line[:80])
                continue
            line = re.sub(r"\s*-Algorithm\s+SHA256", "", line, flags=re.I)   # SHA256 is Get-FileHash's default
        m = re.match(r'if \(\(Get-FileHash (.+?)\)\.Hash(?:\.ToLower\(\))? -ne ["\']([0-9A-Fa-f]{64})["\']\)', line)
        if m:
            p = args_of(m.group(1), env)[0]
            sp, g_inst = rp.map(p)
            got = sha(sp) if os.path.isfile(sp) else None
            ok = got == m.group(2).upper()
            r["guards"].append({"file": p, "want": m.group(2).upper(), "got": got, "ok": ok, "install": g_inst})
            if not ok:
                r["problems"].append("guard %s: want %s.. got %s" % (os.path.basename(p), m.group(2)[:8].upper(), (got or "MISSING")[:8]))
            continue
        if line.startswith("New-Item") or line == "":
            continue
        m = re.match(r"\(Get-Item (.+?)\)\.LastWriteTime\s*=\s*Get-Date\s*$", line)
        if m:                                       # 12-07 RUNBOOK-CHAIN-047: mtime touch after an install copy
            p = args_of(m.group(1), env)[0]
            sp, inst = rp.map(p)
            ok = os.path.isfile(sp)
            if ok:
                os.utime(sp, None)                  # scratch copy only (Kronos paths are mapped into scratch)
            r.setdefault("touches", []).append({"file": p, "install": inst, "ok": ok})
            if not ok:
                r["problems"].append("touch: file missing: " + os.path.basename(p))
            continue
        m = re.match(r"Copy-Item (.+)$", line)
        if m:
            a = args_of(m.group(1).replace("-Force", ""), env)
            if len(a) < 2:
                r["problems"].append("cannot read: " + line)
                continue
            srcs, dst = (a[0] if isinstance(a[0], list) else [a[0]]), a[1]
            dsp, inst = rp.map(dst, write=True)
            for s in srcs:
                ssp, _ = rp.map(s)
                c = {"src": s, "dst": dst, "install": inst}
                if not os.path.isfile(ssp):
                    c["ok"] = False
                    r["problems"].append("copy source missing: " + s)
                else:
                    target = os.path.join(dsp, os.path.basename(ssp)) if (dst.endswith("\\") or os.path.isdir(dsp) or len(srcs) > 1) else dsp
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    shutil.copyfile(ssp, target)
                    c["ok"], c["sha"] = True, sha(target)
                r["copies"].append(c)
            continue
        m = re.match(r"\(Get-FileHash (.+?)\)\.Hash", line)
        if m:
            pending = [rp.map(p)[0] for p in (lambda x: x[0] if isinstance(x[0], list) else x)(args_of(m.group(1), env))]
            want = HEX.findall(line.split("#", 1)[1]) if "#" in line else []
            if want:
                r["expect"] += check_expect(pending, want, r)
                pending = []
            continue
        if "Get-FileHash" in line:                  # 12-07: never pass a hash line silently
            r["problems"].append("hash line not understood (not checked): " + line[:80])
            continue
        if line.startswith("#") and "expect" in line and pending:
            r["expect"] += check_expect(pending, HEX.findall(line), r)
            pending = []
            continue
        if re.match(r"(Remove-Item|Move-Item|Set-Content|Out-File|git |py )", line):
            r["problems"].append("command not replayed (needs a human look): " + line[:80])
    if pending:
        r["problems"].append("end check without an expected hash: " + ", ".join(os.path.basename(p) for p in pending))
    if COMPILE_GATE["on"]:                          # TOOL-UPGRADE-103 (Claude 4): every installed .gsc head must compile
        for c in r["copies"]:
            if not (c.get("install") and c.get("ok")):
                continue
            target = rp.map(c["dst"])[0]
            if os.path.isdir(target):
                target = os.path.join(target, os.path.basename(rp.map(c["src"])[0]))
            if not target.lower().endswith(".gsc") or not os.path.isfile(target):
                continue
            g = compile_gate(target)
            r.setdefault("compile", []).append(dict(g, file=os.path.basename(target)))
            if not g["ok"]:
                r["problems"].append("acts compile gate %s: %s" % (os.path.basename(target), g["detail"][:200]))
    if any(c["install"] for c in r["copies"]):      # 12-07: an install with nothing checked is never "OK"
        if not r["guards"]:
            r["problems"].append("install block has 0 parsed hash guards")
        if not r["expect"]:
            r["problems"].append("install block has 0 parsed end checks")
    r["status"] = "OK" if not r["problems"] else "WOULD STOP"
    # 12-07: a step that is already done (every failing guard is an installed file that already has one of this step's
    # end hashes, and the end check passes) is reported as ALREADY INSTALLED, not as a stop
    bad = [g for g in r["guards"] if not g["ok"]]
    ends = [e["want"] for e in r["expect"]]
    if (bad and r["expect"] and all(e["ok"] for e in r["expect"]) and all(g["install"] and g["got"] for g in bad)
            and all(any(g["got"].startswith(w) for w in ends) for g in bad)
            and all(p.startswith("guard ") for p in r["problems"])):
        r["status"] = "ALREADY INSTALLED (installed files already have the end hashes; guards skipped)"
        r["problems"] = []
    return r


# TOOL-UPGRADE-103 item 3 (Claude 4, 2026-12-07): acts compile gate. Lint-clean heads 2t..2af did NOT compile
# (`foreach (level.x in ...)`), and Kronos compiles the .gsc at load, so an install step whose .gsc does not compile
# Kronos-style (acts gscc -g bo7 -p bo7 --name custom_scripts/<n>.gsc, GetZero 0) is a stop. Scratch only.
COMPILE_GATE = {"on": False, "cache": {}, "compiler": None}


def compile_gate(path):
    """{'ok', 'detail'} for one scratch .gsc; cached by content hash. Fails closed when acts is missing."""
    key = sha(path)
    if key in COMPILE_GATE["cache"]:
        return COMPILE_GATE["cache"][key]
    fn = COMPILE_GATE["compiler"]
    if fn is None:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import gsc_bundle
        if not gsc_bundle.ACTS or not os.path.isfile(gsc_bundle.ACTS):
            res = {"ok": False, "detail": "acts.exe not found - compile gate cannot run"}
            COMPILE_GATE["cache"][key] = res
            return res
        work = tempfile.mkdtemp(prefix="bw_dryrun_acts_")
        try:
            g = gsc_bundle.check_gsc(path, work, kronos_name=os.path.splitext(os.path.basename(path))[0])
        finally:
            shutil.rmtree(work, ignore_errors=True)
        res = {"ok": bool(g.get("ok")), "detail": g.get("detail", "")}
    else:
        res = fn(path)
    COMPILE_GATE["cache"][key] = res
    return res


def check_expect(paths, wants, r):
    out = []
    for i, w in enumerate(wants):
        if i >= len(paths):
            break
        got = sha(paths[i]) if os.path.isfile(paths[i]) else None
        ok = bool(got) and got.startswith(w.upper())
        out.append({"file": paths[i], "want": w.upper(), "got": got, "ok": ok})
        if not ok:
            r["problems"].append("end hash: want %s.. got %s" % (w[:8].upper(), (got or "MISSING")[:8]))
    return out


class ContinueError(Exception):
    """--continue-from refused (fail closed): nothing was replayed."""


def load_previous(prev, first, kronos=KRONOS):
    """DRYRUN-CONT-168: check a previous part's result; returns it. Raises ContinueError on anything off."""
    if isinstance(prev, str):
        try:
            with open(prev, encoding="utf-8") as f:
                prev = json.load(f)
        except (OSError, ValueError) as e:
            raise ContinueError("cannot read the previous part: %s" % e)
    if not isinstance(prev, dict) or "state" not in prev or "final_files_in_scratch" not in prev:
        raise ContinueError("not a continuable dry-run result (made by an older version, or not a dry-run json)")
    scratch = prev.get("scratch") or ""
    if not os.path.isdir(os.path.join(scratch, "kronos")) and prev["final_files_in_scratch"]:
        raise ContinueError("previous scratch folder is missing: %s" % scratch)
    if os.path.abspath(scratch).lower().startswith(os.path.abspath(kronos).lower()):
        raise ContinueError("previous scratch is inside the Kronos folder")
    for rel, want in sorted(prev["final_files_in_scratch"].items()):
        p = os.path.join(scratch, "kronos", rel)
        if not os.path.isfile(p):
            raise ContinueError("previous output file missing: %s" % rel)
        if sha(p) != want.upper():
            raise ContinueError("previous output file changed: %s (want %s.. got %s..)" % (rel, want[:8], sha(p)[:8]))
    for rel, want in sorted(prev["state"].get("repo_write_files", {}).items()):
        p = os.path.join(scratch, "repo_writes", rel)
        if not os.path.isfile(p) or sha(p) != want.upper():
            raise ContinueError("previous scratch repo write missing or changed: %s" % rel)
    last = (prev.get("range") or [None, None])[1]
    if last and order(first) <= order(last):
        raise ContinueError("--first %s is not after the previous part's last step %s" % (first, last))
    return prev


def dryrun(runbook=RUNBOOK, first="2b", last="2q", scratch=None, kronos=KRONOS, repo=REPO, previous=None):
    with open(runbook, encoding="utf-8") as f:
        text = f.read()
    steps = steps_of(text, first, last)
    if not steps:
        raise SystemExit("no steps %s..%s in %s" % (first, last, runbook))
    prev = None
    if previous is not None:
        prev = load_previous(previous, first, kronos)
        if scratch and os.path.abspath(scratch).lower() != os.path.abspath(prev["scratch"]).lower():
            raise ContinueError("--scratch differs from the previous part's scratch")
        scratch = prev["scratch"]
    if scratch and os.path.abspath(scratch).lower().startswith(os.path.abspath(kronos).lower()):
        raise ContinueError("scratch must not be inside the Kronos folder")
    own = scratch is None
    scratch = scratch or tempfile.mkdtemp(prefix="bw_runbook_dryrun_")
    rp, env, res = Replay(scratch, kronos, repo), {}, []
    if prev:   # start from the previous part's scratch state, never from the game files
        rp.seeded = {os.path.join(scratch, "kronos", rel): bool(v) for rel, v in prev["state"]["seeded"].items()}
        rp.repo_writes = set(prev["state"]["repo_writes"])
    for key, title, block in steps:
        res.append(run_step(key, title, block, rp, env))
    final = {os.path.relpath(s, os.path.join(scratch, "kronos")): sha(s) for s in rp.seeded if os.path.isfile(s)}
    stops = [x["step"] for x in res if x["status"] == "WOULD STOP"]
    rw = os.path.join(scratch, "repo_writes")
    out = {"runbook": runbook, "range": [first, last], "scratch": scratch, "steps": res, "first_stop": stops[0] if stops else None,
           "stopping_steps": stops, "final_files_in_scratch": final,
           "note": "Kronos files were only read; every copy went to the scratch folder.",
           "state": {"seeded": {os.path.relpath(s, os.path.join(scratch, "kronos")): v for s, v in rp.seeded.items()},
                     "repo_writes": sorted(rp.repo_writes),
                     "repo_write_files": {os.path.relpath(os.path.join(r, f), rw): sha(os.path.join(r, f))
                                          for r, _d, fs in os.walk(rw) for f in fs}}}
    if prev:
        out["continued_from"] = {"range": prev["range"], "first_stop": prev.get("first_stop"),
                                 "stopping_steps": prev.get("stopping_steps", [])}
        out["first_stop"] = prev.get("first_stop") or out["first_stop"]
    return out, own


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runbook", default=RUNBOOK)
    ap.add_argument("--first", default="2b")
    ap.add_argument("--last", default="2q")
    ap.add_argument("--scratch", help="scratch folder (default: a new temp folder)")
    ap.add_argument("--kronos", default=KRONOS)
    ap.add_argument("--json", help="write the full result here")
    ap.add_argument("--continue-from", metavar="PREV_JSON",
                    help="continue a split dry run: reuse that part's scratch and output (hash-checked), not the game files")
    ap.add_argument("--no-compile", action="store_true",
                    help="skip the acts compile gate on installed .gsc files (default: every installed .gsc must compile)")
    a = ap.parse_args()
    COMPILE_GATE["on"] = not a.no_compile
    if a.scratch and os.path.abspath(a.scratch).lower().startswith(os.path.abspath(a.kronos).lower()):
        print("scratch must not be inside the Kronos folder")
        return 2
    try:
        out, _ = dryrun(a.runbook, a.first, a.last, a.scratch, a.kronos, previous=a.continue_from)
    except ContinueError as e:
        print("refused (fail closed, nothing replayed):", e)
        return 2
    for s in out["steps"]:
        short = s["status"].split(" (")[0]
        print("%-4s %-17s %s" % (s["step"], short, "; ".join(s["problems"]) if s["problems"] else
                                 ("" if short in ("OK", "WOULD STOP") else s["title"][:70])))
    if out.get("continued_from"):
        print("continued from %s..%s (earlier stops: %s)" % (tuple(out["continued_from"]["range"]) +
                                                            (", ".join(out["continued_from"]["stopping_steps"]) or "none",)))
    print("first stop:", out["first_stop"] or "none - the whole range replays")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1)
    return 1 if out["first_stop"] else 0


if __name__ == "__main__":
    sys.exit(main())
