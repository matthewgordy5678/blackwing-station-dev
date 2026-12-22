"""map_mood_apply.py - wire a per-map mood into an already-generated pack GSC (upgrade #2, 2026-12-01).

map_mood.py only GENERATES the lighting/mood GSC block; its own docstring says
"nothing is wired yet" and "the map_import owner wires it into the import pack
template later". That wiring has since landed in map_import.py itself
(mood_zs_gsc(), the "12-01 final wire": build_bundle() replaces the @MOODZS@
marker with the tick call, appends the block and adds the #using lines), so a
pack built through map_import.py already gets its mood.

What was still missing is the step for a pack that did NOT go through
build_bundle(): a hand-built pack, an already-generated .gsc, or a pack whose
template predates the final wire. This module is that step - `apply <map_key>`:

  1. #using lines from map_mood.gsc_usings(preset)  -> after the pack's #using block
  2. the tick call gp_<key>_mood(level.gp_<key>_want); -> inside the pack tick,
     just BEFORE the first `if (level.gp_<key>_want != 1)` line (the docstring's
     paste point; in the GATE template that line carries the @MOODZS@ marker,
     which is replaced instead)
  3. the block from map_mood.gsc_for(preset, key)   -> appended after the pack's
     own functions (end of file)

Then it runs map_mood's existing check (acts compile + GetZero) when asked
with --check. Each of the three insertions is idempotent: running apply twice
changes nothing the second time, and the report says which parts were already
there. Nothing is applied when the map key has no preset, when the key is not
GSC-safe, or when the tick anchor cannot be found - those are errors, not
silent no-ops.

NOTE on map_moods.json: the data file (data/map_moods.json) is NOT in the
public dev repo - it lives on the owner's PC. apply takes --data <path>; without
it, it uses map_mood.DATA_JSON and fails clearly if that file is missing.

Offline only. Edits one .gsc file (in place, or --out to a copy). Never
launches BO7. Does NOT edit map_import.py - see INTEGRATION.md ("for Claude
to merge" note: there is nothing to merge; the template wire already exists).

Usage:
  py -3.12 map_mood_apply.py apply <map_key> <pack.gsc> [--data map_moods.json] [--out out.gsc] [--check] [--json]
  py -3.12 tools\\map_mood.py apply <map_key> <pack.gsc> ...   (after the patch: same thing)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import map_mood  # noqa: E402  (same tools dir; needs data/map_moods.json on --data or DATA_JSON)


def apply_text(pack_text, key, data):
    """Insert usings + tick call + block into pack GSC text. Returns (new_text, report).

    report: {"key", "preset", "usings": "applied"|"already", "call": ..., "block": ...,
             "tick_anchor": <the line the call went before>}. Raises ValueError
    when the key has no preset, is not GSC-safe, or the tick anchor is missing.
    """
    if map_mood.safe_key(key) != key:
        raise ValueError("key %r is not GSC-safe (safe form would be %r)" % (key, map_mood.safe_key(key)))
    preset = map_mood.preset_for_map(key, data)
    if not preset:
        raise ValueError("no mood preset for map key %r (check data['maps'] prefixes in map_moods.json)" % key)
    for lv, where, text in map_mood.validate(data):
        if lv == "error":
            raise ValueError("map_moods.json error: %s: %s" % (where, text))
    usings = ["#using %s;" % u for u in map_mood.gsc_usings(preset, data)]
    call = "    gp_%s_mood(level.gp_%s_want);" % (key, key)
    block = map_mood.gsc_for(preset, key, data)
    fn_def = "gp_%s_mood(on)" % key
    lines = pack_text.splitlines()
    rep = {"key": key, "preset": preset, "usings": "already", "call": "already", "block": "already",
           "tick_anchor": None}

    # 1. #using lines, after the existing #using block (deduped); none present -> top of file.
    have = {ln.strip() for ln in lines if ln.startswith("#using")}
    missing = [u for u in usings if u not in have]
    if missing:
        idx = 0
        while idx < len(lines) and lines[idx].startswith("#using"):
            idx += 1
        lines[idx:idx] = missing
        rep["usings"] = "applied (%d line(s))" % len(missing)

    # 2. tick call: replace a @MOODZS@ marker, else insert before the want-check.
    if any(call.strip() == ln.strip() for ln in lines):
        rep["call"] = "already"
    else:
        done = False
        for i, ln in enumerate(lines):
            if "@MOODZS@" in ln:
                # marker alone on its line -> the call line; marker before the
                # want-check on the same line -> call first, check stays.
                lines[i] = call if ln.strip() == "@MOODZS@" else ln.replace("@MOODZS@", call, 1)
                rep["tick_anchor"] = ln.strip()[:120]
                done = True
                break
        if not done:
            anchor = "if (level.gp_%s_want != 1)" % key
            for i, ln in enumerate(lines):
                if anchor in ln:
                    lines.insert(i, call)
                    rep["tick_anchor"] = ln.strip()[:120]
                    done = True
                    break
        if not done:
            raise ValueError("tick anchor not found: no '@MOODZS@' marker and no "
                             "'if (level.gp_%s_want != 1)' line in the pack" % key)
        rep["call"] = "applied"

    # 3. block, after the pack's own functions (end of file).
    joined = "\n".join(lines)
    if fn_def not in joined:
        if joined and not joined.endswith("\n"):
            joined += "\n"
        joined += "\n" + block
        rep["block"] = "applied"
    return joined + ("\n" if not joined.endswith("\n") else ""), rep


def run_check(preset, data):
    """map_mood's existing check for one preset: {"ok": True/False/None, ...}.

    ok is None (SKIP) when acts.exe is missing - this VM has no acts.exe, so
    the check can only SKIP here; on the owner's PC it compiles for real.
    """
    rows = map_mood.check([preset], data)
    row = rows[0] if rows else {}
    return {"preset": preset, "ok": row.get("ok"), "bytes": row.get("bytes"),
            "getzero": row.get("getzero"), "log": (row.get("log") or "")[-300:]}


def apply_file(path, key, data_path=None, data=None, out=None, check=False, log=print):
    """Apply to a pack .gsc file. Returns the report dict (with "check" when asked)."""
    if data is None:
        dp = data_path or map_mood.DATA_JSON
        if not os.path.isfile(dp):
            raise ValueError("map_moods.json not found: %s (pass --data <path>; the file is not in the public repo)" % dp)
        data = map_mood.load(dp)
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    new_text, rep = apply_text(text, key, data)
    dest = out or path
    if new_text != text or out:
        with open(dest, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(new_text)
    rep["file"] = dest
    rep["changed"] = new_text != text
    if check:
        rep["check"] = run_check(rep["preset"], data)
        if log:
            c = rep["check"]
            log("check %s: compile %s, gscc %s B, GetZero %s" % (
                c["preset"], {True: "OK", False: "FAIL", None: "SKIP (no acts.exe)"}[c["ok"]],
                c["bytes"], c["getzero"]))
    if log:
        log("apply %s (preset %s) -> %s: usings %s, tick call %s, block %s%s" % (
            key, rep["preset"], dest, rep["usings"], rep["call"], rep["block"],
            " (no change)" if not rep["changed"] else ""))
    return rep


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Wire a per-map mood into an already-generated pack GSC.")
    ap.add_argument("cmd", choices=["apply"], help="apply <map_key> <pack.gsc>")
    ap.add_argument("key", help="pack map key, e.g. imp_mustafar_m_lf_v2")
    ap.add_argument("pack", help="generated pack .gsc file")
    ap.add_argument("--data", default=None, help="map_moods.json (default: map_mood.DATA_JSON)")
    ap.add_argument("--out", default=None, help="write to this file instead of editing in place")
    ap.add_argument("--check", action="store_true", help="run map_mood's acts compile + GetZero check after applying")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        rep = apply_file(a.pack, a.key, data_path=a.data, out=a.out, check=a.check,
                         log=None if a.json else print)
    except (OSError, ValueError, KeyError) as e:
        print("apply FAILED: %s" % e)
        return 1
    if a.json:
        print(json.dumps(rep, indent=1, default=str))
    if rep.get("check") and rep["check"]["ok"] is False:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
