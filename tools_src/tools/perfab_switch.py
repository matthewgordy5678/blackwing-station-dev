"""Switch the own-maps TEST SETTINGS FILE on / off with no clicks (KINO-PERF-AB-150b, Claude 10, 12-07). Run it BEFORE
BO7 starts; it never starts or touches the game.

    py -3 perfab_switch.py on [--no-ab] [--set bw_zcap=18 ...] [--room-cull 0|1] [--ring-cull 0|1]
                              [--things-cull 0|1] [--zombie-cull 0|1] [--phase 60] [--start 30]
                              [--b WORDS] [--c WORDS] [--zombies] [--spot dining|alleyway|theater|foyer2]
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
  values.room_cull    --room-cull 0|1 (KINO-FPS-189, Claude 2's room cull; 1 = on). The cull releases itself while the
                      A/B hides things (phases B / C).
  values.ab_spot      --spot dining|alleyway (KINO-PERFAB-SPOT-150c; needs the after-161 GSC with 150c, an older GSC
                      ignores it): right before A1, player 1 goes to Claude 2's walk point (dining 683 / alleyway 78,
                      where the room cull hides 4 of 8 parts instead of 1 at the foyer) and stays frozen until the A/B
                      is over. Only with the A/B and the zombies held (not with --no-ab / --zombies).
                      theater (walk 224) / foyer2 (walk 413) need 150d on top (KINO-FPS-219: ring in the theater,
                      things in foyer2); a GSC with only 150c logs "spot theater unknown, not moved" and runs as today.
  values.ring_cull / things_cull / zombie_cull   --ring-cull / --things-cull / --zombie-cull 0|1 (KINO-FPS-202, Claude 2;
                      PERFAB-CULL-217): ring = Kino's outside ring parts no zone keeps; things = wall guns / machine
                      bodies in a culled room; zombie = walker models in a culled room. things / zombie need
                      --room-cull 1 in the same command (the game ignores them otherwise). Like room_cull: booked,
                      a value that was there before is kept in perfab_prev_<key> and given back by 'off'.
--no-ab writes only --set / the cull flags (e.g. KINO-ZOMBIE-152c: on --no-ab --set bw_zcap=18).

The file is SHARED with other own-maps switches (e.g. KINO-DOORBUY-163a reads buy_hold / door_native from it): 'on'
only writes this tool's keys and keeps every other key. Which keys this tool wrote is recorded in values.perfab_keys;
when --room-cull replaces a room_cull that was already there (e.g. set by staged/kino_roomcull_189/roomcull_switch.py),
the old value is kept in values.perfab_prev_room_cull and put back by 'off'.
'off' first copies the file aside (settings_off_<time>.json, same folder; Kronos only reads settings.json, an earlier
copy is never overwritten), then removes only the keys this tool wrote (and restores a replaced room_cull); when no
other key is left, the file itself is moved aside = no file = no change. Nothing is deleted.
An unreadable file is never overwritten (rc 1). Every write is atomic (temp file + os.replace). 'on' is refused while
BO7 (cod25-cod.exe) runs (rc 3): the game reads the file only at match start, so a change then would silently apply to
the NEXT match. 'off' is always allowed (Claude 1, 12-07: the safe direction; the auto tester's finally step must be
able to switch it off after a failed run); an 'off' while BO7 runs is noted in perfab_switch.log next to the file.
'off' removes / restores ONLY the keys recorded in values.perfab_keys (a v2b file without the book: its core keys),
and only while a key still has the value this tool wrote (recorded in values.perfab_vals): a key someone changed or
removed since then is left exactly as it is, logged ("changed since perfab set it, left as is") and dropped from the
book (v2d, Claude 1 12-07). Claude 1 decision 12-07: this tool is the only installed one that sets room_cull.
No file = the game behaves exactly as without this switch. TURN IT OFF BEFORE A RELEASE OR A NORMAL MATCH.
"""
import json
import os
import re
import shutil
import subprocess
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
LOG_NAME = "perfab_switch.log"   # next to settings.json; Kronos only reads settings.json


def log_path():
    return os.path.join(STORE_DIR, LOG_NAME)
CORE_KEYS = ("set", "run_ab", "hold", "phase_s", "start_s", "ab_b", "ab_c", "ab_spot")   # always this tool's
SPOTS = ("dining", "alleyway", "theater", "foyer2")   # walk points 683 / 78 (150c), 224 / 413 (150d); the GSC knows the places
# the cull keys (KINO-FPS-189 room_cull, KINO-FPS-202 ring / things / zombie): owned only when recorded; a value that was
# there before 'on' is kept in perfab_prev_<key> and given back by 'off' (v2d rules). PERFAB-CULL-217 (Claude 10, 12-07)
SHARED_KEYS = ("room_cull", "ring_cull", "things_cull", "zombie_cull")
CULL_FLAGS = {"--room-cull": "room_cull", "--ring-cull": "ring_cull", "--things-cull": "things_cull",
              "--zombie-cull": "zombie_cull"}
NEEDS_ROOM = ("things_cull", "zombie_cull")   # the GSC (202) ignores these unless room_cull is "1"
BOOK_KEYS = ("perfab_keys", "perfab_vals") + tuple("perfab_prev_" + k for k in SHARED_KEYS)
NAME_RE = r"bw_[a-z0-9_]{1,40}"
VALUE_RE = r"[A-Za-z0-9_.\-]{1,40}"
WORDS_RE = r"[a-z0-9_]+( [a-z0-9_]+){0,11}"
GAME_EXE = "cod25-cod.exe"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def game_running():
    """True when BO7 runs (tasklist); a failed tasklist counts as running (refuse rather than guess)"""
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq %s" % GAME_EXE, "/NH"], capture_output=True,
                             text=True, timeout=30, creationflags=NOWIN).stdout
    except (OSError, subprocess.SubprocessError):
        return True
    return GAME_EXE.lower() in out.lower()


def read_json(path):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"values": {"_": "unreadable"}}


def owned_keys(v):
    """the keys this tool wrote = values.perfab_keys (the book decides; Claude 1 condition 12-07). Only a file written by
    v2b, which had no book, falls back to the core keys (v2b wrote nothing else)."""
    if "perfab_keys" in v:
        rec = str(v.get("perfab_keys", "")).split()
        return [k for k in rec if k in v and k in CORE_KEYS + SHARED_KEYS]
    return [k for k in CORE_KEYS if k in v]


def written_values(v):
    """{key: the value this tool wrote} from values.perfab_vals (a JSON text, so the store stays all strings);
    None when the file has no such record (a v2b file, or a broken record)"""
    try:
        w = json.loads(str(v["perfab_vals"]))
    except (KeyError, ValueError):
        return None
    return w if isinstance(w, dict) else None


def status():
    d = read_json(STORE)
    v = (d or {}).get("values", {}) if isinstance(d, dict) else {}
    if d is None:
        print("perfab file : OFF (no %s)" % STORE)
    else:
        mine = owned_keys(v)
        others = sorted(k for k in v if k not in mine and k not in BOOK_KEYS)
        if others:
            print("other keys  : %s (kept; not this tool's)" % ", ".join("%s=%s" % (k, v[k]) for k in others))
        if mine:
            print("perfab file : ON  run_ab=%s hold=%s phase_s=%s start_s=%s ab_b=[%s] ab_c=[%s] set=[%s] room_cull=%s "
                  "%sab_spot=%s  %s" % (
                      v.get("run_ab"), v.get("hold"), v.get("phase_s"), v.get("start_s"), v.get("ab_b", ""),
                      v.get("ab_c", ""), v.get("set", ""),
                      v.get("room_cull") if "room_cull" in mine else "(not set by perfab)",
                      "".join("%s=%s " % (k, v[k]) for k in SHARED_KEYS[1:] if k in mine),
                      v.get("ab_spot", "spawn") if "ab_spot" in mine or "ab_spot" not in v else "(not set by perfab)",
                      STORE))
        else:
            print("perfab file : OFF (no perfab keys in %s)" % STORE)
    r = read_json(RESULTS)
    if r is None:
        print("last results: (none yet: %s)" % RESULTS)
    else:
        rv = r.get("values", r)
        keys = sorted(k for k in rv if k.startswith("w_") or k in ("v_perf", "v_cull"))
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


def drop_own(v):
    """remove what this tool wrote and put back a room_cull it had replaced, but ONLY for a key whose value is still the
    one this tool wrote (Claude 1 12-07, v2d). A key that someone changed or removed since then is left exactly as it
    is (also no restore), logged, and dropped from the book. -> list of the keys left that way"""
    if "perfab_keys" in v:   # every booked key, also one someone removed since (then nothing is restored)
        booked_names = [k for k in str(v.get("perfab_keys", "")).split() if k in CORE_KEYS + SHARED_KEYS]
    else:                    # v2b file without a book: its core keys
        booked_names = owned_keys(v)
    wrote = written_values(v)
    left = []
    for k in booked_names:
        if wrote is not None and k in wrote and (k not in v or str(v[k]) != str(wrote[k])):
            left.append(k)
            log_line("%s changed since perfab set it (perfab wrote %r, now %s), left as is" % (
                k, wrote[k], repr(v[k]) if k in v else "removed"))
            continue
        if k in v:
            v.pop(k)
            if k in SHARED_KEYS and "perfab_prev_" + k in v:
                v[k] = v.pop("perfab_prev_" + k)
    for k in BOOK_KEYS:
        v.pop(k, None)
    if left:
        print("perfab_switch: changed since perfab set it, left as is: %s (logged in %s)" % (", ".join(left), log_path()))
    return left


def turn_on(run_ab, sets, phase, start, ab_b, ab_c, hold, culls, spot=None):
    """culls = {cull key: "0"/"1"} (only the flags that were given)"""
    values = {"set": " ".join("%s=%s" % kv for kv in sets), "run_ab": "1" if run_ab else "0"}
    if run_ab:
        values.update({"hold": "1" if hold else "0", "phase_s": str(phase), "start_s": str(start),
                       "ab_b": ab_b, "ab_c": ab_c})
        if spot is not None:
            values["ab_spot"] = spot
    doc = load_store_for_edit()
    v = doc["values"]
    drop_own(v)   # a new 'on' replaces this tool's whole earlier state (e.g. --no-ab drops hold / phase_s)
    keys = list(values)
    for k in SHARED_KEYS:   # fixed order, so the book reads the same every time
        if k in culls:
            if k in v:
                v["perfab_prev_" + k] = v[k]
            values[k] = culls[k]
            keys.append(k)
    v.update(values)
    v["perfab_keys"] = " ".join(keys)
    v["perfab_vals"] = json.dumps({k: values[k] for k in keys}, sort_keys=True)
    write_store(doc)


def aside_name():
    stamp = time.strftime("%Y%m%d_%H%M%S")
    aside = os.path.join(STORE_DIR, "settings_off_%s.json" % stamp)
    n = 1
    while os.path.exists(aside) or os.path.exists(aside[:-5] + "_moved.json"):   # never overwrite an earlier copy
        n += 1
        aside = os.path.join(STORE_DIR, "settings_off_%s_%d.json" % (stamp, n))
    return aside


def log_line(text):
    try:
        os.makedirs(STORE_DIR, exist_ok=True)
        with open(log_path(), "a", encoding="utf-8", newline="\n") as fh:
            fh.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except OSError:
        pass


def turn_off():
    """-> text of what happened"""
    if game_running():
        # Claude 1 12-07: 'off' stays allowed while BO7 runs (the store is read only at match start), but it is logged
        log_line("off while BO7 (%s) was running: the running match keeps what it read; this only affects the next "
                 "match" % GAME_EXE)
        print("perfab_switch: NOTE BO7 is running; switching off anyway (logged in %s). The running match keeps what "
              "it read at its start." % log_path())
    if not os.path.isfile(STORE):
        return "there was no file"
    doc = load_store_for_edit()
    v = doc["values"]
    if not owned_keys(v) and not any(k in v for k in BOOK_KEYS):
        return "the file has no perfab keys, left as it is"
    aside = aside_name()
    shutil.copy2(STORE, aside)
    drop_own(v)
    if v:
        write_store(doc)
        return "perfab keys removed, other keys kept (%s); the old file copied to %s" % (", ".join(sorted(v)), aside)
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
        elif a in ("--phase", "--start", "--b", "--c", "--spot") + tuple(CULL_FLAGS):
            if argv.count(a) > 1:
                raise ValueError("%s given twice" % a)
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
    culls = {}
    for flag, key in CULL_FLAGS.items():
        if flag in argv:
            culls[key] = arg_after(argv, flag)
            if culls[key] not in ("0", "1"):
                raise ValueError("%s must be 0 or 1, got %r" % (flag, culls[key]))
    for key in NEEDS_ROOM:   # 202: things / zombie cull work only on top of the room cull
        if culls.get(key) == "1" and culls.get("room_cull") != "1":
            raise ValueError("--%s 1 needs --room-cull 1 in the same command (the game ignores it otherwise)"
                             % key.replace("_", "-"))
    run_ab = "--no-ab" not in argv
    if not run_ab and not sets and not culls:
        raise ValueError("--no-ab without --set or a cull flag would change nothing")
    spot = None
    if "--spot" in argv:
        spot = arg_after(argv, "--spot")
        if spot not in SPOTS:
            raise ValueError("--spot must be one of %s, got %r" % ("/".join(SPOTS), spot))
        if not run_ab:
            raise ValueError("--spot moves the player for the A/B, so it can not go with --no-ab")
        if "--zombies" in argv:
            raise ValueError("--spot freezes the player during the A/B, so it can not go with --zombies")
    return run_ab, sets, phase, start, ab_b, ab_c, "--zombies" not in argv, culls, spot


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
        if game_running():
            print("perfab_switch: BO7 (%s) is running; 'on' refused. The game reads the file only at match start, so "
                  "close BO7 first (or check tasklist)." % GAME_EXE)
            return 3
        try:
            turn_on(*opts)
        except (OSError, ValueError) as e:
            print("perfab_switch: %s is not readable / writable (%s); refusing to overwrite it" % (STORE, e))
            return 1
        print("perfab ON for the next own-map start (A/B %s, set [%s]%s)." % (
            "on" if opts[0] else "off", " ".join("%s=%s" % kv for kv in opts[1]),
            "".join(", %s %s" % (k, opts[7][k]) for k in SHARED_KEYS if k in opts[7])) +
            ("" if opts[8] is None else ", spot " + opts[8]))
        if opts[7].get("zombie_cull") == "1" and opts[0] and opts[6]:
            print("perfab_switch: NOTE zombie_cull with the A/B holding the zombies shows nothing to cull during the "
                  "A/B; for its test use --zombies (or --no-ab).")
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
