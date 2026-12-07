"""Switch the own-maps TEST SETTINGS FILE on / off with no clicks (KINO-PERF-AB-150b, Claude 10, 12-07). Run it BEFORE
BO7 starts; it never starts or touches the game.

    py -3 perfab_switch.py on [--no-ab] [--set bw_zcap=18 ...] [--phase 60] [--start 30] [--b WORDS] [--c WORDS] [--zombies]
    py -3 perfab_switch.py off
    py -3 perfab_switch.py status

'on' writes the Kronos store file kronos\\blackwing_own_maps_cfg\\settings.json. zm_blackwing_own_maps.gsc reads it once
when an own map (bwown=...) starts:
  values.run_ab = 1   the automatic frame-rate A/B at the spawn: A1 all normal, B hide the Kino room parts (--b, default
                      "theater_0"), C hide all of our Kino models (--c, default "bw_own_theater"), D no new lamp lights,
                      A2 all normal; --phase seconds each (default 60, 20..300) after --start seconds (default 30, 5..600).
                      Own zombies wait until it is over (--zombies lets them come). Each phase change goes to dvar
                      bw_kino_st -> poi_reg.log "bw_kino_st = perfab phase B start, ... hidden N of M ..." (for the auto
                      tester's wait_log) and to kronos\\blackwing_own_maps_out\\results.json (w_perfab_*, v_perf).
  values.set          "bw_zcap=18 ..." from every --set: bw_ dvars set once at the match start (bw_ names only).
                      bw_zcap from the file also counts in the zombie cap even if the dvar did not take.
--no-ab writes only the --set values (e.g. the KINO-ZOMBIE-152c test: on --no-ab --set bw_zcap=18).

The file is SHARED with other own-maps switches (e.g. KINO-DOORBUY-163a reads buy_hold / door_native from it): 'on'
only writes this tool's keys (set, run_ab, hold, phase_s, start_s, ab_b, ab_c) and keeps every other key.
'off' first copies the file aside (settings_off_<time>.json, same folder; Kronos only reads settings.json), then
removes only this tool's keys; when no other key is left, the file itself is moved aside = no file = no change.
Nothing is deleted. An unreadable file is never overwritten (the tool refuses, rc 1).
No file = the game behaves exactly as without this switch. TURN IT OFF BEFORE A RELEASE OR A NORMAL MATCH.
"""
import json
import os
import re
import shutil
import sys
import time

try:  # bw_paths (TOOLS EXE 11-29): the folders come from the shared settings
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bw_paths
    KRONOS = bw_paths.kronos()
except ImportError:
    KRONOS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cod25", "kronos")
STORE_DIR = os.path.join(KRONOS, "blackwing_own_maps_cfg")
STORE = os.path.join(STORE_DIR, "settings.json")
RESULTS = os.path.join(KRONOS, "blackwing_own_maps_out", "results.json")
OWN_KEYS = ("set", "run_ab", "hold", "phase_s", "start_s", "ab_b", "ab_c")
NAME_RE = r"bw_[a-z0-9_]{1,40}"
VALUE_RE = r"[A-Za-z0-9_.\-]{1,40}"
WORDS_RE = r"[a-z0-9_]+( [a-z0-9_]+){0,11}"


def read_json(path):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"values": {"_": "unreadable"}}


def status():
    d = read_json(STORE)
    v = (d or {}).get("values", {}) if isinstance(d, dict) else {}
    if d is None:
        print("perfab file : OFF (no %s)" % STORE)
    else:
        others = sorted(k for k in v if k not in OWN_KEYS)
        if others:
            print("other keys  : %s (kept; not this tool's)" % ", ".join("%s=%s" % (k, v[k]) for k in others))
        if any(k in v for k in OWN_KEYS):
            print("perfab file : ON  run_ab=%s hold=%s phase_s=%s start_s=%s ab_b=[%s] ab_c=[%s] set=[%s]  %s" % (
                v.get("run_ab"), v.get("hold"), v.get("phase_s"), v.get("start_s"), v.get("ab_b", ""),
                v.get("ab_c", ""), v.get("set", ""), STORE))
        else:
            print("perfab file : OFF (no perfab keys in %s)" % STORE)
    r = read_json(RESULTS)
    if r is None:
        print("last results: (none yet: %s)" % RESULTS)
    else:
        rv = r.get("values", r)
        keys = sorted(k for k in rv if k.startswith("w_") or k == "v_perf")
        print("last results: %s" % RESULTS)
        for k in keys:
            print("  %-14s %s" % (k, str(rv[k])[:200]))


def write_store(doc):
    os.makedirs(STORE_DIR, exist_ok=True)
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=4)
        fh.write("\n")
    os.replace(tmp, STORE)


def load_store_for_edit():
    """the current file as a dict (other switches' keys kept); an unreadable file raises ValueError (never overwritten)"""
    if not os.path.isfile(STORE):
        return {"dvars": {}, "values": {}, "version": 1}
    with open(STORE, encoding="utf-8") as fh:
        doc = json.load(fh)
    if not isinstance(doc, dict) or not isinstance(doc.get("values", {}), dict):
        raise ValueError("unexpected layout")
    doc.setdefault("dvars", {})
    doc.setdefault("values", {})
    doc.setdefault("version", 1)
    return doc


def turn_on(run_ab, sets, phase, start, ab_b, ab_c, hold):
    values = {"set": " ".join("%s=%s" % kv for kv in sets), "run_ab": "1" if run_ab else "0"}
    if run_ab:
        values.update({"hold": "1" if hold else "0", "phase_s": str(phase), "start_s": str(start),
                       "ab_b": ab_b, "ab_c": ab_c})
    doc = load_store_for_edit()
    for k in OWN_KEYS:   # a new 'on' replaces this tool's whole earlier state (e.g. --no-ab drops hold / phase_s)
        doc["values"].pop(k, None)
    doc["values"].update(values)
    write_store(doc)


def turn_off():
    """-> text of what happened"""
    if not os.path.isfile(STORE):
        return "there was no file"
    doc = load_store_for_edit()
    if not any(k in doc["values"] for k in OWN_KEYS):
        return "the file has no perfab keys, left as it is"
    stamp = time.strftime("%Y%m%d_%H%M%S")
    aside = os.path.join(STORE_DIR, "settings_off_%s.json" % stamp)
    n = 1
    while os.path.exists(aside) or os.path.exists(aside[:-5] + "_moved.json"):   # never overwrite an earlier aside copy
        n += 1
        aside = os.path.join(STORE_DIR, "settings_off_%s_%d.json" % (stamp, n))
    shutil.copy2(STORE, aside)
    for k in OWN_KEYS:
        doc["values"].pop(k, None)
    if doc["values"]:
        write_store(doc)
        return "perfab keys removed, other keys kept (%s); the old file copied to %s" % (
            ", ".join(sorted(doc["values"])), aside)
    moved = aside[:-5] + "_moved.json"
    os.replace(STORE, moved)
    return "no other keys: the file moved aside to %s (copy %s)" % (moved, aside)


def arg_after(argv, flag):
    i = argv.index(flag)
    if i + 1 >= len(argv):
        raise ValueError("%s needs a value" % flag)
    return argv[i + 1]


def parse_on(argv):
    sets, seen = [], set()
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "--set":
            if i + 1 >= len(argv):
                raise ValueError("--set needs bw_name=value")
            kv = argv[i + 1]
            m = re.fullmatch(r"(%s)=(%s)" % (NAME_RE, VALUE_RE), kv)
            if not m:
                raise ValueError("--set %r: use bw_name=value (bw_ + a-z 0-9 _, value letters/digits/_.- only)" % kv)
            if m.group(1) in seen:
                raise ValueError("--set %s given twice" % m.group(1))
            seen.add(m.group(1))
            sets.append((m.group(1), m.group(2)))
            i += 2
        elif a in ("--phase", "--start", "--b", "--c"):
            i += 2
        elif a in ("--no-ab", "--zombies"):
            i += 1
        else:
            raise ValueError("unknown option %r" % a)
    phase = int(arg_after(argv, "--phase")) if "--phase" in argv else 60
    start = int(arg_after(argv, "--start")) if "--start" in argv else 30
    if not 20 <= phase <= 300 or not 5 <= start <= 600:
        raise ValueError("--phase 20..300, --start 5..600")
    ab_b = arg_after(argv, "--b") if "--b" in argv else "theater_0"
    ab_c = arg_after(argv, "--c") if "--c" in argv else "bw_own_theater"
    for w in (ab_b, ab_c):
        if not re.fullmatch(WORDS_RE, w):
            raise ValueError("--b / --c: 1..12 lowercase words (a-z 0-9 _) split by single spaces, got %r" % w)
    run_ab = "--no-ab" not in argv
    if not run_ab and not sets:
        raise ValueError("--no-ab without --set would change nothing")
    return run_ab, sets, phase, start, ab_b, ab_c, "--zombies" not in argv


def main(argv):
    if not argv or argv[0] not in ("on", "off", "status"):
        print(__doc__)
        return 2
    if argv[0] == "on":
        try:
            opts = parse_on(argv)
        except ValueError as e:
            print("perfab_switch: %s" % e)
            return 2
        try:
            turn_on(*opts)
        except (OSError, ValueError) as e:
            print("perfab_switch: %s is not readable / writable (%s); refusing to overwrite it" % (STORE, e))
            return 1
        print("perfab ON for the next own-map start (A/B %s, set [%s])." % (
            "on" if opts[0] else "off", " ".join("%s=%s" % kv for kv in opts[1])))
    elif argv[0] == "off":
        try:
            what = turn_off()
        except (OSError, ValueError) as e:
            print("perfab_switch: %s is not readable (%s); left untouched" % (STORE, e))
            return 1
        print("perfab OFF (%s; a running match keeps what it read until the next match)." % what)
    status()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
