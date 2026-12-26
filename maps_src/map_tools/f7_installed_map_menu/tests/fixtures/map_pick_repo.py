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
    map_pick.py window                   the small picker window (= map_pick.pyw)

From another tool:  import map_pick; map_pick.list_maps(); map_pick.pick(key, dry_run=True); map_pick.open_window(parent)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import map_import as MI  # noqa: E402   store writer (bundle_stores), M.KRONOS, STAGING, HOST_TITLES

NONE_KEY = "none"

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


def list_maps(kronos=None):
    """[{key, title, bo7map, bo7_title, mode, on}] for every pack of the installed bundle (KNOWN order first)."""
    root = kronos_root(kronos)
    bp, _live = find_bundle(kronos)
    packs = json.load(open(bp, encoding="utf-8"))["packs"] if bp else []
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
        status.set("Now: " + (", ".join("%s (start %s)" % (m["title"], m["mode"]) for m in on) if on else "None"))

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
    sp.add_parser("window")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        bp, live = find_bundle(a.kronos)
        print("bundle: %s (%s)" % (bp, "installed" if live else "staging only"))
        for m in list_maps(a.kronos):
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
