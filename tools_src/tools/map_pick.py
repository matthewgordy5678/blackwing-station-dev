r"""map_pick.py - pick one of our imported maps BEFORE the match (no F7 needed). main pc helper LOBBY MAP PICKER, 12-01.

How: the import bundle's pack gate (tools/map_import.py GATE) re-reads two store files at match start and every 10 s;
run = 1 in either one switches that pack on (it still only builds on its own BO7 host map). This module writes those
stores through map_import.bundle_stores (the same writer bundle_switch / bundle_selftest use): the picked pack run 1,
every other pack of the installed bundle run 0, self-test and room tour 0. "None" = every pack 0 (F7 in-match pick only).

The pick STAYS until changed: every match on that host map builds the picked map until you pick None or another map.
Writes only kronos\geo_<key>_cfg\settings.json + kronos\geo_imp_cfg\settings.json, never anything under kronos\mods.
BO7 does not need to be closed (the gate re-reads the stores), but pick before starting the match.

    map_pick.py list                     the maps (installed bundle), host map + Select Match path, current pick
    map_pick.py pick <key|none> [--dry-run]
    map_pick.py install <key|none> [--dry-run] [--force] [--bundle NAME]
                                         12-01 ONE MAP AT A TIME (Kronos 4 MB GSC pool, data\gsc_pool_report.md): puts
                                         ONLY that pack into kronos\mods (mod blackwing_import_pick), backs up + removes
                                         every other blackwing_import_* mod, then picks it (stores run 1). Pool check
                                         first (tools\gsc_pool_check.py); refuses when a script would not fit. BO7 CLOSED.
    map_pick.py window                   the small picker window (= map_pick.pyw)

From another tool:  import map_pick; map_pick.list_maps(); map_pick.pick(key, dry_run=True); map_pick.open_window(parent)
                    map_pick.install(key, dry_run=True); map_pick.installed()
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import map_import as MI  # noqa: E402   store writer (bundle_stores), M.KRONOS, STAGING, HOST_TITLES

NONE_KEY = "none"

# Warnings from the last list_maps() call (e.g. an unreadable bundle.json).
# list_maps() never raises for a bad bundle; callers read this (or pass log=)
# to surface the warning. Cleared on every list_maps() call.
LAST_WARNINGS = []

# key -> (title, Select Match path). Same 9 maps + order as the F7 menu's OUR_MAPS (mods\blackwing_menu\lua\
# blackwing_menu_post.lua); a bundle pack missing here is still listed with its bundle.json title + Standard path.
KNOWN = [
    ("imp_blackwing_ashes_v2", "Blackwing Station", "Standard > Solo > Ashes of the Damned"),
    ("imp_mustafar_m_lf_v2", "Mustafar", "Standard > Solo > Paradox Junction"),
    ("imp_harvest_lf_v2", "Harvest Feast", "Standard > Solo > Kowakujo"),
    ("imp_naboo_temple_v2", "Naboo Jedi Temple", "Standard > Solo > Paradox Junction"),
    ("imp_tantive_lf_v2", "Tantive IV", "Standard > Solo > Paradox Junction"),
    ("imp_giant_fb_lf", "The Giant (Ashes)", "Standard > Solo > Ashes of the Damned"),
    ("imp_giant_kowa_v2", "The Giant (Kowakujo)", "Standard > Solo > Kowakujo"),
    ("imp_giant_farm", "The Giant (Ashes Farm, Survival)", "Survival > Solo > Ashes - Farm"),
    ("imp_harvest_castle", "Harvest Feast Castle (Survival)", "Survival > Solo > Kowakujo (Tenshu / Castle)"),
]


def kronos_root(kronos=None):
    return kronos or MI.M.KRONOS


def find_bundle(kronos=None):
    """(bundle.json path, installed?) - the bundle in kronos\\mods (read only), else the newest one in staging."""
    found = []
    md = os.path.join(kronos_root(kronos), "mods")
    for base, live in ((md, True), (MI.STAGING, False)):
        try:
            names = os.listdir(base)
        except OSError:
            continue
        for n in names:
            p = os.path.join(base, n, "bundle.json")
            if n.startswith("blackwing_import_maps") and os.path.isfile(p):
                found.append((live, os.path.getmtime(p), p))
        if found:
            break                      # an installed bundle wins over staging
    if not found:
        return None, False
    found.sort(reverse=True)
    return found[0][2], found[0][0]


def _store_run(path, name):
    try:
        return json.load(open(path, encoding="utf-8")).get("values", {}).get(name)
    except (OSError, ValueError):
        return None


def list_maps(kronos=None, log=None):
    """[{key, title, bo7map, bo7_title, mode, on}] for every pack of the installed bundle (KNOWN order first).

    A corrupt / unreadable bundle.json is a named warning, never a crash:
    the bundle is skipped (no maps listed) and the reason lands in
    LAST_WARNINGS (and log(), if given). Same guard style as _store_run().
    """
    LAST_WARNINGS.clear()
    root = kronos_root(kronos)
    bp, _live = find_bundle(kronos)
    packs = []
    if bp:
        try:
            with open(bp, encoding="utf-8") as fh:
                data = json.load(fh)
            packs = data["packs"]
            if not isinstance(packs, list):
                raise ValueError("top-level 'packs' is not a list")
        except (OSError, ValueError, KeyError, TypeError) as e:
            packs = []
            warn = "bundle %s is unreadable (%s): skipped" % (bp, e)
            LAST_WARNINGS.append(warn)
            if log:
                log(warn)
    by_key = dict((p["key"], p) for p in packs)
    order = [k for k, _t, _m in KNOWN if k in by_key] + [p["key"] for p in packs if p["key"] not in dict((k, 1) for k, _t, _m in KNOWN)]
    known = dict((k, (t, m)) for k, t, m in KNOWN)
    shared = os.path.join(root, "geo_imp_cfg", "settings.json")
    out = []
    for k in order:
        p = by_key[k]
        host = MI.HOST_TITLES.get(p["bo7map"], p.get("bo7_title") or p["bo7map"])
        title, mode = known.get(k, (p.get("title", k), "Standard > Solo > " + host))
        on = (str(_store_run(shared, k + "_run")) == "1"
              or str(_store_run(os.path.join(root, "geo_%s_cfg" % k, "settings.json"), "run")) == "1")
        out.append({"key": k, "title": title, "bo7map": p["bo7map"], "bo7_title": host, "mode": mode, "on": on})
    return out


def current(kronos=None):
    """keys whose stores say run 1 right now ([] = None / F7 only)."""
    return [m["key"] for m in list_maps(kronos) if m["on"]]


def pick(key, dry_run=True, kronos=None, log=print):
    """key (or None / "none") -> stores: that pack run 1, every other bundle pack 0. Returns a dict with ok, message
    (what to start in BO7), writes [(path, data)]. dry_run=True (default) writes nothing and logs the files."""
    maps = list_maps(kronos)
    if not maps:
        if LAST_WARNINGS:
            return {"ok": False, "message": "; ".join(LAST_WARNINGS), "writes": []}
        return {"ok": False, "message": "no imported-maps bundle found (kronos\\mods or staging)", "writes": []}
    keys = [m["key"] for m in maps]
    if key in (None, "", NONE_KEY, "-"):
        key = None
    elif key not in keys:
        return {"ok": False, "message": "%s is not in the bundle (%s)" % (key, ", ".join(keys)), "writes": []}
    writes = MI.bundle_stores(keys, on_key=key, selftest=False, tour=False, kronos=kronos, dry_run=dry_run, log=log)
    if key is None:
        msg = "None: every imported map is off at match start (pick one in F7 during the match)."
    else:
        m = next(x for x in maps if x["key"] == key)
        msg = ("%s is on for every match on %s (%s). Start: Select Match > %s. It stays on until you pick None."
               % (m["title"], m["bo7_title"], m["bo7map"], m["mode"]))
        _bp, live = find_bundle(kronos)
        if not live:
            msg += " WARNING: the bundle is not installed in kronos\\mods (staging only)."
    if dry_run:
        msg = "DRY RUN (nothing written): " + msg
    if log:
        log(msg)
    return {"ok": True, "message": msg, "writes": writes}


def bundle_name(kronos=None):
    """the name map_import uses for the bundle find_bundle() finds (folder blackwing_import_<name>), or None"""
    bp, _live = find_bundle(kronos)
    if not bp:
        return None
    return os.path.basename(os.path.dirname(bp))[len("blackwing_import_"):]


def installed(kronos=None):
    """the one-map pack in kronos\\mods (its pack.json dict), or None"""
    p = os.path.join(kronos_root(kronos), "mods", MI.ONE_MOD, "pack.json")
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def install(key, dry_run=True, force=False, kronos=None, bundle=None, log=print):
    """ONE MAP AT A TIME (12-01): map_import.one_map_install - only `key` in kronos\\mods (None / 'none' = no imported
    map), the others backed up and removed, pool check first. dry_run=True (default) stages + checks only.
    Returns {ok, message}. Close BO7 first (Kronos reads the mods folder at start)."""
    name = bundle or bundle_name(kronos)
    if not name:
        return {"ok": False, "message": "no imported-maps bundle found (kronos\\mods or staging)"}
    lines = []

    def say(t):
        lines.append(t)
        if log:
            log(t)
    rc = MI.one_map_install(None if key in (None, "", NONE_KEY, "-") else key, name, kronos=kronos, dry_run=dry_run,
                            force=force, log=say)
    if rc == 0 and not dry_run and key not in (None, "", NONE_KEY, "-"):
        _queue_test("map", key)
    return {"ok": rc == 0, "message": "\n".join(lines)}


def _queue_test(kind, target=""):
    """12-01 Test Everything WATCH: queue a targeted test of what was just installed (never raises)"""
    try:
        import test_everything_core
        test_everything_core.enqueue(kind, target, source="map_pick install")
    except Exception:  # noqa: BLE001
        pass


# ================================================================================================= window (tkinter)
def open_window(parent=None, kronos=None):
    """the picker as a Toplevel of parent (Studio / Map Maker), or its own Tk window when parent is None."""
    import tkinter as tk
    from tkinter import ttk
    win = tk.Toplevel(parent) if parent is not None else tk.Tk()
    win.title("Pick Imported Map")
    win.minsize(560, 360)
    tk.Label(win, text="Pick the imported map BEFORE the match (no F7 needed). Then start the BO7 map shown.",
             anchor="w").pack(fill="x", padx=10, pady=(10, 4))
    cols = ("map", "host", "mode", "on")
    tv = ttk.Treeview(win, columns=cols, show="headings", height=11, selectmode="browse")
    for c, w, t in (("map", 210, "Map"), ("host", 140, "BO7 map"), ("mode", 280, "Select Match"), ("on", 50, "On")):
        tv.heading(c, text=t)
        tv.column(c, width=w, anchor="w")
    tv.pack(fill="both", expand=True, padx=10)
    status = tk.StringVar()
    tk.Label(win, textvariable=status, anchor="w", justify="left", wraplength=700).pack(fill="x", padx=10, pady=4)

    def refresh():
        tv.delete(*tv.get_children())
        maps = list_maps(kronos)
        tv.insert("", "end", iid=NONE_KEY, values=("None (F7 in-match pick only)", "-", "-",
                                                   "" if any(m["on"] for m in maps) else "yes"))
        for m in maps:
            tv.insert("", "end", iid=m["key"], values=(m["title"], m["bo7_title"], m["mode"], "yes" if m["on"] else ""))
        on = [m for m in maps if m["on"]]
        now = "Now: " + (", ".join("%s (start %s)" % (m["title"], m["mode"]) for m in on) if on else "None")
        status.set((LAST_WARNINGS[0] + "\n" if LAST_WARNINGS else "") + now)

    def do(dry):
        sel = tv.selection()
        if not sel:
            status.set("Select a row first.")
            return
        lines = []
        r = pick(sel[0], dry_run=dry, kronos=kronos, log=lines.append)
        if not dry:
            refresh()
        status.set(r["message"] if not dry else "\n".join(lines))

    row = tk.Frame(win)
    row.pack(fill="x", padx=10, pady=(0, 10))
    tk.Button(row, text="Use this map", command=lambda: do(False)).pack(side="left")
    tk.Button(row, text="Dry run", command=lambda: do(True)).pack(side="left", padx=6)

    def do_install():   # 12-01 one map at a time (GSC pool): only this map in kronos\mods
        sel = tv.selection()
        if not sel:
            status.set("Select a row first.")
            return
        r = install(sel[0], dry_run=False, kronos=kronos, log=None)
        refresh()
        status.set(r["message"][-900:])
    tk.Button(row, text="Install only this map (BO7 closed)", command=do_install).pack(side="left", padx=6)
    tk.Button(row, text="Refresh", command=refresh).pack(side="left")
    tv.bind("<Double-1>", lambda _e: do(False))
    refresh()
    if parent is None:
        win.mainloop()
    return win


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="pick an imported map before the match (writes the pack stores)")
    ap.add_argument("--kronos", default=None, help="another kronos root (tests)")
    sp = ap.add_subparsers(dest="cmd")
    sp.add_parser("list")
    p = sp.add_parser("pick")
    p.add_argument("key", help="pack key or none")
    p.add_argument("--dry-run", action="store_true")
    ins = sp.add_parser("install", help="ONE MAP AT A TIME: only this pack in kronos\\mods (GSC pool)")
    ins.add_argument("key", help="pack key or none")
    ins.add_argument("--dry-run", action="store_true")
    ins.add_argument("--force", action="store_true", help="install even when the pool check predicts 'does not fit'")
    ins.add_argument("--bundle", default=None, help="bundle name (default: the one find_bundle finds)")
    sp.add_parser("window")
    a = ap.parse_args(argv)
    if a.cmd == "install":
        r = install(a.key, dry_run=a.dry_run, force=a.force, kronos=a.kronos, bundle=a.bundle, log=print)
        return 0 if r["ok"] else 1
    if a.cmd == "list":
        bp, live = find_bundle(a.kronos)
        print("bundle: %s (%s)" % (bp, "installed" if live else "staging only"))
        one = installed(a.kronos)
        print("one-map install: %s" % (("%s (%s compiled bytes)" % (one.get("key"), one.get("compiled_bytes")))
                                       if one else "none in kronos\\mods"))
        maps = list_maps(a.kronos)
        for w in LAST_WARNINGS:
            print("WARNING: " + w)
        for m in maps:
            print("%-24s %-34s %-20s %-46s %s" % (m["key"], m["title"], m["bo7_title"], m["mode"], "ON" if m["on"] else ""))
        return 0
    if a.cmd == "pick":
        r = pick(a.key, dry_run=a.dry_run, kronos=a.kronos)
        if not r["ok"]:
            print(r["message"])
        return 0 if r["ok"] else 1
    open_window(None, a.kronos)
    return 0


if __name__ == "__main__":
    sys.exit(main())
