"""tester_one_map.py - ONE MAP AT A TIME for the Blackwing map tester (12-01).

The problem (all grounded in the public dev repo, HEAD 4f62359):

* The overnight tester installs ALL 11 maps at once. ``overnight_tester.run_maps``
  builds every plan with ``bo7_test_runner.make_plan(bundle=..., key=...)``
  (overnight_tester.py, run_maps), and for a bundle plan ``bo7_test_runner.install``
  calls ``map_import.bundle_switch("on", bundle)`` (bo7_test_runner.py, install),
  which copies the WHOLE bundle -- every pack's GSC parts -- into kronos\\mods
  (map_import.py:5721 bundle_switch, "installed %s (1 GSC script for %d maps)").
  Only the one pack's run store is on; the other 10 packs' scripts are linked too.
* Kronos links at most 64 custom GSC scripts per match (gsc_bundle.py:58,
  SLOT_CAP = 64; script 65+ is dropped WITHOUT any log line, gsc_bundle.py:3-8).
  The Kino + Origins bundle already sits at 62/64 scripts
  (map_script_budget.py docstring). Installing the whole 11-map bundle on top
  of the other enabled mods leaves no headroom, so the fail-fast preflight
  refuses it -- correctly. ``map_build_preflight.preflight_bundle`` returns
  script_cap FAIL "OVER THE CAP - park a mod before installing" when parts +
  other scripts > 64, and ``map_import.build_bundle`` prints the same
  "OVER THE CAP" line (map_import.py:5651-5655). The runner's own preflight
  (bo7_test_runner.py, preflight) only WARNS about other import packs in mods,
  so the all-11 install sailed through the runner and hit the gate later.
* The one-map install already exists and is proven: ``map_import.build_pack``
  writes ONE script ``zm_blackwing_import_<key>.gsc`` into staging
  ``mods/blackwing_import_<name>/`` (map_import.py:5167-5195), and
  ``map_import.switch(proj, "on", selftest=True)`` copies that one dir into
  kronos\\mods -- "+1 GSC script" (map_import.py:5220-5247) -- and
  ``switch off`` takes it straight back out. ``bo7_test_runner.make_plan``
  already builds a project plan on exactly that path (bo7_test_runner.py:103).
  The overnight loop just never used it.

The fix in this module + the patches next to it:

1. ``slot_gate`` -- the real slot count for a proposed install, from
   ``gsc_bundle.load_order`` when importable (the same source
   ``map_script_budget.real_count`` uses), else a stdlib fallback counter
   with the same rules (custom_scripts first, then enabled mods alphabetical,
   mods.json enabled:false skipped, a mod missing from mods.json is ON, a
   .gsc with a same-name .gscc twin counts once). OVER (> 64) = refuse.
   The 64 cap is NEVER raised here.
2. ``one_map_plan`` -- one pack of a bundle, as a bo7_test_runner project
   plan (single-pack install, 1 script slot). Refuses loudly when the pack
   was never built ("build the pack first") or its project file is missing.
3. ``park_imports`` / ``verify_only_one_installed`` -- before map 1, the
   whole bundle and every other import single are parked out of kronos\\mods
   (staging copies are the source of truth and are never touched); after
   every map, exactly nothing (or exactly the one expected pack) is left.
4. The patches make ``overnight_tester`` use all of the above by default
   (``install="one"``; ``install="bundle"`` stays as an explicit escape hatch)
   and make ``bo7_test_runner.preflight`` refuse with the real count instead
   of only warning -- the gate is kept, it just fires earlier and names the
   fix (run one map at a time).

What this will NOT do:

* It will NOT make BO7 load more than 64 scripts, or any BO3 model /
  character / weapon, in-game. It only counts what a match would link and
  installs less of it at a time.
* It never launches BO7 itself. The overnight loop still runs inside
  bo7_test_runner / the Auto Tester, which is the established tester that
  launches + clicks; Matthew / main-pc Claude run that, one map at a time.
* It never edits a project, a bundle, or a staging pack. Parking removes
  live copies from kronos\\mods only; the staging copies stay.

CLI (read-only unless told otherwise):
  py -3.12 tools\\tester_one_map.py check --bundle maps [--kronos DIR] [--staging DIR]
      per-pack table: whole-bundle total vs one-map total, before/after.
  py -3.12 tools\\tester_one_map.py park [--kronos DIR]
      park every blackwing_import_* live dir (BO7 must not be running).
  py -3.12 tools\\tester_one_map.py plan --bundle-dir DIR --key KEY
      print the one-map plan as JSON (dry run, installs nothing).
"""
import json
import os
import shutil
import sys

SLOT_CAP = 64
SLOT_WARN = 60
SCRIPT_EXTS = {".gsc", ".gscc", ".csc", ".cscc"}
IMPORT_PREFIX = "blackwing_import_"


def _status(n, cap=SLOT_CAP):
    return "OK" if n < cap else ("AT CAP" if n == cap else "OVER")


def _dir_scripts(d):
    """The files Kronos takes from one scripts folder, in its order: *.gscc,
    and *.gsc without a same-name .gscc (same rule as gsc_bundle._dir_scripts)."""
    if not os.path.isdir(d):
        return []
    names = sorted((f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))),
                   key=lambda s: s.lower())
    stems_cc = {os.path.splitext(f)[0].lower() for f in names if f.lower().endswith(".gscc")}
    out = []
    for f in names:
        low = f.lower()
        if low.endswith(".gscc") or (low.endswith(".gsc") and os.path.splitext(low)[0] not in stems_cc):
            out.append(f)
    return out


def count_scripts(kronos):
    """Fallback stdlib counter: [(source, file, full path)] in Kronos load
    order (custom_scripts, then enabled mods alphabetical). Mirrors
    gsc_bundle.load_order; used only when gsc_bundle cannot be imported."""
    try:
        with open(os.path.join(kronos, "mods.json"), encoding="utf-8-sig") as f:
            en = json.load(f).get("enabled") or {}
    except (OSError, ValueError):
        en = {}
    if not isinstance(en, dict):
        en = {}
    rows = [("custom_scripts", f, os.path.join(kronos, "custom_scripts", f))
            for f in _dir_scripts(os.path.join(kronos, "custom_scripts"))]
    md = os.path.join(kronos, "mods")
    mods = sorted((m for m in os.listdir(md) if os.path.isdir(os.path.join(md, m))),
                  key=lambda s: s.lower()) if os.path.isdir(md) else []
    for m in mods:
        if en.get(m, True) is False:
            continue
        d = os.path.join(md, m, "scripts")
        rows += [(m, f, os.path.join(d, f)) for f in _dir_scripts(d)]
    return rows


def load_order(kronos):
    """gsc_bundle.load_order when importable, else the fallback counter."""
    try:
        import gsc_bundle
        return gsc_bundle.load_order(kronos)
    except Exception:  # noqa: BLE001 - the fallback still counts
        return count_scripts(kronos)


def _candidate_files(candidate):
    """Script files a candidate install would add. A candidate is a mod dir
    (has a scripts/ subdir) or a scripts dir itself."""
    if not candidate or not os.path.isdir(candidate):
        return []
    d = os.path.join(candidate, "scripts")
    if os.path.isdir(d):
        return _dir_scripts(d)
    return _dir_scripts(candidate)


def slot_gate(kronos, candidates, replace_imports=False, exclude=(), log=print):
    """Real slot count for a proposed install.

    kronos: Kronos root (has mods.json + mods/). candidates: mod dirs (or
    scripts dirs) the install would add. replace_imports: True drops every
    installed blackwing_import_* row first (a bundle install replaces them,
    same rule as map_script_budget.real_count); False drops only a row whose
    mod name matches a candidate being re-installed (a single-pack install).
    exclude: mod names that will be parked before the install (the overnight
    flow parks the whole bundle first; a dry run changes nothing on disk, so
    the gate models the post-park state instead of counting what is live now).
    Returns {status, total, cap, headroom, live, candidate, dropped, source}.
    status OVER (> 64) = refuse the install; AT CAP (== 64) = allowed, warn.
    """
    rows = load_order(kronos)
    source = "gsc_bundle.load_order"
    try:
        import gsc_bundle  # noqa: F401
    except Exception:  # noqa: BLE001
        source = "tester_one_map.count_scripts (gsc_bundle not importable)"
    live = len(rows)
    cand_names = set()
    cand_files = []
    for c in candidates or []:
        cand_names.add(os.path.basename(os.path.normpath(c)))
        cand_files += [(os.path.basename(os.path.normpath(c)), f) for f in _candidate_files(c)]
    if replace_imports:
        kept = [r for r in rows if not r[0].startswith(IMPORT_PREFIX)]
        dropped = ["%s\\%s" % r[:2] for r in rows if r[0].startswith(IMPORT_PREFIX)]
    else:
        kept = [r for r in rows if r[0] not in cand_names]
        dropped = ["%s\\%s" % r[:2] for r in rows if r[0] in cand_names]
    excluded = set(exclude or ())
    if excluded:
        kept = [r for r in kept if r[0] not in excluded]
    total = len(kept) + len(cand_files)
    r = {"status": _status(total), "total": total, "cap": SLOT_CAP, "headroom": SLOT_CAP - total,
         "live": live, "candidate": len(cand_files), "dropped": dropped, "source": source,
         "candidate_files": ["%s\\%s" % cf for cf in cand_files],
         "last_placed": ("%s\\%s" % (kept + [(s, f, "") for s, f in cand_files])[min(total, SLOT_CAP) - 1][:2])
         if total else None}
    log("script gate: %d live now + %d candidate - %d replaced%s = %d of %d (%s)%s" % (
        live, len(cand_files), len(dropped),
        (" - %d parked first" % len(excluded)) if excluded else "",
        total, SLOT_CAP, r["status"],
        ("; would drop: %s" % ", ".join(r["dropped"][:6])) if total > SLOT_CAP and dropped else ""))
    return r


def bundle_packs(bundle_dir):
    """packs of a staged bundle (bundle.json) -> [{key, title, bo7map, project}]."""
    p = os.path.join(bundle_dir, "bundle.json")
    if not os.path.isfile(p):
        raise SystemExit("no bundle %s (%s)" % (bundle_dir, p))
    with open(p, encoding="utf-8") as f:
        info = json.load(f)
    return info.get("packs") or []


def pack_dirs(bundle_dir, key):
    """(project path, staging single-pack dir) for one pack of a bundle."""
    packs = {p["key"]: p for p in bundle_packs(bundle_dir)}
    if key not in packs:
        raise SystemExit("%s is not in bundle %s (%s)" % (key, bundle_dir, ", ".join(sorted(packs))))
    p = packs[key]
    project = p.get("project")
    if not project or not os.path.isfile(project):
        raise SystemExit("pack %s: project file missing: %s -- rebuild the bundle on this machine "
                         "(or copy data\\maps) before the overnight run" % (key, project))
    # The single pack lives in staging/mods/blackwing_import_<name>, next to
    # the bundle dir itself (both under <staging>/mods/).
    name = "blackwing_import_" + p["key"].replace("imp_", "", 1)
    staging = os.path.join(os.path.dirname(bundle_dir.rstrip("\\/")), name)
    return project, staging


def single_pack_ready(staging):
    """The built single pack: exactly its one .gsc (map_import.build_pack
    writes zm_blackwing_import_<key>.gsc). -> (ok, [files] / reason)."""
    scripts = os.path.join(staging, "scripts")
    files = _dir_scripts(scripts)
    if not files:
        return False, "no .gsc in %s -- build the pack first (py -3.12 tools\\map_import.py build ...)" % scripts
    return True, files


def one_map_plan(bundle_dir, key, row=None, mode="solo", minutes=6.0, match_timeout=6.0,
                 shots_every=60, after="off", out=None):
    """One pack of a bundle as a bo7_test_runner PROJECT plan: the existing
    one-map-at-a-time install (map_import.switch on, +1 GSC script), NOT the
    bundle install. Refuses loudly when the pack was never built."""
    project, staging = pack_dirs(bundle_dir, key)
    ok, files = single_pack_ready(staging)
    if not ok:
        raise SystemExit("one-map install refused for %s: %s" % (key, files))
    import bo7_test_runner as TR
    plan = TR.make_plan(project=project, row=row, mode=mode, minutes=minutes,
                        match_timeout=match_timeout, shots_every=shots_every, after=after, out=out)
    plan["one_map"] = True
    plan["bundle"] = os.path.basename(os.path.normpath(bundle_dir))
    return plan


def import_live_dirs(mods):
    """blackwing_import_* dirs currently live in kronos\\mods (not the menu)."""
    if not os.path.isdir(mods):
        return []
    return sorted(d for d in os.listdir(mods)
                  if d.startswith(IMPORT_PREFIX) and os.path.isdir(os.path.join(mods, d)))


def park_imports(kronos, keep=None, dry_run=False, log=print):
    """Park every blackwing_import_* live dir except `keep` (a mod dir name).
    Staging copies are never touched; only live copies in kronos\\mods are
    removed, exactly as map_import.switch off / bundle_switch off do. Refuses
    while BO7 runs. Returns the removed dir names."""
    try:
        import auto_tester_core as C
        pids = C.game_pids()
    except Exception:  # noqa: BLE001 - no game check available, the runner preflight still refuses
        pids = []
    if pids:
        raise SystemExit("BO7 is running (pid %s): close it first, nothing parked" % pids)
    mods = os.path.join(kronos, "mods")
    removed = []
    for d in import_live_dirs(mods):
        if d == keep:
            continue
        p = os.path.join(mods, d)
        if dry_run:
            log("  would park %s (staging copy kept)" % p)
        else:
            shutil.rmtree(p)
            log("  parked %s (staging copy kept)" % p)
        removed.append(d)
    if not removed:
        log("  no import packs live in %s" % mods)
    return removed


def verify_only_one_installed(mods, expected=None, log=print):
    """Exactly the expected live import dir (or none when expected is None).
    -> (ok, found list). Never changes anything."""
    found = import_live_dirs(mods)
    want = [] if expected is None else [expected]
    ok = found == want
    if not ok:
        log("  LEFTOVER import pack(s) in mods: %s (expected %s)" % (
            ", ".join(found) or "none", ", ".join(want) or "none"))
    return ok, found


def check_bundle(bundle_dir, kronos, log=print):
    """Read-only before/after table for a bundle: whole-bundle total vs the
    one-map total, per pack. Returns (ok, rows). ok = every pack's one-map
    install fits the 64 cap (and at least one pack is built)."""
    packs = bundle_packs(bundle_dir)
    rows_now = load_order(kronos)
    live_non_import = sum(1 for r in rows_now if not r[0].startswith(IMPORT_PREFIX))
    bundle_scripts = _dir_scripts(os.path.join(bundle_dir, "scripts"))
    bundle_total = live_non_import + len(bundle_scripts)
    log("bundle %s: %d part(s) + %d other scripts = %d of %d (%s) -- the all-11 install" % (
        bundle_dir, len(bundle_scripts), live_non_import, bundle_total, SLOT_CAP, _status(bundle_total)))
    rows, ok = [], True
    for p in packs:
        try:
            project, staging = pack_dirs(bundle_dir, p["key"])
            ready, files = single_pack_ready(staging)
            reason = "" if ready else files
        except SystemExit as e:
            ready, files, reason = False, [], str(e)
        one_total = live_non_import + (len(files) if ready else 0)
        row = {"key": p["key"], "title": p.get("title", p["key"]), "bo7map": p.get("bo7map", ""),
               "built": ready, "one_map_total": one_total if ready else None,
               "one_map_status": _status(one_total) if ready else "NOT BUILT",
               "bundle_total": bundle_total, "bundle_status": _status(bundle_total),
               "reason": reason if not ready else ""}
        rows.append(row)
        log("  %-28s built=%s  one-map %s of 64 (%s)  |  whole-bundle %d of 64 (%s)%s" % (
            p["key"], "yes" if ready else "NO", one_total if ready else "-", row["one_map_status"],
            bundle_total, row["bundle_status"], ("  -- " + reason) if not ready else ""))
        if not ready or one_total > SLOT_CAP:
            ok = False
    return ok, rows


def _resolve_bundle_dir(name, staging=None):
    if os.path.isdir(name):
        return os.path.abspath(name)
    if staging is None:
        import bw_paths
        staging = os.path.join(bw_paths.staging(), "mods")
    return os.path.join(staging, IMPORT_PREFIX + name)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="One map at a time for the Blackwing map tester.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="read-only: whole-bundle vs one-map slot counts per pack")
    c.add_argument("--bundle", required=True, help="bundle name (e.g. maps) or bundle dir")
    c.add_argument("--kronos", default=None, help="Kronos root (default: bw_paths.kronos())")
    c.add_argument("--staging", default=None, help="staging dir holding mods/ (default: bw_paths.staging())")
    p = sub.add_parser("park", help="park every live import pack (BO7 must not be running)")
    p.add_argument("--kronos", default=None)
    p.add_argument("--keep", default=None, help="one live import dir name to keep")
    p.add_argument("--dry-run", action="store_true")
    pl = sub.add_parser("plan", help="print the one-map plan for one pack (dry run, installs nothing)")
    pl.add_argument("--bundle-dir", required=True)
    pl.add_argument("--key", required=True)
    pl.add_argument("--row", type=int, default=None)
    pl.add_argument("--mode", default="solo")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        kronos = a.kronos
        if kronos is None:
            import bw_paths
            kronos = bw_paths.kronos()
        ok, _rows = check_bundle(_resolve_bundle_dir(a.bundle, a.staging), kronos)
        return 0 if ok else 1
    if a.cmd == "park":
        kronos = a.kronos
        if kronos is None:
            import bw_paths
            kronos = bw_paths.kronos()
        park_imports(kronos, keep=a.keep, dry_run=a.dry_run)
        return 0
    if a.cmd == "plan":
        plan = one_map_plan(a.bundle_dir, a.key, row=a.row, mode=a.mode)
        print(json.dumps({k: v for k, v in plan.items() if k != "backup"}, indent=1, default=str))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
