"""sound_budget.py - how much Kronos audio we can install before BO7 crashes at startup (SOUND BUDGET METER 12-01).

Kronos v1.42 loads every cod25\\kronos\\Assets\\Audio\\<folder>\\*.ogg (and the loose *.ogg in Audio itself) at game
start and decodes each one into memory. Too much audio = BO7 dies at startup (heap corruption / access violation in
ntdll). This tool measures what is installed, offline, READ ONLY (it never writes into the Audio folder).

  python -I sound_budget.py scan [--audio DIR] [--json]
  python -I sound_budget.py check <file-or-folder>... [--audio DIR] [--json]
  python -I sound_budget.py plan [--music 60,45,30] [--drop bw_vo_yoda,...] [--audio DIR] [--json]
  python -I sound_budget.py bo3 <alias.csv>... [--map-rows N] [--json]   (Target BO3: rows per csv, 12-01)

Import (for the Voice Maker / map audio step / Blackwing Studio buttons):
  import sound_budget
  r = sound_budget.scan(log=print)            # dict: folders, totals, duplicates, calibration, meter text
  r = sound_budget.check([path, ...], log=print)  # dict: added samples, new total, verdict SAFE/RISKY/WILL CRASH
  r = sound_budget.plan(music_seconds=(60, 45, 30), log=print)  # dict: options with freed samples + fit seconds
  sound_budget.meter_text(r_scan)              # one-line bar "used vs limit"

Numbers: "decoded samples" = sample values the Opus decoder writes = per-channel frames x channels, at 48 kHz
(Opus always decodes at 48 kHz). Exact, from the Ogg pages: packet durations from each Opus TOC byte (what the
decoder outputs, incl. pre-skip) and the last granule position minus pre-skip (the playable length). The budget
uses the packet total (= what a decoder that does not trim pre-skip allocates; the difference is ~6.5 ms per file).
Bytes are shown both as int16 (2 B/sample) and float32 (4 B/sample) since we do not know which Kronos keeps.

CALIBRATION (measured in game 11-30 / 12-01 with the installed set as of 12-01 = CAL_BASE_* below):
  base + one 2 s mono clip  (map_audio\\tiny_test\\bw_imp_tiny_test.ogg)   -> boots fine
  base + one 10 s mono clip (map_audio\\short_test\\bw_imp_amb_lava.ogg)   -> crash at startup
  base + one 30 s mono clip                                              -> crash at startup
ASSUMPTION (unproven): the limit is on the TOTAL decoded samples of all loaded files, and every file counts in
full, byte-identical copies included (Kronos decodes each file; nothing shows it shares identical data). Then the
limit lies between base+2 s and base+10 s mono:
  total <= known-OK point                     -> SAFE
  known-OK < total < known-crash point        -> RISKY (untested band; may boot, may not)
  total >= known-crash point                  -> WILL CRASH
If the real cause is something else (file count, one heap block size, per-file size, timing) these verdicts can be
wrong; a single in-game boot test is still the proof.
"""
import argparse
import hashlib
import json
import os
import struct
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
try:
    import bw_paths  # noqa: E402  shared folder settings
except Exception:  # pragma: no cover - keeps the CLI usable outside the tools folder
    bw_paths = None

RATE = 48000
# --- calibration (filled from the 12-01 scan of the installed set; see doc above) ---
CAL_BASE_SAMPLES = 305321280     # decoded samples (packet total) of everything installed at the 12-01 tests
CAL_BASE_FILES = 3165             # .ogg files then (12 bw_vo_* = 3,160 + bw_menu_music 1 + 4 loose)
CAL_OK_ADD = 96960                # 2 s mono test clip that booted (packet samples, incl. pre-skip)
CAL_CRASH_ADD = 480960            # 10 s mono test clip that crashed
CAL_NOTE = ("measured 11-30/12-01: base + 2 s mono boots, base + 10 s mono crashes (30 s crashed too); "
            "assumes the limit is total decoded samples, every file incl. duplicates counted - UNPROVEN")

_OPUS_SILK = {0: 480, 1: 960, 2: 1920, 3: 2880}


def audio_dir():
    """cod25\\kronos\\Assets\\Audio from bw_paths (fallback: the usual install)."""
    if bw_paths is not None:
        try:
            return os.path.join(bw_paths.kronos(), "Assets", "Audio")
        except Exception:
            pass
    return r"C:\BO7 Kronos\cod25\kronos\Assets\Audio"


def _pages(b):
    i, n = 0, len(b)
    while i <= n - 27:
        if b[i:i + 4] != b"OggS":
            j = b.find(b"OggS", i + 1)
            if j < 0:
                break
            i = j
            continue
        nseg = b[i + 26]
        segs = b[i + 27:i + 27 + nseg]
        gran = struct.unpack_from("<q", b, i + 6)[0]
        serial = struct.unpack_from("<I", b, i + 14)[0]
        body_at = i + 27 + nseg
        yield gran, serial, segs, body_at
        i = body_at + sum(segs)


def _toc_samples(pkt):
    toc = pkt[0]
    cfg = toc >> 3
    if cfg < 12:
        fs = _OPUS_SILK[cfg & 3]
    elif cfg < 16:
        fs = 480 if (cfg & 1) == 0 else 960
    else:
        fs = (120, 240, 480, 960)[cfg & 3]
    c = toc & 3
    if c == 0:
        n = 1
    elif c in (1, 2):
        n = 2
    else:
        n = (pkt[1] & 0x3F) if len(pkt) > 1 else 0
    return fs * n


def opus_info(path, data=None):
    """Exact sizes of one Ogg Opus file. Returns dict (error key set when it is not Ogg Opus)."""
    b = data if data is not None else open(path, "rb").read()
    out = {"path": path, "bytes": len(b), "channels": 0, "pre_skip": 0, "frames_packets": 0,
           "frames_granule": 0, "packets": 0, "streams": 0, "error": None}
    serials, cur, pk_index, last_gran = set(), b"", 0, 0
    head = None
    try:
        for gran, serial, segs, p in _pages(b):
            serials.add(serial)
            if gran >= 0:
                last_gran = gran
            for s in segs:
                cur += b[p:p + s]
                p += s
                if s < 255:
                    if pk_index == 0:
                        head = cur
                    elif pk_index >= 2 and cur:
                        out["frames_packets"] += _toc_samples(cur)
                        out["packets"] += 1
                    pk_index += 1
                    cur = b""
        if not head or not head.startswith(b"OpusHead"):
            out["error"] = "not Ogg Opus"
            return out
        _ver, ch, pre = struct.unpack_from("<BBH", head, 8)
        out.update(channels=ch, pre_skip=pre, streams=len(serials),
                   frames_granule=max(0, last_gran - pre))
    except Exception as e:  # malformed file
        out["error"] = "parse error: %s" % e
    out["samples"] = out["frames_packets"] * max(out["channels"], 0)
    out["seconds"] = out["frames_granule"] / float(RATE)
    return out


def _list_oggs(folder, recursive=False):
    res = []
    if os.path.isfile(folder):
        return [folder] if folder.lower().endswith(".ogg") else []
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        for f in sorted(files):
            if f.lower().endswith(".ogg"):
                res.append(os.path.join(root, f))
        if not recursive:
            break
    return res


def _fmt_n(n):
    return "{:,}".format(int(n))


def _mb(n):
    return "%.1f MB" % (n / 1048576.0)


def _limits():
    ok = CAL_BASE_SAMPLES + CAL_OK_ADD
    crash = CAL_BASE_SAMPLES + CAL_CRASH_ADD
    return ok, crash


def verdict_for(total):
    ok, crash = _limits()
    if total <= ok:
        return "SAFE"
    if total >= crash:
        return "WILL CRASH"
    return "RISKY"


def meter_text(r, width=40):
    """One-line text bar: used vs the known-OK limit."""
    ok, crash = _limits()
    used = r["totals"]["samples"] if "totals" in r else r["new_total"]
    frac = used / float(ok)
    fill = min(width, int(round(frac * width)))
    return "[%s%s] %5.1f%% of known-OK limit (%s / %s samples; crash at %s)" % (
        "#" * fill, "." * (width - fill), frac * 100, _fmt_n(used), _fmt_n(ok), _fmt_n(crash))


def scan(audio=None, log=print):
    """Scan the installed Kronos audio (read only). Returns a dict."""
    audio = audio or audio_dir()
    groups = []
    loose = _list_oggs(audio)
    if loose:
        groups.append(("(loose in Audio)", loose))
    if os.path.isdir(audio):
        for d in sorted(os.listdir(audio)):
            p = os.path.join(audio, d)
            if os.path.isdir(p):
                groups.append((d, _list_oggs(p)))
    folders, seen_global = [], {}
    tot = dict(files=0, unique=0, frames=0, samples=0, seconds=0.0, dup_samples=0, dup_files=0, errors=0)
    for name, files in groups:
        f = dict(name=name, files=len(files), unique=0, seconds=0.0, frames=0, samples=0,
                 channels={}, dup_files=0, dup_samples=0, unique_samples=0, errors=[])
        seen = set()
        for p in files:
            data = open(p, "rb").read()
            h = hashlib.sha1(data).hexdigest()
            info = opus_info(p, data)
            if info["error"]:
                f["errors"].append("%s: %s" % (os.path.basename(p), info["error"]))
                continue
            f["seconds"] += info["seconds"]
            f["frames"] += info["frames_packets"]
            f["samples"] += info["samples"]
            f["channels"][info["channels"]] = f["channels"].get(info["channels"], 0) + 1
            if h in seen:
                f["dup_files"] += 1
                f["dup_samples"] += info["samples"]
            else:
                seen.add(h)
                f["unique_samples"] += info["samples"]
            if h in seen_global:
                tot["dup_files"] += 1
                tot["dup_samples"] += info["samples"]
            else:
                seen_global[h] = p
        f["unique"] = len(seen)
        f["bytes16"] = f["samples"] * 2
        f["bytes32"] = f["samples"] * 4
        folders.append(f)
        for k in ("files", "frames", "samples", "seconds"):
            tot[k] += f[k]
        tot["errors"] += len(f["errors"])
    tot["unique"] = len(seen_global)
    tot["bytes16"] = tot["samples"] * 2
    tot["bytes32"] = tot["samples"] * 4
    ok, crash = _limits()
    r = dict(audio=audio, folders=folders, totals=tot,
             calibration=dict(base_samples=CAL_BASE_SAMPLES, base_files=CAL_BASE_FILES, ok_total=ok,
                              crash_total=crash, note=CAL_NOTE),
             changed_since_calibration=(tot["samples"] != CAL_BASE_SAMPLES or tot["files"] != CAL_BASE_FILES),
             headroom_samples=ok - tot["samples"], verdict=verdict_for(tot["samples"]))
    r["meter"] = meter_text(r)
    if log:
        log("Kronos audio: %s (read only)" % audio)
        log("%-18s %6s %6s %9s %-11s %13s %10s %10s %12s" % (
            "folder", "files", "uniq", "seconds", "channels", "samples", "int16", "float32", "dup cost"))
        for f in folders:
            chs = ",".join("%dch x%d" % (c, n) for c, n in sorted(f["channels"].items()))
            log("%-18s %6d %6d %9.1f %-11s %13s %10s %10s %12s" % (
                f["name"][:18], f["files"], f["unique"], f["seconds"], chs, _fmt_n(f["samples"]),
                _mb(f["bytes16"]), _mb(f["bytes32"]), _fmt_n(f["dup_samples"])))
            for e in f["errors"]:
                log("   ! " + e)
        log("%-18s %6d %6d %9.1f %-11s %13s %10s %10s %12s" % (
            "TOTAL", tot["files"], tot["unique"], tot["seconds"], "", _fmt_n(tot["samples"]),
            _mb(tot["bytes16"]), _mb(tot["bytes32"]), _fmt_n(tot["dup_samples"])))
        log("Byte-identical copies (across all folders): %d files = %s samples (%s int16 / %s float32), %.0f%% of the total."
            % (tot["dup_files"], _fmt_n(tot["dup_samples"]), _mb(tot["dup_samples"] * 2), _mb(tot["dup_samples"] * 4),
               100.0 * tot["dup_samples"] / max(1, tot["samples"])))
        log("  If Kronos decodes every copy (assumed), they cost that much; deleting a copy frees it but lets BO7's own")
        log("  operator line play in that slot. If Kronos shared identical data the copies would be free - unproven.")
        log("Limit (calibrated): OK up to %s, crash from %s decoded samples. %s" % (_fmt_n(ok), _fmt_n(crash), CAL_NOTE))
        log("Headroom to the known-OK point: %s samples = %.2f s mono / %.2f s stereo.  Now: %s" % (
            _fmt_n(r["headroom_samples"]), r["headroom_samples"] / float(RATE),
            r["headroom_samples"] / float(RATE * 2), r["verdict"]))
        if r["changed_since_calibration"]:
            log("NOTE: installed set differs from the calibration set (%d files / %s samples then)."
                % (CAL_BASE_FILES, _fmt_n(CAL_BASE_SAMPLES)))
        log(r["meter"])
    return r


def check(paths, audio=None, log=print, base=None):
    """What adding these .ogg files/folders would cost. Returns a dict with verdict SAFE / RISKY / WILL CRASH."""
    base = base or scan(audio, log=None)
    items, added = [], 0
    for p in paths:
        for f in _list_oggs(p, recursive=True):
            info = opus_info(f)
            items.append(info)
            if not info["error"]:
                added += info["samples"]
    if not items and log:
        log("no .ogg files found in: %s" % ", ".join(paths))
    now = base["totals"]["samples"]
    new_total = now + added
    ok, crash = _limits()
    r = dict(files=items, added_samples=added, current_total=now, new_total=new_total,
             headroom_after=ok - new_total, verdict=verdict_for(new_total), calibration=base["calibration"])
    r["meter"] = meter_text(r)
    if log:
        for i in items:
            if i["error"]:
                log("  %-40s %s" % (os.path.basename(i["path"]), i["error"]))
            else:
                log("  %-40s %dch %7.2f s %11s samples (%s int16)" % (
                    os.path.basename(i["path"])[:40], i["channels"], i["seconds"], _fmt_n(i["samples"]),
                    _mb(i["samples"] * 2)))
        log("adds %s samples (%.2f s mono-equivalent); installed %s -> %s" % (
            _fmt_n(added), added / float(RATE), _fmt_n(now), _fmt_n(new_total)))
        if r["headroom_after"] >= 0:
            log("left to the known-OK point after: %s samples" % _fmt_n(r["headroom_after"]))
        else:
            log("over the known-OK point by %s samples (%.2f s mono); crash point is %s over the current set"
                % (_fmt_n(-r["headroom_after"]), -r["headroom_after"] / float(RATE), _fmt_n(crash - now)))
        log("VERDICT: %s   (%s)" % (r["verdict"], CAL_NOTE))
        log(r["meter"])
    return r


def plan(music_seconds=(60, 45, 30, 0), drop=None, audio=None, log=print, base=None, parked=None):
    """Freeing options and what map audio would fit after each. Returns a dict."""
    base = base or scan(audio, log=None)
    ok, crash = _limits()
    now = base["totals"]["samples"]
    by = {f["name"]: f for f in base["folders"]}
    opts = []

    def add(label, freed, note=""):
        head = ok - (now - freed)
        opts.append(dict(option=label, freed_samples=freed, headroom_samples=head,
                         mono_seconds=max(0.0, head / float(RATE)), stereo_seconds=max(0.0, head / float(RATE * 2)),
                         note=note))

    add("nothing (as installed)", 0)
    mm = by.get("bw_menu_music")
    if mm and mm["files"]:
        ch = max(mm["channels"], key=mm["channels"].get) if mm["channels"] else 2
        for n in music_seconds:
            keep = int(n * RATE * ch)
            if keep < mm["samples"]:
                add("bw_menu_music -> %g s" % n if n else "remove bw_menu_music", mm["samples"] - keep,
                    "%dch, now %.1f s" % (ch, mm["seconds"]))
    heroes = [f for f in base["folders"] if f["name"].startswith("bw_vo_")]
    names = drop or [f["name"] for f in heroes]
    for n in names:
        f = by.get(n)
        if f:
            add("drop %s" % n, f["samples"], "%d files; BO7's own operator voice plays in those slots" % f["files"])
    alld = sum(f["dup_samples"] for f in heroes)
    if alld:
        add("delete byte-identical copies in all bw_vo_*", alld,
            "keeps 1 of each line; the emptied slots play BO7's own voice")
    # parked map audio
    parked = parked or os.path.join(r"D:\zm_bo7_staging\map_audio", "bw_imp_audio")
    pk = None
    if os.path.isdir(parked):
        pk = dict(folder=parked, amb=0, mus=0)
        for f in _list_oggs(parked):
            i = opus_info(f)
            if not i["error"]:
                pk["mus" if "_mus_" in os.path.basename(f) else "amb"] += i["samples"]
    r = dict(current_total=now, ok_total=ok, crash_total=crash, options=opts, parked=pk)
    if log:
        log("Freeing options (limit = known-OK point %s samples; %s)" % (_fmt_n(ok), CAL_NOTE))
        log("%-48s %13s %13s %10s %10s" % ("option", "frees", "headroom", "mono s", "stereo s"))
        for o in opts:
            log("%-48s %13s %13s %10.1f %10.1f  %s" % (
                o["option"][:48], _fmt_n(o["freed_samples"]), _fmt_n(o["headroom_samples"]),
                o["mono_seconds"], o["stereo_seconds"], o["note"]))
        if pk:
            log("Parked map audio %s: 6 ambience = %s samples (%.1f s mono-eq), 6 music = %s samples (%.1f s mono-eq), "
                "all = %.1f s mono-eq" % (parked, _fmt_n(pk["amb"]), pk["amb"] / float(RATE), _fmt_n(pk["mus"]),
                                          pk["mus"] / float(RATE), (pk["amb"] + pk["mus"]) / float(RATE)))
    return r


# ---- 12-01 Target BO3 (claude-bo3-hud-snd-wpn): BO3 has no Kronos decode budget; its limits are alias rows.
# memory sound-zone-budget (11-23): ~4,096 rows per alias .csv is the real limit; 6,057 rows in one map loaded fine.
BO3_ROWS_PER_CSV = 4096
BO3_ROWS_MAP_OK = 6057


def bo3_alias_check(csv_paths, map_rows_now=0, log=None):
    """BO3 alias .csv files -> {"files": [{file, rows, verdict}], "total", "verdict" SAFE/RISKY/TOO BIG, "text"}.
    map_rows_now = alias rows the map already has (e.g. the owner's csvs), added to the total."""
    files, worst = [], "SAFE"
    total = int(map_rows_now or 0)
    for p in csv_paths:
        try:
            with open(p, encoding="utf-8-sig", errors="replace") as fh:
                n = max(0, sum(1 for line in fh if line.strip() and not line.startswith("#")) - 1)
        except OSError:
            n = -1
        v = "SAFE" if 0 <= n < BO3_ROWS_PER_CSV - 96 else ("TOO BIG" if n >= BO3_ROWS_PER_CSV else ("RISKY" if n > 0 else "UNREADABLE"))
        if v in ("TOO BIG", "UNREADABLE") or (v == "RISKY" and worst == "SAFE"):
            worst = "TOO BIG" if v != "RISKY" else "RISKY"
        files.append({"file": p, "rows": n, "verdict": v})
        total += max(0, n)
    if worst == "SAFE" and total > BO3_ROWS_MAP_OK:
        worst = "RISKY"
    text = "%s: %d alias rows in %d csv (limit ~%d a csv; %d a map known to load)" % (
        worst, total, len(files), BO3_ROWS_PER_CSV, BO3_ROWS_MAP_OK)
    if log:
        log(text)
    return {"files": files, "total": total, "verdict": worst, "text": text}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Kronos sound budget meter (read only)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s3 = sub.add_parser("bo3", help="Target BO3: alias rows per .csv vs the BO3 limits")
    s3.add_argument("paths", nargs="+")
    s3.add_argument("--map-rows", type=int, default=0, help="alias rows the map already has")
    s3.add_argument("--json", action="store_true")
    for name in ("scan", "check", "plan"):
        s = sub.add_parser(name)
        s.add_argument("--audio", default=None, help="Kronos Assets\\Audio folder (default from bw_paths)")
        s.add_argument("--json", action="store_true", help="print the result dict as JSON")
        if name == "check":
            s.add_argument("paths", nargs="+")
        if name == "plan":
            s.add_argument("--music", default="60,45,30,0", help="menu music lengths in seconds to try")
            s.add_argument("--drop", default="", help="comma list of hero folders (default: each bw_vo_*)")
            s.add_argument("--parked", default=None, help="parked map audio folder to size up")
    a = ap.parse_args(argv)
    log = None if a.json else print
    if a.cmd == "bo3":
        r = bo3_alias_check(a.paths, a.map_rows, log=log)
    elif a.cmd == "scan":
        r = scan(a.audio, log=log)
    elif a.cmd == "check":
        r = check(a.paths, a.audio, log=log)
    else:
        r = plan(tuple(float(x) for x in a.music.split(",") if x.strip()),
                 [x.strip() for x in a.drop.split(",") if x.strip()] or None, a.audio, log=log, parked=a.parked)
    if a.json:
        print(json.dumps(r, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
