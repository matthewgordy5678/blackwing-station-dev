"""Searchable local index of Take Everything results; never executes indexed paths."""
import json
from pathlib import Path

import blackwing_validate as validate
import bw_game_mounts as mounts


def read(base):
    try:
        data = json.loads((base / "conversion_library.json").read_text(encoding="utf-8"))
        return {r["source"]: r for r in data["items"] if isinstance(r, dict) and isinstance(r.get("source"), str)}
    except (ValueError, OSError, KeyError, TypeError):
        return {}


def save(base, rows):
    path = base / "conversion_library.json"
    mounts.check_output(base, path, validate.load_config(validate.base_dir()))
    mounts._write_json(path, dict(offline_only=True, items=list(rows.values())))


def visible(rows, query="", state="All"):
    words = query.lower().split()
    for row in rows.values():
        if state != "All" and state != row.get("state"):
            continue
        text = " ".join(str(row.get(k, "")) for k in ("item", "kind", "detail", "source")).lower()
        if all(w in text for w in words):
            yield row


def folder(base, row):
    path = (base / row.get("output", row["source"])).resolve()
    if not path.is_relative_to(base.resolve()) or not path.is_file():
        raise ValueError("Output missing or outside this game folder. Run Resume conversions.")
    return path.parent


def window(parent, base, title):
    import tkinter as tk
    from tkinter import ttk
    import bw_library_actions as actions
    rows = read(base)
    win = tk.Toplevel(parent)
    win.title("Converted assets | " + title)
    win.geometry("1000x570")
    win.minsize(590, 340)
    ttk.Label(win, text="Converted means files were generated. Source fidelity and BO7 gameplay require separate verification.", wraplength=560, padding=(10, 4)).pack(anchor="w")
    top = ttk.Frame(win, padding=10)
    top.pack(fill="x")
    query, state = tk.StringVar(win), tk.StringVar(win, "All")
    ttk.Label(top, text="Search").pack(side="left")
    ttk.Entry(top, textvariable=query).pack(side="left", fill="x", expand=True, padx=8)
    ttk.Combobox(top, state="readonly", values=("All", "Converted", "Review", "Failed"),
                 textvariable=state, width=13).pack(side="left")
    count, detail = tk.StringVar(win), tk.StringVar(win)
    ttk.Label(win, textvariable=count, padding=(10, 3)).pack(fill="x")
    box = ttk.Frame(win, padding=10)
    box.pack(fill="both", expand=True)
    tree = ttk.Treeview(box, columns=("state", "kind", "item"), show="headings", selectmode="browse")
    for key, label, size in (("state","Status",110),("kind","Category",130),("item","Asset",460)):
        tree.heading(key, text=label)
        tree.column(key, width=size, stretch=key=="item")
    bar = ttk.Scrollbar(box, command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")

    bottom = ttk.Frame(win, padding=10)
    bottom.pack(fill="x")
    ttk.Label(bottom, textvariable=detail, wraplength=390).pack(side="left", fill="x", expand=True)
    shown = []
    page = [0]

    def refresh(delta=0):
        if not delta:
            page[0] = 0
        else:
            page[0] += delta
        found = list(visible(subset(), query.get(), state.get()))
        shown[:] = found[page[0]:page[0]+300]
        tree.delete(*tree.get_children())
        for i, row in enumerate(shown):
            tree.insert("", "end", iid=str(i), values=[row.get(k,"") for k in ("state","kind","item")])
        prev.state(["!disabled" if page[0] else "disabled"])
        nxt.state(["!disabled" if page[0]+300 < len(found) else "disabled"])
        count.set(f"{len(found):,} matches | {len(rows):,} indexed | Offline only")
        detail.set("Select an asset to see details." if shown else "No matches. Run Resume conversions to index existing exports.")

    def selected():
        ids = tree.selection()
        return shown[int(ids[0])] if ids else None

    def show(event):
        row = selected()
        if row:
            detail.set(str(row.get("detail") or row.get("output") or row["source"])[:360])

    def open_selected():
        row = selected()
        if row:
            try:
                ok, reason = validate.open_path(folder(base, row))
                if not ok:
                    detail.set(reason)
            except (OSError, ValueError) as exc:
                detail.set(str(exc))

    def preview():
        import bw_export_panel as panel
        row = selected()
        if not row or not row.get("output"):
            detail.set("Choose a converted asset first.")
            return
        try:
            folder(base, row)
            panel.preview(base, base / row["output"])
        except (OSError, ValueError) as exc:
            detail.set(str(exc))

    ttk.Button(bottom, text="Open folder", command=open_selected).pack(side="right")
    ttk.Button(bottom, text="Preview", command=preview).pack(side="right", padx=4)
    nxt = ttk.Button(bottom, text="Next", command=lambda: refresh(300))
    prev = ttk.Button(bottom, text="Previous", command=lambda: refresh(-300))
    for button in (nxt, prev):
        button.pack(side="right", padx=3)
    tree.bind("<<TreeviewSelect>>", show)
    tree.bind("<Double-1>", lambda _: open_selected())
    for var in (query, state):
        var.trace_add("write", lambda *_: refresh())
    subset = actions.tools(win, base, rows, selected, refresh, detail)
    actions.inspector(box, base, tree, selected)
    tree.pack(fill="both", expand=True)
    refresh()
    return win
