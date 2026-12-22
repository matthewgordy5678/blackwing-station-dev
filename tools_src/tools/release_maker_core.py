"""Blackwing One-Click Release: the steps behind tools\\release_maker.pyw (main pc helper ONE-CLICK RELEASE, 11-29).

    py -3.12 -I release_maker_core.py run             DRY RUN (default): checks everything, builds a TEMP zip, changes nothing
    py -3.12 -I release_maker_core.py run --do-it     the real release (the window asks twice before it passes this)
             [--allow-growth]                         go on even when the zip grew more than 10% since the last release
    py -3.12 -I release_maker_core.py baseline        record the current <publish> zip as the last release

It wraps the tools that already exist and calls them, it does not copy them:
  1 BO7 closed?            tasklist, process cod25-cod.exe (Do it stops when BO7 runs; a dry run notes it and goes on)
  2 test switches OFF      every tools\\*_switch.py + harvest_pack.py: 'status' (dry) / 'off' (Do it); then no
                           *_on_post.lua trigger may be left in kronos\\mods
  3 release check          tools\\release_check.py (its CHECKS rows green/red + its own verdict)
  4 compile checks         acts gscc -g bo7 + gscd -a (0 GetZero) for every .gsc of the shipped mods; lupa (Lua 5.1)
                           loadstring syntax check for every .lua
  5 backup                 the shipped mod folders (+ the previous zip) to <backups>\\<MMDD_HHMM>_release\\
  6 Drive zip              <publish>\\make_drive_zip.py (dry run: the same script, its zip redirected to TEMP and
                           its Drive copy skipped); size + file count, WARN when +10% since the last release;
                           release_check's zip rules run on the new zip
  7 Drive copy             the zip to the Drive folder set in Settings > Paths (blank = skipped)
  8 change notes           file diff against the last release + group_chat.md headings since then -> plain-English draft
History: data\\release\\history.json (+ data\\release\\manifests\\<stamp>.json = name -> [size, crc] of each zip).
NEVER: Steam / Workshop uploads, visibility, launching or closing BO7.
Output: plain log lines + one '@@{json}' line per step result (the window reads those).
"""
import concurrent.futures
import contextlib
import datetime
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:  # CCD-LINKER-LOCK-1213: acts.exe / bo7-linker.exe run under the shared acts lock (bw_acts_lock); other commands pass through
    from bw_acts_lock import subprocess_run as _acts_run
except ImportError:  # pragma: no cover - tool copied without bw_acts_lock: old behaviour (NO lock), said once
    _acts_run = subprocess.run
    try:
        sys.stderr.write("WARNING: release_maker_core.py: bw_acts_lock could not be imported; acts.exe / bo7-linker.exe run WITHOUT the acts lock\n")
    except Exception:  # no usable stderr
        pass
try:
    import bw_paths
    KRONOS = bw_paths.kronos()
    WORKBENCH = bw_paths.workbench()
    BACKUPS = bw_paths.backups()
    ACTS = bw_paths.acts()
    DRIVE_ZIP_SCRIPT = bw_paths.drive_zip_script()
except ImportError:
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
    WORKBENCH = os.path.dirname(HERE)
    BACKUPS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups")
    ACTS = os.path.join(KRONOS, "tools", "acts.exe")
    DRIVE_ZIP_SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "publish", "make_drive_zip.py")

MODS = os.path.join(KRONOS, "mods")
PROCESS = "cod25-cod.exe"
_BWP = globals().get("bw_paths")  # PORTABLE TOOLS 11-30: publish / Drive / group chat from the shared config
PUBLISH_ZIP = _BWP.publish_zip() if _BWP else os.path.join(os.path.dirname(DRIVE_ZIP_SCRIPT), "blackwing_menu_mod.zip")
DRIVE_DIR = _BWP.drive_dir() if _BWP else ""      # blank = Drive copy off
GROUP_CHAT = _BWP.group_chat() if _BWP else ""    # blank = no group chat notes
REL_DIR = os.path.join(WORKBENCH, "data", "release")
HISTORY = os.path.join(REL_DIR, "history.json")
MANIFESTS = os.path.join(REL_DIR, "manifests")
NOTES_DIR = os.path.join(REL_DIR, "notes")
TEMP = os.path.join(os.environ.get("TEMP") or os.environ.get("TMP") or HERE, "BlackwingReleaseMaker")
GROWTH_LIMIT = 0.10
FALLBACK_SHIPPED = ("blackwing_menu", "blackwing_hud_styles", "blackwing_rooms")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# acts gscc target. "bo7_19" writes header byte 0x19, which the current BO7 (Kronos v1.42) rejects as
# "not a BO7 gscc"; "bo7" writes 1A 47 53 43 (group_chat 2026-12-06 00:27, live-verified by Claude).
GSC_TARGET = "bo7"
GSC_MAGIC = b"\x1aGSC"


# ---------------------------------------------------------------- small helpers
def log(msg=""):
    print(msg, flush=True)


def emit(n, title, status, detail="", rows=None, data=None):
    """status: ok | warn | fail | info. rows: [[colour, text], ...] colour = green | yellow | red"""
    d = {"n": n, "title": title, "status": status, "detail": detail, "rows": rows or [], "data": data or {}}
    print("@@" + json.dumps(d), flush=True)
    return d


def run(cmd, cwd=None, timeout=900):
    try:
        r = _acts_run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, creationflags=NOWIN,
                           encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError) as e:  # CCD-LINKER-LOCK-1213: + ActsLockBusy
        return -1, str(e)


def python_cmd():
    """an interpreter for the tool scripts (they are plain std-lib; the switches don't need lupa)"""
    return [sys.executable]


def mb(n):
    return "%.1f MB" % (n / 1e6)


def stamp_now():
    return datetime.datetime.now().strftime("%m%d_%H%M")


def load_history():
    try:
        with open(HISTORY, encoding="utf-8") as f:
            h = json.load(f)
        return h if isinstance(h, dict) and isinstance(h.get("releases"), list) else {"releases": []}
    except (OSError, ValueError):
        return {"releases": []}


def save_history(h):
    os.makedirs(REL_DIR, exist_ok=True)
    tmp = HISTORY + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(h, f, indent=2)
    os.replace(tmp, HISTORY)


def last_release(h=None):
    rels = (h or load_history())["releases"]
    return rels[-1] if rels else None


def zip_manifest(path):
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
    man = {i.filename.replace("\\", "/"): [i.file_size, i.CRC] for i in infos if not i.is_dir()}
    return man, sum(v[0] for v in man.values())


def load_manifest(rel):
    if not rel or not rel.get("manifest"):
        return None
    try:
        with open(os.path.join(REL_DIR, rel["manifest"]), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save_manifest(stamp, man):
    os.makedirs(MANIFESTS, exist_ok=True)
    rel = "manifests/%s.json" % stamp
    with open(os.path.join(REL_DIR, rel), "w", encoding="utf-8") as f:
        json.dump(man, f, separators=(",", ":"), sort_keys=True)
    return rel


def shipped_mods():
    """the mod folders make_drive_zip.py ships: read from the script itself so the two never drift apart"""
    try:
        with open(DRIVE_ZIP_SCRIPT, encoding="utf-8") as f:
            m = re.search(r"for\s+mod\s+in\s+\(([^)]*)\)", f.read())
        mods = tuple(re.findall(r"[\"']([^\"']+)[\"']", m.group(1))) if m else ()
        return mods or FALLBACK_SHIPPED
    except OSError:
        return FALLBACK_SHIPPED


def mod_files(ext):
    out = []
    for mod in shipped_mods():
        for root, _d, files in os.walk(os.path.join(MODS, mod)):
            if os.sep + "compiled" in root:
                continue
            out += [os.path.join(root, f) for f in files if f.lower().endswith(ext)]
    return sorted(out)


# ---------------------------------------------------------------- group chat
HEAD_RE = re.compile(r"^### ")
TIME_RE = re.compile(r"\b(\d{1,2})-(\d{1,2})\b[^)\n]*?(\d{1,2}):(\d{2})")


def read_group_chat():
    try:
        with open(GROUP_CHAT, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return None


def chat_start_line(lines, rel):
    """line index where 'since the last release' starts. Prefers the heading text saved with the release (lines
    above may have moved), then the saved line number."""
    if not rel or lines is None:
        return 0
    head = rel.get("group_chat_heading")
    if head:
        for i, l in enumerate(lines):
            if l.strip() == head.strip():
                return i
    n = rel.get("group_chat_line")
    return n if isinstance(n, int) and 0 <= n <= len(lines) else 0


def chat_entries(lines, start):
    """[(heading, [body lines])] from line 'start' on"""
    out, cur = [], None
    for l in lines[start:]:
        if HEAD_RE.match(l):
            cur = (l[4:].strip(), [])
            out.append(cur)
        elif cur is not None:
            cur[1].append(l)
    return out


def first_heading_after(lines, when):
    """baseline helper: the first heading whose (MM-DD HH:MM) is later than 'when' (a datetime)"""
    for i, l in enumerate(lines):
        if not HEAD_RE.match(l):
            continue
        m = TIME_RE.search(l)
        if not m:
            continue
        mo, d, hh, mi = (int(x) for x in m.groups())
        try:
            t = datetime.datetime(when.year, mo, d, hh, mi)
        except ValueError:
            continue
        if t > when:
            return i, l
    return len(lines), None


# ---------------------------------------------------------------- change notes
KIND_WORDS = [((".png", ".jpg", ".jpeg", ".dds", ".tga"), "pictures"), ((".ogg", ".wav", ".flac", ".mp3"), "sound / voice files"),
              ((".lua",), "menu / HUD scripts (Lua)"), ((".gsc", ".csc"), "game scripts (GSC)"),
              ((".json",), "data files"), ((".txt", ".md"), "text files")]


def kind_of(name):
    low = name.lower()
    for exts, word in KIND_WORDS:
        if low.endswith(exts):
            return word
    return "other files"


def diff_manifests(old, new):
    if old is None:
        return None
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changed = sorted(n for n in set(new) & set(old) if new[n] != old[n])
    return {"added": added, "removed": removed, "changed": changed}


def group_by_kind(names):
    g = {}
    for n in names:
        g.setdefault(kind_of(n), []).append(n)
    return g


def plain_heading(h):
    h = re.sub(r"^main pc helper\s+", "", h, flags=re.I)
    h = re.sub(r"\s*\((?:\d{1,2}-\d{1,2}|20\d\d-)[^)]*\)", "", h)          # the (11-29 ~15:10) time
    h = re.sub(r"\s+(BEFORE|AFTER)\b.*$", "", h)
    h = re.sub(r"^maptool\s+", "Map tool: ", h, flags=re.I)
    h = h.strip(" -:")
    return h[:1].upper() + h[1:] if h else h


def draft_notes(diff, entries, files, zbytes, stamp, prev):
    L = ["Blackwing Station for BO7 (Kronos) - release %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), ""]
    ours, others, seen = [], [], set()
    for head, body in entries:
        author_ours = head.lower().startswith("main pc helper")
        t = plain_heading(head)
        key = re.sub(r"\s+v?\d+\b.*$", "", t.lower())       # OPERATOR GRID v3..v7 -> one line (the newest wins below)
        if not t:
            continue
        (ours if author_ours else others).append((key, t, body))
    dedup = {}
    for key, t, body in ours:
        dedup[key] = t                                         # later entries replace earlier ones of the same thing
    L.append("WHAT'S NEW")
    if dedup:
        for t in dedup.values():
            L.append("- " + t)
    else:
        L.append("- (no main pc helper notes in the group chat since the last release - write what changed here)")
    if others:
        L += ["", "FROM OTHER HELPERS (keep only what really shipped)"]
        for _k, t, body in others:
            first = next((b.strip() for b in body if b.strip()), "")
            L.append("- %s: %s" % (t, first[:140]) if first else "- " + t)
    L += ["", "FILES"]
    L.append("- This release: %s files, %s zip." % (format(files, ","), mb(zbytes)))
    if diff is None:
        L.append("- (no earlier release recorded, so no file comparison)")
    else:
        if prev:
            L.append("- Since the last release (%s): %d new, %d changed, %d removed." % (
                prev.get("time", "?"), len(diff["added"]), len(diff["changed"]), len(diff["removed"])))
        for label, names in (("New", diff["added"]), ("Updated", diff["changed"]), ("Removed", diff["removed"])):
            for kind, ns in sorted(group_by_kind(names).items()):
                sample = ", ".join(os.path.splitext(os.path.basename(n))[0] for n in ns[:4])
                L.append("- %s %s: %d (%s%s)" % (label, kind, len(ns), sample, ", ..." if len(ns) > 4 else ""))
    L += ["", "INSTALL", "- Same as before: unzip, copy the kronos folder into <your BO7 Kronos folder>\\cod25 (merge), turn the mods on",
          "  in the Kronos launcher, fully restart BO7. F7 = Blackwing menu, F9 = Blackwing Pass.", ""]
    return "\n".join(L)


# ---------------------------------------------------------------- steps
class Stop(Exception):
    pass


def step1(do_it):
    code, out = run(["tasklist", "/FI", "IMAGENAME eq " + PROCESS, "/NH", "/FO", "CSV"])
    if code != 0:
        emit(1, "BO7 is closed", "fail", "tasklist failed: " + out.strip()[:300])
        if do_it:
            raise Stop("cannot tell if BO7 runs")
        return
    running = PROCESS.lower() in out.lower()
    if not running:
        emit(1, "BO7 is closed", "ok", "%s is not running" % PROCESS)
        return
    emit(1, "BO7 is closed", "fail", "%s is RUNNING. Close BO7 yourself, then start again.%s" % (
        PROCESS, "" if do_it else " (Dry run: going on so you can see the other steps; 'Do it' stops here.)"))
    if do_it:
        raise Stop("BO7 is running")


def switch_scripts():
    """every tools/*_switch.py, harvest_pack.py, and any other script that release_check.py names as an 'off' fix
    (e.g. relic_maker_core.py), so a new test switch is picked up without editing this file"""
    s = sorted(glob.glob(os.path.join(HERE, "*_switch.py")))
    extra = ["harvest_pack.py"]
    try:
        import release_check as rc
        for c in rc.CHECKS:
            m = re.search(r"([\w.-]+\.py)\s+off(?:\s|$)", str(c[-1]))
            if m:
                extra.append(m.group(1))
    except Exception:  # noqa: BLE001
        pass
    for e in extra:
        p = os.path.join(HERE, e)
        if os.path.isfile(p) and p not in s:
            s.append(p)
    return s


ON_RE = re.compile(r":\s*ON\b")


def find_triggers():
    out = []
    for root, _d, files in os.walk(MODS):
        out += [os.path.join(root, f) for f in files if f.lower().endswith("_on_post.lua")]
    return sorted(out)


def step2(do_it):
    rows, bad, would = [], [], []
    for sc in switch_scripts():
        name = os.path.basename(sc)
        code, out = run(python_cmd() + [sc, "status"], cwd=HERE, timeout=120)
        on = [l.strip() for l in out.splitlines() if ON_RE.search(l)]
        if code != 0:
            rows.append(["red", "%s status failed (exit %d): %s" % (name, code, out.strip()[-200:])])
            bad.append(name)
            continue
        if not on:
            rows.append(["green", "%s: off" % name])
            continue
        if not do_it:
            rows.append(["yellow", "%s: ON  (Do it turns it off: %s off)   %s" % (name, name, on[0][:120])])
            would.append(name)
            continue
        code, out2 = run(python_cmd() + [sc, "off"], cwd=HERE, timeout=120)
        code3, out3 = run(python_cmd() + [sc, "status"], cwd=HERE, timeout=120)
        still = [l for l in out3.splitlines() if ON_RE.search(l)]
        if code == 0 and not still:
            rows.append(["green", "%s: was ON, now OFF" % name])
            log("  %s off:\n%s" % (name, out2.strip()))
        else:
            rows.append(["red", "%s: still ON after 'off' (exit %d) %s" % (name, code, (still or [out2.strip()[-200:]])[0])])
            bad.append(name)
    trig = find_triggers()
    ship = shipped_mods()
    for t in trig:
        rel = os.path.relpath(t, MODS)
        in_ship = rel.split(os.sep)[0] in ship
        rows.append(["red" if in_ship else "yellow", "trigger left: %s%s" % (
            rel, "" if in_ship else "  (mod not in the zip; turn it off in the Kronos launcher)")])
        if in_ship:
            bad.append(rel)
    if not trig:
        rows.append(["green", "no *_on_post.lua test trigger in kronos\\mods"])
    if bad:
        emit(2, "Test switches OFF", "fail", "%d problem(s)" % len(bad), rows)
        if do_it:
            raise Stop("test switch still on")
    elif would:
        emit(2, "Test switches OFF", "warn", "ON now: %s. Dry run changes nothing; Do it switches them off." %
             ", ".join(would), rows)
    else:
        emit(2, "Test switches OFF", "ok", "all %d switches off" % len(switch_scripts()), rows)


def release_check_rows(zip_path):
    """runs tools\\release_check.py's own CHECKS + zip rules (module import, its ZIP pointed at zip_path)"""
    import release_check as rc
    old = rc.ZIP
    rc.ZIP = zip_path
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code = rc.main()
    finally:
        rc.ZIP = old
    warns = [l.strip()[8:].strip() for l in buf.getvalue().splitlines() if l.strip().startswith("WARNING:")]
    ziprows = ["WARNING: " + w for w in warns if "zip" in w.lower()]
    sw = [w for w in warns if "zip" not in w.lower()]
    rows = [["red", w] for w in sw]
    # green rows: release_check's own CHECKS (first field = what) that main() did not warn about
    for c in getattr(rc, "CHECKS", []):
        what = str(c[0])
        if not any(w.startswith(what + ":") for w in sw):
            rows.append(["green", "OK: " + what.replace(" is ON", " is off")])
    return rows, ziprows, code, buf.getvalue()


def step3(do_it):
    rows, ziprows, code, text = release_check_rows(PUBLISH_ZIP)
    log(text.strip())
    for z in ziprows:
        rows.append(["yellow", z[8:].strip() + "  (the OLD zip; step 6 rebuilds and checks it again)"])
    if not ziprows and os.path.isfile(PUBLISH_ZIP):
        rows.append(["green", "OK: the current zip has no test switch file and no compiled .gscc"])
    reds = [r for r in rows if r[0] == "red"]
    if reds:
        emit(3, "Release check", "fail" if do_it else "warn",
             "%d red row(s)%s" % (len(reds), "" if do_it else " - Do it turns the switches off first (step 2)"), rows)
        if do_it:
            raise Stop("release check red")
    elif ziprows:
        emit(3, "Release check", "warn", "switches clean; the old zip has %d bad file(s)" % len(ziprows), rows)
    else:
        emit(3, "Release check", "ok", "clean", rows)


def gsc_one(path):
    base = os.path.join(TEMP, "gsc", os.path.splitext(os.path.basename(path))[0])
    if os.path.isdir(base + "_asm"):
        shutil.rmtree(base + "_asm", ignore_errors=True)
    if os.path.isfile(base + ".gscc"):
        os.remove(base + ".gscc")
    code, out = run([ACTS, "-t", "gscc", "-g", GSC_TARGET, "-p", "pc", "-o", base, path], cwd=os.path.dirname(ACTS))
    gscc = base + ".gscc"
    if code != 0 or not os.path.isfile(gscc):
        return path, False, None, out.strip()[-600:]
    with open(gscc, "rb") as fh:
        magic = fh.read(4)
    if magic != GSC_MAGIC:
        return path, False, None, "wrong .gscc header %s (BO7 needs %s; acts -g %s)" % (
            magic.hex(" "), GSC_MAGIC.hex(" "), GSC_TARGET)
    run([ACTS, "-t", "gscd", "-a", "-o", base + "_asm", gscc], cwd=os.path.dirname(ACTS))
    zero, n = 0, 0
    for root, _d, fs in os.walk(base + "_asm"):
        for fn in fs:
            n += 1
            with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                zero += len(re.findall(r"\bGetZero\b", fh.read()))
    if n == 0:
        return path, False, None, "gscd wrote nothing to read"
    return path, True, zero, "%d bytes" % os.path.getsize(gscc)


def lua_check(files):
    try:
        from lupa import lua51
    except ImportError:
        return None
    L = lua51.LuaRuntime(unpack_returned_tuples=True)
    fn = L.eval("function(s, n) local f, e = loadstring(s, n); if not f then return e end; return nil end")
    res = []
    for p in files:
        with open(p, "rb") as fh:
            src = fh.read()
        if src.startswith(b"\xef\xbb\xbf"):
            src = src[3:]
        try:
            e = fn(src, "@" + os.path.basename(p))
        except Exception as ex:  # noqa: BLE001
            e = str(ex)
        res.append((p, e is None, "" if e is None else str(e)[:300]))
    return res


def gsc_bundle_rows(do_it):
    """GSC 64 LIMIT (11-29): Do it rebuilds blackwing_menu's zm_bwb_*.gsc bundles from gsc_src (gsc_bundle.py install);
    a dry run only reports stale bundles + the slot count. Returns (rows, bad)."""
    rows, bad = [], 0
    try:
        import gsc_bundle as GB
    except Exception as e:  # noqa: BLE001
        return [["red", "tools\\gsc_bundle.py missing or broken: %s" % e]], 1
    if do_it:
        log("  GSC bundles: gsc_bundle.py install (~1 min)...")
        r = GB.install(verbose=False)
        if r.get("ok"):
            rows.append(["green", "GSC bundles rebuilt + installed: %s (backup %s)" % (", ".join(r.get("bundles", {})),
                                                                                    r.get("backup"))])
        else:
            rows.append(["red", "GSC bundles NOT installed: " + "; ".join(r.get("notes", []))[:500]])
            bad += 1
    else:
        st = GB.stale()
        for w in st:
            rows.append(["yellow", "GSC bundles stale (Do it rebuilds them): " + w])
        if not st:
            rows.append(["green", "GSC bundles up to date with gsc_src"])
    sr = GB.slot_report()
    msg = "%d custom GSC scripts load (Kronos cap %d, red above %d; blackwing_menu %d)" % (sr["count"], sr["cap"],
                                                                                         sr["warn"], sr["menu"])
    if sr["count"] > sr["warn"]:
        rows.append(["red", msg + "; NOT loaded: " + ", ".join("%s\\%s" % (s, f) for s, f, _p in sr["dropped"])[:500]])
        bad += 1
    else:
        rows.append(["green", msg])
    return rows, bad


def step4(do_it):
    rows, bad = gsc_bundle_rows(do_it)
    gscs, luas = mod_files(".gsc"), mod_files(".lua")
    if not ACTS or not os.path.isfile(ACTS):
        rows.append(["red", "acts.exe not found (looked next to the exe and in kronos\\tools): GSC NOT checked"])
        bad += 1
    else:
        os.makedirs(os.path.join(TEMP, "gsc"), exist_ok=True)
        log("  compiling %d GSC files with acts (4 at a time, ~15 s each)..." % len(gscs))
        t0 = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            for path, ok, zero, det in ex.map(gsc_one, gscs):
                rel = os.path.relpath(path, MODS)
                if not ok:
                    rows.append(["red", "GSC FAILS: %s  %s" % (rel, det)])
                    bad += 1
                elif zero:
                    rows.append(["red", "GetZero = %d (a literal 0 = undefined in BO7): %s" % (zero, rel)])
                    bad += 1
                else:
                    rows.append(["green", "GSC OK, GetZero 0: %s (%s)" % (rel, det)])
                log("  gsc %s %s" % ("OK " if ok and not zero else "BAD", rel))
        log("  GSC done in %d s" % (time.time() - t0))
    lres = lua_check(luas)
    if lres is None:
        rows.append(["red", "lupa missing for %s: Lua NOT checked (run with py -3.12)" % sys.executable])
        bad += 1
    else:
        for p, ok, e in lres:
            rel = os.path.relpath(p, MODS)
            rows.append(["green" if ok else "red", ("Lua syntax OK: " if ok else "Lua ERROR: ") + rel + ("  " + e if e else "")])
            bad += 0 if ok else 1
    det = "%d GSC + %d Lua checked, %d problem(s)" % (len(gscs), len(luas), bad)
    emit(4, "Compile checks (GSC 0 GetZero, Lua syntax)", "fail" if bad else "ok", det, rows)
    if bad and do_it:
        raise Stop("compile check failed")


def dir_size(p):
    n = s = 0
    for root, _d, files in os.walk(p):
        for f in files:
            n += 1
            try:
                s += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return n, s


def step5(do_it, stamp):
    dest = os.path.join(BACKUPS, "%s_release" % stamp)
    rows, total_n, total_s = [], 0, 0
    for mod in shipped_mods():
        src = os.path.join(MODS, mod)
        if not os.path.isdir(src):
            rows.append(["yellow", "missing mod folder: %s" % src])
            continue
        n, s = dir_size(src)
        total_n += n
        total_s += s
        rows.append(["green", "%s: %d files, %s" % (mod, n, mb(s))])
    if os.path.isfile(PUBLISH_ZIP):
        rows.append(["green", "previous zip: %s" % mb(os.path.getsize(PUBLISH_ZIP))])
    if not do_it:
        emit(5, "Backup", "info", "Dry run: would copy %d files (%s) + the previous zip to %s" % (total_n, mb(total_s), dest), rows,
             {"dest": dest})
        return dest
    if os.path.exists(dest):
        dest += "_%s" % datetime.datetime.now().strftime("%S")
    os.makedirs(dest)
    for mod in shipped_mods():
        src = os.path.join(MODS, mod)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dest, "mods", mod))
    if os.path.isfile(PUBLISH_ZIP):
        shutil.copy2(PUBLISH_ZIP, os.path.join(dest, "previous_" + os.path.basename(PUBLISH_ZIP)))
    n, s = dir_size(os.path.join(dest, "mods"))
    if n != total_n:
        emit(5, "Backup", "fail", "copied %d of %d files to %s" % (n, total_n, dest), rows)
        raise Stop("backup incomplete")
    emit(5, "Backup", "ok", "%d files (%s) + previous zip -> %s" % (n, mb(s), dest), rows, {"dest": dest})
    return dest


def zipshim(script, tmp_zip):
    """run make_drive_zip.py unchanged, but every zip it WRITES goes to tmp_zip and its shutil.copyfile (the Drive copy)
    is skipped. Called as: release_maker_core.py zipshim <script> <tmp zip>"""
    import runpy
    real = {}
    orig_zip = zipfile.ZipFile
    orig_size = os.path.getsize
    orig_copy = shutil.copyfile

    def norm(p):
        return os.path.normcase(os.path.abspath(p)) if isinstance(p, (str, bytes, os.PathLike)) else None

    class RedirZip(orig_zip):
        def __init__(self, file, mode="r", *a, **k):
            if mode in ("w", "a", "x") and isinstance(file, (str, os.PathLike)):
                real[norm(file)] = tmp_zip
                file = tmp_zip
            super().__init__(file, mode, *a, **k)

    def getsize(p):
        return orig_size(real.get(norm(p), p))

    def copyfile(src, dst, *a, **k):
        print("[dry run] skipped copy %s -> %s" % (src, dst), flush=True)
        return dst

    zipfile.ZipFile = RedirZip
    os.path.getsize = getsize
    shutil.copyfile = copyfile
    try:
        runpy.run_path(script, run_name="__main__")
    finally:
        zipfile.ZipFile, os.path.getsize, shutil.copyfile = orig_zip, orig_size, orig_copy
    return 0


def step6(do_it, allow_growth, stamp):
    if not os.path.isfile(DRIVE_ZIP_SCRIPT):
        emit(6, "Drive zip", "fail", "missing " + DRIVE_ZIP_SCRIPT)
        raise Stop("no zip script")
    if do_it:
        zpath = PUBLISH_ZIP
        log("  running " + DRIVE_ZIP_SCRIPT)
        code, out = run(python_cmd() + [DRIVE_ZIP_SCRIPT], cwd=os.path.dirname(DRIVE_ZIP_SCRIPT), timeout=1800)
    else:
        os.makedirs(TEMP, exist_ok=True)
        zpath = os.path.join(TEMP, "dry_run_blackwing_menu_mod.zip")
        if os.path.isfile(zpath):
            os.remove(zpath)
        log("  running %s (dry run: zip -> %s, Drive copy skipped)" % (DRIVE_ZIP_SCRIPT, zpath))
        code, out = run(python_cmd() + [os.path.abspath(__file__), "zipshim", DRIVE_ZIP_SCRIPT, zpath],
                        cwd=os.path.dirname(DRIVE_ZIP_SCRIPT), timeout=1800)
    log("  " + out.strip().replace("\n", "\n  "))
    if code != 0 or not os.path.isfile(zpath):
        emit(6, "Drive zip", "fail", "make_drive_zip.py failed (exit %d): %s" % (code, out.strip()[-400:]))
        raise Stop("zip failed")
    man, raw = zip_manifest(zpath)
    zbytes = os.path.getsize(zpath)
    files = len(man)
    prev = last_release()
    rows = [["green", "zip: %s (%s unpacked), %s files  %s" % (mb(zbytes), mb(raw), format(files, ","), zpath)]]
    grew = False
    if prev:
        gs = (zbytes - prev["zip_bytes"]) / float(prev["zip_bytes"] or 1)
        gf = (files - prev["files"]) / float(prev["files"] or 1)
        grew = gs > GROWTH_LIMIT or gf > GROWTH_LIMIT
        rows.append(["red" if grew else "green", "since the last release (%s): size %+.1f%% (%s -> %s), files %+.1f%% (%s -> %s)" % (
            prev.get("time", "?"), gs * 100, mb(prev["zip_bytes"]), mb(zbytes), gf * 100, format(prev["files"], ","),
            format(files, ","))])
    else:
        rows.append(["yellow", "no earlier release in data\\release\\history.json: nothing to compare"])
    crow, ziprows, _c, _t = release_check_rows(zpath)
    for z in ziprows:
        rows.append(["red", "release_check on the NEW zip: " + z[8:].strip()])
    if not ziprows:
        rows.append(["green", "release_check on the new zip: no test switch file, no compiled .gscc"])
    data = {"zip": zpath, "zip_bytes": zbytes, "files": files, "raw_bytes": raw, "grew": grew}
    if ziprows:
        emit(6, "Drive zip", "fail", "the new zip holds test files", rows, data)
        raise Stop("test files in zip")
    if grew:
        emit(6, "Drive zip", "warn", "GREW MORE THAN 10%% since the last release - check why before sharing%s" % (
            "" if not do_it or allow_growth else "; stopped (start again with 'allow growth' ticked)"), rows, data)
        if do_it and not allow_growth:
            raise Stop("zip grew > 10%")
    else:
        emit(6, "Drive zip", "ok", "%s, %s files" % (mb(zbytes), format(files, ",")), rows, data)
    return zpath, man, zbytes, files, raw


def step7(do_it, zpath):
    if not DRIVE_DIR:
        emit(7, "Copy to Drive", "info", "Drive copy off: no Google Drive folder set (Settings > Paths)")
        return None
    dst = os.path.join(DRIVE_DIR, os.path.basename(PUBLISH_ZIP))
    if not os.path.isdir(DRIVE_DIR):
        emit(7, "Copy to Drive", "fail", "Drive folder missing: %s (is Google Drive running?)" % DRIVE_DIR)
        if do_it:
            raise Stop("no Drive folder")
        return None
    if not do_it:
        old = os.path.getsize(dst) if os.path.isfile(dst) else None
        emit(7, "Copy to Drive", "info", "Dry run: would copy %s -> %s (replaces %s)" % (
            mb(os.path.getsize(zpath)), dst, mb(old) if old else "nothing"), data={"dest": dst})
        return dst
    tmp = dst + ".partial"
    shutil.copyfile(zpath, tmp)
    os.replace(tmp, dst)
    ok = os.path.getsize(dst) == os.path.getsize(zpath)
    emit(7, "Copy to Drive", "ok" if ok else "fail", "%s -> %s" % (mb(os.path.getsize(dst)), dst), data={"dest": dst})
    if not ok:
        raise Stop("Drive copy size differs")
    return dst


def step8(do_it, stamp, man, zbytes, files, raw, backup, drive_dst):
    h = load_history()
    prev = last_release(h)
    old_man = load_manifest(prev)
    diff = diff_manifests(old_man, man)
    lines = read_group_chat()
    start = chat_start_line(lines, prev)
    entries = chat_entries(lines or [], start)
    notes = draft_notes(diff, entries, files, zbytes, stamp, prev)
    os.makedirs(NOTES_DIR, exist_ok=True)
    rows = []
    if diff is not None:
        rows.append(["green", "files: %d new, %d changed, %d removed" % (len(diff["added"]), len(diff["changed"]), len(diff["removed"]))])
    else:
        rows.append(["yellow", "no earlier manifest: no file diff"])
    rows.append(["green" if lines is not None else "yellow",
                 "group chat: %d heading(s) since line %d" % (len(entries), start + 1) if lines is not None else
                 "group chat not readable: " + GROUP_CHAT])
    if do_it:
        notes_path = os.path.join(NOTES_DIR, "%s_notes.txt" % stamp)
        with open(notes_path, "w", encoding="utf-8") as f:
            f.write(notes)
        diff_path = os.path.join(NOTES_DIR, "%s_files.json" % stamp)
        with open(diff_path, "w", encoding="utf-8") as f:
            json.dump(diff or {}, f, indent=1)
        last_head = None
        if lines:
            for l in reversed(lines):
                if HEAD_RE.match(l):
                    last_head = l
                    break
        h["releases"].append({
            "stamp": stamp, "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "kind": "release",
            "zip_bytes": zbytes, "files": files, "raw_bytes": raw, "manifest": save_manifest(stamp, man),
            # the next release's notes start AFTER the chat as it is now
            "group_chat_line": len(lines) if lines else 0, "group_chat_heading": None, "group_chat_last_heading": last_head,
            "backup": backup, "drive": drive_dst, "notes": os.path.relpath(notes_path, REL_DIR)})
        save_history(h)
        rows.append(["green", "history.json updated; notes draft " + notes_path])
    else:
        notes_path = os.path.join(REL_DIR, "last_dry_run_notes.txt")
        with open(notes_path, "w", encoding="utf-8") as f:
            f.write(notes)
        rows.append(["green", "dry-run draft: " + notes_path + " (history.json unchanged)"])
    emit(8, "Change notes", "ok", "draft ready - edit it in the window, then Save notes", rows,
         {"notes": notes, "notes_path": notes_path})


def run_all(do_it=False, allow_growth=False):
    stamp = stamp_now()
    log("=== Blackwing One-Click Release - %s - %s ===" % ("DO IT (real)" if do_it else "DRY RUN (changes nothing)", stamp))
    t0 = time.time()
    try:
        step1(do_it)
        step2(do_it)
        step3(do_it)
        step4(do_it)
        backup = step5(do_it, stamp)
        zpath, man, zbytes, files, raw = step6(do_it, allow_growth, stamp)
        drive = step7(do_it, zpath)
        step8(do_it, stamp, man, zbytes, files, raw, backup if do_it else None, drive if do_it else None)
    except Stop as e:
        log("STOPPED: %s" % e)
        print("@@" + json.dumps({"n": 0, "title": "STOPPED", "status": "fail", "detail": str(e), "rows": [], "data": {}}), flush=True)
        return 1
    log("=== finished in %d s (%s) ===" % (time.time() - t0, "released" if do_it else "dry run, nothing changed"))
    print("@@" + json.dumps({"n": 0, "title": "DONE", "status": "ok", "detail": "released" if do_it else "dry run complete",
                             "rows": [], "data": {}}), flush=True)
    return 0


def baseline(force=False):
    h = load_history()
    if h["releases"] and not force:
        log("history.json already has %d release(s); use --force to add a baseline anyway" % len(h["releases"]))
        return 1
    if not os.path.isfile(PUBLISH_ZIP):
        log("no " + PUBLISH_ZIP)
        return 1
    man, raw = zip_manifest(PUBLISH_ZIP)
    mt = datetime.datetime.fromtimestamp(os.path.getmtime(PUBLISH_ZIP))
    st = mt.strftime("%m%d_%H%M") + "_baseline"
    lines = read_group_chat() or []
    gl, gh = first_heading_after(lines, mt)
    h["releases"].append({"stamp": st, "time": mt.strftime("%Y-%m-%d %H:%M"), "kind": "baseline",
                          "zip_bytes": os.path.getsize(PUBLISH_ZIP), "files": len(man), "raw_bytes": raw,
                          "manifest": save_manifest(st, man), "group_chat_line": gl, "group_chat_heading": gh,
                          "backup": None, "drive": None, "notes": "baseline: the zip built %s (recorded by the release maker)" %
                          mt.strftime("%m-%d %H:%M")})
    save_history(h)
    log("baseline recorded: %s, %d files, chat from line %d (%s)" % (mb(os.path.getsize(PUBLISH_ZIP)), len(man), gl + 1, gh))
    return 0


def main(argv):
    if argv[:1] == ["zipshim"] and len(argv) == 3:
        return zipshim(argv[1], argv[2])
    if argv[:1] == ["baseline"]:
        return baseline("--force" in argv)
    if argv[:1] == ["run"]:
        return run_all("--do-it" in argv, "--allow-growth" in argv)
    print(__doc__)
    return 2


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    sys.exit(main(sys.argv[1:]))
