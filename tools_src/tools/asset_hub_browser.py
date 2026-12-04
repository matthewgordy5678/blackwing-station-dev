r"""asset_hub_browser.py - the Asset Hub 'Asset browser' panel for the Map Maker (12-01).

Lists what can be placed for the project's Target:
  BO3 / WaW / BO1  hub-library models converted for that target (D:\zm_bo7_staging\asset_library) + the Older CoD
                   Mod Tools raw model names of that game (asset_hub_oldcod index)
  BO7              'not loadable in BO7 (Kronos)' - BO7 cannot load new models; use the BO7 model browser
                   (asset_hub_bo7) to pick BO7's OWN models for look-alikes instead.
and inserts the chosen model as a prop into the map project:
    {"id": "propN", "pos": [x, y, z], "yaw": 0, "scale": 1.0, "room": "", "<target>_model": "<name>",
     "hub_asset": {"source", "name", "licence", "dir", "target"}}
  bo3 -> "bo3_model" (export_to_bo3.py already reads it); waw -> "waw_model"; bo1 -> "bo1_model"
  (the WaW / BO1 exporters read those keys; bo3_model is also set for raw BO3 names).

Map Maker hook (tools\map_maker.pyw, when its lock holder adds the button):
    import asset_hub_browser as AHB
    AHB.open_browser(self.root, project=self.proj, target=self.target_var.get(),
                     on_insert=lambda prop: (self.proj["props"].append(prop), self.redraw()))
With on_insert the Map Maker keeps the prop in memory (and saves it its own way); without it, insert_prop() writes the
project JSON under an edit_lock.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import asset_hub_core as HUB  # noqa: E402
import game_targets as GT  # noqa: E402

TARGET_KEYS = {"bo3": "bo3_model", "waw": "waw_model", "bo1": "bo1_model",
               "cod4": "cod4_model", "cod2": "cod2_model"}
BO7_MESSAGE = "not loadable in BO7 (Kronos): BO7 cannot load new models. Use the BO7 model browser to pick BO7's own models."
LOCK_OWNER = "claude-asset-hub"


def norm_target(t):
    t = (t or "").strip().lower().replace(" ", "")
    return {"blackops3": "bo3", "t7": "bo3", "worldatwar": "waw", "t4": "waw", "blackops1": "bo1", "t5": "bo1",
            "blackops7": "bo7", "kronos": "bo7"}.get(t, t)


def items_for_target(target, lib_root=None, text="", raw=True, limit=2000):
    """-> (rows, message). rows: {label, name, source, licence, kind: hub|raw, dir, usable}"""
    target = norm_target(target)
    if target == "bo7":
        return [], BO7_MESSAGE
    if target not in TARGET_KEYS:
        return [], "unknown or unsupported model-placement target %r" % target
    words = [w for w in (text or "").lower().split() if w]
    rows = []
    for m in HUB.library(lib_root):
        if m.get("kind") != "model":
            continue
        t = (m.get("targets") or {}).get(target) or {}
        if t.get("status") != "written":
            continue
        if words and not all(w in m["name"] for w in words):
            continue
        rows.append({"label": "%s  [%s, %s]" % (m["name"], m["source"]["key"], m["licence"]["id"]), "name": m["name"],
                     "source": m["source"]["key"], "licence": m["licence"]["id"], "kind": "hub", "dir": m["_dir"],
                     "usable": "local only" if m.get("local_only") else "ok"})
    if raw:
        try:
            import asset_hub_oldcod as OC
            for r in OC.search(text, game=target, kind="model", limit=limit):
                rows.append({"label": "%s  [Mod Tools raw %s]" % (r["name"], target.upper()), "name": r["name"],
                             "source": "oldcod_raw", "licence": "mod-tools-raw", "kind": "raw", "dir": None,
                             "usable": OC.usable_in(r, target)})
        except Exception:  # noqa: BLE001 - no raw index yet
            pass
    return rows[:limit], "%d models for %s" % (len(rows), target.upper())


def make_prop(item, target, props_existing, pos=(0.0, 0.0, 0.0), yaw=0.0, scale=1.0, room=""):
    target = norm_target(target)
    if target not in TARGET_KEYS:
        raise ValueError(BO7_MESSAGE if target == "bo7" else "unknown target %r" % target)
    used = {p.get("id") for p in props_existing}
    n = len(props_existing) + 1
    while "prop%d" % n in used:
        n += 1
    prop = {"id": "prop%d" % n, "pos": [round(float(v), 2) for v in pos], "yaw": float(yaw), "scale": float(scale),
            "room": room, TARGET_KEYS[target]: item["name"],
            "hub_asset": {"source": item["source"], "name": item["name"], "licence": item["licence"],
                          "dir": item.get("dir"), "target": target, "kind": item.get("kind")}}
    return prop


def insert_prop(project_path, item, target, pos=(0.0, 0.0, 0.0), yaw=0.0, scale=1.0, room="", owner=LOCK_OWNER):
    """Append the prop to a saved project JSON (data\\maps\\<key>.json) under an edit_lock. -> the prop dict"""
    import edit_lock as EL
    if not EL.acquire(project_path, owner, ttl=300, wait=10, note="Asset Hub: insert prop"):
        info = EL.who_has(project_path) or {}
        raise RuntimeError("%s is locked by %s" % (os.path.basename(project_path), info.get("owner")))
    try:
        with open(project_path, encoding="utf-8") as fh:
            proj = json.load(fh)
        props = proj.setdefault("props", [])
        prop = make_prop(item, target, props, pos, yaw, scale, room)
        props.append(prop)
        tmp = project_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(proj, fh, indent=1)
        os.replace(tmp, project_path)
        return prop
    finally:
        EL.release(project_path, owner)


def preview_image(item, size=260):
    """PIL image of a hub model (its converted bw_model LOD0), or None for raw names (no mesh to read)."""
    if item.get("kind") != "hub" or not item.get("dir"):
        return None
    try:
        import model_viewer_core as MVC
        folders = MVC.find_models(os.path.join(item["dir"], "bw_models"))
        if not folders:
            return None
        m = MVC.load_model(folders[0])
        cam = MVC.Camera()
        cam.frame(m.bounds())
        img, _n = MVC.render(MVC.Scene(m), cam, size, size)
        return img
    except Exception:  # noqa: BLE001
        return None


def open_browser(parent, project=None, target="bo3", on_insert=None, project_path=None, lib_root=None):
    """Toplevel browser. project: the Map Maker's project dict (for ids / default spot); project_path: a saved
    project JSON used when on_insert is not given."""
    import tkinter as tk
    from tkinter import messagebox, ttk
    win = tk.Toplevel(parent) if parent is not None else tk.Tk()
    win.title("Asset browser - Asset Hub")
    win.geometry("820x520")
    tv = tk.StringVar(value=norm_target(target))
    q = tk.StringVar()
    msg = tk.StringVar()
    top = ttk.Frame(win, padding=6)
    top.pack(fill="x")
    ttk.Label(top, text="Target").pack(side="left")
    ttk.Combobox(top, textvariable=tv, values=GT.labels_for("asset_hub"), width=8, state="readonly").pack(side="left")
    ttk.Label(top, text="  Search").pack(side="left")
    ent = ttk.Entry(top, textvariable=q, width=30)
    ent.pack(side="left")
    body = ttk.Frame(win, padding=6)
    body.pack(fill="both", expand=True)
    lb = tk.Listbox(body, width=60)
    lb.pack(side="left", fill="both", expand=True)
    right = ttk.Frame(body)
    right.pack(side="left", fill="y", padx=6)
    canvas = tk.Label(right, width=260, height=260, bg="#202228")
    canvas.pack()
    info = tk.StringVar()
    ttk.Label(right, textvariable=info, wraplength=260, justify="left").pack(fill="x", pady=4)
    posv = tk.StringVar(value="0 0 0")
    ttk.Label(right, text="Position x y z").pack(anchor="w")
    ttk.Entry(right, textvariable=posv).pack(fill="x")
    ttk.Label(win, textvariable=msg, padding=6).pack(fill="x")
    state = {"rows": [], "img": None}

    def refresh(*_a):
        rows, m = items_for_target(tv.get(), lib_root, q.get())
        state["rows"] = rows
        lb.delete(0, "end")
        for r in rows:
            lb.insert("end", r["label"])
        msg.set(m)

    def on_select(*_a):
        sel = lb.curselection()
        if not sel:
            return
        r = state["rows"][sel[0]]
        info.set("%s\nsource: %s\nlicence: %s\nuse: %s" % (r["name"], r["source"], r["licence"], r["usable"]))
        img = preview_image(r)
        if img is not None:
            from PIL import ImageTk
            state["img"] = ImageTk.PhotoImage(img)
            canvas.configure(image=state["img"], text="")
        else:
            canvas.configure(image="", text="(no preview: name only)", fg="white")

    def insert():
        sel = lb.curselection()
        if not sel:
            return
        r = state["rows"][sel[0]]
        try:
            pos = [float(x) for x in posv.get().replace(",", " ").split()[:3]]
            while len(pos) < 3:
                pos.append(0.0)
            if on_insert is not None:
                prop = make_prop(r, tv.get(), (project or {}).get("props", []), pos)
                on_insert(prop)
            elif project_path:
                prop = insert_prop(project_path, r, tv.get(), pos)
            else:
                raise RuntimeError("no project open")
            msg.set("inserted %s as %s" % (r["name"], prop["id"]))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Asset browser", str(e), parent=win)

    ttk.Button(top, text="Search", command=refresh).pack(side="left", padx=4)
    ttk.Button(top, text="Insert as prop", command=insert).pack(side="right")
    ent.bind("<Return>", refresh)
    tv.trace_add("write", refresh)
    lb.bind("<<ListboxSelect>>", on_select)
    refresh()
    return win


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="bo3")
    ap.add_argument("--project", default=None, help="data\\maps\\<key>.json to insert into")
    a = ap.parse_args()
    w = open_browser(None, target=a.target, project_path=a.project)
    w.mainloop()
