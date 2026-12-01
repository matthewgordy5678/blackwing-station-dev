"""bo7_live_view.py - "what is live now" for the BO7 Kronos mods + restore-from-backup DRY RUN (12-01).

Live view (read only):
  * every folder in cod25\\kronos\\mods with its kind (import bundle / minimap / test pack / our mod / other)
    and its mods.json state (on / OFF / not listed)
  * every entry in cod25\\kronos\\Assets\\Audio (ours = bw_*)
  * which backup folders in D:\\zm_bo7_backups hold the same item (or an older version of the same family,
    e.g. blackwing_import_maps_v9 for a live v10)

Restore dry run: for (live item, backup copy) it lists what WOULD be added / replaced / removed. Nothing is written.
The real restore exists only behind the Backup Manager window: the owner types RESTORE to confirm; the current
live copy is backed up first to <backups>\\<MMDD_HHMM>_pre_restore_<name>. The CLI has no way to apply.

CLI:  python bo7_live_view.py                    (live view)
      python bo7_live_view.py --dry ITEM BACKUP   (restore dry run; BACKUP = a backup folder or the item path in it)
GUI:  backup_manager.pyw > "What is live now..." (open_window).
"""
import datetime
import filecmp
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import bw_paths
except Exception:  # noqa: BLE001
    bw_paths = None


def _p(fn, default):
    try:
        v = getattr(bw_paths, fn)() if bw_paths else None
        return str(v) if v else default
    except Exception:  # noqa: BLE001
        return default


KRONOS = _p("kronos", r"C:\BO7 Kronos\cod25\kronos")
MODS = _p("kronos_mods", os.path.join(KRONOS, "mods"))
AUDIO = os.path.join(KRONOS, "Assets", "Audio")
MODS_JSON = os.path.join(KRONOS, "mods.json")
BACKUPS = _p("backups", r"D:\zm_bo7_backups")

TEST_RX = re.compile(r"(probe|_test\b|test_|_dbg\b|lookalike|startroom|geo_|selftest|perktest|diag)", re.I)


def kind_of(name, where="mods"):
    n = name.lower()
    if where == "audio":
        return "our audio" if n.startswith(("bw_", "readme_blackwing")) else "other audio"
    if n.startswith("blackwing_import_"):
        return "import bundle"
    if n == "blackwing_minimap" or "minimap" in n:
        return "minimap"
    if TEST_RX.search(n) or n.startswith("bw_"):
        return "test pack"
    if n.startswith(("blackwing", "bw")) or n.endswith(("_hud", "_survival")):
        return "our mod"
    return "other mod"


def family(name):
    return re.sub(r"(_v\d+[a-z]?|_parked.*|_\d{4}.*)$", "", name.lower())


def mods_state():
    try:
        return json.load(open(MODS_JSON, encoding="utf-8")).get("enabled", {})
    except (OSError, ValueError):
        return {}


def backup_index():
    """name (lower) -> list of (path in backup, backup folder name, mtime). Looks 2 levels deep."""
    idx = {}
    if not os.path.isdir(BACKUPS):
        return idx
    for b in os.listdir(BACKUPS):
        bp = os.path.join(BACKUPS, b)
        if not os.path.isdir(bp):
            continue
        try:
            mt = os.path.getmtime(bp)
            kids = os.listdir(bp)
        except OSError:
            continue
        for k in kids:
            kp = os.path.join(bp, k)
            idx.setdefault(k.lower(), []).append((kp, b, mt))
            if os.path.isdir(kp) and (k.lower().startswith("parked") or k.lower() in ("mods", "audio")):
                try:
                    for g in os.listdir(kp):
                        idx.setdefault(g.lower(), []).append((os.path.join(kp, g), b, mt))
                except OSError:
                    pass
    return idx


def _matches(name, idx, isdir):
    exact = sorted(idx.get(name.lower(), []), key=lambda t: -t[2])
    fam = []
    if isdir and re.search(r"_v\d+", name):
        f = family(name)
        for k, lst in idx.items():
            if k != name.lower() and family(k) == f:
                fam += lst
    fam.sort(key=lambda t: -t[2])
    return exact, fam


def live_view():
    st = mods_state()
    idx = backup_index()
    rows = []
    for where, root in (("mods", MODS), ("audio", AUDIO)):
        if not os.path.isdir(root):
            continue
        for n in sorted(os.listdir(root), key=str.lower):
            p = os.path.join(root, n)
            isdir = os.path.isdir(p)
            exact, fam = _matches(n, idx, isdir)
            if where == "mods":
                state = {True: "on", False: "OFF"}.get(st.get(n), "not listed")
            else:
                state = "live"
            rows.append({"where": where, "name": n, "path": p, "dir": isdir, "kind": kind_of(n, where), "state": state,
                         "backups": [e[0] for e in exact[:6]], "older": [e[0] for e in fam[:6]]})
    listed_missing = sorted(k for k in st if not os.path.isdir(os.path.join(MODS, k)))
    return {"kronos": KRONOS, "rows": rows, "mods_json_missing_folders": listed_missing, "backups": BACKUPS}


def format_live(v):
    order = ["import bundle", "minimap", "test pack", "our audio", "our mod", "other audio", "other mod"]
    out = ["WHAT IS LIVE NOW  (%s)" % v["kronos"], ""]
    for k in order:
        rows = [r for r in v["rows"] if r["kind"] == k]
        if not rows:
            continue
        out.append("%s (%d):" % (k.upper(), len(rows)))
        for r in rows:
            out.append("  %-38s %-11s %s" % (r["name"], r["state"], "" if r["dir"] else "(file)"))
            if k in ("import bundle", "minimap", "test pack", "our audio"):
                if r["backups"]:
                    out.append("      backups: " + "; ".join(os.path.relpath(b, v["backups"]) for b in r["backups"][:3]))
                if r["older"]:
                    out.append("      older versions: " + "; ".join(os.path.relpath(b, v["backups"]) for b in r["older"][:3]))
                if not r["backups"] and not r["older"]:
                    out.append("      backups: none found")
        out.append("")
    bundles = [r for r in v["rows"] if r["kind"] == "import bundle"]
    if len(bundles) > 1:
        out.append("NOTE: %d import bundles are live (%s) - Kronos should run only one." % (
            len(bundles), ", ".join(r["name"] for r in bundles)))
    if v["mods_json_missing_folders"]:
        out.append("mods.json lists folders that are not there: " + ", ".join(v["mods_json_missing_folders"]))
    return "\n".join(out)


# ------------------------------------------------------------------------------------------- restore
def _tree(root):
    out = {}
    if os.path.isfile(root):
        return {"": root}
    for dp, dns, fns in os.walk(root):
        for fn in fns:
            full = os.path.join(dp, fn)
            out[os.path.relpath(full, root)] = full
    return out


def restore_plan(item, backup):
    """item: live name (or path) in mods / Assets\\Audio; backup: backup folder or the item's path inside it."""
    if os.path.isabs(item) and os.path.exists(item):
        live = item
    else:
        live = os.path.join(MODS, item)
        if not os.path.exists(live) and os.path.exists(os.path.join(AUDIO, item)):
            live = os.path.join(AUDIO, item)
    name = os.path.basename(live.rstrip("\\/"))
    src = backup
    if os.path.isdir(backup) and os.path.basename(backup.rstrip("\\/")).lower() != name.lower() \
            and os.path.exists(os.path.join(backup, name)):
        src = os.path.join(backup, name)
    elif os.path.isdir(backup) and os.path.basename(backup.rstrip("\\/")).lower() != name.lower():
        same_fam = [k for k in os.listdir(backup) if family(k) == family(name)]
        if len(same_fam) == 1:   # e.g. 1201_0505_install_v9\blackwing_import_maps_v8 for a live v10
            src = os.path.join(backup, same_fam[0])
    if not os.path.exists(src):
        raise FileNotFoundError("backup copy not found: %s" % src)
    sname = os.path.basename(src.rstrip("\\/"))
    target = live if sname.lower() == name.lower() else os.path.join(os.path.dirname(live), sname)
    old, new = _tree(target) if os.path.exists(target) else {}, _tree(src)
    add = sorted(k for k in new if k not in old)
    rem = sorted(k for k in old if k not in new)
    rep, same = [], []
    for k in sorted(set(new) & set(old)):
        (same if filecmp.cmp(new[k], old[k], shallow=False) else rep).append(k)
    notes = []
    if target != live:
        notes.append("the backup is a DIFFERENT version (%s): it would be added next to the live %s; "
                     "disable or park %s yourself so only one runs" % (sname, name, name))
    return {"live": live, "target": target, "source": src, "add": add, "replace": rep, "remove": rem, "same": len(same),
            "notes": notes, "pre_backup": os.path.join(BACKUPS, datetime.datetime.now().strftime("%m%d_%H%M") +
                                                       "_pre_restore_" + os.path.basename(target))}


def format_plan(pl):
    out = ["RESTORE DRY RUN - nothing was changed", "  live target : %s" % pl["target"], "  from backup : %s" % pl["source"],
           "  would first back up the live copy to: %s" % pl["pre_backup"],
           "  add %d, replace %d, remove %d, unchanged %d" % (len(pl["add"]), len(pl["replace"]), len(pl["remove"]),
                                                              pl["same"])]
    for lab, key in (("ADD", "add"), ("REPLACE", "replace"), ("REMOVE", "remove")):
        for k in pl[key][:25]:
            out.append("    %-7s %s" % (lab, k or os.path.basename(pl["target"])))
        if len(pl[key]) > 25:
            out.append("    ... %d more" % (len(pl[key]) - 25))
    out += ["  NOTE: " + n for n in pl["notes"]]
    return "\n".join(out)


def apply_restore(pl, confirm):
    """Only called from the GUI after the owner typed RESTORE. Backs up the live copy first."""
    if confirm != "RESTORE":
        raise PermissionError("restore not confirmed")
    t, s = pl["target"], pl["source"]
    if os.path.exists(t):
        if os.path.isdir(t):
            shutil.copytree(t, pl["pre_backup"])
        else:
            os.makedirs(pl["pre_backup"], exist_ok=True)
            shutil.copy2(t, pl["pre_backup"])
    if os.path.isdir(s):
        for k in pl["remove"]:
            os.remove(os.path.join(t, k))
        shutil.copytree(s, t, dirs_exist_ok=True)
    else:
        shutil.copy2(s, t)
    return pl["pre_backup"]


# ------------------------------------------------------------------------------------------- GUI
def open_window(parent):
    import threading
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk
    w = tk.Toplevel(parent)
    w.title("What is live now (BO7 Kronos) - read only")
    w.geometry("1200x720")
    w.configure(bg="#1b1f27")
    pw = ttk.PanedWindow(w, orient="horizontal")
    pw.pack(fill="both", expand=True, padx=8, pady=8)
    left = ttk.Frame(pw)
    pw.add(left, weight=3)
    tree = ttk.Treeview(left, columns=("kind", "state", "nb"), show="tree headings", selectmode="browse")
    tree.heading("#0", text="Live item / backup copy")
    for c, t, wd in (("kind", "Kind", 110), ("state", "mods.json", 80), ("nb", "Backups", 70)):
        tree.heading(c, text=t)
        tree.column(c, width=wd, anchor="center")
    tree.column("#0", width=420)
    tree.pack(fill="both", expand=True)
    right = ttk.Frame(pw)
    pw.add(right, weight=4)
    txt = tk.Text(right, bg="#242a35", fg="#e8edf5", font=("Consolas", 9), wrap="none")
    txt.pack(fill="both", expand=True)
    bar = ttk.Frame(w)
    bar.pack(fill="x", padx=8, pady=(0, 8))
    state = {"plan": None, "rows": {}}

    def put(s):
        txt.delete("1.0", "end")
        txt.insert("end", s)

    def load():
        put("reading live folders and backups...")

        def run():
            v = live_view()
            w.after(0, fill, v)
        threading.Thread(target=run, daemon=True).start()

    def fill(v):
        tree.delete(*tree.get_children())
        state["rows"].clear()
        for r in v["rows"]:
            iid = tree.insert("", "end", text=r["name"] + ("" if r["dir"] else "  (file)"),
                              values=(r["kind"], r["state"], len(r["backups"]) + len(r["older"])))
            state["rows"][iid] = (r, None)
            for b in r["backups"]:
                c = tree.insert(iid, "end", text="backup: " + os.path.relpath(b, v["backups"]), values=("", "", ""))
                state["rows"][c] = (r, b)
            for b in r["older"]:
                c = tree.insert(iid, "end", text="older version: " + os.path.relpath(b, v["backups"]), values=("", "", ""))
                state["rows"][c] = (r, b)
        put(format_live(v))

    def dry():
        sel = tree.selection()
        if not sel or state["rows"].get(sel[0], (None, None))[1] is None:
            messagebox.showinfo("Restore dry run", "Open a live item and pick one of its backup copies first.", parent=w)
            return
        r, b = state["rows"][sel[0]]
        try:
            state["plan"] = restore_plan(r["path"], b)
            put(format_plan(state["plan"]))
            b_apply.configure(state="normal")
        except Exception as ex:  # noqa: BLE001
            put("dry run failed: %s" % ex)

    def apply():
        pl = state["plan"]
        if not pl:
            return
        ans = simpledialog.askstring("Confirm restore",
                                     "This WILL change the live game folder:\n%s\n\nThe live copy is backed up first to\n%s\n\n"
                                     "Game must be closed. Type RESTORE to go on." % (pl["target"], pl["pre_backup"]),
                                     parent=w)
        if ans != "RESTORE":
            put(format_plan(pl) + "\n\nNot confirmed: nothing changed.")
            return
        try:
            pre = apply_restore(pl, ans)
            put("RESTORED %s\nprevious live copy saved in %s" % (pl["target"], pre))
        except Exception as ex:  # noqa: BLE001
            put("restore failed: %s" % ex)
        state["plan"] = None
        b_apply.configure(state="disabled")

    ttk.Button(bar, text="Refresh", command=load).pack(side="left")
    ttk.Button(bar, text="Restore dry run (selected backup)", command=dry).pack(side="left", padx=6)
    b_apply = ttk.Button(bar, text="Restore for real...", command=apply, state="disabled")
    b_apply.pack(side="left", padx=18)
    ttk.Label(bar, text="Read only. 'Restore for real' unlocks after a dry run and needs you to type RESTORE.").pack(side="left")
    load()
    return w


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description="What is live in Kronos + restore DRY RUN (never restores).")
    ap.add_argument("--dry", nargs=2, metavar=("ITEM", "BACKUP"))
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    if a.dry:
        print(format_plan(restore_plan(*a.dry)))
        return 0
    v = live_view()
    if a.json:
        json.dump(v, open(a.json, "w", encoding="utf-8"), indent=1)
    print(format_live(v))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
