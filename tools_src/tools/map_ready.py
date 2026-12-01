r"""map_ready.py - the Map Maker's 'Make it ready' pipeline (12-01 round 3), headless.

  validate -> (offer fixes: link fixes, over-budget split) -> dedupe ids -> auto spawns -> wall piece check ->
  look score -> build to staging -> Test in BO7 DRY RUN

Everything works on a COPY: data\maps\<map>_rd.json (map key <map>_rd, so its staging pack and plan never replace the
original's). Stops at the first error. NEVER installs: the build writes the staging folder only (D:\zm_bo7_staging
via map_import.mod_dir) and the test runner is called with dry_run=True (read-only preflight).

  py tools\map_ready.py <project.json> [--yes]       (--yes accepts every offered fix; default: decline)
"""
import argparse
import copy
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE) if HERE not in sys.path else None
import map_maker_core as M  # noqa: E402
import map_reach as R  # noqa: E402

STEPS = ["Validate", "Offer fixes", "Dedupe ids", "Auto spawns (copy)", "Wall piece check", "Look score",
         "Build to staging", "Test in BO7 (dry run)"]
# validate kinds that later steps (or the build's own room split) take care of: not a stop
HANDLED_LATER = {"over budget", "no spawns", "overlap", "room ref", "unreachable"}


def ready_key(proj):
    k = proj["map"]
    return k if k.endswith("_rd") else (k[:37] + "_rd")


def _live_mods():
    try:
        import bw_paths
        return os.path.normcase(os.path.abspath(bw_paths.kronos_mods()))
    except Exception:  # noqa: BLE001
        return os.path.normcase(os.path.abspath(os.path.join(os.path.dirname(M.PROTO), "cod25", "kronos", "mods")))


def run(project, ask=None, log=print, on_step=None, test_dry_run=True):
    """project = path or dict. ask(title, text) -> bool (None = decline every fix). on_step(index, status, text) for
    every step: status run | ok | warn | error | skip. -> {"steps": [(name, status, text)], "ok", "copy"}"""
    ask = ask or (lambda title, text: False)
    src = M.load_project(project) if isinstance(project, str) else project
    P = copy.deepcopy(src)
    steps = []

    def mark(i, status, text):
        if status != "run":
            steps.append((STEPS[i], status, text))
        log("[%s] %s: %s" % (status.upper(), STEPS[i], text))
        if on_step:
            on_step(i, status, text)
        return status != "error"

    def done(ok, path=None):
        for j in range(len(steps), len(STEPS)):
            if on_step:
                on_step(j, "skip", "not run (stopped earlier)" if not ok else "")
        return {"steps": steps, "ok": ok, "copy": path}

    # 1. validate
    i = 0
    mark(i, "run", "checks + validate")
    try:
        plan, cf = M.derive_plan(P)
        res = M.run_checks(P, plan, cf)
        probs = M.validate(P, res)
    except Exception as e:  # noqa: BLE001
        mark(i, "error", "validate failed: %s" % e)
        return done(False)
    bad = [p for p in probs if p["level"] == "bad"]
    # duplicate ids: step 3 renames them; "no spawns" without a room = the map has no player spawn (a stop)
    stop = [p for p in bad if (p["kind"] not in HANDLED_LATER and p["kind"] != "duplicate id")
            or (p["kind"] == "no spawns" and not p.get("id"))]
    kinds = {}
    for p in bad:
        kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
    txt = "%d bad, %d warnings (%s)" % (len(bad), sum(1 for p in probs if p["level"] == "warn"),
                                       ", ".join("%s %d" % kv for kv in sorted(kinds.items())) or "no bad")
    if stop:
        mark(i, "error", txt + "; must fix by hand: " + "; ".join(p["text"] for p in stop[:4]))
        return done(False)
    mark(i, "warn" if bad else "ok", txt)

    # 2. offer fixes
    i = 1
    mark(i, "run", "link fixes / room split")
    notes = []
    try:
        rm = R.reach_map(P)
        fx = R.propose_link_fixes(P, rm)
        if fx and ask("Link fixes", "%d unreachable room(s). Apply these %d link fix(es) to the copy?\n\n- %s" % (
                rm["counts"]["unreachable"], len(fx), "\n- ".join(f["text"] for f in fx[:20]))):
            Q, b, a, applied = R.fix_links_all(P, log=log)
            P = Q
            notes.append("links: %d applied, unreachable %d -> %d" % (len(applied), b["unreachable"], a["unreachable"]))
        elif fx:
            notes.append("links: %d proposed, declined" % len(fx))
        else:
            notes.append("links: none proposed (%d unreachable)" % rm["counts"]["unreachable"])
        over = [p for p in bad if p["kind"] == "over budget"]
        if over and P.get("builder") != "harvest_pack" and ask(
                "Split rooms", "%d room(s) over the per-room tile budget. Split them in the copy (map_import.fit_rooms, "
                               "the build's own split)?" % len(over)):
            Q, b, a = R.split_over_budget(P, log=log)
            P = Q
            notes.append("split: rooms %d -> %d, over %d -> %d" % (b["rooms"], a["rooms"], len(b["over"]), len(a["over"])))
        elif over:
            notes.append("split: %d over budget, declined (the build splits them anyway)" % len(over))
    except Exception as e:  # noqa: BLE001
        mark(i, "error", "fix step failed: %s" % e)
        return done(False)
    mark(i, "ok", "; ".join(notes))

    # 3. dedupe ids
    i = 2
    mark(i, "run", "dedupe_room_ids.fix_project")
    try:
        import dedupe_room_ids as DD
        dn = DD.fix_project(P)
        others = []
        for layer in M.ALL_ID_LAYERS:
            if layer == "rooms":
                continue
            seen = set()
            for o in P.get(layer, []) or []:
                if isinstance(o, dict) and o.get("id") is not None:
                    if o["id"] in seen:
                        o["id"] = M.new_id(P, str(o["id"]) + "_")
                        others.append(o["id"])
                    seen.add(o["id"])
    except Exception as e:  # noqa: BLE001
        mark(i, "error", "dedupe failed: %s" % e)
        return done(False)
    mark(i, "ok", "%d room note(s), %d other id(s) renamed" % (len(dn), len(others)))

    # 4. auto spawns (in the copy)
    i = 3
    mark(i, "run", "spawn_placer (2 per room, host navmesh)")
    try:
        import spawn_placer as SP
        sres = SP.place(copy.deepcopy(P), per_room=2, dry_run=True, log=lambda *a, **k: None)
        used = {z["id"] for z in P.get("zombie_spawns", [])}
        for o in sres.get("added", []):
            if o["id"] in used:
                o["id"] = M.new_id(P, "zsp")
            used.add(o["id"])
            P.setdefault("zombie_spawns", []).append(o)
    except Exception as e:  # noqa: BLE001
        mark(i, "error", "spawn_placer failed: %s" % e)
        return done(False)
    mark(i, "ok", "%d spawns added, %d rooms skipped (no navmesh spot)" % (len(sres.get("added", [])),
                                                                          len(sres.get("skipped", []))))

    # save the copy (the build and the test runner read a file)
    P["map"] = ready_key(src)
    if not P.get("title", "").endswith("(ready)"):
        P["title"] = P.get("title", P["map"]) + " (ready)"
    P.setdefault("log", []).append("%s map_ready: made from %s" % (M.now(), src["map"]))
    cpath = M.save_project(P, os.path.join(M.MAPS_DIR, P["map"] + ".json"))
    log("copy written: %s" % cpath)

    # 5. wall piece check
    i = 4
    mark(i, "run", "wall_piece_check.check")
    try:
        import wall_piece_check as WPC
        wr = WPC.check(P, log)
        mark(i, "ok" if wr.get("ok") else "warn", "OK" if wr.get("ok") else "%d warning(s): %s" % (
            len(wr.get("warnings", [])), (wr.get("warnings") or [""])[0][:160]))
    except (Exception, SystemExit) as e:  # noqa: BLE001
        mark(i, "error", "wall piece check failed: %s" % e)
        return done(False, cpath)

    # 6. look score
    i = 5
    mark(i, "run", "lookalike.score (not written)")
    try:
        import lookalike as LA
        sc = LA.score(copy.deepcopy(P), log, write=False)
        mark(i, "ok", "%.1f / 100" % float((sc or {}).get("score", 0) or 0))
    except (Exception, SystemExit) as e:  # noqa: BLE001
        mark(i, "error", "look score failed: %s" % e)
        return done(False, cpath)

    # 7. build to staging (never the live mods folder)
    i = 6
    mark(i, "run", "pack build")
    if P.get("builder") == "harvest_pack":   # import_pack and from_project imports (builder None) build with map_import
        mark(i, "error", "harvest_pack projects build into the live mods folder: Make it ready only builds imported "
                         "projects (map_import.build_pack -> staging)")
        return done(False, cpath)
    try:
        import map_import as MI
        md = os.path.normcase(os.path.abspath(MI.mod_dir(P)))
        if md.startswith(_live_mods()):
            mark(i, "error", "staging folder %s is inside the live mods folder: not building" % md)
            return done(False, cpath)
        import io
        import contextlib
        buf = io.StringIO()
        t0 = time.time()
        with contextlib.redirect_stdout(buf):
            ok = MI.build_pack(P)
        for ln in buf.getvalue().splitlines():
            log("  " + ln)
        M.save_project(P, cpath)
    except (Exception, SystemExit) as e:  # noqa: BLE001
        mark(i, "error", "build failed: %s" % e)
        return done(False, cpath)
    if not ok:
        mark(i, "error", "BUILD FAILED (see log)")
        return done(False, cpath)
    mark(i, "ok", "built %s in %.0f s" % (MI.mod_dir(P), time.time() - t0))

    # 8. Test in BO7, dry run only
    i = 7
    mark(i, "run", "bo7_test_runner dry run")
    try:
        import bo7_test_runner as TR
        tplan = TR.make_plan(project=cpath)
        tres = TR.run(tplan, dry_run=True, log=log) if test_dry_run else {"verdict": "DRY-RUN"}
        v = tres.get("verdict", "?")
        fails = [t for lv, t in tres.get("preflight", []) if lv == "fail"]
    except (Exception, SystemExit) as e:  # noqa: BLE001
        mark(i, "error", "test runner failed: %s" % e)
        return done(False, cpath)
    if v != "DRY-RUN":
        mark(i, "error", "%s: %s" % (v, "; ".join(fails[:3])))
        return done(False, cpath)
    mark(i, "ok", "%s (nothing installed, BO7 not started)" % v)
    return done(True, cpath)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--yes", action="store_true", help="accept every offered fix")
    a = ap.parse_args(argv)
    r = run(a.project, ask=(lambda t, x: True) if a.yes else None)
    print("\nMAKE IT READY: %s" % ("READY" if r["ok"] else "STOPPED"))
    for name, st, txt in r["steps"]:
        print("  %-24s %-5s %s" % (name, st.upper(), txt))
    print("copy: %s" % r["copy"])
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
